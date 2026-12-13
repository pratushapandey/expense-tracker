import csv
import io
import os
import re
import secrets
import sqlite3
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from functools import wraps

from flask import (Flask, Response, abort, flash, g, jsonify, redirect,
                   render_template, request, session, url_for)
from markupsafe import Markup
from werkzeug.security import check_password_hash, generate_password_hash

import budget
from database.db import close_db, get_db, init_db, seed_db

CATEGORIES = {
    "Food": "#e8743b",
    "Shopping": "#3b8ee8",
    "Travel": "#2f9e63",
    "Bills": "#6446be",
    "Health": "#d6498f",
    "Other": "#7a7391",
}
# The navbar's Features menu. "page" is the function that shows the feature.
FEATURES = {
    "safe-to-spend": {"name": "Safe to spend today", "about": "One number to check each morning", "page": "safe_to_spend"},
    "can-i-afford-it": {"name": "Can I afford it?", "about": "Check a price before you buy", "page": "afford"},
    "pay": {"name": "Pay with UPI", "about": "Scan, pay or get paid, and log it", "page": "pay"},
    "add-expense": {"name": "Add an expense", "about": "Log cash, card or anything else", "page": "add_expense"},
    "bills": {"name": "Bills", "about": "See what's due and set it aside", "page": "bills"},
    "split": {"name": "Split with friends", "about": "A UPI code for each person's share", "page": "split"},
    "charts": {"name": "Spending charts", "about": "See where it went, for any dates", "page": "charts"},
    "budget": {"name": "Budget and limits", "about": "Cap the month or a single category", "page": "limits"},
    "export": {"name": "Download your data", "about": "Every expense in a CSV file", "page": "export"},
}
MAX_AMOUNT = 10_000_000_00  # one crore rupees, in paise


def load_secret_key(folder):
    """Use SECRET_KEY if it is set, otherwise create one and keep it out of Git."""
    if os.environ.get("SECRET_KEY"):
        return os.environ["SECRET_KEY"]
    path = os.path.join(folder, "secret_key")
    try:
        with open(path, "x") as file:
            file.write(secrets.token_hex(32))
        os.chmod(path, 0o600)
    except FileExistsError:
        pass
    with open(path) as file:
        return file.read()


app = Flask(__name__)
os.makedirs(app.instance_path, exist_ok=True)
app.config.update(
    DATABASE=os.path.join(app.instance_path, "cashlume.db"),
    SECRET_KEY=load_secret_key(app.instance_path),
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_HTTPONLY=True,
)
app.teardown_appcontext(close_db)
with app.app_context():
    init_db()


@app.cli.command("seed-demo")
def seed_demo():
    """Create a demo account filled with sample spending."""
    password = secrets.token_urlsafe(9)
    seed_db("demo@example.com", password)
    print(f"Sign in as demo@example.com with the password {password}")


# ------------------------------------------------------------------ #
# Helpers                                                             #
# ------------------------------------------------------------------ #

@app.template_filter()
def rupees(paise):
    """Format paise with Indian digit grouping, such as ₹1,25,000.50."""
    whole, part = divmod(abs(int(paise)), 100)
    digits = str(whole)
    head, tail = digits[:-3], digits[-3:]
    if head:
        tail = re.sub(r"(?<=\d)(?=(\d\d)+$)", ",", head) + "," + tail
    return ("-" if paise < 0 else "") + "₹" + tail + (f".{part:02d}" if part else "")


@app.template_filter()
def short_date(value):
    """Show a stored date as 5 Dec, adding the year if it isn't this year."""
    day = value if isinstance(value, date) else date.fromisoformat(value)
    return f"{day.day} {day:%b}" + ("" if day.year == date.today().year else f" {day.year}")


def parse_amount(text):
    """Turn text such as "1,250.50" into paise, or None if it is not a valid amount."""
    text = (text or "").replace(",", "").strip()
    if not re.fullmatch(r"\d{1,9}(\.\d{1,2})?", text, re.ASCII):
        return None
    try:
        paise = int(Decimal(text) * 100)
    except InvalidOperation:
        return None
    return paise if 0 < paise <= MAX_AMOUNT else None


