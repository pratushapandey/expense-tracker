"""Straight answers to common questions about someone's own money. Each one gives a verdict first, worked out in code, so it's
right even when the model is small or switched off. answer(question, task) returns findings, or None if it isn't one of these."""

import re
from datetime import date, timedelta

from ai.agents import letters, tax, trips, whatif, words
from ai.agents.base import Job, finding
from ai.agents.budget_agent import flexible, monthly_income, set_aside, usual_month
from ai.services.pace import passing_soon
from app import rupees, short_date

OTHERS = re.compile(r"\b(?:people|someone|anyone|one|students?|families)\b", re.I)


def asks(question):
    if whatif.asked(words.plain(question)):
        return True
    return not OTHERS.search(words.plain(question)) and any(re.search(pattern, words.plain(question), re.I) for pattern, _ in QUESTIONS)


def answer(question, task):
    text = words.plain(question)
    if whatif.asked(text):
        return whatif.reply(text, task)
    if OTHERS.search(text):
        return None
    for pattern, reply in QUESTIONS:
        if re.search(pattern, text, re.I):
            return reply(text, task)
    return None


def month_start(today):
    return today.replace(day=1)


def last_full(task):
    """The latest month before this one with both income and spending, or None."""
    return next((row for row in reversed(Job("finance", "", task).use("get_monthly_summary", months=6)[:-1]) if row["income"] and row["spent"]), None)


def more_than_earned(text, task):
    rows = [row for row in Job("finance", "", task).use("get_monthly_summary", months=4) if row["income"] or row["spent"]]
    full = last_full(task)
    if not full:
        return [finding("note", "I can't tell yet. I need one full month with both your income and your spending logged.")]
    gap = full["income"] - full["spent"]
    return [finding("record", f"{'No' if gap >= 0 else 'Yes'}. In {full['month']} you logged {rupees(full['income'])} in and {rupees(full['spent'])} out, so {rupees(abs(gap))} {'was left' if gap >= 0 else 'more went out than came in'}.",
                    {"head": ["Month", "In", "Out"], "rows": [[row["month"], rupees(row["income"]), rupees(row["spent"])] for row in rows]}),
            finding("note", "The current month isn't over, so its figures will still change.")]


def where_it_goes(text, task):
    job, today = Job("finance", "", task), date.today()
    start, end, label = words.period(text, today)
    data = job.use("get_user_expenses", start=start, end=end)
    if not data["count"]:
        return [finding("note", f"You haven't logged any spending {label}.")]
    top = data["by_category"][0]
    return [finding("record", f"Most of it goes on {top['category']}: {rupees(top['amount'])} of the {rupees(data['total'])} you spent {label}, or {top['amount'] * 100 // data['total']}%.",
                    {"head": ["Category", "Amount", "Share"], "rows": [[row["category"], rupees(row["amount"]), f"{row['amount'] * 100 // data['total']}%"] for row in data["by_category"][:8]]})]


