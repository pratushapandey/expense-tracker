"""Remembers which category someone picks for a name, so the next one is filled in for them.

What they chose last always wins, then how they logged similar names before, then common Indian shops. It's counting, not a model,
and it only ever looks at the signed-in person's own expenses.
"""

import re
import time
from collections import Counter, defaultdict
from datetime import date

from flask import g, jsonify, request

import forecast as ahead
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


def book():
    """What this person's own choices say: whole names, and words that nearly always meant one category."""
    if not g.user:
        return {"names": {}, "words": {}}
    names, seen = {}, defaultdict(Counter)
    for row in reversed(expenses_between(date.min, date.today())):
        if row["note"] and row["category"] != "Other":
            names[ahead.key_for(row["note"])] = row["category"]
    names.update({row["name"]: row["category"] for row in get_db().execute("SELECT * FROM learned_categories WHERE user_id = ? ORDER BY at", (g.user["id"],))})
    for name, category in names.items():
        for word in useful(name):
            seen[word][category] += 1
    return {"names": names, "words": {word: count.most_common(1)[0][0] for word, count in seen.items() if count.most_common(1)[0][1] / count.total() >= 0.8}}


def useful(name):
    return {word for word in re.findall(r"[^\W\d_]+", name.lower()) if len(word) > 3 and word not in DULL}


def guess(name, known=None):
    """(category, why). why is "yours", "similar", "common" or None when it's only a fallback."""
    known, mine = known if known is not None else book(), categories()
    if (found := known["names"].get(ahead.key_for(name))) in mine:
        return found, "yours"
    votes = Counter(known["words"][word] for word in useful(name) if known["words"].get(word) in mine)
    if votes:
        return votes.most_common(1)[0][0], "similar"
    words = set(re.findall(r"[a-z]+", name.lower()))
    common = next((category for category, hints in COMMON.items() if words & set(hints.split())), None)
    return (common, "common") if common else ("Other", None)


@app.route("/expenses/category")
def suggest_category():
    """For the Add an expense form. Visitors get the common shops only."""
    category, why = guess(request.args.get("note", "")[:80])
    return jsonify(category=category if why else None, why=why)