def parse_date(text):
    try:
        return date.fromisoformat(text or "")
    except ValueError:
        return None


def csrf_token():
    if "csrf" not in session:
        session["csrf"] = secrets.token_urlsafe(32)
    return session["csrf"]


@app.context_processor
def template_helpers():
    return {
        "user": g.user,
        "categories": CATEGORIES,
        "features": FEATURES,
        "csrf_token": csrf_token,
        "csrf_field": lambda: Markup('<input type="hidden" name="csrf_token" value="{}">').format(csrf_token()),
    }


@app.before_request
def load_user():
    g.user = None
    if request.endpoint == "static":
        return
    if "user_id" in session:
        g.user = get_db().execute("SELECT * FROM users WHERE id = ?", (session["user_id"],)).fetchone()
    if request.method == "POST":
        sent = request.form.get("csrf_token", "")
        if not secrets.compare_digest(sent.encode(), session.get("csrf", "").encode()) or not sent:
            abort(400, "This page was open too long. Go back, refresh it and try again.")


def ask_to_sign_in():
    """Send a guest to sign in, remembering the feature so they come straight back to it."""
    slug = {"set_budget": "safe-to-spend", "add_expense": "add-expense", "add_bill": "bills", "split": "split",
            "charts": "charts", "limits": "budget", "export_expenses": "export"}.get(request.endpoint)
    return redirect(url_for("login", feature=slug))


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if g.user is None:
            return ask_to_sign_in()
        return view(*args, **kwargs)
    return wrapped


def user_id():
    """The signed-in person's id. It's None for guests, which matches no rows."""
    return g.user["id"] if g.user else None


def wanted_feature():
    """The feature someone was heading for when asked to sign in, or None."""
    slug = request.args.get("feature")
    return slug if slug in FEATURES else None


def after_sign_in():
    slug = wanted_feature()
    return redirect(url_for(FEATURES[slug]["page"] if slug else "dashboard"))


def sign_in(new_id):
    session.clear()
    session["user_id"] = new_id


def read_expense():
    """Read the expense form. Returns (values, error)."""
    amount = parse_amount(request.form.get("amount"))
    category = request.form.get("category")
    day = parse_date(request.form.get("date")) or date.today()
    if amount is None:
        return None, "Enter an amount above zero, such as 250 or 99.50."
    if category not in CATEGORIES:
        return None, "Choose a category."
    if day > date.today():
        return None, "The date can't be in the future."
    return {"amount": amount, "category": category, "date": day.isoformat(),
            "note": request.form.get("note", "").strip()[:80]}, None


def own_row(table, row_id):
    """Fetch a row that belongs to the signed-in person, or stop with a 404."""
    assert table in ("expenses", "bills")
    row = get_db().execute(f"SELECT * FROM {table} WHERE id = ? AND user_id = ?", (row_id, g.user["id"])).fetchone()
    return row or abort(404)


# ------------------------------------------------------------------ #
# Public pages                                                        #
# ------------------------------------------------------------------ #

@app.route("/")
def landing():
    return render_template("landing.html")


@app.route("/terms")
def terms():
    return render_template("terms.html")


@app.route("/privacy")
def privacy():
    return render_template("privacy.html")


# ------------------------------------------------------------------ #
# Accounts                                                            #
# ------------------------------------------------------------------ #

@app.route("/register", methods=["GET", "POST"])
def register():
    if g.user:
        return after_sign_in()
    error = None
    if request.method == "POST":
        name = request.form.get("name", "").strip()[:80]
        email = request.form.get("email", "").strip()
        password = request.form.get("password", "")
        if not name:
            error = "Enter your name."
        elif len(email) > 254 or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
            error = "Enter a valid email address."
        elif not 8 <= len(password) <= 200:
            error = "Use a password with at least 8 characters."
        else:
            try:
                with get_db() as db:
                    new_id = db.execute(
                        "INSERT INTO users (name, email, password_hash) VALUES (?, ?, ?)",
                        (name, email, generate_password_hash(password))).lastrowid
            except sqlite3.IntegrityError:
                error = "That email already has an account. Sign in instead."
            else:
                sign_in(new_id)
                return after_sign_in()
    return render_template("register.html", error=error, wanted=wanted_feature()), 400 if error else 200


