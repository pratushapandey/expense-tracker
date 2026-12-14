"""Personal finance: what came in, what went out, and where."""

import re
from datetime import date, timedelta

from ai.agents import words
from ai.agents.base import finding
from app import rupees, short_date


def run(job):
    ask, today, found = job.question.lower(), date.today(), []
    if re.search(r"net worth|what (?:do )?i (?:own|owe)|\b(?:loan|debt|emi)s?\b", ask):
        worth = job.use("get_net_worth")
        found.append(finding("record", f"Your net worth is {rupees(worth['total'])}: you own {rupees(worth['own'])} and owe {rupees(worth['owe'])}.")
                     if worth["own"] or worth["owe"] else finding("note", "You haven't added anything you own or owe yet. Add it on the Net worth page."))
        found += [finding("estimate", f"{loan['name']}: {rupees(loan['owed'])} owed, clear in about {loan['months_left']} months at your current payment.")
                  for loan in worth["loans"] if loan["months_left"]]
    if re.search(r"\b(?:balance|accounts?|cards?)\b", ask):
        accounts = job.use("get_accounts")
        found.append(finding("record", "Your accounts and cards, from the balances you typed and what you've logged since:", {
            "head": ["Account", "Amount"], "rows": [[a["name"], rupees(a["amount"]) + (" owed" if a["card"] else "")] for a in accounts["rows"]]})
            if accounts["rows"] else finding("record", f"Your balance is about {rupees(accounts['balance'])}, from the one you typed and what you've logged since.")
            if accounts["balance"] is not None else finding("note", "You haven't added any accounts yet. Add one on the Accounts page."))
    if re.search(r"subscription|recurring|repeat", ask):
        items = sorted(job.use("get_recurring_payments"), key=lambda item: -item["yearly"])
        found.append(finding("estimate", f"I found {len(items)} repeating payment{'' if len(items) == 1 else 's'}, about {rupees(sum(i['yearly'] for i in items))} a year in all.", {
            "head": ["Payment", "Amount", "How often", "A year"], "rows": [[i["name"], rupees(i["amount"]), i["often"], rupees(i["yearly"])] for i in items[:10]]})
            if items else finding("note", "I couldn't find any repeating payments yet."))
    if re.search(r"unusual|odd|strange|anomal|suspicious", ask):
        rows = job.use("get_unusual_spending")
        found.append(finding("estimate", "These were at least three times what you usually spend in their category:", {
            "head": ["Date", "What", "Amount", "Usual"], "rows": [[short_date(r["date"]), r["name"], rupees(r["amount"]), rupees(r["typical"])] for r in rows]})
            if rows else finding("note", "Nothing stands out as unusual in the last 30 days."))
    if re.search(r"health|score|habits", ask):
        health = job.use("get_health_score")
        if health["score"] is None:
            found.append(finding("note", "There isn't enough logged yet for a health score."))
        else:
            found.append(finding("estimate", f"Your money health score is {health['score']} out of 100: {health['label']}."))
            found += [finding("suggestion", f"{check['name']}: {check['why']}. {check['tip']}.") for check in health["checks"] if check["tip"]][:3]
    if re.search(r"\b(?:income|earn\w*|salary|received)\b", ask):
        start, end, label = words.period(ask, today)
        income = job.use("get_user_income", start=start, end=end)
        found.append(finding("record", f"You logged {rupees(income['total'])} of income {label}.", income["count"] > 1 and {
            "head": ["Source", "Amount"], "rows": [[row["source"], rupees(row["amount"])] for row in income["by_source"]]} or None))
    if not found or re.search(r"\b(?:spen[dt]|spending|expenses?)\b", ask):
        found += spending(job, ask, today)
    return found


