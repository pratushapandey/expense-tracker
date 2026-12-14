"""Printable and Excel reports, and statement import."""

import json
import re
from datetime import date, timedelta

from flask import Response, flash, g, redirect, render_template, request, url_for

import forecast as ahead
import smart
import statements
import xlsx
from app import (INCOME_SOURCES, app, categories, chosen_account, expenses_between, login_required, parse_date, sample_expenses, short_date)
from database.db import get_db

# Tags that the report adds up separately.
TAX_TAGS = {"80c": "80C investments", "80d": "80D health insurance", "hra": "Rent for HRA", "donation": "Donations",
            "business": "Business costs", "gst": "Bills with GST"}

# ---- Reports ----

def year_start(day):
    """1 April of the Indian financial year that holds this day."""
    return date(day.year if day.month >= 4 else day.year - 1, 4, 1)


def report_range(today):
    this_year = year_start(today)
    choice = request.args.get("range", "year")
    if choice == "month":
        return choice, today.replace(day=1), today
    if choice == "last-month":
        end = today.replace(day=1) - timedelta(days=1)
        return choice, end.replace(day=1), end
    if choice == "last-year":
        return choice, date(this_year.year - 1, 4, 1), this_year - timedelta(days=1)
    start, end = parse_date(request.args.get("from")), parse_date(request.args.get("to"))
    if choice == "custom" and start and end and start <= end:
        return choice, start, end
    return "year", this_year, today


def report_data(start, end):
    if g.user:
        spent = [dict(row) for row in expenses_between(start, end)]
        earned = [dict(row) for row in get_db().execute(
            "SELECT * FROM income WHERE user_id = ? AND date BETWEEN ? AND ? ORDER BY date DESC",
            (g.user["id"], start.isoformat(), end.isoformat()))]
    else:
        spent = [{**row, "tags": "80d" if row["note"] == "Pharmacy" else ""} for row in sample_expenses(date.today())
                 if start.isoformat() <= row["date"] <= end.isoformat()]
        earned = [{"date": date.today().isoformat(), "source": "Salary", "amount": 4500000, "note": ""}]

    def totals(rows, name):
        found = {}
        for row in rows:
            for key in name(row):
                found[key] = found.get(key, 0) + row["amount"]
        return found

    by_month = {}
    for kind, rows in (("in", earned), ("out", spent)):
        for month, amount in totals(rows, lambda row: [row["date"][:7]]).items():
            by_month.setdefault(month, {"in": 0, "out": 0})[kind] = amount
    largest = lambda found: sorted(found.items(), key=lambda item: item[1], reverse=True)
    return {"spent": spent, "earned": earned, "out": sum(r["amount"] for r in spent), "in": sum(r["amount"] for r in earned),
            "categories": largest(totals(spent, lambda row: [row["category"]])), "sources": largest(totals(earned, lambda row: [row["source"]])),
            "tax": [(tag, name, amount) for tag, name in TAX_TAGS.items()
                    if (amount := totals(spent, lambda row: row["tags"].split()).get(tag))],
            "months": [{"label": f"{date.fromisoformat(month + '-01'):%b %Y}", **by_month[month]} for month in sorted(by_month)]}


@app.route("/reports")
def reports():
    today = date.today()
    choice, start, end = report_range(today)
    return render_template("reports.html", choice=choice, start=start, end=end, today=today, data=report_data(start, end), tax_tags=TAX_TAGS)


@app.route("/report.xlsx")
@login_required
def report_xlsx():
    _, start, end = report_range(date.today())
    data = report_data(start, end)
    day = lambda row: date.fromisoformat(row["date"])
    content = xlsx.workbook({
        "Summary": [[f"Cashlume report, {short_date(start)} to {short_date(end)}", "Amount"], ["Money in", data["in"]], ["Money out", data["out"]],
                    ["Difference", data["in"] - data["out"]], ["", ""], *[[name, amount] for name, amount in data["categories"]],
                    *([["", ""]] if data["tax"] else []), *[[name, amount] for _, name, amount in data["tax"]]],
        "Expenses": [["Date", "Category", "Amount", "Note", "Tags"], *[[day(r), r["category"], r["amount"], r["note"], r["tags"]] for r in data["spent"]]],
        "Income": [["Date", "Source", "Amount", "Note"], *[[day(r), r["source"], r["amount"], r["note"]] for r in data["earned"]]]})
    return Response(content, mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f"attachment; filename=cashlume-{start}-to-{end}.xlsx"})


