"""Autopilot, Money AI Team, and the chat's API under /api/v1/ai. The assistant itself is in ai/, and docs/AI.md explains it.

Everything here works for the signed-in person only. Nothing else in Cashlume depends on it.
"""

import json
import os
from datetime import date
from functools import wraps
from typing import Annotated, Literal

import click
from flask import abort, flash, g, jsonify, redirect, render_template, request, session, url_for
from pydantic import Field, ValidationError

import assistant_pages
import data_pages
import statements
import steps
from ai import guide, speech
from ai.agents import catalogue
from ai.agents import document as document_agent
from ai.memory import store
from ai.model_provider import ModelDown, provider
from ai.security import approvals
from ai.security.guard import clean
from ai.services import automations, chat, checks, documents, ratings
from ai.tools import changing, looking, reading  # noqa: F401  (adds them to the registry)
from ai.tools.registry import Args
from app import allowed, app, count_attempt, login_required, moment
from database.db import get_db

IDEAS = ("Summarise my month", "Where can I cut back?", "What if I spend 20% less on shopping?", "Will I go over any limit?")
GUIDE_IDEAS = ("What is Autopilot?", "How does Money AI Team work?", "How is safe to spend worked out?")


def outside():
    return app.config["AI_SETTINGS"].outside


def agreed(user):
    """1 means they agreed to send details to Anthropic. 2 means only to an assistant that runs here."""
    return user["ai_ok"] == 1 or user["ai_ok"] == 2 and not outside()


def news(user):
    """Is there a message they haven't seen? Shows as a dot on the chat button."""
    return bool(user and app.config["AI_ENABLED"] and agreed(user) and get_db().execute(
        "SELECT 1 FROM ai_notifications WHERE user_id = ? AND text != '' AND NOT seen AND day <= ?", (user["id"], date.today().isoformat())).fetchone())


app.jinja_env.globals.update(ai_agreed=agreed, ai_outside=outside, ai_ideas=IDEAS, ai_guide_ideas=GUIDE_IDEAS, ai_agents=catalogue.AGENTS, ai_voice=lambda: speech.ready())


def api(rule, method="GET", needs_agreement=True, **options):
    """A JSON endpoint. The same CSRF, frozen-account and sign-in checks as every page have already run."""
    def add(view):
        @wraps(view)
        def wrapped(**values):
            if not app.config["AI_ENABLED"]:
                abort(404)
            if g.user is None:
                return jsonify(error="Sign in first."), 401
            if needs_agreement and not agreed(g.user):
                return jsonify(error="Turn on the assistant first."), 403
            return view(**values)
        return app.route("/api/v1/ai" + rule, methods=[method], **options)(wrapped)
    return add


def too_many():
    key = f"ai:{g.user['id']}"
    if not allowed(key, app.config["AI_SETTINGS"].per_hour, 60):
        return jsonify(error="You've used the assistant a lot this hour. Please try again later."), 429
    count_attempt(key)


class Question(Args):
    message: Annotated[str, Field(min_length=1, max_length=1000)]
    thread_id: int | None = None
    agent: Literal["finance", "budget", "forecast", "reporting", "document", "automation", "team"] | None = None


class Rating(Args):
    good: bool
    reason: Literal["facts", "misread", "unhelpful"] | None = None
    share: bool = False


class Memory(Args):
    text: Annotated[str, Field(min_length=3, max_length=300)]


def body(shape):
    """The request's JSON as a checked object, or None."""
    try:
        return shape.model_validate(request.get_json(silent=True))
    except ValidationError:
        return None


# ---- Page ----

@app.route("/autopilot")
@login_required
def autopilot():
    if not app.config["AI_ENABLED"]:
        abort(404)
    ready = agreed(g.user)
    if ready:
        checks.look()
    return render_template("autopilot.html", jobs=automations.shown(), waiting=automations.waiting() if ready else [])


def job_or_404():
    if not app.config["AI_ENABLED"] or request.form.get("kind") not in automations.JOBS:
        abort(404)
    if not agreed(g.user):
        flash("Turn on the assistant first.", "error")
        return None
    return request.form["kind"]


@app.route("/autopilot/switch", methods=["POST"])
@login_required
def switch_automation():
    if kind := job_or_404():
        on, name = request.form.get("on") == "yes", automations.JOBS[kind][0]
        result = automations.switch(kind, on)
        flash(f"{name} is on. {result}" if on else f"{name} is off.")
    return redirect(url_for("autopilot"))


@app.route("/autopilot/run", methods=["POST"])
@login_required
def run_automation():
    if (kind := job_or_404()) and kind in automations.rows():
        flash(f"{automations.JOBS[kind][0]}: {automations.run(kind)}")
    return redirect(url_for("autopilot"))


