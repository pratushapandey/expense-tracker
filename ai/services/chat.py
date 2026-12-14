"""Conversations and the tasks that answer them. A task runs in the background, so a slow model never holds up a page."""

import json
import re
import time
from concurrent.futures import ThreadPoolExecutor

from flask import current_app, g

import steps
from ai.agents.base import Job, finding
from ai.security import approvals, audit
from ai.security.guard import clean, forbidden, hide_secrets
from ai.services import ratings
from database.db import get_db

workers = ThreadPoolExecutor(max_workers=2, thread_name_prefix="assistant")
STUCK = 10 * 60  # a task still running after this long was cut off by a restart


class Busy(Exception):
    pass


def thread(id):
    return get_db().execute("SELECT * FROM ai_threads WHERE id = ? AND user_id = ?", (id, g.user["id"])).fetchone()


def threads(kind="chat"):
    """The assistant ("chat") and Money AI Team ("team") keep separate conversations. Plans also show how far they got."""
    return [dict(row) for row in get_db().execute(
        """SELECT id, title, at, (SELECT COUNT(*) FROM ai_approvals WHERE state = 'done' AND task_id IN (SELECT id FROM ai_tasks WHERE thread_id = ai_threads.id)) AS done,
           (SELECT COUNT(*) FROM ai_approvals WHERE state = 'waiting' AND expires > ? AND task_id IN (SELECT id FROM ai_tasks WHERE thread_id = ai_threads.id)) AS waiting
           FROM ai_threads WHERE user_id = ? AND kind = ? ORDER BY at DESC, id DESC LIMIT 100""", (int(time.time()), g.user["id"], kind))]


def open_thread(id, title, kind="chat"):
    now = int(time.time())
    if not id and kind == "chat":
        delete_old()
    with get_db() as db:
        if id:
            db.execute("UPDATE ai_threads SET at = ? WHERE id = ? AND user_id = ?", (now, id, g.user["id"]))
            return id
        return db.execute("INSERT INTO ai_threads (user_id, title, at, kind) VALUES (?, ?, ?, ?)", (g.user["id"], title[:60], now, kind)).lastrowid


def facts(task):
    """What someone has told Money AI Team in this conversation, such as the goal and their salary."""
    row = get_db().execute("SELECT facts FROM ai_threads WHERE user_id = ? AND id = (SELECT thread_id FROM ai_tasks WHERE id = ?)", (g.user["id"], task)).fetchone()
    return json.loads(row["facts"]) if row else {}


def told_before(task):
    """Income and usual spending from the last Money AI Team conversation that had them, if it's recent. Deleting that conversation forgets them."""
    for row in get_db().execute("SELECT facts FROM ai_threads WHERE user_id = ? AND kind = 'team' AND at > ? AND id != (SELECT thread_id FROM ai_tasks WHERE id = ?) ORDER BY at DESC, id DESC LIMIT 10",
                                (g.user["id"], int(time.time()) - 90 * 86400, task)):
        if found := {slot: amount for slot, amount in json.loads(row["facts"]).items() if slot in ("income", "spend") and amount}:
            return found
    return {}


def keep_facts(task, known):
    with get_db() as db:
        db.execute("UPDATE ai_threads SET facts = ? WHERE user_id = ? AND id = (SELECT thread_id FROM ai_tasks WHERE id = ?)", (json.dumps(known, ensure_ascii=False), g.user["id"], task))


