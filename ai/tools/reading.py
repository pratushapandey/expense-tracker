"""Read-only tools. Each is a thin wrapper around the function that Cashlume's own page uses. Amounts are paise."""

import re
from datetime import date
from typing import Annotated

from flask import g
from pydantic import Field, model_validator

import budget
import data_pages
import insights as maths
import money_pages as money
from ai.tools.registry import Args, tool
from app import categories, category_limits, current_balance, expenses_between, goals_so_far, monthly_totals, outlook, repeating, spent_by_category
from account_pages import accounts_now
from database.db import get_db


class Between(Args):
    start: date
    end: date
    category: Annotated[str, Field(max_length=20)] | None = None

    @model_validator(mode="after")
    def in_order(self):
        if self.start > self.end:
            raise ValueError("the start is after the end")
        return self


class Listed(Between):
    limit: Annotated[int, Field(ge=1, le=50)] = 10
    named: Annotated[str, Field(min_length=2, max_length=40)] | None = None


class Months(Args):
    months: Annotated[int, Field(ge=1, le=24)] = 6


def spending(args):
    return [row for row in expenses_between(args.start, args.end) if args.category in (None, row["category"])]


def short(row):
    return {"date": row["date"], "name": row["note"] or row["category"], "category": row["category"], "amount": row["amount"]}


@tool(Between)
def get_user_expenses(args):
    rows, found = spending(args), {}
    for row in rows:
        found[row["category"]] = found.get(row["category"], 0) + row["amount"]
    return {"total": sum(found.values()), "count": len(rows),
            "by_category": [{"category": name, "amount": amount} for name, amount in sorted(found.items(), key=lambda item: -item[1])],
            "largest": [short(row) for row in sorted(rows, key=lambda row: -row["amount"])[:5]]}


@tool(Between)
def get_user_income(args):
    data = data_pages.report_data(args.start, args.end)
    return {"total": data["in"], "count": len(data["earned"]), "by_source": [{"source": name, "amount": amount} for name, amount in data["sources"]]}


@tool(Listed)
def get_transaction_history(args):
    rows = [row for row in spending(args) if not args.named or re.search(rf"\b{re.escape(args.named)}\b", row["note"] or "", re.I)]
    return {"count": len(rows), "total": sum(row["amount"] for row in rows), "rows": [short(row) for row in rows[:args.limit]]}


@tool(Months)
def get_monthly_summary(args):
    today = date.today()
    return [{"month": a["label"], "income": a["total"], "spent": b["total"]}
            for a, b in zip(monthly_totals("income", today, args.months), monthly_totals("expenses", today, args.months))]


class Month(Args):
    first: date


@tool(Month)
def get_monthly_story(args):
    """The Monthly story page's own words and figures."""
    import story
    return story.gather(args.first.replace(day=1), date.today())


@tool()
def get_spending_categories(args):
    return list(categories())


