"""Bank accounts and cards with balances that follow what is logged, and the location check on UPI payments."""

import re
from datetime import date
from math import asin, cos, radians, sin, sqrt

from flask import flash, g, jsonify, redirect, render_template, request, url_for

import forecast as ahead
from app import ACCOUNT_KINDS, app, login_required, own_row, amount_problem, read_day, read_place, parse_amount, rupees, user_accounts, user_id
from database.db import get_db
from money_pages import optional_amount, save_history

BANKS = ["Axis Bank", "Bank of Baroda", "Bank of India", "Canara Bank", "Central Bank of India", "Federal Bank", "HDFC Bank",
         "ICICI Bank", "IDBI Bank", "IDFC FIRST Bank", "Indian Bank", "Indian Overseas Bank", "IndusInd Bank", "Kotak Mahindra Bank",
         "Punjab National Bank", "RBL Bank", "State Bank of India", "UCO Bank", "Union Bank of India", "YES Bank"]
SAMPLE = [{"id": None, "kind": "Bank account", "name": "Salary account", "bank": "HDFC Bank", "last4": "4821", "value": 4218000, "credit_limit": None, "due_day": None},
          {"id": None, "kind": "Credit card", "name": "Everyday card", "bank": "ICICI Bank", "last4": "7730", "value": 1240000, "credit_limit": 8000000, "due_day": 18}]
FAR = 100  # kilometres


def next_due(day_of_month, today):
    """The next time this day of the month comes round, counting today."""
    due = ahead.add_months(today.replace(day=1), 0, day_of_month)
    return due if due >= today else ahead.add_months(today.replace(day=1), 1, day_of_month)


def accounts_now(today):
    items = user_accounts() if g.user else [dict(item) for item in SAMPLE]
    for item in items:
        item["card"] = item["kind"] == "Credit card"
        item["due"] = next_due(item["due_day"], today) if item["card"] and item["due_day"] else None
        item["days"] = item["due"] and (item["due"] - today).days
        item["used"] = round(max(0, item["value"]) / item["credit_limit"] * 100) if item["credit_limit"] else None
    return items


def totals(items):
    bank = sum(item["value"] for item in items if not item["card"])
    owed = sum(item["value"] for item in items if item["card"])
    return {"bank": bank, "owed": owed, "left": bank - owed}


@app.route("/accounts")
def accounts():
    today = date.today()
    items = accounts_now(today)
    moves = get_db().execute(
        """SELECT * FROM (
               SELECT e.id, 'out' AS kind, e.amount, e.date, CASE e.note WHEN '' THEN e.category ELSE e.note END AS name, h.name AS account
               FROM expenses e JOIN holdings h ON h.id = e.account_id WHERE e.user_id = :me
               UNION ALL SELECT i.id, 'in', i.amount, i.date, CASE i.note WHEN '' THEN i.source ELSE i.note END, h.name
               FROM income i JOIN holdings h ON h.id = i.account_id WHERE i.user_id = :me
               UNION ALL SELECT t.id, 'move', t.amount, t.date, b.name, a.name
               FROM transfers t JOIN holdings a ON a.id = t.from_id JOIN holdings b ON b.id = t.to_id WHERE t.user_id = :me
           ) ORDER BY date DESC, id DESC LIMIT 12""", {"me": user_id()}).fetchall()
    return render_template("accounts.html", items=items, total=totals(items), moves=moves, banks=BANKS, today=today)


@app.route("/accounts/live")
@login_required
def live_balances():
    """Polled by the Accounts page, so a payment logged on a phone shows up on an open laptop."""
    items = accounts_now(date.today())
    answer = jsonify({"total": totals(items), "items": [{key: item[key] for key in ("id", "value", "used")} for item in items]})
    answer.headers["Cache-Control"] = "no-store"
    return answer


