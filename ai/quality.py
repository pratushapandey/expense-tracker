"""Asks the assistant a fixed list of questions (quality.txt) and checks the answers, so a change that makes it worse is noticed.

flask ai-quality                 every question, with the model that's set up
flask ai-quality --only hindi    one group, or several with commas
flask ai-quality --no-model      what the assistant answers by itself

It runs on made-up demo records in a temporary folder. Nobody's own records are opened, and the real database isn't touched.
"""

import json
import tempfile
import time
from pathlib import Path

from flask import g

from app import app
from database.db import close_db, get_db, init_db, seed_db

NEEDS_MODEL = {"general", "hindi", "hinglish", "bengali", "tamil", "telugu", "marathi", "gujarati", "kannada", "malayalam"}
EMAIL = "quality@example.com"


def questions(only=None):
    """[(group, question, checks, carries on?)]"""
    found = []
    for line in (Path(__file__).parent / "quality.txt").read_text(encoding="utf-8").splitlines():
        if line.strip() and not line.startswith("#"):
            group, question, checks = (part.strip() for part in line.split(" | "))
            found.append((group.lstrip("> "), question, [check.strip() for check in checks.split(";")], line.startswith(">")))
    return [one for one in found if not only or one[0] in only]


def wrong(checks, message, tools):
    """What's missing from the answer, or None when it's right. Only fixed wording and tools are checked, not a model's style."""
    from ai.orchestration.graph import HELLO
    shown = "\n".join([message["text"], *(item["text"] + " " + json.dumps(item["table"] or "", ensure_ascii=False) for item in message["findings"])])
    for check in checks:
        kind, _, want = check.partition(":")
        fine = {"has": lambda: want.lower() in shown.lower(), "not": lambda: want.lower() not in shown.lower(), "tool": lambda: want in tools, "by": lambda: message["by"] == want,
                "change": lambda: any(want.lower() in one["summary"].lower() for one in message["approvals"]), "none": lambda: not message["approvals"],
                "text": lambda: len(message["text"]) > 15 and message["text"] != HELLO}[kind]()
        if not fine:
            return check
    return None


def run(only=None, tell=lambda line: None):
    """[{"group", "question", "missing", "said", "seconds"}] for each question."""
    from ai.services import chat
    keep = {key: app.config.get(key) for key in ("DATABASE", "LOG_DIR", "TESTING")}
    close_db()
    with tempfile.TemporaryDirectory() as folder:
        app.config.update(DATABASE=f"{folder}/quality.db", LOG_DIR=f"{folder}/logs", TESTING=True)  # TESTING answers at once, without a background thread
        try:
            init_db()
            seed_db(EMAIL, "only-for-this-run")
            with get_db() as db:
                db.execute("UPDATE users SET ai_ok = 2")
            g.user, g.categories = get_db().execute("SELECT * FROM users").fetchone(), None
            g.pop("categories")
            results, thread = [], None
            for group, question, checks, more in questions(only):
                started = time.time()
                task, thread = chat.ask(question, thread if more else None)
                message = chat.messages(thread)[-1]
                tools = [row["tool"] for row in get_db().execute("SELECT tool FROM ai_tool_calls WHERE task_id = ?", (task,))]
                failed = message["role"] != "assistant"
                missing = "no answer" if failed else wrong(checks, message, tools)
                results.append({"group": group, "question": question, "missing": missing, "said": "" if failed else message["text"][:200], "seconds": round(time.time() - started, 1)})
                tell(results[-1])
            return results
        finally:
            close_db()
            app.config.update(keep)


def report(results, before):
    """The score for each group, and what got worse or better since the last run."""
    lines, groups = [], dict.fromkeys(one["group"] for one in results)
    for group in groups:
        rows = [one for one in results if one["group"] == group]
        lines.append(f"{group:<11}{sum(not one['missing'] for one in rows):>4} of {len(rows):<4}{sum(one['seconds'] for one in rows) / len(rows):>6.1f} s each")
    right = sum(not one["missing"] for one in results)
    lines.append(f"{'All':<11}{right:>4} of {len(results)}, {right * 100 // max(1, len(results))}%")
    was = {one["question"]: one["missing"] for one in before}
    for title, rows in (("Worse than last time", [one for one in results if one["missing"] and was.get(one["question"], "new") is None]),
                        ("Better than last time", [one for one in results if not one["missing"] and was.get(one["question"])])):
        if rows:
            lines += ["", f"{title}:", *(f"  {one['question']}" for one in rows)]
    return "\n".join(lines)
