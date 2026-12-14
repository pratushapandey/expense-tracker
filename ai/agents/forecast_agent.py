"""Forecasts. Every number comes from Cashlume's own forecast code, never from a language model."""

import calendar
from datetime import date

from ai.agents.base import finding
from ai.agents.budget_agent import usual_month
from app import rupees, short_date


def run(job):
    today, found = date.today(), []
    ahead = job.use("get_forecast")
    if ahead["days_seen"]:
        found.append(finding("estimate", f"Your everyday spending is about {rupees(ahead['daily'])} a day, from your last {ahead['days_seen']} days."))
    if ahead["balance"] is None:
        found.append(finding("note", "Add your balance on the 30-day forecast page and I can also tell you if you might run short."))
    else:
        found.append(finding("prediction", f"You have {rupees(ahead['balance'])} now. In 30 days you could have about {rupees(ahead['end'])}. "
                                           f"The lowest point looks like {rupees(ahead['low']['amount'])} on {short_date(ahead['low']['date'])}."))
        if ahead["short"]:
            found.append(finding("prediction", f"You could run short around {short_date(ahead['short'])}."))
    rows = job.use("get_month_end_prediction")
    if rows and (today.day >= 3 or ahead["days_seen"]):
        last = calendar.monthrange(today.year, today.month)[1]
        found.append(finding("prediction", f"By {last} {today:%b}, spending could reach about {rupees(sum(r['total'] for r in rows))}, not counting bills still to pay. You've spent {rupees(sum(r['spent'] for r in rows))} so far.", {
            "head": ["Category", "Spent so far", "Could reach"], "rows": [[r["category"], rupees(r["spent"]), rupees(r["total"])] for r in rows[:8]]}))
    usual = usual_month(job)
    if usual["months"] and "next month" in job.question.lower():
        found.insert(0, finding("prediction", f"Next month could cost about {rupees(usual['total'] // 100 * 100)}, going by your last {usual['months']} full month{'' if usual['months'] == 1 else 's'} and your bills."))
    if not found or not (rows or usual["months"] or ahead["balance"] is not None):
        return [finding("note", "There isn't enough logged yet for a forecast. Add a week or two of expenses first.")]
    return found + [finding("note", "Predictions assume you carry on as you have been, so treat them as a guide.")]
