"""Small machine learning models, in plain Python. Each one learns only from the signed-in person's own records.

  Names       which category a name belongs to: naive Bayes on groups of three letters, so it copes with typing mistakes and new branches
  best_way    how to expect the days ahead: three ways compete on the person's own past, and a new way must beat the plain average to be used
  ceiling     how much one day may count for, so a hospital bill or a new phone isn't expected every month
  odd_amount  whether an amount is out of the ordinary: distance from the middle of past amounts, on a log scale

They're trained on the spot from the records, so there's no model file to store, share or go stale. `flask ml-report` measures them.
"""

import math
from collections import Counter, defaultdict
from datetime import date, timedelta
from statistics import median

from textwords import words_in


# ---- Categories ----

SURE = 0.8  # below this it stays quiet. Measured by `flask ml-report`: a wrong guess is worse than none
KNOWN = 0.5  # this share of a name's letter groups must have been seen before, or it's a stranger's name and any answer is a fluke


def grams(name):
    """"uber" gives ^ub, ube, ber, er$. The marks show where a word starts and ends."""
    return [word[i:i + 3] for word in (f"^{w}$" for w in words_in(name)) for i in range(max(1, len(word) - 2))]


class Names:
    """Naive Bayes. Learns one name at a time and can unlearn it, so changing a category is cheap."""

    def __init__(self):
        self.grams, self.names, self.vocabulary = defaultdict(Counter), Counter(), Counter()

    def learn(self, name, category, times=1):
        self.names[category] += times
        for gram in set(grams(name)):
            self.grams[category][gram] += times
            self.vocabulary[gram] += times

    def chances(self, name, allowed):
        """{category: chance}, adding up to 1. Empty when too little of the name is familiar."""
        found = set(grams(name))
        seen = {gram for gram in found if self.vocabulary[gram] > 0}
        options = [category for category in allowed if self.names[category] > 0]
        if not options or len(seen) < 2 or len(seen) < KNOWN * len(found):
            return {}
        everything, size = sum(self.names[c] for c in options), sum(count > 0 for count in self.vocabulary.values())
        score = {}
        for category in options:
            counts, total = self.grams[category], sum(self.grams[category].values())
            score[category] = math.log(self.names[category] / everything) + sum(math.log((counts[gram] + 0.1) / (total + 0.1 * size)) for gram in seen)
        top = max(score.values())
        # Letter groups in one word aren't independent, which makes naive Bayes far too sure of itself. Halving the scores corrects for that.
        weight = {category: math.exp((value - top) / 2) for category, value in score.items()}
        return {category: value / sum(weight.values()) for category, value in weight.items()}

    def guess(self, name, allowed):
        chances = self.chances(name, allowed)
        best = max(chances, key=chances.get, default=None)
        return best if best and chances[best] >= SURE else None


# ---- The days ahead ----

# Days learned from, days expected at once, days needed first, and how far a new way must beat the average. Five days at once, not
# seven: over a whole week, busy weekends and quiet weekdays cancel out, and the test couldn't tell that they differ.
WINDOW, AHEAD, LEAST, BETTER = 60, 5, 28, 0.95


def average(days, start):
    """The plain average: every day the same."""
    usual = sum(days) / max(1, len(days))
    return lambda day: usual


def weekday(days, start):
    """Each day of the week has its own usual. Few examples pull it towards the overall average."""
    usual, sums = sum(days) / max(1, len(days)), defaultdict(list)
    for n, amount in enumerate(days):
        sums[(start + timedelta(days=n)).weekday()].append(amount)
    return lambda day: (sum(sums[day.weekday()]) + 3 * usual) / (len(sums[day.weekday()]) + 3)


def recent(days, start):
    """Newer days count for more: a day two weeks ago counts half as much as yesterday."""
    weights = [0.5 ** ((len(days) - 1 - n) / 14) for n in range(len(days))]
    usual = sum(a * w for a, w in zip(days, weights)) / max(sum(weights), 1e-9)
    return lambda day: usual


