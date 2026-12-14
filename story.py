"""The month as a short story: what changed, why, and one thing to try. Every figure and sentence is worked out here, so none of it
can be made up. tell() is plain Python, and gather() gets the person's records for it."""

from collections import defaultdict
from datetime import date, timedelta

from flask import abort, g, render_template, request

from app import app, category_limits, expenses_between, goals_so_far, rupees, sample_expenses, sample_history, short_date
from database.db import get_db

SMALL = 500_00  # paise: what counts as a small payment


def totals(rows):
    found = defaultdict(int)
    for row in rows:
        found[row["category"]] += row["amount"]
    return found


def month_before(first):
    return (first - timedelta(days=1)).replace(day=1)


def tell(first, end, partial, spent, before, earlier, income, limits, budget, has_goal):
    """spent and before are the rows of this month and the one before (up to the same day when this month isn't over).
    earlier holds the rows of up to three full months before, each a list, for what's usual."""
    now, then, month, last = totals(spent), totals(before), f"{first:%B}", f"{month_before(first):%B}"
    total, was = sum(now.values()), sum(then.values())
    if not spent:
        return {"lines": [f"Nothing is logged for {month}."], "rows": [], "try": ("Log what you spend, and this page will explain your month.", "add_expense", "Add an expense")}
    lines, change = [f"So far in {month}, you've spent {rupees(total)}." if partial else f"You spent {rupees(total)} in {month}."], total - was
    if not was:
        lines.append(f"Nothing is logged for the same days in {last}, so there's nothing to compare with yet." if partial else f"Nothing is logged for {last}, so there's nothing to compare with yet.")
    elif abs(change) < max(10000, was * 0.03):
        lines.append(f"That's about the same as by this day in {last}." if partial else f"That's about the same as in {last}.")
    else:
        lines.append(f"That's {rupees(abs(change))} {'more' if change > 0 else 'less'} than {'by this day in' if partial else 'in'} {last}.")
    moved = sorted(((now.get(name, 0) - then.get(name, 0), name) for name in {*now, *then}), reverse=True) if was else []
    if moved and moved[0][0] >= 10000:
        up, name = moved[0]
        mine, old = [row for row in spent if row["category"] == name], [row for row in before if row["category"] == name]
        big = max(mine, key=lambda row: row["amount"])
        lines.append(f"{name} went up the most, by {rupees(up)}.")
        if big["amount"] >= up * 0.5:
            lines.append(f"The main reason was {big['note'] or name}: {rupees(big['amount'])} on {short_date(big['date'])}.")
        elif len(mine) > len(old) > 0:
            lines.append(f"You paid for it {len(mine)} times, up from {len(old)}.")
    if moved and moved[-1][0] <= -10000:
        lines.append(f"{moved[-1][1]} went down the most, by {rupees(-moved[-1][0])}.")
    often = defaultdict(list)
    for row in spent:
        if row["note"] and not row["is_bill"]:
            often[row["note"].strip().casefold()].append(row)
    habit = max((rows for rows in often.values() if len(rows) >= 3 and all(row["amount"] <= SMALL for row in rows)), key=lambda rows: sum(row["amount"] for row in rows), default=None)
    if habit:
        lines.append(f"Small payments add up: {habit[0]['note']} came to {rupees(sum(row['amount'] for row in habit))} over {len(habit)} payments.")
    if income:
        kept = income - total
        lines.append(f"{rupees(income)} came in, so you {'have' if partial else 'kept'} {rupees(kept)}{' left' if partial else ''}." if kept >= 0 else f"{rupees(income)} came in, so you spent {rupees(-kept)} more than that.")
    else:
        lines.append(f"No income is logged for {month}, so I can't say how much you kept.")
    names = sorted({*now, *then}, key=lambda name: -max(now.get(name, 0), then.get(name, 0)))
    return {"lines": lines, "rows": [(name, then.get(name, 0), now.get(name, 0)) for name in names],
            "try": one_thing(now, spent, earlier, income - total if income and not partial else 0, limits, budget, has_goal)}


def one_thing(now, spent, earlier, kept, limits, budget, has_goal):
    """(what to try, page, button). The first that fits, from the most useful."""
    over = max(((now[name] - limit, name) for name, limit in limits.items() if now.get(name, 0) > limit), default=None)
    if over:
        return f"{over[1]} is {rupees(over[0])} over its limit. See which payments did it, then keep or change the limit.", "limits", "Open Budget and limits"
    flexible = totals(row for row in spent if not row["is_bill"])
    usual = {name: sum(totals(row for row in rows if not row["is_bill"]).get(name, 0) for rows in earlier) // len(earlier) for name in flexible} if len(earlier) > 1 else {}
    above = max(((flexible[name] - amount, name) for name, amount in usual.items() if amount >= 20000 and name not in limits and flexible[name] > amount * 1.2), default=None)
    if above:
        limit = -(-usual[above[1]] // 10000) * 10000
        return f"Set a {rupees(limit)} limit for {above[1]}. That's about what you usually spend on it.", "limits", "Open Budget and limits"
    if not budget:
        return "Set a monthly budget, so you can see each day what's safe to spend.", "limits", "Open Budget and limits"
    if kept >= 100000 and not has_goal:
        return f"Start a savings goal with some of the {rupees(kept)} you kept.", "goals", "Open Savings goals"
    return "Nothing stands out, so keep going as you are.", "safe_to_spend", "See what's safe to spend"


def gather(first, today):
    end = min(today, (first.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1))
    partial, before = first == today.replace(day=1), month_before(first)
    if g.user:
        rows = [dict(row) for row in expenses_between(date.min, end)]
        income = get_db().execute("SELECT COALESCE(SUM(amount), 0) FROM income WHERE user_id = ? AND date BETWEEN ? AND ?", (g.user["id"], first.isoformat(), end.isoformat())).fetchone()[0]
    else:
        rows = [{"is_bill": 0, **row} for row in sample_expenses(today) + sample_history(today)]
        income = 4500000
    between = lambda start, stop: [row for row in rows if start.isoformat() <= str(row["date"]) <= stop.isoformat()]
    stop = min(first - timedelta(days=1), before + timedelta(days=today.day - 1)) if partial else first - timedelta(days=1)
    earlier, start = [], first
    for _ in range(3):
        last, start = start - timedelta(days=1), month_before(start)
        if found := between(start, last):
            earlier.append(found)
    return {"first": first, "partial": partial, "before": before, **tell(
        first, end, partial, between(first, end), between(before, stop), earlier, income, category_limits() if g.user else {},
        g.user["monthly_budget"] if g.user else None, bool(g.user and goals_so_far()))}


@app.route("/monthly-story")
def monthly_story():
    today = date.today()
    try:
        first = date.fromisoformat(request.args.get("month", f"{today:%Y-%m}") + "-01")
    except ValueError:
        abort(404)
    if first > today or first.year < 2000:
        abort(404)
    following = (first.replace(day=28) + timedelta(days=4)).replace(day=1)
    return render_template("story.html", story=gather(first, today), following=following if following <= today else None)
