"""Early warnings: the day a limit would be passed if spending carries on as it has. Ordinary sums, no model."""

from datetime import date, timedelta

import budget
from app import rupees, short_date


def day_passed(left, rate, today, last):
    """The day the money left runs out at this rate, or None if that's after the month ends."""
    if left < 0 or rate <= 0:
        return None
    day = today + timedelta(days=left // rate + 1)
    return day if day <= last else None


def passing_soon(job, today):
    """[{"key", "text"}] for what will be passed, or None when there's too little to go on. Anything already passed isn't repeated here."""
    status, (first, last) = job.use("get_budget_status"), budget.month_bounds(today)
    rows = {row["category"]: row for row in job.use("get_month_end_prediction")}
    if not rows or not (status["limits"] or status["budget"]):
        return None
    ahead, found = (last - today).days, []
    if ahead < 1:
        return []
    rate = lambda row: (row["total"] - row["spent"]) / ahead  # what's usual for a day, bills left out
    for limit in status["limits"]:
        row = rows.get(limit["category"])
        if row and (day := day_passed(limit["limit"] - limit["spent"], rate(row), today, last)):
            found.append({"key": f"{first:%Y-%m}:{limit['category']}", "text": f"At this pace, you'll pass your {limit['category']} limit around {short_date(day)}. {rupees(limit['limit'] - limit['spent'])} of it is left."})
    if status["left"] is not None and (day := day_passed(status["left"], sum(map(rate, rows.values())), today, last)):
        found.append({"key": f"{first:%Y-%m}:budget", "text": f"At this pace, your monthly budget runs out around {short_date(day)}. {rupees(status['left'])} is left after unpaid bills."})
    return found
