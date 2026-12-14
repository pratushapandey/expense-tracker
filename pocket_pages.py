"""Pocket money: a regular allowance for each child, what they've spent and what is left."""

from datetime import date, timedelta

from flask import flash, g, redirect, render_template, request, url_for

import forecast as ahead
import reminder_pages
from app import amount_problem, app, chosen_account, login_required, own_row, parse_amount, parse_date, rupees
from database.db import get_db

SAMPLE = [{"id": None, "name": "Anaya", "amount": 20000, "cadence": "weekly", "days": 2, "left": 34000, "given": 80000,
           "moves": [{"id": None, "amount": -6000, "note": "Stickers", "date": date.today().isoformat()}]}]


@app.route("/pocket-money")
def pocket_money():
    today, pockets = date.today(), [] if g.user else SAMPLE
    if g.user:
        for row in get_db().execute("SELECT * FROM pockets WHERE user_id = ? ORDER BY id", (g.user["id"],)).fetchall():
            moves = get_db().execute("SELECT * FROM pocket_moves WHERE pocket_id = ? ORDER BY id DESC", (row["id"],)).fetchall()
            pockets.append({**row, "days": (date.fromisoformat(row["due"]) - today).days, "left": sum(m["amount"] for m in moves),
                            "given": sum(m["amount"] for m in moves if m["amount"] > 0), "moves": moves[:5]})
    return render_template("pocket.html", pockets=pockets, today=today)


@app.route("/pocket-money/add", methods=["POST"])
@login_required
def add_pocket():
    name, amount = request.form.get("name", "").strip()[:40], parse_amount(request.form.get("amount"))
    cadence, due = request.form.get("cadence"), parse_date(request.form.get("due"))
    if not name or amount is None or cadence not in ("weekly", "monthly") or not due:
        flash(amount_problem("Enter a name, an amount and the first day.", request.form.get("amount")), "error")
    else:
        with get_db() as db:
            db.execute("INSERT INTO pockets (user_id, name, amount, cadence, due, due_day) VALUES (?, ?, ?, ?, ?, ?)",
                       (g.user["id"], name, amount, cadence, due.isoformat(), due.day))
        flash(f"Pocket money set up for {name}.")
    return redirect(url_for("pocket_money"))


@app.route("/pocket-money/<int:id>/give", methods=["POST"])
@login_required
def give_pocket(id):
    """Hand over the next allowance: it joins the child's balance and the parent's expenses."""
    pocket, today = own_row("pockets", id), date.today()
    due = date.fromisoformat(pocket["due"])
    while due <= max(today, date.fromisoformat(pocket["due"])):  # paying early or late still moves to the next future day
        due = due + timedelta(days=7) if pocket["cadence"] == "weekly" else ahead.add_months(due, 1, pocket["due_day"])
    with get_db() as db:
        db.execute("INSERT INTO pocket_moves (pocket_id, amount, note, date) VALUES (?, ?, 'Pocket money', ?)", (id, pocket["amount"], today.isoformat()))
        db.execute("UPDATE pockets SET due = ? WHERE id = ?", (due.isoformat(), id))
        db.execute("INSERT INTO expenses (user_id, amount, category, date, note, account_id) VALUES (?, ?, 'Other', ?, ?, ?)",
                   (g.user["id"], pocket["amount"], today.isoformat(), f"Pocket money for {pocket['name']}", chosen_account()))
    reminder_pages.alert(pocket["amount"], f"Pocket money for {pocket['name']}")
    flash(f"{rupees(pocket['amount'])} given to {pocket['name']} and added to your expenses.")
    return redirect(url_for("pocket_money"))


@app.route("/pocket-money/<int:id>/spend", methods=["POST"])
@login_required
def spend_pocket(id):
    """What the child spent. The parent's expense was already counted when the money was given."""
    pocket, amount = own_row("pockets", id), parse_amount(request.form.get("amount"))
    left = get_db().execute("SELECT COALESCE(SUM(amount), 0) FROM pocket_moves WHERE pocket_id = ?", (id,)).fetchone()[0]
    if amount is None:
        flash(amount_problem("Enter an amount above zero, such as 250 or 99.50.", request.form.get("amount")), "error")
    elif amount > left:
        flash(f"{pocket['name']} has only {rupees(left)} left.", "error")
    else:
        with get_db() as db:
            db.execute("INSERT INTO pocket_moves (pocket_id, amount, note, date) VALUES (?, ?, ?, ?)",
                       (id, -amount, request.form.get("note", "").strip()[:40] or "Spent", date.today().isoformat()))
        flash(f"{rupees(amount)} taken off. {pocket['name']} has {rupees(left - amount)} left.")
    return redirect(url_for("pocket_money"))


@app.route("/pocket-money/<int:id>/delete", methods=["POST"])
@login_required
def delete_pocket(id):
    own_row("pockets", id)
    with get_db() as db:
        db.execute("DELETE FROM pockets WHERE id = ?", (id,))
    flash("Removed. The money you gave stays in your expenses.")
    return redirect(url_for("pocket_money"))
