"""Health score, net worth and the future simulator."""

import re
from datetime import date, timedelta

from flask import flash, g, redirect, render_template, request, url_for

import budget
import forecast as ahead
import insights as maths
import learning
import smart
from app import (all_spending, amount_problem, app, categories, category_limits, expenses_between, goals_so_far, login_required, monthly_totals, own_row,
                 parse_amount, repeating, rupees, user_id, with_live_values)
from database.db import get_db

OWNED = ["Bank account", "Cash", "Mutual fund", "Stocks", "Fixed deposit", "Recurring deposit", "PPF", "EPF", "NPS",
         "Gold", "Property", "Money lent", "Other asset"]
OWED = ["Loan", "Credit card", "Money borrowed"]
# What could be used in an emergency without much delay.
READY = {"Bank account", "Cash", "Fixed deposit"}
SAMPLE = [("Savings account", "Bank account", 6200000, 0, 0, None), ("Index fund SIP", "Mutual fund", 8400000, 0, 300000, None),
          ("EPF", "EPF", 14500000, 0, 0, None), ("Bike loan", "Loan", 5200000, 1050, 420000, None),
          ("Credit card", "Credit card", 860000, 0, 0, 8000000)]


# ---- Health score and insights ----

def keyed_spending(today):
    """Expenses with their matching key, and the keys of bills and repeating payments."""
    rows = [{**row, "key": ahead.key_for(row["name"])} for row in all_spending(today)]
    return rows, {ahead.key_for(item["name"]) for item in repeating(today, rows)}


def typical_month(today):
    """Average income and spending over up to three full months, or this month for someone new."""
    if not g.user:
        return 4500000, 2950000
    earned, spent = (monthly_totals(table, today, 4) for table in ("income", "expenses"))
    full = [(a["total"], b["total"]) for a, b in zip(earned[:-1], spent[:-1]) if a["total"] and b["total"]]
    if not full:
        return earned[-1]["total"], spent[-1]["total"]
    return sum(a for a, _ in full) // len(full), sum(b for _, b in full) // len(full)


def health_now(today):
    earned, spent = typical_month(today)
    owned = worth_now()["items"]
    bills = budget.bills_this_month(get_db(), user_id(), today)
    first, last = budget.month_bounds(today)
    used = get_db().execute("SELECT COALESCE(SUM(amount), 0) FROM expenses WHERE user_id = ? AND NOT is_bill AND date BETWEEN ? AND ?",
                            (user_id(), first.isoformat(), today.isoformat())).fetchone()[0]
    limit = g.user["monthly_budget"] if g.user else 3000000
    bill_total = sum(bill["amount"] for bill in bills)
    goals = sum(goal["saved"] for goal in goals_so_far())
    # Goal money usually sits in one of these accounts, so take the larger figure instead of adding the two.
    ready = [item["value"] for item in owned if item["kind"] in READY]
    return maths.health({
        "earned": earned, "spent": spent, "reserve": max(goals, sum(ready)) if ready or goals else None,
        "budget": max(0, limit - bill_total) if limit else None, "used": used if g.user else 1100000,
        "elapsed": today.day / last.day, "emi": sum(item["monthly"] for item in owned if item["kind"] in OWED),
        "debts_known": bool(owned), "bills": bool(bills), "overdue": sum(not b["paid"] and b["days"] < 0 for b in bills),
    }, rupees)


@app.route("/insights")
def insights():
    today = date.today()
    first, last = budget.month_bounds(today)
    rows, skip = keyed_spending(today)
    daily = maths.everyday(rows, skip)
    earned, spent = typical_month(today)
    challenge = get_db().execute("SELECT * FROM challenges WHERE user_id = ? ORDER BY id DESC LIMIT 1", (user_id(),)).fetchone()
    days = maths.challenge_days(challenge, daily, today) if challenge else []
    spent_days = {row["date"] for row in daily}
    learned = {"forecast": learning.best_way(daily, today), "names": smart.track_record(list(reversed(expenses_between(date.min, today))), categories())} if g.user else None
    streak = 0
    if rows:
        oldest = date.fromisoformat(min(row["date"] for row in rows))
        while today - timedelta(days=streak) >= oldest and (today - timedelta(days=streak)).isoformat() not in spent_days:
            streak += 1
    return render_template(
        "insights.html", health=health_now(today), earned=earned, spent=spent, unusual=maths.unusual(daily, today),
        predictions=maths.predict_categories(daily, [r for r in rows if r["date"] >= first.isoformat()], today, last, learned and learned["forecast"]["way"]),
        learned=learned, limits=category_limits(), month_end=last, challenge=challenge, days=days, streak=streak, today=today)


@app.route("/insights/challenge", methods=["POST"])
@login_required
def start_challenge():
    days, category = request.form.get("days", type=int), request.form.get("category", "")
    if days not in (3, 7, 14, 30) or (category and category not in categories()):
        flash("Choose how long and what to skip.", "error")
    else:
        with get_db() as db:
            db.execute("DELETE FROM challenges WHERE user_id = ?", (g.user["id"],))
            db.execute("INSERT INTO challenges (user_id, days, category, start) VALUES (?, ?, ?, ?)",
                       (g.user["id"], days, category, date.today().isoformat()))
        flash(f"Your {days}-day challenge starts today. Good luck!")
    return redirect(url_for("insights", _anchor="challenge"))


@app.route("/insights/challenge/<int:id>/delete", methods=["POST"])
@login_required
def stop_challenge(id):
    own_row("challenges", id)
    with get_db() as db:
        db.execute("DELETE FROM challenges WHERE id = ?", (id,))
    return redirect(url_for("insights", _anchor="challenge"))


# ---- Net worth and loans ----

