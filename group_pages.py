"""Groups: trips, shared homes and family budgets, with custom splits and settling up."""

import secrets
from datetime import date

from flask import abort, flash, g, redirect, render_template, request, session, url_for

from app import amount_problem, app, categories, login_required, parse_amount, read_day, rupees, user_id
import reminder_pages
from database.db import get_db

KINDS = {"Trip": "Total budget", "Home": "Monthly budget", "Friends": "Total budget"}


def my_group(id):
    """A group the signed-in person belongs to, with "me" as their member id, or a 404."""
    row = get_db().execute("""SELECT groups.*, members.id AS me FROM groups JOIN members ON members.group_id = groups.id
                              WHERE groups.id = ? AND members.user_id = ?""", (id, g.user["id"])).fetchone()
    return row or abort(404)


def members_of(id):
    return [dict(row) for row in get_db().execute("SELECT * FROM members WHERE group_id = ? ORDER BY id", (id,))]


def balances(id, members):
    """What each member is owed (above zero) or owes (below zero)."""
    db = get_db()
    paid = dict(db.execute("SELECT paid_by, SUM(amount) FROM group_expenses WHERE group_id = ? GROUP BY paid_by", (id,)).fetchall())
    used = dict(db.execute("""SELECT member_id, SUM(group_shares.amount) FROM group_shares JOIN group_expenses
                              ON group_expenses.id = expense_id WHERE group_id = ? GROUP BY member_id""", (id,)).fetchall())
    return {member["id"]: paid.get(member["id"], 0) - used.get(member["id"], 0) for member in members}


def settle(owed):
    """A short list of payments that clears every balance: (from, to, amount)."""
    left, moves = {key: value for key, value in owed.items() if value}, []
    while left:
        payer, receiver = min(left, key=left.get), max(left, key=left.get)
        amount = min(-left[payer], left[receiver])
        if amount <= 0:
            break
        moves.append((payer, receiver, amount))
        for key, change in ((payer, amount), (receiver, -amount)):
            left[key] += change
            if not left[key]:
                del left[key]
    return moves


def equal_shares(amount, ids, payer):
    """Whole paise each. Any remainder goes to the person who paid, or the first person."""
    each, extra = divmod(amount, len(ids))
    shares = {id: each for id in ids}
    shares[payer if payer in shares else ids[0]] += extra
    return shares


@app.route("/groups")
def groups():
    found = []
    for row in get_db().execute("""SELECT groups.*, members.id AS me FROM groups JOIN members ON members.group_id = groups.id
                                   WHERE members.user_id = ? ORDER BY groups.id DESC""", (user_id(),)).fetchall():
        people = members_of(row["id"])
        found.append({**dict(row), "people": people, "mine": balances(row["id"], people)[row["me"]]})
    return render_template("groups.html", groups=found, kinds=KINDS)


@app.route("/groups/add", methods=["POST"])
@login_required
def add_group():
    name, kind = request.form.get("name", "").strip()[:40], request.form.get("kind")
    people = list(dict.fromkeys(person.strip()[:30] for person in request.form.get("people", "").split(",") if person.strip()))
    text = request.form.get("budget", "").strip()
    if not name or kind not in KINDS or len(people) > 19 or (text and parse_amount(text) is None):
        flash(amount_problem("Give the group a name, up to 19 other people and a budget above zero, or no budget.", text), "error")
        return redirect(url_for("groups"))
    with get_db() as db:
        id = db.execute("INSERT INTO groups (owner_id, name, kind, budget, token) VALUES (?, ?, ?, ?, ?)",
                        (g.user["id"], name, kind, parse_amount(text), secrets.token_urlsafe(16))).lastrowid
        db.execute("INSERT INTO members (group_id, user_id, name) VALUES (?, ?, ?)", (id, g.user["id"], g.user["name"].split()[0][:30]))
        db.executemany("INSERT INTO members (group_id, name) VALUES (?, ?)", [(id, person) for person in people])
    return redirect(url_for("group", id=id))


@app.route("/groups/<int:id>")
@login_required
def group(id):
    row, people = my_group(id), members_of(id)
    entries = [dict(entry) for entry in get_db().execute("SELECT * FROM group_expenses WHERE group_id = ? ORDER BY date DESC, id DESC", (id,))]
    shares = {}
    for share in get_db().execute("SELECT group_shares.* FROM group_shares JOIN group_expenses ON group_expenses.id = expense_id WHERE group_id = ?", (id,)):
        shares.setdefault(share["expense_id"], {})[share["member_id"]] = share["amount"]
    for entry in entries:
        entry["shares"] = shares.get(entry["id"], {})
    month = date.today().isoformat()[:7]
    counted = [entry for entry in entries if not entry["settles"] and (row["kind"] != "Home" or entry["date"][:7] == month)]
    owed = balances(id, people)
    return render_template("group.html", group=row, people=people, names={p["id"]: p["name"] for p in people}, entries=entries, owed=owed,
                           moves=settle(owed), spent=sum(entry["amount"] for entry in counted), today=date.today(),
                           owner=row["owner_id"] == g.user["id"], link=url_for("join_group", token=row["token"], _external=True))


