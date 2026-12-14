"""The knowledge base: what the assistant and Money AI Team can look up besides someone's own records (retrieval, or RAG).

files/*.md holds it, and one "## heading" is one passage. Cashlume's own help is added from the code that already holds it.
To add knowledge, write another passage in a file. Nothing else is needed.

Passages are found by shared words, and also by meaning when a local embedding model is running. They hold general information
only. Nobody's records are ever put in here.
"""

import array
import hashlib
import math
import re
from functools import lru_cache
from pathlib import Path

from ai.memory.store import closeness, words
from ai.model_provider import ModelDown, provider
from app import rupees
from database.db import get_db

FILES = Path(__file__).parent / "files"


def sections(name):
    for part in re.split(r"(?m)^## ", (FILES / name).read_text(encoding="utf-8"))[1:]:
        title, _, body = part.partition("\n")
        yield title.strip(), body.strip()


@lru_cache(maxsize=1)
def places():
    found = []
    for title, body in sections("trips.md"):
        name, names, cost, reach, best = [part.strip() for part in title.split("|")]
        low, high = (int(n) * 100 for n in cost.split("-"))
        found.append({"name": name, "names": [n.strip() for n in names.split(",")], "low": low, "high": high, "reach": reach, "best": best,
                      "days": [tuple(part.strip() for part in line[2:].split(" | ", 1)) for line in body.splitlines() if line.startswith("- ")]})
    return found


def place(text):
    """The place someone names, or None. The longest name wins."""
    found = [(len(name), one, name) for one in places() for name in one["names"] if re.search(rf"\b{re.escape(name)}\b", text or "", re.I)]
    best = max(found, key=lambda item: item[0], default=None)
    return best and {**best[1], "said": best[2].title()}


@lru_cache(maxsize=1)
def passages():
    import help_text
    import tutorials
    from ai import guide
    found = [{"title": title, "text": body, "about": "general"} for name in ("money.md", "travel.md", "general.md") for title, body in sections(name)]
    found += [{"title": f"Visiting {one['name']}", "about": "general", "text": f"Best time: {one['best']}. Things to do: " + ". ".join(f"{title}: {plan}" for title, plan in one["days"]) +
               f". As a rough planning figure, one person needs about {rupees(one['low'])} to {rupees(one['high'])} a day, besides getting there."} for one in places()]
    found += [{"title": f"{name} in Cashlume", "text": f"{how} For example: {example}", "about": "cashlume"} for name, _, how, example in guide.TOPICS.values()]
    found += [{"title": f"How to use {tutorials.NAMES[slug]['name']}", "text": " ".join(steps), "about": "cashlume"} for slug, steps in tutorials.STEPS.items()]
    found += [{"title": question, "text": text, "about": "cashlume"} for question, text in questions(help_text)]
    for one in found:
        one["words"] = words(one["title"] + " " + one["text"])
        one["key"] = hashlib.sha256((one["title"] + one["text"]).encode()).hexdigest()[:24]
    return found


def questions(help_text):
    """The help centre's own answers."""
    for _, pairs in help_text.TOPICS:
        yield from pairs


def vectors():
    """{key: vector} for this embedding model. Each passage is measured once and kept, so only new wording costs any time."""
    model = provider()
    if not model.embed_name:
        return {}
    db = get_db()
    kept = {row["key"]: array.array("f", row["vector"]) for row in db.execute("SELECT key, vector FROM ai_knowledge WHERE model = ?", (model.embed_name,))}
    new = [one for one in passages() if one["key"] not in kept]
    try:
        for one in new:
            kept[one["key"]] = array.array("f", model.embed(f"{one['title']}. {one['text']}"[:1500]))
    except ModelDown:
        pass
    if made := [(one["key"], model.embed_name, kept[one["key"]].tobytes()) for one in new if one["key"] in kept]:
        with db:
            db.executemany("INSERT OR REPLACE INTO ai_knowledge (key, model, vector) VALUES (?, ?, ?)", made)
    return kept


def stem(word):
    return re.sub(r"(?:ies|ing|ed|es|s|y)$", "", word) if len(word) > 4 else word


def search(question, most=3):
    """The passages that fit a question, best first. Empty when nothing is close."""
    asked = {stem(word) for word in words(question)}
    if not asked:
        return []
    all_of_them = passages()
    stems = [({stem(word) for word in one["words"]}, {stem(word) for word in words(one["title"])}) for one in all_of_them]
    weight = {word: math.log(1 + len(stems) / (1 + sum(word in body for body, _ in stems))) for word in asked}
    total = sum(weight.values())
    known = vectors()
    try:
        mine = array.array("f", provider().embed(question)) if known else None
    except ModelDown:
        mine = None
    scored = []
    for one, (body, title) in zip(all_of_them, stems):
        score = sum(weight[word] * (1.5 if word in title else 0.7) for word in asked & body) / total
        if mine and one["key"] in known and (near := closeness(mine, known[one["key"]])) > 0.6:
            score += (near - 0.6) * 4
        if score >= 0.45:
            scored.append((score, one))
    return [{"title": one["title"], "text": one["text"], "about": one["about"], "score": round(score, 2)} for score, one in sorted(scored, key=lambda item: -item[0])[:most]]


def general(question):
    """Is this about money or travel in general, and not about how Cashlume works? "How do I clear card debt?" is."""
    found = search(question, 1)
    return bool(found and found[0]["about"] == "general" and found[0]["score"] >= 0.6)


SCRIPTS = {"\u0900-\u097f": "Hindi, in Devanagari script", "\u0980-\u09ff": "Bengali", "\u0b80-\u0bff": "Tamil", "\u0c00-\u0c7f": "Telugu", "\u0a80-\u0aff": "Gujarati",
           "\u0c80-\u0cff": "Kannada", "\u0d00-\u0d7f": "Malayalam", "\u0a00-\u0a7f": "Punjabi", "\u0600-\u06ff": "the language of the message, in its own script"}


def reply_in(question):
    """A last line for the model, because a small one drifts back to English. Empty for a question in Latin letters."""
    return next((f"\n\nWrite the whole answer in {name}." for letters, name in SCRIPTS.items() if len(re.findall(f"[{letters}]", question)) > 2), "")


def unlabelled(reply):
    """Plain text: without a passage's [title] copied in front, HTML tags or star bullets, which a model sometimes adds."""
    reply = re.sub(r"</?[a-z][a-z0-9]*>", "", re.sub(r"^\s*\[[^\]\n]{3,80}\]:?\s*", "", reply), flags=re.I)
    return re.sub(r"^[ \t]*\*[ \t]+", "- ", reply, flags=re.M)


def as_text(found):
    return "\n".join(f"[{one['title']}] {one['text']}" for one in found)
