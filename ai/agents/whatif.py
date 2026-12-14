"""What-if questions: "What if my rent goes up by ₹3,000 and I cancel Netflix?". Code works out every figure, and nothing is saved."""

import re
from datetime import date

from ai.agents import words
from ai.agents.base import Job, finding
from ai.agents.budget_agent import monthly_income, set_aside, usual_month
from app import categories, rupees
from textwords import words_in

IF = r"\b(?:what (?:if|happens if|would happen if|happens when)|if|suppose|imagine|say)\b"
STOP = r"\b(?:cancel(?:led|ling)?|stop(?:ped)?(?: paying(?: for)?| buying| spending on)?|drop(?:ped)?|quit|end(?:ed)?|get rid of|give up|gave up|unsubscribe from)\b"
UP = r"\b(?:goes? up|went up|increases?d?|rises?|rose|hikes?d?|raises?d?|more|extra|higher|grows?|added?|jumps?)\b"
DOWN = r"\b(?:goes? down|went down|decreases?d?|falls?|fell|drops?(?:ped)?|less|lower|reduces?d?|cuts?|trims?|fewer|halves?|halved?)\b"
TO = r"\b(?:becomes?|became|is now|was|is|were|to|changes? to|costs?)\b"
PAID = r"\b(?:income|salary|pay|earnings?|earn|paid)\b"
ONCE = r"\b(?:buy|bought|purchase|one[- ]time|once|get (?:a|an) )\b"
NEW = r"\b(?:emi|loan|subscribe|subscription|join|start(?:ed)? paying|new bill)\b"
EXAMPLE = "Try one like these: what if my rent goes up by ₹3,000? What if I cancel Netflix? What if I spend 20% less on shopping?"


def asked(text):
    """Is it about a change to their own money? "What if the market falls?" isn't, and saving an amount has its own answer."""
    return bool(re.search(rf"^\W*(?:and |so |ok(?:ay)? |but )?{IF}", text, re.I)) and bool(re.search(r"\b(?:my|i|i'm|we|our|rent)\b", text, re.I)) \
        and bool(re.search(rf"{STOP}|{UP}|{DOWN}|{PAID}|{ONCE}|{NEW}|{TO}.*\d", text, re.I)) and bool(re.search(rf"\d|\bhalf\b|\bdouble\b|{STOP}", text, re.I)) \
        and not re.search(r"\b(?:sav(?:e|ing|ings)|invest\w*|sip|job|die|sick|ill)\b", text, re.I)


def named(text, items):
    """The payment they mean. The longest name wins, so "Phone EMI" isn't taken for "Phone"."""
    for item in sorted(items, key=lambda item: -len(item["name"])):
        first = next((word for word in words_in(item["name"]) if len(word) > 2), None)
        if re.search(rf"\b{re.escape(item['name'])}\b", text, re.I) or first and first in words_in(text):
            return item
    return None