@app.route("/groups/<int:id>/expense", methods=["POST"])
@login_required
def add_group_expense(id):
    row, people = my_group(id), [member["id"] for member in members_of(id)]
    amount, (day, wrong_day) = parse_amount(request.form.get("amount")), read_day()
    payer, note = request.form.get("paid_by", type=int), request.form.get("note", "").strip()[:60]
    error, shares = None, {}
    if amount is None or payer not in people:
        error = amount_problem("Enter an amount above zero and who paid.", request.form.get("amount"))
    elif wrong_day:
        error = wrong_day
    elif request.form.get("how") == "custom":
        for member in people:
            text = request.form.get(f"share_{member}", "").strip()
            share = 0 if not text or text.strip("0.") == "" else parse_amount(text)
            if share is None:
                error = amount_problem("One of the shares isn't a valid amount.", text)
            elif share:
                shares[member] = share
        if not error and sum(shares.values()) != amount:
            error = f"The shares add up to {rupees(sum(shares.values()))}, but the bill is {rupees(amount)}."
    else:
        chosen = [member for member in people if request.form.get(f"with_{member}")]
        if not chosen or amount < len(chosen):
            error = "Choose who shares this."
        else:
            shares = equal_shares(amount, chosen, payer)
    if error:
        flash(error, "error")
        return redirect(url_for("group", id=id))
    mine = shares.get(row["me"], 0)
    with get_db() as db:
        entry = db.execute("INSERT INTO group_expenses (group_id, paid_by, amount, note, date) VALUES (?, ?, ?, ?, ?)",
                           (id, payer, amount, note or "Shared expense", day.isoformat())).lastrowid
        db.executemany("INSERT INTO group_shares VALUES (?, ?, ?)", [(entry, member, share) for member, share in shares.items()])
        if request.form.get("log") and mine:
            category = request.form.get("category")
            db.execute("INSERT INTO expenses (user_id, amount, category, date, note) VALUES (?, ?, ?, ?, ?)",
                       (g.user["id"], mine, category if category in categories() else "Other", day.isoformat(), f"{note or 'Shared expense'} ({row['name']})"))
    flash(f"Added. Your share is {rupees(mine)}.")
    if request.form.get("log") and mine:
        reminder_pages.alert(mine, note or "Shared expense")
    return redirect(url_for("group", id=id))


@app.route("/groups/<int:id>/settle", methods=["POST"])
@login_required
def settle_up(id):
    my_group(id)
    people = members_of(id)
    move = request.form.get("from", type=int), request.form.get("to", type=int), request.form.get("amount", type=int)
    # Only a payment that is still suggested can be recorded, so pressing twice does no harm.
    if move not in settle(balances(id, people)):
        flash("Those balances have changed. Have another look.", "error")
    else:
        with get_db() as db:
            entry = db.execute("INSERT INTO group_expenses (group_id, paid_by, amount, note, date, settles) VALUES (?, ?, ?, 'Settled up', ?, 1)",
                               (id, move[0], move[2], date.today().isoformat())).lastrowid
            db.execute("INSERT INTO group_shares VALUES (?, ?, ?)", (entry, move[1], move[2]))
        flash(f"{rupees(move[2])} marked as paid.")
    return redirect(url_for("group", id=id))


@app.route("/groups/<int:id>/expense/<int:entry>/delete", methods=["POST"])
@login_required
def delete_group_expense(id, entry):
    my_group(id)
    with get_db() as db:
        if not db.execute("DELETE FROM group_expenses WHERE id = ? AND group_id = ?", (entry, id)).rowcount:
            abort(404)
    flash("Removed from the group. If you also logged your share, delete that in All transactions.")
    return redirect(url_for("group", id=id))


@app.route("/groups/<int:id>/person", methods=["POST"])
@login_required
def add_person(id):
    my_group(id)
    name = request.form.get("name", "").strip()[:30]
    if not name or len(members_of(id)) >= 20:
        flash("Enter a name. A group can have up to 20 people.", "error")
    else:
        with get_db() as db:
            db.execute("INSERT INTO members (group_id, name) VALUES (?, ?)", (id, name))
    return redirect(url_for("group", id=id))


@app.route("/groups/<int:id>/delete", methods=["POST"])
@login_required
def delete_group(id):
    if my_group(id)["owner_id"] != g.user["id"]:
        abort(404)
    with get_db() as db:
        db.execute("DELETE FROM groups WHERE id = ?", (id,))
    flash("Group deleted.")
    return redirect(url_for("groups"))


@app.route("/groups/<int:id>/new-link", methods=["POST"])
@login_required
def new_group_link(id):
    if my_group(id)["owner_id"] != g.user["id"]:
        abort(404)
    with get_db() as db:
        db.execute("UPDATE groups SET token = ? WHERE id = ?", (secrets.token_urlsafe(16), id))
    flash("The old link no longer works. Share the new one.")
    return redirect(url_for("group", id=id))


@app.route("/groups/join/<token>", methods=["GET", "POST"])
def join_group(token):
    db = get_db()
    row = db.execute("SELECT * FROM groups WHERE token = ?", (token,)).fetchone() or abort(404)
    people = members_of(row["id"])
    if g.user and any(member["user_id"] == g.user["id"] for member in people):
        return redirect(url_for("group", id=row["id"]))
    free = [member for member in people if not member["user_id"]]
    if request.method == "POST":
        if not g.user:
            return redirect(url_for("join_group", token=token))
        chosen = request.form.get("member", type=int)
        with db:
            if chosen in [member["id"] for member in free]:
                db.execute("UPDATE members SET user_id = ? WHERE id = ? AND user_id IS NULL", (g.user["id"], chosen))
            elif len(people) < 20:
                db.execute("INSERT INTO members (group_id, user_id, name) VALUES (?, ?, ?)", (row["id"], g.user["id"], g.user["name"].split()[0][:30]))
            else:
                flash("This group is full.", "error")
                return redirect(url_for("groups"))
        return redirect(url_for("group", id=row["id"]))
    if not g.user:
        session["joining"] = token  # so signing in leads back here
    return render_template("group_join.html", group=row, free=free)
