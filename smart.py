"""Remembers which category someone picks for a name, so the next one is filled in for them.

What they chose last always wins, then how they logged similar names before, then common Indian shops. Only when none of those knows
the name does a small model (learning.py) try. It all works from the signed-in person's own expenses.
"""

import re
import time
from collections import Counter, defaultdict
from datetime import date

from flask import g, jsonify, request

import forecast as ahead
import learning
from app import app, categories, expenses_between
from database.db import get_db

COMMON = {
    "Food": "dmart swiggy zomato restaurant cafe food dominos pizza bakery blinkit zepto instamart bigbasket grocer grocery groceries kirana supermarket dmart tea coffee hotel lunch dinner breakfast snacks vegetables milk rice atta dal bread eggs curd paneer butter fruit sugar salt",
    "Shopping": "amazon flipkart myntra ajio meesho nykaa store mart fashion decathlon croma shirt tshirt jeans kurta saree dress shoes sandals socks towel",
    "Travel": "uber ola rapido irctc railway metro petrol fuel indigo makemytrip redbus fastag toll hpcl bpcl iocl airlines parking auto cab taxi",
    "Bills": "airtel jio vodafone electricity bescom recharge broadband gas water insurance lic rent emi netflix spotify hotstar dth act",
    "Health": "pharmacy apollo hospital clinic medical medplus pharmeasy gym diagnostics doctor dental medicine paracetamol crocin dolo tablet tablets capsule capsules syrup bandage",
}
# Words that say nothing about what was bought, so they never decide a category.
DULL = set("payment payments paid order orders online store shop india private limited bill with from the and for via transfer sent received bank card cash home office friend friends".split())


def learn(note, category):
    """Called whenever someone saves an expense with a name. "Other" means they don't know, so it only undoes an older choice."""
    if not (key := ahead.key_for(note or "")):
        return
    with get_db() as db:
        if category == "Other":
            db.execute("DELETE FROM learned_categories WHERE user_id = ? AND name = ?", (g.user["id"], key))
        else:
            db.execute("INSERT OR REPLACE INTO learned_categories VALUES (?, ?, ?, ?)", (g.user["id"], key, category, int(time.time())))


class Memory:
    """What someone's choices say: whole names, words that nearly always meant one category, and the model for names nobody has seen."""

    def __init__(self):
        self.names, self.words, self.model = {}, defaultdict(Counter), learning.Names()
        for category, hints in COMMON.items():
            for word in set(hints.split()):
                self.model.learn(word, category)

    def choose(self, name, category):
        """The newest choice for a name replaces the older one."""
        before = self.names.get(name)
        if not name or before == category:
            return
        for chosen, times in ((before, -1), (category, 1)):
            if chosen:
                self.model.learn(name, chosen, 3 * times)  # their own choice counts for more than a common word
                for word in useful(name):
                    self.words[word][chosen] += times
        self.names[name] = category

    def word(self, word):
        counts = self.words.get(word)
        if counts and counts.total():
            category, times = counts.most_common(1)[0]
            return category if times / counts.total() >= 0.8 else None


def book():
    """Everything this person's own choices say."""
    known = Memory()
    if g.user:
        latest = {}
        for row in reversed(expenses_between(date.min, date.today())):
            if row["note"] and row["category"] != "Other":
                latest[ahead.key_for(row["note"])] = row["category"]
        latest.update({row["name"]: row["category"] for row in get_db().execute("SELECT * FROM learned_categories WHERE user_id = ? ORDER BY at", (g.user["id"],))})
        for name, category in latest.items():
            known.choose(name, category)
    return known


def track_record(rows, mine, most=300):
    """Go back to the start and guess each expense before learning from it. rows are oldest first. Nothing is guessed with later knowledge.

    "new" counts only names that had never been logged before, which is the hard part.
    """
    known, result = Memory(), {"tests": 0, "right": 0, "wrong": 0, "new": 0, "new_right": 0}
    for n, row in enumerate(rows):
        if not row["note"] or row["category"] == "Other" or row["category"] not in mine:
            continue
        name = ahead.key_for(row["note"])
        if n >= len(rows) - most:
            (found, why), fresh = guess(row["note"], known, mine), name not in known.names
            right = bool(why) and found == row["category"]
            result["tests"] += 1
            result["right"] += right
            result["wrong"] += bool(why) and not right
            result["new"] += fresh
            result["new_right"] += fresh and right
        known.choose(name, row["category"])
    return result


def useful(name):
    return {word for word in re.findall(r"[^\W\d_]+", name.lower()) if len(word) > 3 and word not in DULL}


def guess(name, known=None, mine=None):
    """(category, why). why is "yours", "similar", "common", "learned" for the model, or None when it's only a fallback."""
    known, mine = known if known is not None else book(), mine or categories()
    if (found := known.names.get(ahead.key_for(name))) in mine:
        return found, "yours"
    votes = Counter(category for word in useful(name) if (category := known.word(word)) in mine)
    if votes:
        return votes.most_common(1)[0][0], "similar"
    words = set(re.findall(r"[a-z]+", name.lower()))
    common = next((category for category, hints in COMMON.items() if words & set(hints.split())), None)
    if common:
        return common, "common"
    return (found, "learned") if (found := known.model.guess(name, [c for c in mine if c != "Other"])) else ("Other", None)


@app.route("/expenses/category")
def suggest_category():
    """For the Add an expense form. Visitors get the common shops only."""
    category, why = guess(request.args.get("note", "")[:80])
    return jsonify(category=category if why else None, why=why)
