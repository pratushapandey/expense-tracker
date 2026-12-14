"""Budgets: what is left, what is over, and what a sensible budget could be. Suggestions are never saved from here."""

import re
from datetime import date

import budget
from ai.agents import words
from ai.agents.base import finding
from app import categories, month_summary, rupees


def round_up(paise):
    """To the next ₹500, so a suggestion looks like one."""
    return -(-paise // 50000) * 50000


def usual_month(job):
    """Average spending by category. Bills that are set up but haven't been logged yet count too, so rent isn't forgotten."""
    usual = job.use("get_category_averages")
    rows = {row["category"]: row["amount"] for row in usual["rows"]}
    logged = rows.get("Bills", 0)
    rows["Bills"] = max(logged, sum(bill["amount"] for bill in job.use("get_upcoming_bills")))
    return {"months": usual["months"], "rows": [{"category": n, "amount": a} for n, a in sorted(rows.items(), key=lambda item: -item[1]) if a],
            "total": sum(rows.values()), "unlogged": rows["Bills"] - logged}


def flexible(rows):
    """Rent, power and medicine are hard to cut, so they're left alone."""
    return [row for row in rows if row["category"] not in ("Bills", "Health")]


def monthly_income(job):
    """The average over up to three full months that have income logged, or None."""
    months = [month["income"] for month in job.use("get_monthly_summary", months=4)[:-1] if month["income"]]
    return sum(months) // len(months) if months else None


def ask_income():
    return "How much comes in each month? Tell me, such as: my salary is ₹40,000. I couldn't find a full month of income in your records."


def set_aside(job, besides=""):
    """What dated savings goals already need each month, so the same money isn't promised twice."""
    return sum(goal["monthly"] or 0 for goal in job.use("get_savings_goals") if goal["name"].lower() != besides.lower())


def feasible(income, stated, usual, want, goals=0):
    """Can this much be saved from that income? Works from the salary they typed, even when nothing is logged."""
    source = f"With {rupees(income)} coming in each month" if stated else f"You've logged about {rupees(income)} of income a month. With that"
    left = income - want
    if want >= income:
        return [finding("estimate", f"No. Saving {rupees(want)} a month is {'all of' if want == income else 'more than'} the {rupees(income)} that comes in.")]
    if not usual["months"] and not usual.get("said"):
        text = f"{source}, saving {rupees(want)} leaves {rupees(left)} for everything else."
        if usual["total"]:
            text += f" Your bills are {rupees(usual['total'])} a month, so " + (f"{rupees(left - usual['total'])} would remain after them." if left >= usual["total"] else "that isn't enough to cover them.")
        return [finding("estimate", text), finding("note", "You haven't logged a full month of expenses yet, so I can't compare that with what you usually spend.")]
    spare = left - usual["total"] - goals
    table = {"head": ["Each month", "Amount"], "rows": [["Comes in", rupees(income)], ["Usual spending, with bills", rupees(usual["total"])], ["Saving", rupees(want)], *([["Your other goals", rupees(goals)]] if goals else []),
                                                          ["Left over" if spare >= 0 else "Short by", rupees(abs(spare))]]}
    return [finding("estimate", ((f"Yes, it looks possible. {source}, saving {rupees(want)} and spending as usual still leaves {rupees(spare)}" + (" after your other goals." if goals else ".")) if spare >= 0 else
                                 (f"Not with your usual spending. {source}, saving {rupees(want)} leaves you {rupees(-spare)} short" + (", with your other goals counted." if goals else "."))), table)]


def is_saving(question):
    """"Can I save ₹50,000 if my salary is 1 lakh?" needs sums, not a list of what's logged."""
    question = words.plain(question)
    return bool(re.search(r"\b(?:save|saving)\b", question, re.I)) and bool(words.income(question)[0] or words.amount(question)) and not re.search(r"\b(?:did|have|saved)\b", question, re.I)


def can_save(job):
    stated, rest = words.income(job.question)
    income, want = stated or monthly_income(job), words.amount(rest)
    if not income:
        return [finding("note", ask_income())]
    usual = usual_month(job)
    if not want and (share := words.percent(rest)):
        want = income * share // 100
    if not want:
        goals = set_aside(job)
        spare = income - usual["total"] - goals
        if not usual["months"]:
            return [finding("estimate", f"With {rupees(income)} coming in, a common starting point is a fifth of it: {rupees(income // 5)} a month."),
                    finding("note", "Log a full month of expenses, and I can work it out from what you really spend.")]
        return [finding("estimate", (f"Your usual month costs {rupees(usual['total'])} with bills, so up to about {rupees(spare)} a month could be saved" + (f", on top of {rupees(goals)} for your goals." if goals else ".")) if spare > 0 else
                        f"Your usual month costs {rupees(usual['total'])} with bills, and {rupees(income)} comes in. Nothing is left to save yet.")]
    found = feasible(income, bool(stated), usual, want, set_aside(job))
    if not words.MONTHLY.search(rest):
        found.append(finding("note", "I took that as an amount each month."))
    if want < income:
        goal = f"I want to save {rupees(want)} a month" + (f", my salary is {rupees(income)}" if stated else "")
        found.append(finding("suggestion", "Money AI Team can turn this into a plan.", goal=goal))
    return found


def run(job):
    if is_saving(job.question):
        return can_save(job)
    ask, found = job.question.lower(), []
    status = job.use("get_budget_status")
    price = words.amount(ask)
    if re.search(r"\b(?:afford|buy)\b", ask):
        if status["left"] is None:
            return [finding("note", "Set a monthly budget first, and I can check a price against it.")]
        if not price:
            return [finding("note", "Tell me the price, such as: can I afford ₹2,000?")]
        return [finding("estimate", budget.check(month_summary(), price, rupees)[1])]
    if status["budget"]:
        over = status["left"] < 0
        found.append(finding("record", f"Your budget this month is {rupees(status['budget'])} and you've spent {rupees(status['spent'])}. " + (
            f"With {rupees(status['unpaid_bills'])} of unpaid bills set aside, " if status["unpaid_bills"] else "") + (
            f"you're {rupees(-status['left'])} over." if over else f"{rupees(status['left'])} is left.")))
    else:
        found.append(finding("note", "You haven't set a monthly budget yet."))
    named = words.category(ask, categories())
    if named and not any(row["category"] == named for row in status["limits"]):
        found.append(finding("note", f"{named} has no limit of its own. To add one, say: limit {named} to ₹5,000."))
    for row in status["limits"]:
        if row["category"] == named and row["spent"] * 5 < row["limit"] * 4:
            found.append(finding("record", f"{named} has used {rupees(row['spent'])} of its {rupees(row['limit'])} limit."))
        if row["spent"] > row["limit"]:
            found.append(finding("record", f"{row['category']} is {rupees(row['spent'] - row['limit'])} over its {rupees(row['limit'])} limit."))
        elif row["spent"] * 5 >= row["limit"] * 4:
            found.append(finding("record", f"{row['category']} has used {rupees(row['spent'])} of its {rupees(row['limit'])} limit."))
    if re.search(r"\bgoals?\b", ask):
        goals = job.use("get_savings_goals")
        found += [finding("record", f"{goal['name']}: {rupees(goal['saved'])} saved of {rupees(goal['target'])} ({goal['percent']}%)." + (
            f" Put aside {rupees(goal['monthly'])} a month to make it." if goal["monthly"] else "")) for goal in goals] or [finding("note", "You haven't set up a savings goal yet.")]
    if re.search(r"suggest|recommend|plan|should|cut|reduce|save|lower|less|ideal|better|improve|over ?spen|create|make", ask):
        found += suggest(job)
    return found


def suggest(job):
    usual = usual_month(job)
    if not usual["months"]:
        return [finding("note", "I need at least one full month of expenses before I can suggest a budget.")]
    total, found = usual["total"], []
    room = flexible(usual["rows"])
    over = f"your average over {usual['months']} full month{'' if usual['months'] == 1 else 's'}"
    if room:
        found.append(finding("suggestion", f"Trimming a tenth from these would free about {rupees(sum(r['amount'] for r in room[:3]) // 1000 * 100)} a month, going by {over}:", {
            "head": ["Category", "Usual month", "A tenth less"], "rows": [[r["category"], rupees(r["amount"]), rupees(r["amount"] * 9 // 1000 * 100)] for r in room[:3]]}))
    found.append(finding("suggestion", f"A budget of {rupees(round_up(total))} would cover what you usually spend, bills included ({rupees(total)} a month, {over}). To use one, say: set my budget to {rupees(round_up(total))}."))
    return found
