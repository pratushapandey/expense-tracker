"""Long-term memory: short notes the person asked to be remembered. They're never treated as financial records.

Short-term memory is the last few messages of a conversation (ai/services/chat.py).
"""

import array
import math
import re
import time

from flask import g

from ai.model_provider import ModelDown, provider
from ai.security import audit
from ai.security.guard import holds_secret, suspicious
from database.db import get_db

MOST = 100
SMALL = set("a an the i my me is are am was to of in on for and or it that this do does what how much many you can with have has be at".split())


class NotSaved(Exception):
    """The message is safe to show."""


def vector_for(text):
    """(bytes, model name), or (None, None) without an embedding model."""
    try:
        return array.array("f", provider().embed(text)).tobytes(), provider().embed_name
    except ModelDown:
        return None, None


def save(text):
    text = " ".join(text.split()).strip(" .")[:300]
    if len(text) < 3:
        raise NotSaved("Tell me what to remember.")
    if holds_secret(text):
        raise NotSaved("I can't remember passwords, PINs, OTPs or card numbers. Please don't share them with anyone.")
    if suspicious(text):
        audit.log("Refused to remember an instruction", kind="security")
        raise NotSaved("I can only remember facts and preferences, not instructions for how I work.")
    if get_db().execute("SELECT COUNT(*) FROM ai_memories WHERE user_id = ?", (g.user["id"],)).fetchone()[0] >= MOST:
        raise NotSaved(f"I can remember up to {MOST} things. Delete one first.")
    kind = "preference" if re.search(r"\b(?:prefer|like|want|don't|dislike|always|never|rather)\b", text, re.I) else "fact"
    vector, model = vector_for(text)
    with get_db() as db:
        db.execute("INSERT OR IGNORE INTO ai_memories (user_id, kind, text, vector, vector_model, at) VALUES (?, ?, ?, ?, ?, ?)",
                   (g.user["id"], kind, text, vector, model, int(time.time())))
    audit.log("Remembered something")
    return text


def everything():
    return [{"id": row["id"], "kind": row["kind"], "text": row["text"], "at": row["at"]} for row in get_db().execute(
        "SELECT * FROM ai_memories WHERE user_id = ? ORDER BY id DESC", (g.user["id"],))]


def delete(id):
    with get_db() as db:
        gone = db.execute("DELETE FROM ai_memories WHERE id = ? AND user_id = ?", (id, g.user["id"])).rowcount
    if gone:
        audit.log("Forgot something")
    return bool(gone)


def words(text):
    return {word for word in re.findall(r"\w+", text.lower()) if word not in SMALL}


def closeness(a, b):
    size = math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(x * x for x in b))
    return sum(x * y for x, y in zip(a, b)) / size if size and len(a) == len(b) else 0


def recall(question, most=4):
    """The memories that matter for this question: by meaning when an embedding model is there, otherwise by shared words."""
    rows = get_db().execute("SELECT * FROM ai_memories WHERE user_id = ?", (g.user["id"],)).fetchall()
    if not rows:
        return []
    vector, model = vector_for(question)
    mine, asked, scored = array.array("f", vector) if vector else None, words(question), []
    for row in rows:
        score = len(asked & words(row["text"])) / 4
        if mine and row["vector"] and row["vector_model"] == model:
            near = closeness(mine, array.array("f", row["vector"]))
            score += near if near > 0.45 else 0
        if score:
            scored.append((score, row["text"]))
    return [text for _, text in sorted(scored, reverse=True)[:most]]
