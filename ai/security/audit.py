"""What the assistant did and refused. Kept for 180 days and shown to the person on the assistant page."""

import json
import time

from flask import current_app, g

import steps
from ai.security.guard import clean
from database.db import get_db

KEEP = 180 * 86400


def log(what, detail="", kind="audit", agent=None, task=None):
    """kind is "audit" for ordinary work and "security" for anything refused or suspicious."""
    now = int(time.time())
    steps.write("assistant", what, agent, f"task {task}" if task else None)
    with get_db() as db:
        db.execute("INSERT INTO ai_events (user_id, task_id, kind, agent, what, detail, at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                   (g.user["id"], task, kind, agent, what, str(clean(detail))[:300], now))
        db.execute("DELETE FROM ai_events WHERE at < ?", (now - KEEP,))
    # The server's log gets no questions, notes or amounts.
    current_app.logger.info(json.dumps({"ai": kind, "what": what, "agent": agent, "task": task, "user": g.user["id"]}))


def tool_used(task, agent, name, args, outcome, started):
    steps.write("assistant", f"Used {name.replace('_', ' ')}", agent, outcome, f"{(time.time() - started) * 1000:.0f} ms", f"task {task}" if task else None)
    with get_db() as db:
        db.execute("INSERT INTO ai_tool_calls (user_id, task_id, agent, tool, args, outcome, ms, at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                   (g.user["id"], task, agent, name, json.dumps(clean(args), ensure_ascii=False, default=str)[:1000], outcome,
                    int((time.time() - started) * 1000), int(started)))
        db.execute("DELETE FROM ai_tool_calls WHERE at < ?", (int(started) - KEEP,))
