"""Thumbs up or down on an answer, so wrong ones can be found and fixed. The words are kept only if the person chooses to share them."""

import time

from flask import g

from ai.security.guard import hide_secrets
from database.db import get_db

REASONS = {"facts": "The facts are wrong", "misread": "It misunderstood me", "unhelpful": "It didn't help"}
KEEP = 180 * 86400


def rate(message_id, good, reason=None, share=False):
    """False if it isn't one of their answers. Rating again replaces the last one."""
    db = get_db()
    answer = db.execute("SELECT * FROM ai_messages WHERE id = ? AND user_id = ? AND role = 'assistant'", (message_id, g.user["id"])).fetchone()
    if not answer:
        return False
    asked = share and db.execute("SELECT text FROM ai_messages WHERE thread_id = ? AND id < ? AND role = 'user' ORDER BY id DESC LIMIT 1", (answer["thread_id"], message_id)).fetchone()
    now = int(time.time())
    with db:
        db.execute("DELETE FROM ai_ratings WHERE at < ?", (now - KEEP,))
        db.execute("INSERT OR REPLACE INTO ai_ratings (user_id, message_id, good, reason, question, answer, at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                   (g.user["id"], message_id, good, None if good else reason, hide_secrets(asked["text"]) if asked else None, hide_secrets(answer["text"])[:2000] if share else None, now))
    return True


def given(ids):
    """{message id: good} for the answers on screen."""
    if not ids:
        return {}
    return {row["message_id"]: bool(row["good"]) for row in get_db().execute(
        f"SELECT message_id, good FROM ai_ratings WHERE user_id = ? AND message_id IN ({','.join('?' * len(ids))})", (g.user["id"], *ids))}


def report():
    """For whoever runs the site: how many of each, and the answers people chose to share. No names."""
    db = get_db()
    good, bad = (db.execute("SELECT COUNT(*) FROM ai_ratings WHERE good = ?", (n,)).fetchone()[0] for n in (1, 0))
    lines = [f"{good} helpful, {bad} not helpful, in the last 180 days."]
    lines += [f"  {text}: {count}" for key, text in REASONS.items() if (count := db.execute("SELECT COUNT(*) FROM ai_ratings WHERE reason = ?", (key,)).fetchone()[0])]
    for row in db.execute("SELECT * FROM ai_ratings WHERE answer IS NOT NULL AND NOT good ORDER BY at DESC LIMIT 50"):
        lines.append(f"\n[{REASONS.get(row['reason'], 'No reason given')}]\nAsked: {row['question'] or ''}\nAnswered: {row['answer']}")
    return "\n".join(lines)
