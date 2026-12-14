"""Health score, unusual spending, predictions and loan maths. Amounts are whole paise."""

from datetime import date, timedelta
from statistics import median

import learning


def share(value, best, worst):
    """1 at `best` or beyond, 0 at `worst` or beyond, and a straight line between."""
    return max(0.0, min(1.0, (value - worst) / (best - worst)))


def health(facts, rupees):
    """Score what is known out of 100. Checks without any data are left out, not marked down."""
    checks = []

    def add(name, out_of, part, why, tip):
        checks.append({"name": name, "points": round(out_of * part), "out_of": out_of, "why": why,
                       "tip": tip if part < 1 else None})

    earned, spent = facts["earned"], facts["spent"]
    if earned:
        rate = (earned - spent) * 100 // earned
        add("Saving", 30, share(rate, 20, 0), f"You keep {rate}% of your income" if rate >= 0 else "You spend more than you earn",
            f"Keeping 20% means spending {rupees(max(0, spent - earned * 8 // 10))} less a month")
    if spent and facts["reserve"] is not None:
        months = facts["reserve"] / spent
        add("Safety net", 25, share(months, 3, 0), f"Your savings cover {months:.1f} months of spending",
            f"{rupees(max(0, spent * 3 - facts['reserve']))} more would cover three months")
    if facts["budget"]:
        pace = facts["used"] / max(1, facts["budget"] * facts["elapsed"])
        add("Budget", 20, share(pace, 1, 1.5), "Your spending is within this month's pace" if pace <= 1
            else f"You're {round(pace * 100 - 100)}% ahead of this month's pace", "Slow down for a few days to get back on track")
    if earned and facts["debts_known"]:
        load = facts["emi"] * 100 // earned
        add("Debt", 15, share(load, 10, 50), f"Monthly repayments take {load}% of your income",
            "Paying a little extra on the costliest loan brings this down")
    if facts["bills"]:
        late = facts["overdue"]
        add("Bills", 10, share(late, 0, 2), "No bills are overdue" if not late else f"{late} bill{'' if late == 1 else 's'} overdue",
            "Mark bills as paid once you've paid them")
    if len(checks) < 2:
        return {"score": None, "checks": checks}
    score = round(sum(c["points"] for c in checks) * 100 / sum(c["out_of"] for c in checks))
    return {"score": score, "checks": checks,
            "label": "Strong" if score >= 80 else "Steady" if score >= 60 else "Needs care" if score >= 40 else "At risk"}


def everyday(rows, skip):
    """Spending that isn't a bill or a repeating payment."""
    return [row for row in rows if not row["is_bill"] and row["key"] not in skip]


def unusual(rows, today):
    """Recent expenses at least three times what is typical for their category, or far outside how much it usually varies."""
    recent, since = (today - timedelta(days=30)).isoformat(), (today - timedelta(days=210)).isoformat()
    found = []
    for row in rows:
        if row["date"] < recent:
            continue
        before = [r["amount"] for r in rows if r["category"] == row["category"] and since <= r["date"] < row["date"]]
        if len(before) < 5:
            continue
        typical = int(median(before))
        far = row["amount"] >= 3 * typical or row["amount"] >= 1.5 * typical and learning.odd_amount(row["amount"], before)
        if far and row["amount"] - typical >= 50000:
            found.append({**row, "typical": typical, "times": round(row["amount"] / typical)})
    return sorted(found, key=lambda row: row["amount"], reverse=True)[:5]


def predict_categories(rows, month_rows, today, last, way=None):
    """Month-end spending by category: what is spent so far plus what's usual for the days left. "way" is how learning.best_way says to expect it."""
    past = [row for row in rows if row["date"] < today.isoformat()]
    if not past:
        return []
    first = max(date.fromisoformat(min(row["date"] for row in past)), today - timedelta(days=60))
    days, found = max(7, (today - first).days), {}
    for row in month_rows:
        found.setdefault(row["category"], [0, 0])[0] += row["amount"]
    usual_rows = learning.calm(past, first, today)  # one huge day has been spent, but isn't expected again
    for row in usual_rows:
        found.setdefault(row["category"], [0, 0])[1] += row["amount"]
    way = way or learning.best_way(rows, today)["way"]

    def rest(name, usual):
        if way == "average":
            return usual * (last - today).days // days
        return int(learning.expected([row for row in usual_rows if row["category"] == name], first, today, last, way))
    result = [{"category": name, "spent": spent, "total": (spent + rest(name, usual)) // 100 * 100} for name, (spent, usual) in found.items()]
    return sorted(result, key=lambda item: item["total"], reverse=True)


def challenge_days(challenge, rows, today):
    """Each day of a no-spend challenge as "clean", "slip", "today" or "ahead"."""
    start = date.fromisoformat(challenge["start"])
    spent = {row["date"] for row in rows if not challenge["category"] or row["category"] == challenge["category"]}
    days = []
    for n in range(challenge["days"]):
        day = start + timedelta(days=n)
        days.append({"date": day, "state": "ahead" if day > today else "slip" if day.isoformat() in spent
                     else "today" if day == today else "clean"})
    return days


def payoff(balance, rate, emi):
    """Months to clear a loan and the interest paid, or None if the payment never clears it. Rate is in hundredths of a percent."""
    months = interest = 0
    while balance > 0:
        charge = round(balance * rate / 120000)
        if emi <= charge or months >= 600:
            return None
        balance += charge - emi
        interest += charge
        months += 1
    return {"months": months, "interest": interest}
