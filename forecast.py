"""Finds payments that repeat and estimates the balance ahead. Amounts are whole paise."""

from calendar import monthrange
from datetime import date, timedelta

import learning
from textwords import words_in

HORIZON = 30  # days ahead
# name: (shortest gap, longest gap, payments needed, times a year)
CADENCES = {
    "weekly": (6, 8, 4, 52),
    "fortnightly": (13, 15, 3, 26),
    "monthly": (26, 35, 3, 12),
    "quarterly": (85, 97, 3, 4),
    "yearly": (355, 375, 2, 1),
}
MONTHS = set("jan feb mar apr may jun jul aug sep sept oct nov dec january february march april june july august "
             "september october november december".split())


def add_months(day, count, anchor=None):
    """Move by whole months, keeping to the last day when a month is too short."""
    month = day.year * 12 + day.month - 1 + count
    year, month = month // 12, month % 12 + 1
    return date(year, month, min(anchor or day.day, monthrange(year, month)[1]))


def key_for(name):
    """"Netflix Dec 2026" and "netflix" are the same payment."""
    words = words_in(name)
    return " ".join([word for word in words if word not in MONTHS] or words)


def step(day, cadence, anchor):
    days = {"weekly": 7, "fortnightly": 14}.get(cadence)
    if days:
        return day + timedelta(days=days)
    return add_months(day, {"monthly": 1, "quarterly": 3, "yearly": 12}[cadence], anchor)


def find_cadence(days, needed=None):
    gaps = [(later - earlier).days for earlier, later in zip(days, days[1:])]
    if not gaps:
        return None
    for name, (low, high, count, _) in CADENCES.items():
        if len(days) < (needed or count) or not all(low <= gap <= high for gap in gaps):
            continue
        # Something bought every six days or so isn't a weekly payment.
        if name == "weekly" and not 6.7 <= sum(gaps) / len(gaps) <= 7.3:
            continue
        return name
    return None


def find_repeats(rows, today, needed=None):
    """Find active repeating payments. Each row needs "name", "amount" and "date"."""
    groups = {}
    for row in rows:
        if key_for(row["name"]):
            groups.setdefault(key_for(row["name"]), []).append(row)
    found = []
    for key, group in groups.items():
        by_day = {}
        for row in sorted(group, key=lambda row: row["date"]):
            by_day[row["date"]] = by_day.get(row["date"], 0) + row["amount"]
        # The latest year and a bit is enough, and lets an old change of date be forgotten.
        days = [date.fromisoformat(day) for day in by_day][-6:]
        amounts = list(by_day.values())[-6:]
        cadence = find_cadence(days, needed)
        if not cadence:
            continue
        # Amounts that jump around are ordinary shopping, not a repeating payment.
        loosest = 1.25 if cadence in ("weekly", "fortnightly") else 2
        if any(max(a, b) > loosest * min(a, b) for a, b in zip(amounts, amounts[1:])):
            continue
        last = days[-1]
        month_end = add_months(last, 0, 31)
        anchor = max(day.day for day in days) if last == month_end else last.day
        due = step(last, cadence, anchor)
        grace = 3 if cadence == "weekly" else 7 if cadence == "fortnightly" else 15
        if due + timedelta(days=grace) < today:
            continue  # it has probably stopped

        prices = [amount for i, amount in enumerate(amounts) if i == 0 or amount != amounts[i - 1]]
        fixed = len(prices) <= 2
        rise = None
        if len(prices) == 2 and prices[1] > prices[0] and amounts.count(prices[0]) > 1:
            since = days[amounts.index(prices[1])]
            if since in days[-3:]:
                rise = {"by": prices[1] - prices[0], "since": since}
        found.append({
            "key": key, "name": max(group, key=lambda row: row["date"])["name"], "cadence": cadence,
            "amount": amounts[-1] if fixed else round(sum(amounts[-3:]) / len(amounts[-3:]) / 100) * 100,
            "varies": not fixed, "rise": rise, "last": last, "due": due, "anchor": anchor,
        })
    return sorted(found, key=lambda item: item["due"])


def yearly_cost(item):
    return item["amount"] * CADENCES[item["cadence"]][3]


def mark_lookalikes(items):
    """Point out pairs such as "Music" and "Music family" that may be the same thing paid for twice."""
    for item in items:
        words = set(key_for(item["name"]).split())
        item["twin"] = next((other["name"] for other in items if other is not item and words and (
            words <= set(key_for(other["name"]).split()) or words >= set(key_for(other["name"]).split()) != set())), None)


def due_dates(item, today):
    """Every date in the forecast window. The first one may already have passed."""
    day, dates = item["due"], []
    while day <= today + timedelta(days=HORIZON):
        dates.append(day)
        day = step(day, item["cadence"], item["anchor"])
    return dates


def usual_daily(rows, repeats, today):
    """Average everyday spending over up to 60 full days, leaving out bills and repeating payments."""
    keys = {item["key"] for item in repeats}
    past = [row for row in rows if row["date"] < today.isoformat()]
    if not past:
        return 0, 0
    first = max(date.fromisoformat(min(row["date"] for row in past)), today - timedelta(days=60))
    days = (today - first).days
    ordinary = [row for row in past if not row["is_bill"] and key_for(row["name"]) not in keys]
    total = sum(row["amount"] for row in learning.calm(ordinary, first, today))
    # A single big day shouldn't be treated as a habit, so spread it over at least a week.
    return total // max(days, 7) // 100 * 100, days


def project(balance, daily, events):
    """The balance at the end of today and each of the next 30 days."""
    line = [balance]
    for day in range(1, HORIZON + 1):
        line.append(line[-1] - daily + sum(event["amount"] for event in events if event["day"] == day))
    return line