@app.route("/money-ai-team")
@login_required
def money_ai_team():
    if not app.config["AI_ENABLED"]:
        abort(404)
    return render_template("money_ai_team.html", agents=catalogue.cards())


def back_to_chat():
    """The page they were on, with the chat open. Only addresses that open as a page here are used."""
    page = request.form.get("back", "")
    try:
        endpoint, values = app.url_map.bind("").match(page, method="GET")
        return redirect(url_for(endpoint, **values, _anchor="chat"))
    except Exception:
        return redirect(url_for("dashboard", _anchor="chat"))


@app.route("/assistant/allow", methods=["POST"])
@login_required
def allow_assistant():
    on = request.form.get("allow") == "yes"
    with get_db() as db:
        db.execute("UPDATE users SET ai_ok = ? WHERE id = ?", ((1 if outside() else 2) if on else 0, g.user["id"]))
    if on:
        return back_to_chat()
    flash("The assistant is off. Your conversations are still here if you turn it on again.")
    return redirect(url_for("money_ai_team"))


@app.route("/assistant/erase", methods=["POST"])
@login_required
def erase_assistant():
    """Conversations, memories, requests, reminders and the activity log. Money records aren't touched."""
    forget_progress()
    with get_db() as db:
        for table in ("ai_threads", "ai_memories", "ai_approvals", "ai_tool_calls", "ai_events", "ai_notifications", "ai_automations", "ai_ratings"):
            db.execute(f"DELETE FROM {table} WHERE user_id = ?", (g.user["id"],))
    flash("Everything the assistant kept about you has been deleted.")
    return redirect(url_for("money_ai_team"))


def forget_progress(owner=None):
    """Also used when an account is deleted, so it must never get in the way of that."""
    tasks = [row["id"] for row in get_db().execute("SELECT id FROM ai_tasks WHERE user_id = ?", (owner or g.user["id"],))]
    if tasks:
        try:
            from ai.orchestration import graph
            graph.forget(tasks)
        except Exception:
            app.logger.exception("The assistant's progress file couldn't be cleared")


# ---- API ----

@app.route("/api/v1/ai/guide", methods=["POST"])
def ai_guide():
    """How Cashlume works, for anyone. It has no access to records, and the question isn't saved."""
    if not app.config["AI_ENABLED"]:
        abort(404)
    asked, key = body(Question), f"guide:{request.remote_addr}"
    if not asked:
        return jsonify(error="Type a question of up to 1,000 characters."), 400
    if not allowed(key, 60, 60):
        return jsonify(error="That's a lot of questions for now. Please try again later, or look in the Help centre."), 429
    count_attempt(key)
    text, topic, stage, needs_login = guide.answer(asked.message, tuple(session.get("topic", ())) or None, g.user is not None)
    if topic:
        session["topic"] = [topic, stage]
    steps.write("assistant", "Asked to sign in or agree first" if needs_login else f"Explained {topic or 'something'}", None if g.user else "visitor")
    return jsonify(text=text, login=needs_login)


@api("/status", needs_agreement=False)
def ai_status():
    model = provider()
    ready = model.available()
    return jsonify(model=model.name if ready else None, mode="model" if ready else "rules", outside=outside(), agreed=agreed(g.user))


@api("/chat", "POST")
def ai_chat():
    asked = body(Question)
    if not asked:
        return jsonify(error="Type a question of up to 1,000 characters."), 400
    kind = "team" if asked.agent == "team" else "chat"
    if asked.thread_id and not ((found := chat.thread(asked.thread_id)) and found["kind"] == kind):
        return jsonify(error="That conversation wasn't found."), 404
    if problem := too_many():
        return problem
    try:
        task, thread = chat.ask(asked.message, asked.thread_id, asked.agent)
    except chat.Busy:
        return jsonify(error="I'm still working on your last question."), 409
    return jsonify(task=task, thread=thread), 202


def pdf_pages(data):
    """A locked or scanned PDF goes to the statement reader, which says what's wrong with it."""
    try:
        return documents.read(data)
    except statements.Unreadable:
        return []


@api("/messages/<int:id>/rating", "POST")
def ai_rate(id):
    given = body(Rating)
    if not given:
        return jsonify(error="Choose one of the answers."), 400
    return jsonify(saved=True) if ratings.rate(id, given.good, given.reason, given.share) else (jsonify(error="That answer wasn't found."), 404)


VISITOR_RECORDINGS, ALL_VISITOR_RECORDINGS = 20, 200  # an hour, from one address and from everyone who isn't signed in