# Words that don't name a thing someone paid for.
FILLER = set("""a an the my all each every any of in on for to and is are was were this last next past first day days week weeks weekend weekends month months year years today
yesterday so far now total average overall money spend spent spending expense expenses payment payments transaction transactions category categories biggest largest highest most top
everything anything things stuff much many doing going please me i it that what where jan feb mar apr may jun jul aug sep oct nov dec january february march april june july august
september october november december monday tuesday wednesday thursday friday saturday sunday amount amounts cost costs date income salary earnings budget balance account accounts card cards loan loans finances cash habits score health subscriptions recurring""".split())


def thing(ask):
    """What a question names that isn't a category: "my SIP" or "spend on Netflix". None when it's about spending as a whole."""
    found = re.search(r"\b(?:spen[dt]|spending|paid|pay|expenses?) (?:\w+ ){0,2}?(?:on|for) ([a-z][a-z' &-]*)", ask) or re.search(r"\bmy ([a-z][a-z' &-]*)", ask)
    if not found:
        return None
    if found.re.pattern.startswith(r"\bmy") and found[1].split()[0] in FILLER:
        return None  # "Where did my money go?"
    name = []
    for word in found[1].split():
        if word not in FILLER:
            name.append(word)
        elif name:
            break
    return " ".join(name[:3])[:40].strip(" '&-") if name and len(" ".join(name)) > 1 else None


def payments_named(job, name, ask, start, end, label, today):
    """Only payments whose note has that name. Showing all spending instead would look like an answer and be wrong."""
    if label == "this month" and "month" not in ask and not re.search(r"spen[dt]", ask):
        start, end, label = today - timedelta(days=365), today, "in the last 12 months"
    data = job.use("get_transaction_history", start=start, end=end, named=name, limit=10)
    if not data["count"]:
        return [finding("note", f'I couldn\'t find any payments with "{name}" in the note {label}. Add it as the note when you log one, and I can total it for you.')]
    return [finding("record", f'You paid {rupees(data["total"])} {label} with "{name}" in the note, in {data["count"]} payment{"" if data["count"] == 1 else "s"}.', {
        "head": ["Date", "What", "Category", "Amount"], "rows": [[short_date(r["date"]), r["name"], r["category"], rupees(r["amount"])] for r in data["rows"]]})]


def spending(job, ask, today):
    start, end, label = words.period(ask, today)
    category = words.category(ask, job.use("get_spending_categories"))
    if not category and (name := thing(ask)):
        return payments_named(job, name, ask, start, end, label, today)
    data = job.use("get_user_expenses", start=start, end=end, category=category)
    what = f" on {category}" if category else ""
    if not data["count"]:
        return [finding("note", f"You haven't logged any spending{what} {label}.")]
    payments = f"{data['count']} payment{'' if data['count'] == 1 else 's'}"
    found = [finding("record", f"You spent {rupees(data['total'])}{what} {label}, in {payments}.",
                     bars=None if category else [{"label": row["category"], "amount": row["amount"]} for row in data["by_category"][:8]])]
    if re.search(r"transactions?|list|show|biggest|largest|most|top|where", ask) or category:
        found.append(finding("record", "The largest:", {"head": ["Date", "What", "Category", "Amount"], "rows": [
            [short_date(row["date"]), row["name"], row["category"], rupees(row["amount"])] for row in data["largest"]]}))
    if re.search(r"\b(?:biggest|largest|highest)\b", ask):
        top = data["largest"][0]
        found.insert(0, finding("record", f"Your biggest was {top['name']}: {rupees(top['amount'])} on {short_date(top['date'])}."))
    # The same stretch of time just before, so half a month is compared with half a month.
    if label == "this month":
        last = (start - timedelta(days=1)).replace(day=1)
        past_end = min(last + (end - start), start - timedelta(days=1))
        before = job.use("get_user_expenses", start=last, end=past_end, category=category)
        if before["total"]:
            change = data["total"] - before["total"]
            found.append(finding("record", f"That's {rupees(abs(change))} {'more' if change > 0 else 'less'} than the same days last month." if change
                                 else "That's the same as these days last month."))
    return found