@app.route("/login", methods=["GET", "POST"])
def login():
    if g.user:
        return after_sign_in()
    error = None
    if request.method == "POST":
        row = get_db().execute("SELECT * FROM users WHERE email = ?",
                               (request.form.get("email", "").strip(),)).fetchone()
        if row and check_password_hash(row["password_hash"], request.form.get("password", "")):
            sign_in(row["id"])
            return after_sign_in()
        error = "That email and password don't match."
    return render_template("login.html", error=error, wanted=wanted_feature()), 400 if error else 200


@app.route("/logout", methods=["POST"])
def logout():
    session.clear()
    return redirect(url_for("landing"))


@app.route("/profile")
@login_required
def profile():
    return render_template("profile.html")


@app.route("/account/delete", methods=["POST"])
@login_required
def delete_account():
    if not check_password_hash(g.user["password_hash"], request.form.get("password", "")):
        flash("That password isn't right, so nothing was deleted.", "error")
        return redirect(url_for("profile"))
    with get_db() as db:
        db.execute("DELETE FROM users WHERE id = ?", (g.user["id"],))
    session.clear()
    flash("Your account and all its data have been deleted.")
    return redirect(url_for("login"))


# ------------------------------------------------------------------ #
# Features: one page each                                             #
# ------------------------------------------------------------------ #
# Guests can open these pages and fill in the forms. They're asked to sign in when they submit.

def month_summary():
    return budget.summarise(get_db(), g.user, date.today()) if g.user else None


def expenses_between(start, end):
    return get_db().execute(
        "SELECT * FROM expenses WHERE user_id = ? AND date BETWEEN ? AND ? ORDER BY date DESC, id DESC",
        (user_id(), start.isoformat(), end.isoformat())).fetchall()


def recent_expenses(order="id DESC"):
    return get_db().execute(f"SELECT * FROM expenses WHERE user_id = ? ORDER BY {order} LIMIT 5", (user_id(),)).fetchall()


def spent_by_category(today):
    first, last = budget.month_bounds(today)
    return dict(get_db().execute(
        "SELECT category, SUM(amount) FROM expenses WHERE user_id = ? AND date BETWEEN ? AND ? GROUP BY category",
        (user_id(), first.isoformat(), last.isoformat())).fetchall())


def category_limits():
    return dict(get_db().execute("SELECT category, amount FROM limits WHERE user_id = ?", (user_id(),)).fetchall())


def sample_expenses(today):
    """Made-up spending, so guests can try the charts and download pages. Always labelled as a sample."""
    pattern = [("Food", 32000, "Groceries"), ("Travel", 18000, "Cab"), ("Food", 24000, "Lunch"),
               ("Shopping", 89900, "T-shirt"), ("Bills", 39900, "Phone recharge"), ("Food", 56000, "Dinner out"),
               ("Health", 38000, "Pharmacy"), ("Travel", 45000, "Train"), ("Other", 25000, "Gift")]
    return [{"id": None, "category": category, "amount": amount, "note": note, "source": "manual", "is_bill": 0,
             "date": (today - timedelta(days=days)).isoformat()}
            for days in range(30) for category, amount, note in (pattern[days * 4 % 9], pattern[days * 7 % 9])[:1 + days % 2]]


