"""Changes wait here until the person presses Approve. A model's words never count as approval.

Each request is sealed to one person, one tool and its exact values. It can be used once, within half an hour, or a week if a scheduled job made it.
"""

import hashlib
import hmac
import json
import secrets
import time

from flask import current_app, g

from ai.security import audit
from database.db import get_db

LASTS = 30 * 60
LASTS_ALONE = 7 * 86400  # for changes a scheduled job prepared, because nobody was there to see them


class Refused(Exception):
    """The message is safe to show."""


def seal(id, tool, args):
    text = json.dumps([id, g.user["id"], tool, args], sort_keys=True, ensure_ascii=False)
    return hmac.new(current_app.config["SECRET_KEY"].encode(), b"ai-approval:" + text.encode(), hashlib.sha256).hexdigest()


def propose(task, agent, tool, args):
    """Save a request for the person to decide. Asking for the same thing again in the same task gives the same request."""
    from ai.tools.registry import TOOLS
    db, now = get_db(), int(time.time())
    same = hashlib.sha256(json.dumps([tool, args], sort_keys=True).encode()).hexdigest()
    row = db.execute("SELECT * FROM ai_approvals WHERE user_id = ? AND same = ? AND (task_id IS ? OR (state = 'waiting' AND expires > ?)) ORDER BY at DESC",
                     (g.user["id"], same, task, now)).fetchone()
    if row and not (task is None and shown(row)["state"] == "expired"):
        return shown(row)
    id = secrets.token_urlsafe(12)
    with db:
        db.execute("INSERT INTO ai_approvals (id, user_id, task_id, agent, tool, args, summary, same, seal, at, expires) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                   (id, g.user["id"], task, agent, tool, json.dumps(args, sort_keys=True, ensure_ascii=False), TOOLS[tool].describe(args), same,
                    seal(id, tool, args), now, now + (LASTS if task else LASTS_ALONE)))
    audit.log("Asked for approval", tool, agent=agent, task=task)
    return shown(db.execute("SELECT * FROM ai_approvals WHERE id = ?", (id,)).fetchone())


def shown(row):
    state = "expired" if row["state"] == "waiting" and row["expires"] < time.time() else row["state"]
    return {"id": row["id"], "tool": row["tool"], "summary": row["summary"], "state": state, "result": row["result"], "expires": row["expires"]}


def mine(id):
    return get_db().execute("SELECT * FROM ai_approvals WHERE id = ? AND user_id = ?", (id, g.user["id"])).fetchone()


def replace(task):
    """A new plan takes the place of the last one in its conversation, so its unanswered changes can't be approved any more."""
    with get_db() as db:
        db.execute("""UPDATE ai_approvals SET expires = 0 WHERE user_id = ? AND state = 'waiting' AND task_id != ?
                      AND task_id IN (SELECT id FROM ai_tasks WHERE thread_id = (SELECT thread_id FROM ai_tasks WHERE id = ?))""", (g.user["id"], task, task))


def settle(task):
    """The task is over once nothing in it is waiting."""
    with get_db() as db:
        db.execute("""UPDATE ai_tasks SET state = 'done' WHERE id = ? AND user_id = ? AND state = 'waiting'
                      AND NOT EXISTS (SELECT 1 FROM ai_approvals WHERE task_id = ai_tasks.id AND state IN ('waiting', 'running'))""", (task, g.user["id"]))


def reject(id):
    with get_db() as db:
        if not db.execute("UPDATE ai_approvals SET state = 'rejected' WHERE id = ? AND user_id = ? AND state = 'waiting'", (id, g.user["id"])).rowcount:
            raise Refused("That request has already been dealt with.")
    settle(mine(id)["task_id"])
    audit.log("You said no", mine(id)["tool"], task=mine(id)["task_id"])
    return shown(mine(id))


def approve(id):
    """Called only by the person's own button press. Checks everything again, then does it once."""
    from ai.tools import registry
    row, db = mine(id), get_db()
    if not row:
        raise Refused("That request wasn't found.")
    args = json.loads(row["args"])
    if not hmac.compare_digest(seal(id, row["tool"], args), row["seal"]):
        audit.log("An approval didn't match its request", row["tool"], kind="security", task=row["task_id"])
        raise Refused("That request was changed after it was shown, so nothing was done.")
    if row["state"] == "waiting" and row["expires"] < time.time():
        raise Refused("That request has expired. Ask again.")
    with db:  # whoever changes the state first is the only one who carries on
        if not db.execute("UPDATE ai_approvals SET state = 'running' WHERE id = ? AND user_id = ? AND state = 'waiting'", (id, g.user["id"])).rowcount:
            raise Refused("That request has already been dealt with.")
    try:
        result, state = registry.run_approved(row["agent"], row["tool"], args, row["task_id"]), "done"
    except registry.ToolError as problem:
        result, state = str(problem), "failed"
    except Exception:
        current_app.logger.exception("An approved change failed")
        result, state = "Something went wrong, and nothing was saved.", "failed"
    with db:
        db.execute("UPDATE ai_approvals SET state = ?, result = ? WHERE id = ?", (state, result, id))
    settle(row["task_id"])
    audit.log("Approved change done" if state == "done" else "Approved change failed", row["tool"], agent=row["agent"], task=row["task_id"])
    return shown(mine(id))