def what_to_cut(text, task):
    """Their own biggest flexible spending, with what a fifth less would free."""
    usual, job = usual_month(Job("budget", "", task)), Job("finance", "", task)
    rows, found = [row for row in flexible(usual["rows"]) if row["amount"] >= 50000][:4], []
    if usual["months"] and rows:
        freed = [row["amount"] // 5 // 10000 * 10000 for row in rows]
        found.append(finding("suggestion", f"Start with {rows[0]['category']}. You spend about {rupees(rows[0]['amount'])} on it in a usual month, the most after bills and health. A fifth less on these would free about {rupees(sum(freed))} a month.",
                             {"head": ["Category", "Usual month", "A fifth less"], "rows": [[row["category"], rupees(row["amount"]), rupees(row["amount"] - less)] for row, less in zip(rows, freed)]}))
    else:
        today = date.today()
        logged = flexible(job.use("get_user_expenses", start=today - timedelta(days=60), end=today)["by_category"])[:4]
        if not logged:
            return [finding("note", "You haven't logged enough spending for me to see what to cut. Log a couple of weeks, and I can point to the exact places.")]
        found.append(finding("suggestion", f"Start with {logged[0]['category']}. It's your biggest one in the last 60 days that isn't bills or health.", {"head": ["Category", "Last 60 days"], "rows": [[row["category"], rupees(row["amount"])] for row in logged]}))
    repeats = [item for item in job.use("get_recurring_payments") if not re.search(r"rent|emi|loan|electric|water|gas|insurance|school|fees?", item["name"], re.I)][:4]
    if repeats:
        found.append(finding("suggestion", f"Then look at what repeats. Dropping one you don't use saves it every time: {', '.join(item['name'] + ' (' + rupees(item['yearly']) + ' a year)' for item in repeats)}."))
    income = monthly_income(job)
    if income and usual["months"]:
        spare = income - usual["total"] - set_aside(Job("budget", "", task))
        found.append(finding("estimate", f"Right now, about {rupees(spare)} a month is left after usual spending and your goals. Move it to savings on the day your income arrives." if spare > 0 else f"Right now you're about {rupees(-spare)} a month short after usual spending and your goals, so these cuts come first."))
    return found


def enough_for_bills(text, task):
    unpaid = [bill for bill in Job("automation", "", task).use("get_upcoming_bills") if not bill["paid"]]
    if not unpaid:
        return [finding("record", "You have no unpaid bills left this month.")]
    need, accounts = sum(bill["amount"] for bill in unpaid), Job("finance", "", task).use("get_accounts")
    have = sum(row["amount"] for row in accounts["rows"] if not row["card"]) if any(not row["card"] for row in accounts["rows"]) else accounts["balance"]
    table = {"head": ["Bill", "Amount", "Due"], "rows": [[bill["name"], rupees(bill["amount"]), short_date(bill["due"])] for bill in unpaid]}
    if have is None:
        return [finding("record", f"You still have {rupees(need)} of bills to pay this month. I can't see your bank balance, so add it on the Accounts page and I can tell you if it's enough.", table)]
    return [finding("estimate", f"Yes. You have {rupees(have)}, and {rupees(need)} of bills to pay, so {rupees(have - need)} would be left." if have >= need else
                    f"No. You have {rupees(have)}, but {rupees(need)} of bills to pay, so you're {rupees(need - have)} short.", table)]


def goals_on_track(text, task):
    job = Job("budget", "", task)
    goals = [goal for goal in job.use("get_savings_goals") if goal["left"]]
    if named := [goal for goal in goals if goal["name"].split()[0].lower() in text.lower()]:
        goals = named
    if not goals:
        return [finding("note", "You have no unfinished savings goals. Tell me what you want to save for, and I'll plan it.")]
    table = {"head": ["Goal", "Saved", "Needs a month", "By"], "rows": [[goal["name"], f"{rupees(goal['saved'])} of {rupees(goal['target'])}", rupees(goal["monthly"]) if goal["monthly"] else "No date", short_date(goal["due"]) if goal["due"] else "No date"] for goal in goals]}
    income, usual, need = monthly_income(Job("finance", "", task)), usual_month(job), sum(goal["monthly"] or 0 for goal in goals)
    if not need:
        return [finding("record", "Your goals have no date, so there's nothing to be late for. Add a date to see what to save each month.", table)]
    if not income or not usual["months"]:
        return [finding("record", f"Together they need {rupees(need)} a month. I need a full month of income and spending to say if that fits.", table)]
    spare = income - usual["total"]
    return [finding("estimate", (f"Yes, it fits. You have about {rupees(spare)} left in a usual month, and {'this needs' if len(goals) == 1 else 'these need'} {rupees(need)}." if spare >= need else
                                 f"Not at this pace. You have about {rupees(max(0, spare))} left in a usual month, but {'this needs' if len(goals) == 1 else 'these need'} {rupees(need)}."), table)]


def busiest_day(text, task):
    start, end, label = words.period(text, date.today())
    days = {}
    for row in Job("finance", "", task).use("get_transaction_history", start=start, end=end, limit=50)["rows"]:
        days.setdefault(row["date"], []).append(row)
    if not days:
        return [finding("note", f"You haven't logged any spending {label}.")]
    if Job("finance", "", task).use("get_user_expenses", start=start, end=end)["count"] > 50:
        return None  # too many to list, so this can't be exact
    day, rows = max(days.items(), key=lambda item: sum(row["amount"] for row in item[1]))
    return [finding("record", f"{short_date(day)}, with {rupees(sum(row['amount'] for row in rows))} {label}.", {"head": ["What", "Category", "Amount"], "rows": [[row["name"], row["category"], rupees(row["amount"])] for row in rows[:8]]})]


def two_months(text, task):
    job, today = Job("finance", "", task), date.today()
    earlier = month_start(today) - timedelta(days=1)
    same = earlier.replace(day=min(today.day, earlier.day))  # the same days, so a half month isn't set against a full one
    now, before = job.use("get_user_expenses", start=month_start(today), end=today), job.use("get_user_expenses", start=month_start(earlier), end=same)
    if not now["count"] or not before["count"]:
        return [finding("note", "I need spending logged in both months to compare them.")]
    new, old = ({row["category"]: row["amount"] for row in data["by_category"]} for data in (now, before))
    gap = now["total"] - before["total"]
    names = sorted({*new, *old}, key=lambda name: -abs(new.get(name, 0) - old.get(name, 0)))
    return [finding("record", f"You've spent {rupees(now['total'])} so far this month, against {rupees(before['total'])} in the same days of last month. That's " + ("the same." if not gap else f"{rupees(abs(gap))} {'more' if gap > 0 else 'less'}, and {names[0]} changed the most."),
                    {"head": ["Category", "This month", "Same days last month"], "rows": [[name, rupees(new.get(name, 0)), rupees(old.get(name, 0))] for name in names[:8]]})]


def doing_okay(text, task):
    """Income against spending, then the score's own weakest points."""
    full, health = last_full(task), Job("finance", "", task).use("get_health_score")
    if not full:
        spent = sum(row["spent"] for row in Job("finance", "", task).use("get_monthly_summary", months=1))
        return [finding("note", (f"You've spent {rupees(spent)} so far this month. " if spent else "") + "To say how you're doing, I need one full month with both your income and your spending logged.")]
    gap = full["income"] - full["spent"]
    found = [finding("record", f"{'Yes, mostly' if gap > 0 else 'Not quite'}. In {full['month']} you {'kept' if gap > 0 else 'went over by'} {rupees(abs(gap))} " + (f"of the {rupees(full['income'])} that came in, or {gap * 100 // full['income']}%." if gap > 0 else f"after {rupees(full['income'])} came in."))]
    if health["score"] is not None:
        found.append(finding("estimate", f"Your money health score is {health['score']} out of 100: {health['label']}."))
        found += [finding("suggestion", f"{check['name']}: {check['why']}. {check['tip']}.") for check in health["checks"] if check["tip"]][:2]
    return found


def rent_share(text, task):
    job = Job("finance", "", task)
    income = monthly_income(job)
    rent = next((row["amount"] for row in [*Job("automation", "", task).use("get_upcoming_bills"), *job.use("get_recurring_payments")] if re.search(r"\brent\b", row["name"], re.I)), None)
    if not income or not rent:
        return [finding("note", "I need " + " and ".join(part for part, there in (("a month of income", income), ("your rent as a bill", rent)) if not there) + " in your records to say. A common guide is to keep rent under about 30% of income.")]
    part = rent * 100 // income
    return [finding("estimate", f"Your rent is {rupees(rent)}, which is {part}% of the {rupees(income)} that usually comes in. A common guide is up to about 30%, so it's {'within that' if part <= 30 else 'above that'}.")]


def bought(text, task):
    start, end, label = words.period(text, date.today())
    data = Job("finance", "", task).use("get_transaction_history", start=start, end=end, limit=15)
    if not data["count"]:
        return [finding("record", f"You haven't logged anything {label}.")]
    return [finding("record", f"You logged {data['count']} payment{'' if data['count'] == 1 else 's'} {label}, {rupees(data['total'])} in all." + (" These are the latest 15:" if data["count"] > 15 else ""),
                    {"head": ["Date", "What", "Category", "Amount"], "rows": [[short_date(row["date"]), row["name"], row["category"], rupees(row["amount"])] for row in data["rows"]]})]


def owed(text, task):
    job = Job("finance", "", task)
    loans = [(loan["name"], loan["owed"]) for loan in job.use("get_net_worth")["loans"] if loan["owed"]]
    names = {name.lower() for name, _ in loans}
    loans += [(row["name"], row["amount"]) for row in job.use("get_accounts")["rows"] if row["card"] and row["amount"] and row["name"].lower() not in names]
    if not loans:
        return [finding("record", "Your records show nothing owed. Add loans and cards on the Net worth and Accounts pages if something is missing.")]
    return [finding("record", f"You owe {rupees(sum(amount for _, amount in loans))} in all.", {"head": ["What", "Owed"], "rows": [[name, rupees(amount)] for name, amount in sorted(loans, key=lambda item: -item[1])]})]


def loan_or_invest(text, task):
    loans = [loan for loan in Job("finance", "", task).use("get_net_worth")["loans"] if loan["owed"]]
    rated = [loan for loan in loans if loan["rate"]]
    if not rated:
        return None
    loan = max(rated, key=lambda one: one["rate"])
    rate, high = f"{loan['rate'] / 100:g}%", loan["rate"] >= 900
    return [finding("suggestion", f"{'Pay extra on the loan first' if high else 'Either can make sense'}. Your {loan['name']} charges {rate} a year on {rupees(loan['owed'])}. Every extra rupee you pay saves that {rate} for certain, while investment returns can go up or down."),
            finding("suggestion", "Keep at least one month of expenses in savings before you do either, and check the loan's charges for paying early." + ("" if high else " With a low rate like this, some people pay the loan as normal and invest the extra for the long term.")),
            finding("note", "This is general information, not investment advice.")]


def affordable(text, task):
    """Something with a price: from what's in the bank, or after how many months of what's usually left."""
    price, job, money = words.amount(text), Job("finance", "", task), Job("budget", "", task)
    income, usual = monthly_income(job), usual_month(money)
    if not price or price < 500000 or not income or not usual["months"]:
        return None  # small things are answered from the month's budget
    spare = income - usual["total"] - set_aside(money)
    accounts = [row["amount"] for row in job.use("get_accounts")["rows"] if not row["card"]]
    have = sum(accounts) if accounts else job.use("get_accounts")["balance"] or 0
    safe = max(0, have - usual["total"])  # a month of spending stays in the bank
    if safe >= price:
        return [finding("estimate", f"Yes. You have {rupees(have)}, and paying {rupees(price)} still leaves {rupees(have - price)}, more than a usual month of spending ({rupees(usual['total'])}).")]
    if spare < 50000:
        return [finding("estimate", f"Not now. You have {rupees(have)}, and after usual spending and your goals only about {rupees(max(0, spare))} a month is left.")] + what_to_cut(text, task)[:1]
    months = -(-(price - safe) // spare)
    return [finding("estimate", f"Not today, but in about {months} month{'' if months == 1 else 's'}. About {rupees(spare)} a month is left after usual spending and your goals" + (f", and {rupees(safe)} of your {rupees(have)} can go towards it while keeping a month of spending aside." if safe else f". The {rupees(have)} you have is best kept for a month of spending.")),
            finding("note", "To turn it into a plan, say: I want to save " + rupees(price) + f" in {months} month{'' if months == 1 else 's'}.")]


def in_bank(job):
    """What their bank accounts hold, or the balance they typed. None if neither is there."""
    accounts = job.use("get_accounts")
    held = [row["amount"] for row in accounts["rows"] if not row["card"]]
    return sum(held) if held else accounts["balance"]


NO_BALANCE = "I can't see your bank balance. Add your accounts on the Accounts page, and I can work this out."


def how_long(text, task):
    have, usual = in_bank(Job("finance", "", task)), usual_month(Job("budget", "", task))
    if have is None or not usual["months"]:
        return [finding("note", NO_BALANCE if have is None else "I need one full month of spending logged to work that out.")]
    months, three = have * 10 // usual["total"] / 10, usual["total"] * 3
    return [finding("estimate", f"About {months:g} months. You have {rupees(have)}, and a usual month costs {rupees(usual['total'])}."),
            finding("suggestion", f"A common aim is at least three months, which is {rupees(three)} for you. " + ("You're there." if have >= three else f"You need {rupees(three - have)} more."))]


def savings_rate(text, task):
    full = last_full(task)
    if not full:
        return more_than_earned(text, task)
    gap = full["income"] - full["spent"]
    return [finding("record", f"{gap * 100 // full['income']}%. In {full['month']}, {rupees(gap)} of the {rupees(full['income'])} that came in wasn't spent. A common aim is 20%." if gap > 0 else f"Below zero. In {full['month']} you spent {rupees(-gap)} more than the {rupees(full['income'])} that came in.")]


def saved_so_far(text, task):
    goals, have = Job("budget", "", task).use("get_savings_goals"), in_bank(Job("finance", "", task))
    found = [finding("record", f"You've put {rupees(sum(goal['saved'] for goal in goals))} into your savings goals.", {"head": ["Goal", "Saved", "Target"], "rows": [[goal["name"], rupees(goal["saved"]), rupees(goal["target"])] for goal in goals]})
             if goals else finding("note", "You have no savings goals yet, so nothing is recorded as saved.")]
    return found + ([finding("record", f"Your bank accounts hold {rupees(have)}. That may include the goal money.")] if have is not None else [])


def later_on(text, task):
    """The bank balance after some months of carrying on as usual."""
    count = re.search(r"\b(\d{1,2}) (month|year)", text, re.I)
    months = int(count[1]) * (12 if count[2].lower() == "year" else 1) if count else 12
    job, usual = Job("finance", "", task), usual_month(Job("budget", "", task))
    have, income = in_bank(job), monthly_income(job)
    if have is None or not income or not usual["months"] or not 0 < months <= 120:
        return [finding("note", NO_BALANCE if have is None else "I need one full month of income and spending logged to work that out.")]
    spare = income - usual["total"]
    return [finding("prediction", f"About {rupees(have + spare * months)}, if each month stays the same. You have {rupees(have)} now, and {rupees(abs(spare))} a month is {'left over' if spare >= 0 else 'overspent'} ({rupees(income)} in, {rupees(usual['total'])} out)."),
            finding("note", "Money you put into goals is part of that. One large cost can change it.")]


def fifty_thirty_twenty(text, task):
    income = words.income(text)[0] or words.amount(re.sub(r"50\W+30\W+20", " ", text)) or monthly_income(Job("finance", "", task))
    if not income:
        return [finding("note", "Tell me your monthly income, such as: a 50/30/20 budget for ₹40,000.")]
    usual = {row["category"]: row["amount"] for row in usual_month(Job("budget", "", task))["rows"]}
    needs = sum(usual.get(name, 0) for name in ("Bills", "Health", "Food", "Travel"))
    found = [finding("suggestion", f"For {rupees(income)} a month, the 50/30/20 idea gives:", {"head": ["Part", "For", "A month"], "rows": [
        ["50%", "Needs: rent, bills, food, travel, health", rupees(income // 2)], ["30%", "Wants: shopping, eating out, fun", rupees(income * 3 // 10)], ["20%", "Savings and paying off debt", rupees(income // 5)]]})]
    return found + ([finding("estimate", f"Your needs come to about {rupees(needs)} in a usual month, so they {'fit' if needs <= income // 2 else 'are above that half, and the wants part has to shrink'}.")] if needs else [])


def one_bill(text, task):
    bills = Job("automation", "", task).use("get_upcoming_bills")
    if not (named := [bill for bill in bills if re.search(rf"\b{re.escape(bill['name'].split()[0])}", text, re.I)]):
        return None
    return [finding("record", f"{bill['name']}, {rupees(bill['amount'])}: " + (f"paid for this month. It was due on {short_date(bill['due'])}." if bill["paid"] else f"due on {short_date(bill['due'])}.")) for bill in named]


def the_story(text, task):
    today = date.today()
    start = words.period(text, today)[0] if re.search(rf"\blast month\b|\b{words.MONTH}\b", text, re.I) else today
    told = Job("finance", "", task).use("get_monthly_story", first=min(start, today).replace(day=1))
    return [finding("record", told["lines"][0], {"head": ["Category", "Before", "Now"], "rows": [[name, rupees(was), rupees(now)] for name, was, now in told["rows"]]} if told["rows"] else None),
            *(finding("record", line) for line in told["lines"][1:]), finding("suggestion", told["try"][0])]


def saving_plan(text, task):
    """"A savings plan for six months", with no amount: what could be kept, worked out from their own months."""
    job, today = Job("budget", "", task), date.today()
    income, usual = monthly_income(Job("finance", "", task)), usual_month(job)
    if not income or not usual["months"]:
        return [finding("note", "I need one full month of income and spending logged to plan this. Or tell me the goal, such as: I want to save ₹50,000 in 6 months.")]
    when = words.day(re.sub(r"\b(?:the )?next (?=\d)", "in ", re.sub(r"\bfor (?=the next|\d)", "in ", text)), today)
    months = max(1, (when.year - today.year) * 12 + when.month - today.month) if when and when > today else 6
    goals = set_aside(job)
    spare = (income - usual["total"] - goals) // 10000 * 10000
    if spare <= 0:
        return [finding("estimate", f"Nothing is left to save yet: {rupees(income)} comes in, and a usual month costs {rupees(usual['total'])}" + (f" plus {rupees(goals)} for your goals." if goals else ".")), *what_to_cut(text, task)]
    safe = max(10000, spare * 8 // 10 // 10000 * 10000)
    return [finding("suggestion", f"Save {rupees(safe)} a month for {months} month{'' if months == 1 else 's'}, and you'd have about {rupees(safe * months)}. Move it on the day your money comes in."),
            finding("estimate", f"You could keep up to about {rupees(spare)} a month. I left a fifth of that free for surprises.", {"head": ["Each month", "Amount"], "rows": [
                ["Comes in", rupees(income)], ["Usual spending, with bills", rupees(usual["total"])], *([["Your other goals", rupees(goals)]] if goals else []), ["This plan", rupees(safe)], ["Still free", rupees(income - usual["total"] - goals - safe)]]}),
            finding("suggestion", "Money AI Team can set this up for you to approve.", goal=f"I want to save {rupees(safe * months)} in {months} months")]


def close_account(text, task):
    return [finding("note", "You can delete your Cashlume account yourself on the Account page. Download your data first, because it can't be undone. I can't do it for you, and I can't do anything at your bank.")]


def early_warning(text, task):
    """Limits that will be passed at this pace, before it happens."""
    soon = passing_soon(Job("budget", "", task), date.today())
    if soon is None:
        return [finding("note", "I need a limit or a monthly budget, and at least a week of spending, to look ahead.")]
    if not soon:
        return [finding("prediction", "At this pace, you'll stay within your budget and every limit this month.")]
    return [finding("prediction", one["text"]) for one in soon] + [finding("note", "This assumes you keep spending as you have been.")]


QUESTIONS = [
    (tax.ASKED, tax.reply),
    (letters.ASKED, letters.reply),
    (trips.ASKED, trips.reply),
    (r"\bwill i (?:go over|cross|pass|exceed|break|overshoot|stay (?:in|within|under))\b|\b(?:which|what) (?:limits?|budgets?)\b.*\b(?:will|going to|about to)\b", early_warning),
    (r"\bhow\b.*\b(?:close|delete|deactivate|remove) my (?:cashlume )?account\b", close_account),
    (r"\bsavings? plan\b(?!.*(?:₹|\brs\b|\d{3}))", saving_plan),
    (r"\b(?:which|what) category\b.*\b(?:highest|most|biggest|largest|top)\b", where_it_goes),
    (r"\bhow (?:is|are) my .*\bgoals?\b", goals_on_track),
    (r"\b(?:monthly|month'?s|money|my) story\b|\bstory of (?:my|the|this|last) month\b|\bwhy (?:did|have|am|do) i (?:spen[dt]|spending) (?:so much|more|less)\b|\bwhat(?:'s| has| is)? changed (?:this|last|in|from) \w+", the_story),
    (r"\bhow (?:long|many months)\b.*\b(?:savings?|money)\b.*\b(?:last|survive)\b|\b(?:lose|lost) my job\b|\bhow (?:long|many months) can i survive\b", how_long),
    (r"\bsavings? rate\b|\bwhat (?:percent(?:age)?|share|part|%) .*\bsav", savings_rate),
    (r"\bhow much (?:money )?(?:have|did) i sav", saved_so_far),
    (r"\bhow much (?:money )?(?:will|would|can) i (?:have|save)\b.*\b(?:\d+ (?:months?|years?)|(?:a|next|one) year)\b", later_on),
    (r"\b50\W+30\W+20\b", fifty_thirty_twenty),
    (r"^\W*when\b.*\b(?:due|bill|pay)\b|^\W*(?:is|has)\b.*\bbill\b.*\b(?:due|paid)\b", one_bill),
    (r"\b(?:mistakes?|wasting|wasted?|overspend\w*)\b.*\b(?:money|spend\w*|on|i|finances?)\b|\b(?:money|i)\b.*\b(?:mistakes?|wasting|wasted?|overspend\w*)\b", what_to_cut),
    (r"(?:सबसे ज़्यादा|सबसे ज्यादा|কোথায়|সবচেয়ে বেশি|कहाँ|कहां).*(?:खर्च|খরচ|पैसे|टাকা)", where_it_goes),
    (r"\bwhat (?:all )?(?:did|have) i (?:buy|bought|purchased?|pa(?:y|id) for|spen[dt](?: money)? on)\b", bought),
    (r"\bhow much (?:money )?(?:do|am) i (?:still )?(?:owe|in debt)\b|\bwhat do i owe\b|\bmy (?:total )?debts?\b", owed),
    (r"\bloans?\b.*\bor\b.*\b(?:invest\w*|sip|save)\b|\b(?:invest\w*|sip|save)\b.*\bor\b.*\bloans?\b", loan_or_invest),
    (r"\b(?:can|could) (?:i|we) (?:really )?(?:afford|buy)\b", affordable),
    (r"\b(?:spend\w*|spent) more than (?:i|we|my|what)\b.*\b(?:earn|make|income|get|salary)|\b(?:living|live) (?:beyond|within) my means", more_than_earned),
    (r"^\W*where (?:is|does|did|do|has) (?:all )?(?:my|the) (?:money|salary|income)\b.*\b(?:go\w*|gone|went)|\bwhat (?:do|did|am) i (?:spend\w*|spent) (?:the )?most on", where_it_goes),
    (r"\b(?:what|where) (?:should|can|could|do) i (?:cut|reduce|save|stop|trim)\b|\bhow (?:can|do|could|should) i (?:save more|spend less|cut (?:down|back|my)|reduce my (?:spending|expenses))\b(?!.*\b(?:on|for) (?!my\b)\w)", what_to_cut),
    (r"\benough\b.*\bbills?\b|\b(?:can|will) i (?:be able to )?(?:pay|cover) (?:all )?my bills\b", enough_for_bills),
    (r"\bon track\b|\bwhen will my .*\bgoals?\b|\b(?:reach|meet|hit) my .*\bgoals?\b", goals_on_track),
    (r"\b(?:which|what) day\b.*\b(?:spen[dt]|most)\b", busiest_day),
    (r"\bcompare\b.*\bmonths?\b|\bthis month\b.*\b(?:vs|versus|against|than|compared)\b.*\blast month\b", two_months),
    (r"\bam i (?:doing )?(?:ok(?:ay)?|fine|good|well|alright)\b|\bhow am i doing\b|\bhow(?:'s| is| are) my (?:money|finances?)\b", doing_okay),
    (r"\brent\b.*\b(?:too (?:high|much)|reasonable|okay|affordable)\b", rent_share),
]