def worth_now():
    if g.user:
        items = with_live_values(get_db().execute("SELECT * FROM holdings WHERE user_id = ? ORDER BY value DESC", (g.user["id"],)).fetchall())
    else:
        items = [dict(zip(("id", "name", "kind", "value", "rate", "monthly", "credit_limit"), (None, *row))) for row in SAMPLE]
    for item in items:
        item["owed"] = item["kind"] in OWED
        item["payoff"] = maths.payoff(item["value"], item["rate"], item["monthly"]) if item["owed"] and item["monthly"] else None
        if item["payoff"]:
            item["cleared_by"] = ahead.add_months(date.today(), item["payoff"]["months"])
    own = sum(item["value"] for item in items if not item["owed"])
    owe = sum(item["value"] for item in items if item["owed"])
    return {"items": items, "own": own, "owe": owe, "total": own - owe}


def save_history(db):
    db.execute("INSERT OR REPLACE INTO worth_history VALUES (?, ?, ?)",
               (g.user["id"], date.today().isoformat()[:7], worth_now()["total"]))


def set_value(db, id, value):
    """Save a new balance. Everything logged so far is already part of it."""
    db.execute("UPDATE holdings SET value = ?, value_date = ? WHERE id = ?", (value, date.today().isoformat(), id))
    for table in ("expenses", "income"):
        db.execute(f"UPDATE {table} SET moves_account = 0 WHERE account_id = ?", (id,))
    db.execute("UPDATE transfers SET moves_from = 0 WHERE from_id = ?", (id,))
    db.execute("UPDATE transfers SET moves_to = 0 WHERE to_id = ?", (id,))


def back():
    """Accounts can be changed from two pages, so return to the one they came from."""
    return redirect(url_for("accounts" if request.form.get("back") == "accounts" else "worth"))


def parse_rate(text):
    """Turn "10.5" into 1050. Empty means no interest; anything invalid is None."""
    text = (text or "").strip()
    if not text:
        return 0
    if not re.fullmatch(r"\d{1,2}(\.\d{1,2})?", text, re.ASCII) or float(text) > 60:
        return None
    return round(float(text) * 100)


def optional_amount(text):
    """(value, valid): an empty box is fine, a wrong one isn't."""
    text = (text or "").strip()
    return (0, True) if not text or re.fullmatch(r"0+(\.0+)?", text) else (parse_amount(text) or 0, parse_amount(text) is not None)


@app.route("/net-worth")
def worth():
    worth = worth_now()
    if g.user and worth["items"]:
        with get_db() as db:  # account balances move by themselves, so keep this month's total current
            save_history(db)
    months = [dict(row) for row in get_db().execute(
        "SELECT * FROM worth_history WHERE user_id = ? ORDER BY month DESC LIMIT 12", (user_id(),))][::-1]
    for month in months:
        month["label"] = f"{date.fromisoformat(month['month'] + '-01'):%b}"
    return render_template("worth.html", worth=worth, months=months, owned=OWNED, owed=OWED)


@app.route("/net-worth/add", methods=["POST"])
@login_required
def add_holding():
    kind, name = request.form.get("kind"), request.form.get("name", "").strip()[:40]
    value, value_ok = optional_amount(request.form.get("value"))
    monthly, monthly_ok = optional_amount(request.form.get("monthly"))
    limit, limit_ok = optional_amount(request.form.get("credit_limit"))
    rate, due = parse_rate(request.form.get("rate")), request.form.get("due_day", type=int)
    if kind not in OWNED + OWED or not (value_ok and monthly_ok and limit_ok) or not request.form.get("value", "").strip():
        flash(amount_problem("Choose a type and enter its value, such as 50000.", *(request.form.get(box) for box in ("value", "monthly", "credit_limit"))), "error")
    elif rate is None:
        flash("Enter interest as a yearly percentage up to 60, such as 10.5.", "error")
    else:
        owed = kind in OWED
        with get_db() as db:
            db.execute("INSERT INTO holdings (user_id, kind, name, value, rate, monthly, credit_limit, value_date) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                       (g.user["id"], kind, name or kind, value, rate if owed else 0, monthly,
                        limit or None if kind == "Credit card" else None, date.today().isoformat()))
            if owed and monthly and due and 1 <= due <= 31:
                db.execute("INSERT INTO bills (user_id, name, amount, due_day) VALUES (?, ?, ?, ?)",
                           (g.user["id"], name or kind, monthly, due))
                flash(f"Its {rupees(monthly)} payment is in your bills too.")
            save_history(db)
        flash(f"{name or kind} added.")
    return redirect(url_for("worth"))


@app.route("/net-worth/<int:id>/update", methods=["POST"])
@login_required
def update_holding(id):
    item = own_row("holdings", id)
    value, valid = optional_amount(request.form.get("value"))
    if not valid or not request.form.get("value", "").strip():
        flash(amount_problem("Enter the new value, or 0 if it's cleared.", request.form.get("value")), "error")
    else:
        with get_db() as db:
            set_value(db, id, value)
            save_history(db)
        flash(f"{item['name']} is now {rupees(value)}.")
    return back()


@app.route("/net-worth/<int:id>/delete", methods=["POST"])
@login_required
def delete_holding(id):
    own_row("holdings", id)
    with get_db() as db:
        db.execute("DELETE FROM holdings WHERE id = ?", (id,))
        save_history(db)
    flash("Removed. Anything you logged with it is still in your transactions.")
    return back()


# ---- Future simulator ----

@app.route("/future")
def future():
    earned, spent = typical_month(date.today())
    return render_template("future.html", earned=earned, spent=spent, known=bool(g.user and earned),
                           start=max(0, worth_now()["total"]) if g.user else 1000000, today=date.today())