@app.route("/api/v1/ai/speech", methods=["POST"], endpoint="ai_speech")
def ai_speech():
    """Up to 30 seconds of sound in, text out. Neither is saved. Visitors can use it too, with fewer recordings an hour, because it's heavy work for the server."""
    if not app.config["AI_ENABLED"]:
        abort(404)
    if not speech.ready():
        return jsonify(error="Voice isn't set up on this site."), 503
    if g.user:
        if problem := too_many():
            return problem
    else:
        mine, everyone = f"speech:{request.remote_addr}", "speech:visitors"
        if not allowed(mine, VISITOR_RECORDINGS, 60) or not allowed(everyone, ALL_VISITOR_RECORDINGS, 60):
            return jsonify(error="That's a lot of recordings for now. Please type your question, or try again later."), 429
        count_attempt(mine, everyone)
    sound = request.files.get("sound")
    try:
        return jsonify(text=speech.listen(sound.read() if sound else b""))
    except speech.NotHeard as problem:
        return jsonify(error=str(problem)), 422


@api("/documents", "POST", endpoint="ai_document")
def ai_document():
    """A receipt photo or a statement. The file is read and thrown away. Nothing is added to the records here."""
    file, thread = request.files.get("file"), request.form.get("thread_id", type=int)
    data = file.read() if file else b""
    if not data:
        return jsonify(error="Choose a file first."), 400
    if thread and not chat.thread(thread):
        return jsonify(error="That conversation wasn't found."), 404
    if problem := too_many():
        return problem
    try:
        if assistant_pages.photo_kind(data):
            read = assistant_pages.read_receipt(data)
            read["items"] = assistant_pages.read_items(data, read["amount"])
            found = lambda job: document_agent.receipt(job, read)
        elif data.startswith(b"%PDF") and documents.is_document(pages := pdf_pages(data)):
            found = lambda job: documents.keep(job, clean(file.filename or "")[:60] or "Your document", pages)
        else:
            rows, more = data_pages.review(statements.read(file.filename or "", data, "", request.form.get("password", "")[:100]))
            found = lambda job: document_agent.statement(job, rows, more)
        task, thread = chat.document(file.filename or "", thread, found)
    except statements.Unreadable as problem:
        return jsonify(error=str(problem)), 422
    except assistant_pages.NotReceipt as problem:
        return jsonify(error=str(problem)), 422
    except ModelDown:
        return jsonify(error="Reading photos needs a vision model, and none is running. Type the expense in, or attach a PDF, Excel or CSV statement."), 503
    except chat.Busy:
        return jsonify(error="I'm still working on your last question."), 409
    return jsonify(task=task, thread=thread), 201


@api("/threads")
def ai_threads():
    return jsonify(threads=chat.threads("team" if request.args.get("kind") == "team" else "chat"))


@api("/threads/<int:id>")
def ai_thread(id):
    row = chat.thread(id)
    if not row:
        return jsonify(error="That conversation wasn't found."), 404
    latest = get_db().execute("SELECT * FROM ai_tasks WHERE thread_id = ? AND user_id = ? ORDER BY id DESC LIMIT 1", (id, g.user["id"])).fetchone()
    return jsonify(id=id, kind=row["kind"], title=row["title"], messages=chat.messages(id), task=latest and chat.shown_task(latest))


@api("/threads/<int:id>", "DELETE")
def ai_delete_thread(id):
    return jsonify(deleted=True) if chat.delete_thread(id) else (jsonify(error="That conversation wasn't found."), 404)


@api("/memories")
def ai_memories():
    return jsonify(memories=store.everything())


@api("/memories", "POST")
def ai_add_memory():
    given = body(Memory)
    try:
        return (jsonify(text=store.save(given.text)), 201) if given else (jsonify(error="Type 3 to 300 characters."), 400)
    except store.NotSaved as problem:
        return jsonify(error=str(problem)), 422


@api("/memories/<int:id>", "DELETE")
def ai_delete_memory(id):
    return jsonify(deleted=True) if store.delete(id) else (jsonify(error="That memory wasn't found."), 404)


@api("/tasks")
def ai_tasks():
    rows = get_db().execute("SELECT * FROM ai_tasks WHERE user_id = ? ORDER BY id DESC LIMIT 30", (g.user["id"],))
    return jsonify(tasks=[chat.shown_task(row) for row in rows])


@api("/tasks/<int:id>")
def ai_task(id):
    row = chat.task(id)
    return jsonify(chat.shown_task(row)) if row else (jsonify(error="That task wasn't found."), 404)


@api("/tasks/<int:id>/retry", "POST")
def ai_retry(id):
    if problem := too_many():
        return problem
    return (jsonify(task=id), 202) if chat.retry(id) else (jsonify(error="That task can't be tried again."), 409)


@api("/approvals")
def ai_approvals():
    rows = get_db().execute("SELECT * FROM ai_approvals WHERE user_id = ? ORDER BY at DESC LIMIT 30", (g.user["id"],))
    return jsonify(approvals=[approvals.shown(row) for row in rows])


def decide(id, how):
    if not approvals.mine(id):
        return jsonify(error="That request wasn't found."), 404
    try:
        return jsonify(how(id))
    except approvals.Refused as problem:
        return jsonify(error=str(problem)), 409