# ---- Statement import ----

@app.route("/import", methods=["GET", "POST"])
def statement():
    if request.method == "GET" or not g.user:
        return render_template("import.html", rows=None) if request.method == "GET" else redirect(url_for("login", feature="import"))
    file = request.files.get("file")
    try:
        rows = statements.read(file.filename if file else "", file.read() if file else b"",
                               request.form.get("text", "")[:400_000], request.form.get("password", ""))
    except statements.Unreadable as problem:
        flash(str(problem), "error")
        return redirect(url_for("statement"))
    rows, more = review(rows)
    return render_template("import.html", rows=rows, more=more, sources=INCOME_SOURCES)


def review(rows):
    """Guess each payment's category and mark likely repeats. Returns (rows, how many were left out)."""
    mine = [dict(row) for row in expenses_between(date.min, date.today())]
    known = smart.book()
    seen = [("out", row["date"], row["amount"]) for row in mine] + [
        ("in", row["date"], row["amount"]) for row in get_db().execute("SELECT * FROM income WHERE user_id = ?", (g.user["id"],))]
    more, rows = max(0, len(rows) - statements.MAX_ROWS), rows[:statements.MAX_ROWS]
    for row in rows:
        row["guess"] = smart.guess(row["name"], known)[0] if row["kind"] == "out" else (
            "Salary" if re.search(r"\bsalary\b", row["name"], re.I) else "Refund" if re.search(r"refund|reversal", row["name"], re.I) else "Other")
        match = (row["kind"], row["date"], row["amount"])
        row["repeat"] = match in seen
        if row["repeat"]:
            seen.remove(match)  # two equal payments on one day are only both repeats if both are logged
        row["own"] = bool(re.search(r"self transfer|own account", row["name"], re.I))
    return rows, more


@app.route("/import/save", methods=["POST"])
@login_required
def save_import():
    """Save the rows ticked on the review screen. They come back from the browser, so every value is checked again."""
    try:
        picked = json.loads(request.form.get("picked", ""))
        assert isinstance(picked, list) and len(picked) <= statements.MAX_ROWS
        spent, earned = [], []
        for row in picked:
            day, amount, name = date.fromisoformat(row["date"]), row["amount"], str(row["name"])[:80]
            assert type(amount) is int and 0 < amount <= 10_000_000_00 and day <= date.today()
            if row["kind"] == "out":
                assert row["group"] in categories()
                spent.append((g.user["id"], amount, row["group"], day.isoformat(), name))
            else:
                assert row["group"] in INCOME_SOURCES
                earned.append((g.user["id"], amount, row["group"], day.isoformat(), name))
    except (ValueError, KeyError, TypeError, AssertionError):
        flash("Something in that list didn't look right, so nothing was saved. Try the file again.", "error")
        return redirect(url_for("statement"))
    for row in spent:
        smart.learn(row[4], row[2])
    account = chosen_account()
    with get_db() as db:
        db.executemany("INSERT INTO expenses (user_id, amount, category, date, note, source, account_id) VALUES (?, ?, ?, ?, ?, 'import', ?)", [(*row, account) for row in spent])
        db.executemany("INSERT INTO income (user_id, amount, source, date, note, account_id) VALUES (?, ?, ?, ?, ?, ?)", [(*row, account) for row in earned])
    flash(f"{len(spent)} expense{'' if len(spent) == 1 else 's'} and {len(earned)} income entr{'y' if len(earned) == 1 else 'ies'} added.")
    return redirect(url_for("transactions"))