@app.route("/dashboard")
def dashboard():
    today = date.today()
    first, _ = budget.month_bounds(today)
    month = expenses_between(first, today)
    daily = [0] * today.day
    for row in month:
        daily[int(row["date"][8:]) - 1] += row["amount"]
    bills = budget.bills_this_month(get_db(), user_id(), today)
    return render_template(
        "dashboard.html", summary=month_summary(), daily=daily, total=sum(daily), recent=recent_expenses("date DESC, id DESC"),
        next_bill=next((b for b in bills if not b["paid"]), None), bill_count=len(bills),
        spent=spent_by_category(today), limits=category_limits())


@app.route("/safe-to-spend")
def safe_to_spend():
    today = date.today()
    first, last = budget.month_bounds(today)
    days = [0] * last.day
    for row in expenses_between(first, last):
        if not row["is_bill"]:
            days[int(row["date"][8:]) - 1] += row["amount"]
    return render_template("safe.html", summary=month_summary(), days=days, today=today)


@app.route("/can-i-afford-it")
def afford():
    return render_template("afford.html", summary=month_summary(), amount=parse_amount(request.args.get("amount")))


@app.route("/check")
def check():
    """Used by the Pay and "Can I afford it?" pages."""
    amount = parse_amount(request.args.get("amount"))
    if g.user is None:
        return jsonify(level="info", message="Sign in to check this against your budget.")
    if amount is None:
        return jsonify(level="info", message="Enter an amount above zero."), 400
    summary = month_summary()
    if summary is None:
        return jsonify(level="info", message="Set a monthly budget to check this.")
    level, message = budget.check(summary, amount, rupees)
    return jsonify(level=level, message=message)


@app.route("/pay")
def pay():
    recent = get_db().execute(
        "SELECT * FROM expenses WHERE user_id = ? AND source = 'upi' ORDER BY date DESC, id DESC LIMIT 10",
        (user_id(),)).fetchall()
    return render_template("pay.html", recent=recent)


# ---- Charts ----

def chosen_range(today):
    """Work out the dates to show. Returns (preset name, first day, last day)."""
    first, _ = budget.month_bounds(today)
    start, end = parse_date(request.args.get("from")), parse_date(request.args.get("to"))
    if start and end:
        # Keep hand-edited addresses within sensible dates.
        start, end = (min(max(day, date(2000, 1, 1)), today) for day in sorted((start, end)))
        return "custom", start, end
    last_month = first - timedelta(days=1)
    presets = {
        "week": (today - timedelta(days=6), today),
        "last-month": (last_month.replace(day=1), last_month),
        "year": (today.replace(month=1, day=1), today),
    }
    name = request.args.get("range")
    return (name, *presets[name]) if name in presets else ("month", first, today)


def chart_bars(start, end):
    """Split the dates into days, months or years. Returns {start of the ISO date: label}."""
    days = (end - start).days + 1
    size, style = (10, "%d %b") if days <= 31 else (7, "%b %Y") if days <= 750 else (4, "%Y")
    step = 1 if days <= 750 else 28
    shown = [start + timedelta(days=n) for n in range(0, days, step)] + [end]
    return {day.isoformat()[:size]: day.strftime(style).lstrip("0") for day in shown}


@app.route("/charts")
def charts():
    today = date.today()
    if g.user is None:
        if "range" in request.args or "from" in request.args:
            return ask_to_sign_in()
        preset, start, end = "sample", today - timedelta(days=29), today
        expenses = sample_expenses(today)
    else:
        preset, start, end = chosen_range(today)
        expenses = expenses_between(start, end)
    bars = chart_bars(start, end)
    size = len(next(iter(bars)))
    position = {key: index for index, key in enumerate(bars)}
    return render_template(
        "charts.html", today=today, preset=preset, start=start, end=end, bars=list(bars.values()),
        days=(end - start).days + 1, expenses=[{**dict(row), "bar": position[row["date"][:size]]} for row in expenses])


# ---- Budget ----