@app.route("/accounts/add", methods=["POST"])
@login_required
def add_account():
    form = request.form
    kind, bank, name = form.get("kind"), form.get("bank", "").strip()[:40], form.get("name", "").strip()[:40]
    last4, due = form.get("last4", "").strip(), form.get("due_day", "").strip()
    value, value_ok = optional_amount(form.get("value"))
    limit, limit_ok = optional_amount(form.get("credit_limit"))
    card = kind == "Credit card"
    if kind not in ACCOUNT_KINDS or not bank:
        flash("Choose account or card, and enter the bank's name.", "error")
    elif re.search(r"\d[\d -]{9,}", f"{bank} {name}") or last4 and not re.fullmatch(r"\d{4}", last4, re.ASCII):
        flash("Enter only the last 4 digits. Please don't type a full card or account number here.", "error")
    elif not (value_ok and limit_ok) or not form.get("value", "").strip():
        flash(amount_problem("Enter the amount, such as 18500. Use 0 if it's empty.", form.get("value"), form.get("credit_limit")), "error")
    elif card and due and not (re.fullmatch(r"\d{1,2}", due, re.ASCII) and 1 <= int(due) <= 31):
        flash("The due day is a number from 1 to 31.", "error")
    else:
        with get_db() as db:
            db.execute(
                """INSERT INTO holdings (user_id, kind, name, value, credit_limit, bank, last4, due_day, value_date)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (g.user["id"], kind, name or bank, value, limit or None if card else None, bank, last4,
                 int(due) if card and due else None, date.today().isoformat()))
            save_history(db)
        flash(f"{name or bank} added. Choose it when you log a payment and its balance will follow.")
    return redirect(url_for("accounts"))


@app.route("/accounts/move", methods=["POST"])
@login_required
def move_money():
    """Money between the person's own accounts, such as paying a card bill. It is neither income nor an expense."""
    mine = {item["id"]: item for item in user_accounts()}
    start, end = (mine.get(request.form.get(side, type=int)) for side in ("from", "to"))
    amount, (day, wrong_day) = parse_amount(request.form.get("amount")), read_day()
    if not start or not end or start["id"] == end["id"]:
        flash("Choose two different accounts.", "error")
    elif amount is None:
        flash(amount_problem("Enter an amount above zero.", request.form.get("amount")), "error")
    elif wrong_day:
        flash(wrong_day, "error")
    else:
        with get_db() as db:
            db.execute("INSERT INTO transfers (user_id, from_id, to_id, amount, date) VALUES (?, ?, ?, ?, ?)",
                       (g.user["id"], start["id"], end["id"], amount, day.isoformat()))
            save_history(db)
        flash(f"Recorded {rupees(amount)} from {start['name']} to {end['name']}. No money was sent by Cashlume.")
    return redirect(url_for("accounts"))


@app.route("/accounts/move/<int:id>/delete", methods=["POST"])
@login_required
def delete_move(id):
    own_row("transfers", id)
    with get_db() as db:
        db.execute("DELETE FROM transfers WHERE id = ?", (id,))
        save_history(db)
    flash("Transfer removed and both balances put back.")
    return redirect(url_for("accounts"))


# ---- Location check on UPI payments ----

def distance(a, b):
    """Kilometres between two (lat, lng) points."""
    (lat1, lng1), (lat2, lng2) = (map(radians, point) for point in (a, b))
    half = sin((lat2 - lat1) / 2) ** 2 + cos(lat1) * cos(lat2) * sin((lng2 - lng1) / 2) ** 2
    return 12742 * asin(sqrt(min(1, half)))


@app.route("/pay/place", methods=["POST"])
@login_required
def check_place():
    """Compare where this payment is being made with where earlier ones were."""
    here = read_place()
    if here[0] is None:
        return jsonify(level="none", message="We couldn't read your location."), 400
    before = get_db().execute("SELECT lat, lng FROM expenses WHERE user_id = ? AND lat IS NOT NULL ORDER BY id DESC LIMIT 100",
                              (g.user["id"],)).fetchall()
    if not before:
        return jsonify(level="first", message="Location is on. We'll compare your next payments with this area.")
    nearest = min(distance(here, (row["lat"], row["lng"])) for row in before)
    if nearest <= FAR:
        return jsonify(level="yes", message="Location checked. You've paid from around here before.")
    return jsonify(level="careful", message=f"You're about {round(nearest, -1):,.0f} km from anywhere you've paid before. "
                                            "If someone is rushing you or guiding you on a call, stop and check first.")


@app.route("/pay/places/delete", methods=["POST"])
@login_required
def forget_places():
    with get_db() as db:
        db.execute("UPDATE expenses SET lat = NULL, lng = NULL WHERE user_id = ?", (g.user["id"],))
    flash("Saved payment locations deleted.")
    return redirect(url_for("account"))