@tool()
def get_category_averages(args):
    """Average a month over up to three full months. Months with nothing logged are left out."""
    today = date.today()
    months = [month for month in monthly_totals("expenses", today, 4)[:-1]]
    used = sum(1 for month in months if month["total"])
    if not used:
        return {"months": 0, "rows": []}
    end = today.replace(day=1).toordinal() - 1
    start = date.fromordinal(end)
    for _ in range(2):
        start = date.fromordinal(start.replace(day=1).toordinal() - 1)
    found = {}
    for row in expenses_between(start.replace(day=1), date.fromordinal(end)):
        found[row["category"]] = found.get(row["category"], 0) + row["amount"]
    return {"months": used, "rows": [{"category": name, "amount": amount // used // 100 * 100} for name, amount in sorted(found.items(), key=lambda item: -item[1])]}


@tool()
def get_budget_status(args):
    today = date.today()
    summary, spent = budget.summarise(get_db(), g.user, today), spent_by_category(today)
    return {"budget": g.user["monthly_budget"], "spent": sum(spent.values()), "left": summary and summary.left,
            "today": summary and summary.today, "unpaid_bills": summary and summary.unpaid, "days_after": summary and summary.days_after,
            "limits": [{"category": name, "limit": limit, "spent": spent.get(name, 0)} for name, limit in category_limits().items()]}



@tool()
def get_upcoming_bills(args):
    return [{"name": bill["name"], "amount": bill["amount"], "due": bill["due"].isoformat(), "days": bill["days"], "paid": bool(bill["paid"])}
            for bill in budget.bills_this_month(get_db(), g.user["id"], date.today())]


@tool()
def get_savings_goals(args):
    return [{key: goal[key] for key in ("name", "target", "saved", "left", "monthly", "percent", "due")} for goal in goals_so_far()]


@tool()
def get_recurring_payments(args):
    return [{"name": item["name"], "amount": item["amount"], "often": item["cadence"], "yearly": item["yearly"], "next": item["due"].isoformat(), "bill": item["bill"],
             "rise": item["rise"] and {"by": item["rise"]["by"], "since": item["rise"]["since"].isoformat()}}
            for item in repeating(date.today())]


@tool()
def get_accounts(args):
    """The last four digits are left out. "balance" is the one typed on the 30-day forecast page."""
    return {"balance": current_balance(), "rows": [
        {"name": item["name"], "card": item["card"], "amount": item["value"], "limit": item["credit_limit"]} for item in accounts_now(date.today())]}


@tool()
def get_net_worth(args):
    worth = money.worth_now()
    return {"own": worth["own"], "owe": worth["owe"], "total": worth["total"],
            "loans": [{"name": item["name"], "owed": item["value"], "rate": item["rate"] or 0, "monthly": item["monthly"] or 0,
                       "months_left": item["payoff"] and item["payoff"]["months"]}
                      for item in worth["items"] if item["owed"]]}


@tool()
def get_unusual_spending(args):
    rows, skip = money.keyed_spending(date.today())
    return [{**short(row), "typical": row["typical"], "times": row["times"]} for row in maths.unusual(maths.everyday(rows, skip), date.today())]


@tool()
def get_health_score(args):
    health = money.health_now(date.today())
    return {"score": health["score"], "label": health.get("label"), "checks": [{"name": c["name"], "why": c["why"], "tip": c["tip"]} for c in health["checks"]]}


@tool()
def get_forecast(args):
    ahead = outlook(date.today())
    return {"balance": ahead["balance"], "daily": ahead["daily"], "days_seen": ahead["days_seen"],
            "end": ahead["line"] and ahead["line"][-1], "line": ahead["line"], "labels": ahead["labels"],
            "low": ahead["low"] and {"amount": ahead["low"]["amount"], "date": ahead["low"]["date"].isoformat()},
            "short": ahead["short"] and ahead["short"].isoformat(),
            "events": [{"name": e["name"], "amount": e["amount"], "day": e["day"]} for e in ahead["events"]]}


@tool()
def get_month_end_prediction(args):
    """The same calculation as the Health score page."""
    today = date.today()
    first, last = budget.month_bounds(today)
    rows, skip = money.keyed_spending(today)
    return maths.predict_categories(maths.everyday(rows, skip), [row for row in rows if row["date"] >= first.isoformat()], today, last)


@tool(Between)
def generate_financial_report(args):
    data = data_pages.report_data(args.start, args.end)
    return {"in": data["in"], "out": data["out"], "months": data["months"], "categories": [{"category": n, "amount": a} for n, a in data["categories"]],
            "sources": [{"source": n, "amount": a} for n, a in data["sources"]]}


@tool(Between)
def get_named_payments(args):
    """Payments with a name, for the tax helper. The id is needed to tag one."""
    return [{"id": row["id"], **short(row), "tags": row["tags"]} for row in spending(args) if row["note"]]


@tool()
def get_groups(args):
    """The person's own groups, with the Groups page's sums. Their own name is shown as You."""
    import group_pages as shared
    found, db = [], get_db()
    for group in db.execute("SELECT groups.*, members.id AS me FROM groups JOIN members ON members.group_id = groups.id WHERE members.user_id = ? ORDER BY groups.id DESC", (g.user["id"],)).fetchall():
        members = shared.members_of(group["id"])
        names = {one["id"]: "You" if one["id"] == group["me"] else one["name"] for one in members}
        rows = db.execute("SELECT * FROM group_expenses WHERE group_id = ? AND NOT settles ORDER BY amount DESC, id", (group["id"],)).fetchall()
        share = dict(db.execute("SELECT member_id, SUM(s.amount) FROM group_shares s JOIN group_expenses e ON e.id = s.expense_id WHERE e.group_id = ? AND NOT e.settles GROUP BY member_id", (group["id"],)).fetchall())
        found.append({"name": group["name"], "kind": group["kind"], "budget": group["budget"] if group["kind"] != "Home" else None, "spent": sum(row["amount"] for row in rows), "count": len(rows),
                      "me": next(one["name"] for one in members if one["id"] == group["me"]),
                      "settled": bool(db.execute("SELECT 1 FROM group_expenses WHERE group_id = ? AND settles", (group["id"],)).fetchone()),
                      "people": [{"name": names[one["id"]], "paid": sum(row["amount"] for row in rows if row["paid_by"] == one["id"]), "share": share.get(one["id"], 0)} for one in members],
                      "moves": [{"from": names[a], "to": names[b], "amount": amount} for a, b, amount in shared.settle(shared.balances(group["id"], members))],
                      "largest": [{"note": row["note"], "amount": row["amount"], "by": names[row["paid_by"]], "date": row["date"]} for row in rows[:8]]})
    return found


@tool()
def get_autopilot_jobs(args):
    from ai.services import automations
    return [{"kind": job["kind"], "name": job["name"], "on": job["on"]} for job in automations.shown()]
