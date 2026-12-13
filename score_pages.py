"""CIBIL score: typed in by the person, because only TransUnion CIBIL and its partners can look one up."""

from datetime import date

from flask import flash, g, redirect, render_template, request, url_for

import budget
from app import app, login_required, parse_date, user_accounts, user_id
from database.db import get_db

BANDS = ((750, "Strong"), (700, "Good"), (650, "Fair"), (300, "Needs work"))


def band(score):
    return next(name for floor, name in BANDS if score >= floor)


def habits(today):
    """Things lenders look at that can be seen in what the person has logged, as (good, text) pairs."""
    found, cards = [], [a for a in user_accounts() if a["kind"] == "Credit card" and a["credit_limit"]]
    if cards:
        used = round(sum(max(0, c["value"]) for c in cards) * 100 / sum(c["credit_limit"] for c in cards))
        found.append((used <= 30, f"You're using {used}% of your card limits. Under 30% is a common guide."))
    bills = budget.bills_this_month(get_db(), user_id(), today)
    if bills:
        late = sum(not b["paid"] and b["days"] < 0 for b in bills)
        found.append((not late, f"{late} of this month's bills are overdue." if late else "No overdue bills this month."))
    return found


@app.route("/cibil-score")
def credit_score():
    rows = [dict(row) for row in get_db().execute("SELECT * FROM scores WHERE user_id = ? ORDER BY date DESC LIMIT 12", (user_id(),))]
    if not g.user:
        rows = [{"score": 742, "date": date.today().isoformat()}]
    now = rows[0] if rows else None
    return render_template("score.html", now=now, band=now and band(now["score"]), rows=rows, habits=habits(date.today()),
                           change=rows[0]["score"] - rows[1]["score"] if len(rows) > 1 else 0, today=date.today())


@app.route("/cibil-score/add", methods=["POST"])
@login_required
def add_score():
    score, day = request.form.get("score", type=int), parse_date(request.form.get("date"))
    if score is None or not 300 <= score <= 900:
        flash("A CIBIL score is a number from 300 to 900.", "error")
    elif not day or day > date.today():
        flash("The date can't be in the future.", "error")
    else:
        with get_db() as db:
            db.execute("INSERT OR REPLACE INTO scores VALUES (?, ?, ?)", (g.user["id"], day.isoformat(), score))
        flash("Score saved.")
    return redirect(url_for("credit_score"))


@app.route("/cibil-score/delete", methods=["POST"])
@login_required
def delete_score():
    with get_db() as db:
        db.execute("DELETE FROM scores WHERE user_id = ? AND date = ?", (g.user["id"], request.form.get("date", "")))
    flash("Score removed.")
    return redirect(url_for("credit_score"))