WAYS = {"average": average, "weekday": weekday, "recent": recent}


def daily(rows, start, end):
    """Total for every day from start up to, but not including, end."""
    days = [0] * max(0, (end - start).days)
    for row in rows:
        if 0 <= (n := (date.fromisoformat(row["date"]) - start).days) < len(days):
            days[n] += row["amount"]
    return days


def ceiling(days):
    """The most one day may count for when expecting the days ahead, or None to leave them alone. One hospital bill isn't a habit.

    It's the middle of the days with spending plus five times their usual distance from it (the MAD). Two things keep real habits whole:
    days without spending are left out, or the middle of an occasional spender would be zero, and only one day in twenty can be cut,
    so a big weekly shop among small teas still counts in full.
    """
    spent = sorted(amount for amount in days if amount > 0)
    if len(spent) < 5:
        return None
    middle, rare = median(spent), max(1, len(days) // 20)
    far = middle + 5 * median(abs(amount - middle) for amount in spent)
    return int(max(far, 2 * middle, spent[-1 - rare]))  # twice the middle, for someone who always spends the same


def steady(days):
    most = ceiling(days)
    return days if most is None else [min(amount, most) for amount in days]


def calm(rows, start, end):
    """The same rows from start up to end, with one-off big days cut to the ceiling. The largest payment of the day is cut first."""
    rows = [dict(row) for row in rows if start.isoformat() <= row["date"] < end.isoformat()]
    days = daily(rows, start, end)
    most = ceiling(days)
    if most is None:
        return rows
    over = {(start + timedelta(days=n)).isoformat(): amount - most for n, amount in enumerate(days) if amount > most}
    for row in sorted(rows, key=lambda row: -row["amount"]):
        if cut := min(over.get(row["date"], 0), row["amount"]):
            row["amount"] -= cut
            over[row["date"]] -= cut
    return rows


def best_way(rows, today):
    """Try each way on the past: hide five days, predict them from the days before, and compare. Returns the winner and how far off it was.

    {"way", "tests", "off": {way: average miss in paise}, "usual": average spending in paise}, both for five days. tests is 0 when there's too little to go on.
    """
    past = [row for row in rows if row["date"] < today.isoformat()]
    nothing = {"way": "average", "tests": 0, "off": {}, "usual": 0}
    if not past:
        return nothing
    start = max(date.fromisoformat(min(row["date"] for row in past)), today - timedelta(days=180))
    days = daily(past, start, today)
    misses, spent = defaultdict(list), []
    for cut in range(len(days) - AHEAD, LEAST - 1, -AHEAD):  # each hidden stretch is used once
        begin = max(0, cut - WINDOW)
        actual = sum(days[cut:cut + AHEAD])
        spent.append(actual)
        for name, way in WAYS.items():
            expect = way(steady(days[begin:cut]), start + timedelta(days=begin))
            misses[name].append(abs(sum(expect(start + timedelta(days=cut + n)) for n in range(AHEAD)) - actual))
    if len(spent) < 4:
        return nothing
    off = {name: round(sum(values) / len(values)) for name, values in misses.items()}
    best = min(off, key=off.get)
    return {"way": best if off[best] < BETTER * off["average"] else "average", "tests": len(spent), "off": off, "usual": round(sum(spent) / len(spent))}


def expected(rows, start, today, last, way):
    """What these rows suggest for the days after today, up to the last one."""
    expect = WAYS[way](daily(rows, start, today), start)
    return sum(expect(today + timedelta(days=n)) for n in range(1, (last - today).days + 1))


# ---- Out of the ordinary ----

def odd_amount(amount, before):
    """True if this is far above how these amounts usually vary. Someone who always pays about the same is told sooner than someone who doesn't."""
    if len(before) < 8:
        return False
    logs = [math.log(max(1, value)) for value in before]
    middle = median(logs)
    spread = max(1.4826 * median(abs(value - middle) for value in logs), 0.15)  # a floor, or two identical payments make everything look odd
    return (math.log(max(1, amount)) - middle) / spread >= 3.5