@app.route("/budget", methods=["GET", "POST"])
def limits():
    if g.user is None and request.method == "POST":
        return ask_to_sign_in()
    db = get_db()
    if request.method == "POST":
        texts = {name: request.form.get(f"limit_{name}", "").strip() for name in CATEGORIES}
        amounts = {name: parse_amount(text) for name, text in texts.items() if text}
        monthly = parse_amount(request.form.get("monthly_budget"))
        if monthly is None or None in amounts.values():
            flash("Enter amounts above zero. Leave a category empty for no limit.", "error")
        else:
            with db:
                db.execute("UPDATE users SET monthly_budget = ? WHERE id = ?", (monthly, g.user["id"]))
                db.execute("DELETE FROM limits WHERE user_id = ?", (g.user["id"],))
                db.executemany("INSERT INTO limits VALUES (?, ?, ?)",
                               [(g.user["id"], name, amount) for name, amount in amounts.items()])
            flash("Budget saved.")
            return redirect(url_for("limits"))
    return render_template("budget.html", limits=category_limits(), spent=spent_by_category(date.today()))


@app.route("/budget/monthly", methods=["POST"])
@login_required
def set_budget():
    """Set only the monthly amount, leaving category limits alone."""
    monthly = parse_amount(request.form.get("monthly_budget"))
    if monthly is None:
        flash("Enter a monthly budget above zero.", "error")
    else:
        with get_db() as db:
            db.execute("UPDATE users SET monthly_budget = ? WHERE id = ?", (monthly, g.user["id"]))
    return redirect(url_for("safe_to_spend"))


# ---- Expenses ----

@app.route("/expenses/add", methods=["GET", "POST"])
def add_expense():
    if request.method == "GET":
        category = request.args.get("category")
        return render_template("add.html", today=date.today(), yesterday=date.today() - timedelta(days=1),
                               amount=parse_amount(request.args.get("amount")), recent=recent_expenses(),
                               chosen=category if category in CATEGORIES else "Food")
    if g.user is None:
        return ask_to_sign_in()
    values, error = read_expense()
    source = "upi" if request.form.get("source") == "upi" else "manual"
    if error:
        flash(error, "error")
    else:
        with get_db() as db:
            db.execute(
                """INSERT INTO expenses (user_id, amount, category, date, note, source)
                   VALUES (:user_id, :amount, :category, :date, :note, :source)""",
                {**values, "user_id": g.user["id"], "source": source})
        flash(f"{rupees(values['amount'])} added to {values['category']}.")
    return redirect(url_for("pay" if source == "upi" else "add_expense"))


@app.route("/expenses/<int:id>/edit", methods=["GET", "POST"])
@login_required
def edit_expense(id):
    expense, error = own_row("expenses", id), None
    if request.method == "POST":
        values, error = read_expense()
        if not error:
            with get_db() as db:
                db.execute("UPDATE expenses SET amount = :amount, category = :category, date = :date, note = :note "
                           "WHERE id = :id", {**values, "id": id})
            flash("Expense updated.")
            return redirect(url_for("charts"))
    return render_template("edit_expense.html", expense=expense, error=error, today=date.today()), 400 if error else 200


@app.route("/expenses/<int:id>/delete", methods=["POST"])
@login_required
def delete_expense(id):
    own_row("expenses", id)
    with get_db() as db:
        db.execute("DELETE FROM expenses WHERE id = ?", (id,))
    flash("Expense deleted.")
    return redirect(url_for("charts"))


# ---- Split ----

