"""Tools that change something. None runs until the person approves it. They save through the same functions as the forms."""

from datetime import date
from typing import Annotated, Literal

from flask import g
from pydantic import Field, field_validator

from ai.security.guard import holds_secret
from ai.security.policy import MEDIUM
from ai.tools.registry import Args, ToolError, tool
from app import (MAX_AMOUNT, app, categories, category_limits, goals_so_far, move_goal_due, rupees, save_bill, save_category_limit, save_expense, save_goal,
                 save_monthly_budget, short_date)
from database.db import get_db
from reminder_pages import remind_about_bills

Amount = Annotated[int, Field(gt=0, le=MAX_AMOUNT, strict=True)]  # paise
Name = Annotated[str, Field(min_length=1, max_length=40)]


def known_category(name):
    if name not in categories():
        raise ValueError("that category doesn't exist")
    return name


class Bill(Args):
    name: Name
    amount: Amount
    due_day: Annotated[int, Field(ge=1, le=31)]


@tool(Bill, MEDIUM, lambda a: f"Add a monthly bill: {a['name']}, {rupees(a['amount'])}, due on day {a['due_day']} of each month")
def create_bill_reminder(args):
    if get_db().execute("SELECT 1 FROM bills WHERE user_id = ? AND lower(name) = lower(?)", (g.user["id"], args.name)).fetchone():
        raise ToolError(f"You already have a bill called {args.name}, so nothing was added.")
    save_bill(args.name, args.amount, args.due_day)
    return f"{args.name} was added to your bills."


@tool(Args, MEDIUM, lambda a: "Turn on email reminders for bills that are due soon")
def turn_on_bill_reminders(args):
    if not app.config["SMTP_HOST"]:
        raise ToolError("Email isn't set up on this site, so reminders can't be sent. Your bills still show on the Bills page.")
    remind_about_bills()
    return "Bill reminders are on. Change them on your Account page."


class Monthly(Args):
    amount: Amount


@tool(Monthly, MEDIUM, lambda a: f"Set your monthly budget to {rupees(a['amount'])}" + (
    f" (now {rupees(g.user['monthly_budget'])})" if g.user["monthly_budget"] else ""))
def update_budget(args):
    save_monthly_budget(args.amount)
    return f"Your monthly budget is now {rupees(args.amount)}."


class Limit(Args):
    category: str
    amount: Amount
    _known = field_validator("category")(known_category)


@tool(Limit, MEDIUM, lambda a: f"Set the {a['category']} limit to {rupees(a['amount'])} a month" + (
    f" (now {rupees(category_limits()[a['category']])})" if a["category"] in category_limits() else ""))
def set_category_limit(args):
    save_category_limit(args.category, args.amount)
    return f"The {args.category} limit is now {rupees(args.amount)} a month."


class Goal(Args):
    name: Name
    target: Amount
    due: date | None = None

    @field_validator("due")
    @classmethod
    def ahead(cls, due):
        if due and due <= date.today():
            raise ValueError("choose a date in the future")
        return due


@tool(Goal, MEDIUM, lambda a: f"Create a savings goal: {a['name']}, {rupees(a['target'])}" + (f", by {short_date(a['due'])}" if a["due"] else ""))
def create_savings_goal(args):
    if args.name.lower() in [goal["name"].lower() for goal in goals_so_far()]:
        raise ToolError(f"You already have a goal called {args.name}, so nothing was added.")
    save_goal(args.name, args.target, args.due)
    return f"{args.name} is set up in Savings goals."


class GoalDate(Args):
    name: Name
    due: date
    _ahead = field_validator("due")(lambda due: Goal.ahead(due))


def goal_date(name):
    due = next((goal["due"] for goal in goals_so_far() if goal["name"].lower() == name.lower()), None)
    return f" (now {short_date(due)})" if due else ""


@tool(GoalDate, MEDIUM, lambda a: f"Move the date of your {a['name']} goal to {short_date(a['due'])}" + goal_date(a["name"]))
def move_goal_date(args):
    if not move_goal_due(args.name, args.due):
        raise ToolError(f"You don't have a goal called {args.name}, so nothing was changed.")
    return f"{args.name} is now due by {short_date(args.due)}."


class Expense(Args):
    amount: Amount
    category: str
    note: Annotated[str, Field(max_length=80)] = ""
    day: date
    _known = field_validator("category")(known_category)

    @field_validator("day")
    @classmethod
    def past(cls, day):
        if day > date.today():
            raise ValueError("the date can't be in the future")
        return day


@tool(Expense, MEDIUM, lambda a: f"Log an expense: {rupees(a['amount'])} in {a['category']}" + (f", {a['note']}" if a["note"] else "") + f", on {short_date(a['day'])}")
def add_expense(args):
    """Records what was already spent. It doesn't move any money."""
    repeat = save_expense({"amount": args.amount, "category": args.category, "date": args.day.isoformat(), "note": args.note, "tags": ""})
    return f"{rupees(args.amount)} was added to {args.category}." + (" You already had one exactly like it, so check All transactions." if repeat else "")


class Notice(Args):
    text: Annotated[str, Field(min_length=1, max_length=120)]
    day: date

    @field_validator("text")
    @classmethod
    def no_secrets(cls, text):
        if holds_secret(text):
            raise ValueError("leave passwords, PINs and OTPs out of reminders")
        return text

    @field_validator("day")
    @classmethod
    def not_past(cls, day):
        if day < date.today():
            raise ValueError("choose today or a later date")
        return day


@tool(Notice, MEDIUM, lambda a: f"Remind you on {short_date(a['day'])}: {a['text']}")
def create_user_notification(args):
    from ai.services.checks import notify
    notify(f"note:{args.day}:{args.text.lower()}", args.text, args.day)
    return f"I'll show this on the assistant page on {short_date(args.day)}."


class AutopilotJob(Args):
    kind: Literal["watch", "weekly", "find_bills", "monthly", "plan", "save_up"]


def job_name(kind):
    from ai.services import automations
    return automations.JOBS[kind][0]


@tool(AutopilotJob, MEDIUM, lambda a: f"Turn on {job_name(a['kind'])} in Autopilot")
def switch_on_autopilot(args):
    from ai.services import automations
    automations.switch(args.kind, True)
    return f"{job_name(args.kind)} is on. You can turn it off in Autopilot."


class TaxTag(Args):
    payment: Annotated[int, Field(gt=0, strict=True)]
    tag: Literal["80c", "80d", "hra", "donation"]
    name: Annotated[str, Field(min_length=1, max_length=80)]
    amount: Amount
    day: date


@tool(TaxTag, MEDIUM, lambda a: f"Add the tax tag #{a['tag']} to {a['name']}, {rupees(a['amount'])}, {short_date(a['day'])}")
def add_tax_tag(args):
    """Only the payment that was shown: if it was edited or deleted since, nothing happens."""
    with get_db() as db:
        row = db.execute("SELECT tags FROM expenses WHERE id = ? AND user_id = ? AND amount = ? AND date = ?", (args.payment, g.user["id"], args.amount, args.day.isoformat())).fetchone()
        if not row:
            raise ToolError("That payment has changed or is gone, so nothing was tagged.")
        if args.tag not in (tags := row["tags"].split()):
            if len(tags) >= 8:
                raise ToolError("That payment already has eight tags, so this one wasn't added.")
            db.execute("UPDATE expenses SET tags = ? WHERE id = ? AND user_id = ?", (" ".join([*tags, args.tag]), args.payment, g.user["id"]))
    return f"{args.name} is now tagged #{args.tag}."