def say(thread_id, role, text, task=None, extra=None):
    with get_db() as db:
        db.execute("INSERT INTO ai_messages (thread_id, user_id, task_id, role, text, extra, at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                   (thread_id, g.user["id"], task, role, text, json.dumps(extra or {}, ensure_ascii=False), int(time.time())))


def new_task(thread_id, question):
    """One at a time in each conversation, so pressing Ask twice doesn't do the work twice."""
    now = int(time.time())
    with get_db() as db:
        db.execute("UPDATE ai_tasks SET state = 'failed', error = 'This was interrupted. Try again.', ended = ? WHERE user_id = ? AND state = 'running' AND at < ?",
                   (now, g.user["id"], now - STUCK))
        id = db.execute("""INSERT INTO ai_tasks (user_id, thread_id, question, at) SELECT ?, ?, ?, ?
                           WHERE NOT EXISTS (SELECT 1 FROM ai_tasks WHERE thread_id = ? AND state = 'running')""",
                        (g.user["id"], thread_id, question, now, thread_id))
    if not id.rowcount:
        raise Busy
    return id.lastrowid


SCAM = re.compile(r"^\W*(?:please |can you )*(?:check (?:if )?(?:this|the) (?:message|sms|email|text)(?: (?:is|for) (?:an? )?scam)?|is (?:this|it) (?:message |sms |email )?(?:an? )?(?:scam|fraud|fake|real|genuine)(?: message| sms| email)?)\W*[:?\n-]\s*(?=\S{2,}\s+\S)", re.I)


def check_scam(text, thread_id, agent):
    import scams
    thread_id = open_thread(thread_id, "Scam check", "team" if agent == "team" else "chat")
    task = new_task(thread_id, "[a message to check, not saved]")
    say(thread_id, "user", "[a message to check, not saved]", task)
    found = scams.check(text)
    items = [finding("note", f"{found['title']}. {found['advice']}"), *(finding("note", f"{what}. {why}") for what, why in found["signs"])]
    finish(task, thread_id, {"answer": "\n".join(item["text"] for item in items), "by": "rules", "findings": items})
    return task, thread_id


def ask(question, thread_id=None, agent=None):
    if pasted := SCAM.match(question):  # a pasted message may hold codes or links, so it's checked and never stored
        return check_scam(question[pasted.end():], thread_id, agent)
    refused = forbidden(question)
    # A password or OTP typed by mistake is never stored, not even in the conversation.
    question = "[a message about something private, not saved]" if refused and refused[0] == "secret" else hide_secrets(question)
    thread_id = open_thread(thread_id, question, "team" if agent == "team" else "chat")
    task = new_task(thread_id, question)
    if refused and refused[0] == "secret":
        say(thread_id, "user", question, task)
        audit.log("Refused a request", "secret", kind="security", task=task)
        finish(task, thread_id, {"answer": refused[1], "by": "refused"})
        return task, thread_id
    history = [{"role": row["role"], "content": row["text"][:1500]} for row in reversed(get_db().execute(
        "SELECT role, text FROM ai_messages WHERE thread_id = ? AND user_id = ? ORDER BY id DESC LIMIT 6", (thread_id, g.user["id"])).fetchall())]
    say(thread_id, "user", question, task)
    start(task, thread_id, {"question": question, "history": history, "agent": agent})
    return task, thread_id


def start(task, thread_id, state):
    app, owner = current_app._get_current_object(), g.user["id"]
    if app.testing or not app.config["BACKGROUND_THREADS"]:
        run(task, thread_id, state)
    else:
        workers.submit(in_background, app, owner, task, thread_id, state)


def in_background(app, owner, task, thread_id, state):
    with app.app_context():
        g.user = get_db().execute("SELECT * FROM users WHERE id = ? AND NOT frozen", (owner,)).fetchone()
        if g.user:
            run(task, thread_id, state)


def run(task, thread_id, state):
    steps.write("assistant", "Started on a question", f"task {task}")
    try:
        from ai.orchestration import graph
        finish(task, thread_id, graph.run(task, state))
    except Exception:
        current_app.logger.exception("An assistant task failed")
        with get_db() as db:
            db.execute("UPDATE ai_tasks SET state = 'failed', error = ?, ended = ? WHERE id = ?",
                       ("Something went wrong while working on this. Nothing was changed.", int(time.time()), task))


def finish(task, thread_id, done):
    steps.write("assistant", f"Answered by {done['by']}", f"task {task}")
    if not thread(thread_id):
        return  # deleted while it was running
    say(thread_id, "assistant", done["answer"], task, {"by": done["by"], "findings": done.get("findings", []), "approvals": done.get("approvals", [])})
    with get_db() as db:
        db.execute("UPDATE ai_tasks SET state = ?, step = 'Done', ended = ? WHERE id = ?",
                   ("waiting" if done.get("approvals") else "done", int(time.time()), task))


def retry(id):
    """Carry on with a failed task from its last finished step."""
    row = task(id)
    with get_db() as db:
        if not row or not db.execute("UPDATE ai_tasks SET state = 'running', error = NULL, ended = NULL, at = ? WHERE id = ? AND state = 'failed'", (int(time.time()), id)).rowcount:
            return False
    start(id, row["thread_id"], {"question": row["question"], "history": [], "agent": "team" if thread(row["thread_id"])["kind"] == "team" else None})
    return True


def task(id):
    return get_db().execute("SELECT * FROM ai_tasks WHERE id = ? AND user_id = ?", (id, g.user["id"])).fetchone()


def shown_task(row):
    return {"id": row["id"], "thread": row["thread_id"], "question": row["question"], "state": row["state"], "step": row["step"],
            "steps": json.loads(row["steps"]), "error": row["error"], "at": row["at"]}


def messages(thread_id):
    found = []
    for row in get_db().execute("SELECT * FROM ai_messages WHERE thread_id = ? AND user_id = ? ORDER BY id", (thread_id, g.user["id"])):
        extra = json.loads(row["extra"])
        waiting = [approvals.shown(item) for id in extra.get("approvals", []) if (item := approvals.mine(id))]
        found.append({"id": row["id"], "role": row["role"], "text": row["text"], "at": row["at"], "by": extra.get("by"),
                      "findings": extra.get("findings", []), "approvals": waiting})
    rated = ratings.given([one["id"] for one in found if one["role"] == "assistant"])
    return [{**one, "rated": rated.get(one["id"])} for one in found]


def delete_thread(id):
    from ai.orchestration import graph
    graph.forget([row["id"] for row in get_db().execute("SELECT id FROM ai_tasks WHERE thread_id = ? AND user_id = ?", (id, g.user["id"]))])
    with get_db() as db:
        # A change nobody approved goes with its conversation.
        db.execute("DELETE FROM ai_approvals WHERE user_id = ? AND task_id IN (SELECT id FROM ai_tasks WHERE thread_id = ?)", (g.user["id"], id))
        return bool(db.execute("DELETE FROM ai_threads WHERE id = ? AND user_id = ?", (id, g.user["id"])).rowcount)


CHAT_MINUTES = 30


def delete_old():
    """The assistant keeps no past chats: one that's been quiet for half an hour is deleted. Plans stay for AI_KEEP_DAYS."""
    now = int(time.time())
    for row in get_db().execute("SELECT id FROM ai_threads WHERE user_id = ? AND (at < ? OR kind = 'chat' AND at < ? AND id NOT IN (SELECT thread_id FROM ai_tasks WHERE state = 'running' AND user_id = ai_threads.user_id))",
                                (g.user["id"], now - current_app.config["AI_SETTINGS"].keep_days * 86400, now - CHAT_MINUTES * 60)).fetchall():
        delete_thread(row["id"])


def document(filename, thread_id, work):
    """Record an upload as a turn in the conversation. work(job) reads it and returns the findings."""
    from ai.tools.registry import ToolError
    name = clean(filename)[:60] or "a file"
    thread_id = open_thread(thread_id, name)
    id = new_task(thread_id, f"Read {name}")
    say(thread_id, "user", f"Read {name}", id)
    job = Job("document", "", id)
    try:
        found = work(job)
    except ToolError as problem:
        found = [{"kind": "note", "text": str(problem), "table": None, "bars": None}]
    except Exception:
        with get_db() as db:
            db.execute("UPDATE ai_tasks SET state = 'failed', error = 'The file could not be read.', ended = ? WHERE id = ?", (int(time.time()), id))
        raise
    finish(id, thread_id, {"answer": "\n".join(item["text"] for item in found), "by": "rules", "findings": found, "approvals": job.approvals})
    return id, thread_id