@app.route("/split", methods=["GET", "POST"])
def split():
    """Log only the signed-in person's share, so friends' shares don't use up the budget.

    With expense_id, an expense that is already logged is cut down to that share.
    """
    if g.user is None and request.method == "POST":
        return ask_to_sign_in()
    chosen = request.values.get("expense_id", type=int)
    expense = own_row("expenses", chosen) if chosen and g.user else None
    if request.method == "GET":
        return render_template("split.html", expense=expense)

    values, error = read_expense()
    if expense:
        values, error = dict(expense), None
    people = request.form.get("people", type=int)
    if not error and (people is None or not 2 <= people <= 20 or values["amount"] < people):
        error = "Choose between 2 and 20 people."
    if error:
        flash(error, "error")
        return redirect(url_for("split", expense_id=chosen))
    # Friends pay whole paise and any remainder stays with the person who paid.
    share = values["amount"] - (values["amount"] // people) * (people - 1)
    note = f"{values['note']} (split {people} ways)".strip()
    with get_db() as db:
        if expense:
            db.execute("UPDATE expenses SET amount = ?, note = ? WHERE id = ?", (share, note, expense["id"]))
        else:
            db.execute("INSERT INTO expenses (user_id, amount, category, date, note) VALUES (?, ?, ?, ?, ?)",
                       (g.user["id"], share, values["category"], values["date"], note))
    flash(f"Saved. Your share is {rupees(share)}.")
    return redirect(url_for("split"))


# ---- Bills ----

@app.route("/bills")
def bills():
    today = date.today()
    first, last = budget.month_bounds(today)
    return render_template("bills.html", today=today, blanks=first.weekday(), last_day=last.day,
                           bills=budget.bills_this_month(get_db(), user_id(), today))


@app.route("/bills/add", methods=["POST"])
@login_required
def add_bill():
    name = request.form.get("name", "").strip()[:40]
    amount = parse_amount(request.form.get("amount"))
    due_day = request.form.get("due_day", type=int)
    if not name or amount is None or due_day is None or not 1 <= due_day <= 31:
        flash("Enter the bill's name, amount and a due day from 1 to 31.", "error")
    else:
        with get_db() as db:
            db.execute("INSERT INTO bills (user_id, name, amount, due_day) VALUES (?, ?, ?, ?)",
                       (g.user["id"], name, amount, due_day))
        flash(f"{name} added. It's now set aside from your budget.")
    return redirect(url_for("bills"))


@app.route("/bills/<int:id>/pay", methods=["POST"])
@login_required
def pay_bill(id):
    own_row("bills", id)
    bill = next(b for b in budget.bills_this_month(get_db(), g.user["id"], date.today()) if b["id"] == id)
    if not bill["paid"]:
        with get_db() as db:
            db.execute("""INSERT INTO expenses (user_id, amount, category, date, note, is_bill, bill_id)
                          VALUES (?, ?, 'Bills', ?, ?, 1, ?)""",
                       (g.user["id"], bill["amount"], date.today().isoformat(), bill["name"], id))
        flash(f"{bill['name']} marked as paid.")
    return redirect(url_for("bills"))


@app.route("/bills/<int:id>/delete", methods=["POST"])
@login_required
def delete_bill(id):
    own_row("bills", id)
    with get_db() as db:
        db.execute("DELETE FROM bills WHERE id = ?", (id,))
    flash("Bill removed. Payments you already logged are kept.")
    return redirect(url_for("bills"))


# ---- Download ----

@app.route("/export")
def export():
    today = date.today()
    rows = expenses_between(date.min, today) if g.user else sample_expenses(today)
    rows = [{key: row[key] for key in ("date", "category", "amount", "note")} for row in rows]
    return render_template("export.html", rows=rows, today=today,
                           earliest=rows[-1]["date"] if rows else today.isoformat())


@app.route("/expenses.csv")
@login_required
def export_expenses():
    start = parse_date(request.args.get("from")) or date.min
    end = parse_date(request.args.get("to")) or date.max
    category = request.args.get("category")
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(["Date", "Category", "Amount (INR)", "Note"])
    for row in reversed(expenses_between(start, end)):
        if category in CATEGORIES and row["category"] != category:
            continue
        # A leading quote stops spreadsheets from running a note as a formula.
        note = "'" + row["note"] if row["note"][:1] in ("=", "+", "-", "@", "\t", "\r") else row["note"]
        writer.writerow([row["date"], row["category"], f"{row['amount'] / 100:.2f}", note])
    return Response("﻿" + out.getvalue(), mimetype="text/csv",
                    headers={"Content-Disposition": "attachment; filename=cashlume-expenses.csv"})


if __name__ == "__main__":
    app.run(debug=True, port=5001)