@api("/approvals/<id>/approve", "POST")
def ai_approve(id):
    return decide(id, approvals.approve)


@api("/approvals/<id>/reject", "POST")
def ai_reject(id):
    return decide(id, approvals.reject)


@api("/notifications")
def ai_notifications():
    try:
        checks.look()
    except Exception:  # the daily check is a bonus, so the page still opens without it
        app.logger.exception("The assistant's daily check failed")
    return jsonify(notifications=checks.shown())


@api("/notifications/seen", "POST")
def ai_seen():
    checks.seen()
    return jsonify(done=True)


@api("/audit")
def ai_audit():
    """The person's own log: what was used, what was refused and what they approved."""
    db, me = get_db(), (g.user["id"],)
    events = [{"what": r["what"], "detail": r["detail"], "kind": r["kind"], "when": moment(r["at"])} for r in db.execute(
        "SELECT * FROM ai_events WHERE user_id = ? ORDER BY id DESC LIMIT 50", me)]
    calls = [{"agent": r["agent"], "tool": r["tool"], "outcome": r["outcome"], "ms": r["ms"], "when": moment(r["at"])} for r in db.execute(
        "SELECT * FROM ai_tool_calls WHERE user_id = ? ORDER BY id DESC LIMIT 50", me)]
    return jsonify(events=events, tools=calls)


# ---- For whoever runs the site ----

@app.route("/healthz")
def healthz():
    """Is the site up? A missing model isn't a fault, because everything else works without one."""
    get_db().execute("SELECT 1")
    return jsonify(ok=True)


@app.cli.command("ai-status")
def ai_status_command():
    """Show which model the assistant uses and whether it answers."""
    settings = app.config["AI_SETTINGS"]
    print(f"Provider: {settings.provider}. Model: {settings.claude_model if settings.outside else settings.model}. Ready: {'yes' if provider().available() else 'no, so answers come from rules'}")


@app.cli.command("ai-ratings")
def ai_ratings_command():
    """Show how people rated the answers, and the wrong ones they chose to share."""
    print(ratings.report())


@app.cli.command("get-speech-model")
def get_speech_model_command():
    """Download the model that turns speech into text (about 550 MB)."""
    print(f"Saved to {speech.download()}")


@app.cli.command("ai-checks")
def ai_checks_command():
    """Run the daily check for everyone who uses the assistant. Good for a scheduled job."""
    print(f"Checked {checks.look_for_everyone()}")


@app.cli.command("ai-benchmark")
@click.argument("models", nargs=-1, required=True)
def ai_benchmark_command(models):
    """Score local models on routing, JSON, faithful wording and speed, using made-up figures."""
    from ai import benchmark
    for name in models:
        score = benchmark.measure(app.config["AI_SETTINGS"], name)
        if score:
            print(f"{name}: routing {score[0]}/{len(benchmark.ROUTES)}, JSON {score[1]}/{len(benchmark.ROUTES)}, usable answers {score[2]}/{len(benchmark.QUESTIONS)}, {score[3]:.1f} s each")
        else:
            print(f"{name}: not available. Run: ollama pull {name}")


@app.cli.command("ai-quality")
@click.option("--only", help="Groups from ai/quality.txt, separated by commas.")
@click.option("--no-model", is_flag=True, help="Skip the questions that need a model, and answer without one.")
def ai_quality_command(only, no_model):
    """Ask 150 fixed questions about made-up records, score the answers and compare with the last run."""
    from ai import quality
    from ai.model_provider import NoModel
    groups = {one[0] for one in quality.questions()}
    chosen = {name.strip() for name in only.split(",")} if only else groups
    if chosen - groups:
        raise click.ClickException(f"Choose from: {', '.join(sorted(groups))}")
    if no_model:
        chosen, app.config["AI_MODEL_PROVIDER"] = chosen - quality.NEEDS_MODEL, NoModel()
    name = "no model" if no_model or not provider().available() else provider().name
    print(f"Model: {name}")
    results = quality.run(chosen, lambda one: one["missing"] and print(f"WRONG  {one['question']}\n       expected {one['missing']}, said: {one['said'][:140]!r}"))
    saved = os.path.join(app.instance_path, "ai-quality.json")
    try:
        with open(saved, encoding="utf-8") as file:
            everything = json.load(file)
    except (OSError, ValueError):
        everything = {}
    before = everything.get(name, [])
    print("\n" + quality.report(results, before))
    asked = {one["question"] for one in results}
    everything[name] = [one for one in before if one["question"] not in asked] + results
    with open(saved, "w", encoding="utf-8") as file:
        json.dump(everything, file, ensure_ascii=False, indent=1)
    raise SystemExit(any(one["missing"] for one in results))
