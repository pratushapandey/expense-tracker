"""Jobs the assistant does on its own, when the person has switched them on. They use Cashlume's sums, so they cost no AI tokens.

A job can tell the person something, or prepare a change that waits for approval. It can never make the change.
"""

from datetime import date, timedelta

from flask import current_app, g

import forecast as ahead
import steps
from ai.agents.base import Job
from ai.agents.budget_agent import round_up, usual_month
from ai.security import approvals
from ai.services import checks
from app import rupees
from database.db import get_db

DAY, WEEK, MONTH = "Every day", "Every Monday", "On the 1st of each month"


def watch(job, today):
    return checks.watch(job, today)


def weekly(job, today):
    start = today - timedelta(days=today.weekday() + 7)
    end, before = start + timedelta(days=6), start - timedelta(days=7)
    this = job.use("get_user_expenses", start=start, end=end)
    last = job.use("get_user_expenses", start=before, end=start - timedelta(days=1))
    if not this["count"]:
        return "Nothing was logged last week."
    top, change = this["by_category"][0], this["total"] - last["total"]
    text = f"Last week you spent {rupees(this['total'])}, most of it on {top['category']} ({rupees(top['amount'])})." + (
        f" That's {rupees(abs(change))} {'more' if change > 0 else 'less'} than the week before." if last["total"] and change else "")
    checks.notify(f"week:{start}", text)
    return text


def monthly(job, today):
    end = today.replace(day=1) - timedelta(days=1)
    data = job.use("generate_financial_report", start=end.replace(day=1), end=end)
    if not data["in"] and not data["out"]:
        return f"Nothing was logged in {end:%B}."
    text = f"In {end:%B}, {rupees(data['in'])} came in and {rupees(data['out'])} went out." + (
        f" {data['categories'][0]['category']} was the biggest part." if data["categories"] else "")
    checks.notify(f"month:{end:%Y-%m}", text)
    return text


def plan(job, today):
    usual, status = usual_month(job), job.use("get_budget_status")
    amount = round_up(usual["total"])
    if not usual["months"]:
        return "This needs one full month of expenses first."
    if amount == status["budget"]:
        return "Your budget already fits what you usually spend."
    return prepared(job, [("update_budget", {"amount": amount})], "a budget based on your usual month")


def find_bills(job, today):
    known = {bill["name"].lower() for bill in job.use("get_upcoming_bills")}
    found = [item for item in job.use("get_recurring_payments") if not item["bill"] and item["often"] == "monthly" and item["name"].lower() not in known][:5]
    if not found:
        return "No new repeating payments found."
    return prepared(job, [("create_bill_reminder", {"name": item["name"][:40], "amount": item["amount"], "due_day": date.fromisoformat(item["next"]).day})
                          for item in found], f"{len(found)} bill{'' if len(found) == 1 else 's'} from payments that repeat")


def save_up(job, today):
    goals = [goal for goal in job.use("get_savings_goals") if goal["monthly"]]
    if not goals:
        return "No savings goal with a date needs money right now."
    text = f"To stay on track, put aside {rupees(sum(goal['monthly'] for goal in goals))} this month for {', '.join(goal['name'] for goal in goals[:3])}" + (" and more." if len(goals) > 3 else ".")
    checks.notify(f"goals:{today:%Y-%m}", text)
    return text


def prepared(job, changes, what):
    """Something already refused isn't suggested again unless its amount changes."""
    waiting = [request for name, args in changes if (request := job.use(name, **args))["state"] == "waiting"]
    if not waiting:
        return "Nothing new to suggest."
    checks.notify(f"ready:{waiting[0]['id']}", f"I prepared {what}. Look at it in Autopilot, and approve it if it's right.")
    return f"Prepared {what}, waiting for your approval."


JOBS = {
    "watch": ("Watch my money", "Warns you before you pass a limit, and about bills due, price rises, unusual payments and a possible shortage.", DAY, watch),
    "weekly": ("Weekly summary", "What you spent last week, and how it compares with the week before.", WEEK, weekly),
    "find_bills": ("Find my bills", "Spots payments that repeat each month and prepares them as bills.", WEEK, find_bills),
    "monthly": ("Month-end report", "What came in, what went out, and where most of it went.", MONTH, monthly),
    "plan": ("Plan my budget", "Prepares a budget from your usual month, with bills included.", MONTH, plan),
    "save_up": ("Savings nudge", "Says how much to put aside this month to reach your goals on time.", MONTH, save_up),
}


def due_since(when, today):
    """The day this round of the job began."""
    return {DAY: today, WEEK: today - timedelta(days=today.weekday()), MONTH: today.replace(day=1)}[when].isoformat()


def rows():
    with get_db() as db:
        db.execute("INSERT OR IGNORE INTO ai_automations (user_id, kind, is_on) VALUES (?, 'watch', 1)", (g.user["id"],))
    return {row["kind"]: row for row in get_db().execute("SELECT * FROM ai_automations WHERE user_id = ?", (g.user["id"],))}


def shown():
    saved, today = rows(), date.today()
    found = []
    for kind, (name, does, when, _) in JOBS.items():
        row = saved.get(kind)
        following = {DAY: today + timedelta(days=1), WEEK: today + timedelta(days=7 - today.weekday()), MONTH: ahead.add_months(today.replace(day=1), 1)}[when]
        found.append({"kind": kind, "name": name, "does": does, "when": when, "on": bool(row and row["is_on"]), "result": row and row["result"],
                      "ran": row and row["ran"], "next": following})
    return found


def switch(kind, on):
    """Switching one on runs it now, so the person can see what it does."""
    with get_db() as db:
        db.execute("INSERT INTO ai_automations (user_id, kind, is_on) VALUES (?, ?, ?) ON CONFLICT DO UPDATE SET is_on = excluded.is_on", (g.user["id"], kind, on))
    return run(kind) if on else None


def run(kind):
    """Do one job now."""
    today = date.today()
    steps.write("autopilot", f"Started: {JOBS[kind][0]}")
    try:
        result = JOBS[kind][3](Job("automation", ""), today)
    except Exception:
        current_app.logger.exception("The %s automation failed", kind)
        result = "This couldn't run. It will try again next time."
        steps.write("autopilot", f"Failed: {JOBS[kind][0]}")
    else:
        steps.write("autopilot", f"Finished: {JOBS[kind][0]}")
    with get_db() as db:
        db.execute("UPDATE ai_automations SET result = ?, ran = ? WHERE user_id = ? AND kind = ?", (result, today.isoformat(), g.user["id"], kind))
    return result


def run_due():
    """Everything this person switched on that hasn't run in its current day, week or month."""
    today = date.today()
    for kind, row in rows().items():
        if kind not in JOBS or not row["is_on"]:
            continue
        with get_db() as db:  # claimed first, so two server processes never do the same job
            mine = db.execute("UPDATE ai_automations SET ran = ? WHERE user_id = ? AND kind = ? AND (ran IS NULL OR ran < ?)",
                              (today.isoformat(), g.user["id"], kind, due_since(JOBS[kind][2], today))).rowcount
        if mine:
            run(kind)


def waiting():
    """Changes that jobs prepared. What someone asked for in a conversation, or in Money AI Team, waits there."""
    found = get_db().execute("SELECT * FROM ai_approvals WHERE user_id = ? AND state = 'waiting' AND task_id IS NULL ORDER BY at DESC", (g.user["id"],)).fetchall()
    return [item for item in map(approvals.shown, found) if item["state"] == "waiting"]