def moved(text, now):
    """What an amount becomes, or None when the size of the change isn't given."""
    share, sum_, down = words.percent(text), words.amount(re.sub(r"\d+\s*(?:%|per ?cent)", " ", text)), bool(re.search(DOWN, text, re.I))
    if re.search(r"\bhalf\b|\bhalv", text, re.I):
        return now // 2
    if re.search(r"\bdoubles?d?\b", text, re.I):
        return now * 2
    if share:
        return max(0, now + (now * share // 100) * (-1 if down else 1))
    if not sum_:
        return None
    if re.search(rf"\bto (?:₹|rs\.?|inr)?\s*\d", text, re.I) or not down and not re.search(UP, text, re.I):
        return sum_
    return max(0, now + sum_ * (-1 if down else 1))


def split(text):
    """"My rent rises by 2000 and I cancel the gym" holds two changes."""
    return [part for part in re.split(r"\s*(?:,|;|\band\b|\bbut\b|\balso\b)\s+(?=(?:and |also |if )?(?:my|i|the|rent|we|cancel|stop|drop|spend|cut|reduce|quit)\b)", text, flags=re.I) if part.strip()]


def change(part, look):
    """One change: {"what", "income", "spend", "once"} with amounts as a difference each month, or a question for the person."""
    if re.search(STOP, part, re.I) and (item := named(part, look["repeats"])):
        return {"what": f"Without {item['name']}", "spend": -item["month"]}
    if re.search(STOP, part, re.I) and not re.search(r"\d|\bhalf\b", part):
        if not (name := words.category(part, categories())) or name not in look["usual"]:
            return {"ask": "I couldn't find that in your bills or repeating payments. Add it as a bill, or tell me what it costs: what if I spend ₹500 less a month?"}
        return {"what": f"No spending on {name}", "spend": -look["usual"][name]}
    if re.search(ONCE, part, re.I) and not words.MONTHLY.search(part) and not re.search(rf"{NEW}|\bbill\b", part, re.I) and (amount := words.amount(part)):
        return {"what": f"Paying {rupees(amount)} once", "once": amount}
    if re.search(PAID, part, re.I) and not re.search(r"\b(?:rent|bill|emi|paid for|pay for)\b", part, re.I):
        if look["income"] is None:
            return {"ask": "I need one full month of income logged to compare with. Log it under Income first."}
        new = moved(part, look["income"])
        return None if new is None else {"what": f"Income of {rupees(new)} a month", "income": new - look["income"]}
    if item := named(part, look["repeats"]):
        new = moved(part, item["month"])
        return None if new is None else {"what": f"{item['name']} at {rupees(new)} a month", "spend": new - item["month"]}
    if (name := words.category(part, categories())):
        now = look["usual"].get(name, 0)
        new = moved(part, now)
        return None if new is None else {"what": f"{name} at {rupees(new)} a month", "spend": new - now}
    if re.search(r"\brent\b", part, re.I):
        if re.search(UP, part, re.I) and (more := words.amount(part)) and not words.percent(part):
            return {"what": f"Rent up by {rupees(more)}", "spend": more}
        return {"ask": "I couldn't find your rent. Add it under Bills, and I can work this out."}
    amount = words.amount(part)
    if not amount:
        return None
    down = bool(re.search(DOWN, part, re.I))
    return {"what": f"{rupees(amount)} a month {'less' if down else 'more'} spending", "spend": -amount if down else amount}


def gather(task):
    """What they have now. Bills that repeat are counted once."""
    finance, budget = Job("finance", "", task), Job("budget", "", task)
    usual = usual_month(budget)
    bills = {bill["name"].lower(): {"name": bill["name"], "month": bill["amount"]} for bill in budget.use("get_upcoming_bills")}
    for item in finance.use("get_recurring_payments"):
        bills.setdefault(item["name"].lower(), {"name": item["name"], "month": item["yearly"] // 12})
    return {"income": monthly_income(finance), "usual": {row["category"]: row["amount"] for row in usual["rows"]}, "total": usual["total"],
            "months": usual["months"], "repeats": list(bills.values()), "goals": set_aside(budget)}


def reply(text, task):
    look = gather(task)
    changes = [change(part, look) for part in split(text)]
    if problem := next((one["ask"] for one in changes if one and "ask" in one), None):
        return [finding("note", problem)]
    if not changes or None in changes:
        return [finding("note", f"I couldn't tell what changes, or by how much. {EXAMPLE}")]
    extra, earns, once = (sum(one.get(key, 0) for one in changes) for key in ("spend", "income", "once"))
    what = changes[0]["what"] if len(changes) == 1 else "All of that together"
    if once and not extra and not earns:
        return one_off(once, look, task)
    better = earns - extra
    found = [finding("estimate", f"{what}: you'd have {rupees(abs(better))} a month {'more' if better >= 0 else 'less'}, or {rupees(abs(better) * 12)} over a year." if better else
                     f"{what}: that changes nothing from month to month.")]
    if len(changes) > 1:
        found.append(finding("estimate", "One at a time:", {"head": ["Change", "Each month"], "rows": [
            [one["what"], "Once" if "once" in one else ("+" if (more := one.get("income", 0) - one.get("spend", 0)) > 0 else "") + money(more)] for one in changes]}))
    if look["income"] is not None and look["months"]:
        before, after = look["income"] - look["total"], look["income"] + earns - look["total"] - extra
        found[0]["table"] = {"head": ["Each month", "Now", "Then"], "rows": [
            ["Comes in", rupees(look["income"]), rupees(look["income"] + earns)], ["Usual spending, with bills", rupees(look["total"]), rupees(look["total"] + extra)],
            ["Left over" if min(before, after) >= 0 else "Left over, or short (-)", money(before), money(after)]]}
        if after < 0:
            found.append(finding("estimate", f"You'd be {rupees(-after)} short each month, so something else would have to give."))
        elif look["goals"]:
            found.append(finding("estimate", f"Your savings goals need {rupees(look['goals'])} a month, and that would {'still fit' if after >= look['goals'] else 'no longer fit'}."))
    else:
        found.append(finding("note", "Log one full month of income and spending, and I can also show what would be left over."))
    if once:
        found += one_off(once, look, task)
    return found + [finding("note", "This is only a what-if. Nothing was changed.")]


def one_off(amount, look, task):
    """A single purchase matters on the day money is lowest, not over a year."""
    ahead = Job("forecast", "", task).use("get_forecast")
    if ahead["balance"] is None:
        return [finding("note", "Add your balance on the 30-day forecast page, and I can show what's left after buying it.")]
    low = ahead["low"]["amount"] - amount
    return [finding("prediction", f"After paying {rupees(amount)} once, your lowest point in the next 30 days would be about {money(low)}, around {date.fromisoformat(ahead['low']['date']):%d %b}. " +
                    ("That still stays above zero." if low >= 0 else "That means you'd run short, so waiting is safer."))]


def money(paise):
    return f"-{rupees(-paise)}" if paise < 0 else rupees(paise)
