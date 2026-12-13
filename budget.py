"""Works out what is safe to spend. All amounts are in paise."""

from calendar import monthrange
from dataclasses import dataclass
from datetime import date


@dataclass
class Summary:
    left: int          # left this month after everything spent and every unpaid bill
    today: int         # still safe to spend today; negative once today's share is used up
    daily: int         # today's full share, before anything was spent today
    days_after: int    # days left in the month after today
    unpaid: int        # bills still to pay this month


def per_day(amount, days):
    """Share an amount across days, rounded down to whole rupees."""
    return amount // days // 100 * 100


def month_bounds(day):
    return day.replace(day=1), day.replace(day=monthrange(day.year, day.month)[1])


def summarise(db, user, today):
    """Return a Summary, or None if the person has not set a monthly budget."""
    if user["monthly_budget"] is None:
        return None
    first, last = month_bounds(today)

    # Bills are set aside from day one, so paying one does not use up today's share.
    spent = db.execute(
        """SELECT COALESCE(SUM(amount), 0) AS total,
                  COALESCE(SUM(CASE WHEN date = :today AND NOT is_bill THEN amount END), 0) AS today
           FROM expenses WHERE user_id = :user AND date BETWEEN :first AND :last""",
        {"user": user["id"], "today": today.isoformat(), "first": first.isoformat(), "last": last.isoformat()},
    ).fetchone()
    unpaid = sum(b["amount"] for b in bills_this_month(db, user["id"], today) if not b["paid"])

    left = user["monthly_budget"] - spent["total"] - unpaid
    days_after = (last - today).days
    daily = per_day(max(0, left + spent["today"]), days_after + 1)
    return Summary(left, min(daily - spent["today"], left), daily, days_after, unpaid)


def bills_this_month(db, user_id, today):
    first, last = month_bounds(today)
    rows = db.execute(
        """SELECT bills.*, EXISTS (
               SELECT 1 FROM expenses WHERE bill_id = bills.id AND date BETWEEN ? AND ?
           ) AS paid
           FROM bills WHERE user_id = ? ORDER BY paid, due_day""",
        (first.isoformat(), last.isoformat(), user_id),
    ).fetchall()
    bills = []
    for row in rows:
        due = date(today.year, today.month, min(row["due_day"], last.day))
        bills.append({**dict(row), "due": due, "days": (due - today).days})
    return bills


def check(summary, amount, rupees):
    """Answer "can I afford this?" as a (level, message) pair."""
    if amount > summary.left:
        if summary.left <= 0:
            return "no", "Not this month. Your budget is already used up."
        return "no", f"Not this month. It's {rupees(amount - summary.left)} more than you have left."
    if amount <= summary.today:
        return "yes", f"Yes. You'd still have {rupees(summary.today - amount)} to spend today."
    if summary.days_after == 0:
        return "yes", f"Yes. It's the last day of the month, and you'd finish {rupees(summary.left - amount)} under budget."
    later = per_day(summary.left - amount, summary.days_after)
    return "careful", f"You can, but it's more than today's share. You'd have {rupees(later)} a day for the rest of the month."
