"""Bank transfers and mobile recharges. Cashlume prepares and logs them; the person's bank or operator does the paying."""

from datetime import date, timedelta

from flask import flash, g, redirect, render_template, request, url_for

import reminder_pages
from app import amount_problem, app, chosen_account, login_required, own_row, parse_amount, parse_phone, rupees, user_id
from database.db import get_db

# The operators' own recharge pages.
OPERATORS = {"Jio": "https://www.jio.com/selfcare/recharge/mobility/", "Airtel": "https://www.airtel.in/recharge/prepaid/",
             "Vi": "https://www.myvi.in/prepaid/online-mobile-recharge", "BSNL": "https://portal2.bsnl.in/myportal/quickrecharge.do"}


@app.route("/bank-transfer")
def bank_transfer():
    recent = get_db().execute("SELECT * FROM expenses WHERE user_id = ? AND source = 'bank' ORDER BY date DESC, id DESC LIMIT 8",
                              (user_id(),)).fetchall()
    return render_template("transfer.html", recent=recent)


@app.route("/recharge")
def recharge():
    today = date.today()
    plans = [{**row, "left": (date.fromisoformat(row["ends"]) - today).days} for row in
             get_db().execute("SELECT * FROM recharges WHERE user_id = ? ORDER BY ends", (user_id(),))]
    return render_template("recharge.html", plans=plans, operators=OPERATORS)


@app.route("/recharge/add", methods=["POST"])
@login_required
def add_recharge():
    number, operator, amount = parse_phone(request.form.get("number")), request.form.get("operator"), parse_amount(request.form.get("amount"))
    days, today = request.form.get("days", type=int), date.today()
    if not number or operator not in OPERATORS:
        flash("Enter a 10-digit Indian mobile number.", "error")
    elif amount is None or days is None or not 1 <= days <= 400:
        flash(amount_problem("Enter the plan's price and how many days it lasts.", request.form.get("amount")), "error")
    else:
        name = request.form.get("name", "").strip()[:40] or f"{operator} ••{number[-4:]}"
        ends = (today + timedelta(days=days)).isoformat()
        with get_db() as db:
            db.execute(
                """INSERT INTO recharges (user_id, name, number, operator, amount, days, ends) VALUES (?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT (user_id, number) DO UPDATE SET name = excluded.name, operator = excluded.operator,
                   amount = excluded.amount, days = excluded.days, ends = excluded.ends""",
                (g.user["id"], name, number, operator, amount, days, ends))
            db.execute("INSERT INTO expenses (user_id, amount, category, date, note, account_id) VALUES (?, ?, 'Bills', ?, ?, ?)",
                       (g.user["id"], amount, today.isoformat(), f"{name} recharge", chosen_account()))
        reminder_pages.alert(amount, f"{name} recharge")
        flash(f"{rupees(amount)} recharge logged.")
    return redirect(url_for("recharge"))


@app.route("/recharge/<int:id>/delete", methods=["POST"])
@login_required
def delete_recharge(id):
    own_row("recharges", id)
    with get_db() as db:
        db.execute("DELETE FROM recharges WHERE id = ?", (id,))
    flash("Number removed. Its past recharges stay in your expenses.")
    return redirect(url_for("recharge"))
