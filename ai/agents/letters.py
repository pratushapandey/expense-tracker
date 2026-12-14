"""Price rises, and a polite message asking for a better price. The person sends it themselves: Cashlume has no way to."""

import re
from datetime import date

from ai.agents.base import Job, finding
from ai.agents.whatif import named
from app import rupees, short_date

ASKED = r"\bnegotiat\w*\b|\b(?:write|draft|prepare|send)\b.*\b(?:message|email|letter|mail)\b.*\b(?:bill|price|plan|rent|subscription|discount|deal|cheaper|lower|reduce)\b|\b(?:ask|get)\b.*\b(?:discount|better (?:deal|price|rate|plan))\b" \
        r"|\b(?:price|prices|subscriptions?|bills?)\b.*\b(?:gone up|went up|rise|risen|rose|hiked?|increased?)\b|\bprice (?:rise|rises|hike|hikes|increases?)\b"


def reply(text, task):
    items = [item for item in Job("finance", "", task).use("get_recurring_payments") if not re.search(r"\b(?:salary|sip)\b", item["name"], re.I)]
    risen = [item for item in items if item["rise"]]
    item = named(text, items)
    if not item and re.search(r"\b(?:write|draft|negotiat\w*|discount|deal|better|message|email|letter)\b", text, re.I):
        item = risen[0] if len(risen) == 1 else None
    if item:
        return message(item)
    if not items:
        return [finding("note", "I couldn't find any repeating payments yet. Log one for three months, or add it as a bill, and I can help with it.")]
    if not risen:
        return [finding("record", "None of your repeating payments has gone up lately."), finding("suggestion", "I can still write a message asking for a better price. Which one?", choices=[f"Negotiate my {one['name']}" for one in items[:4]])]
    return [finding("record", f"{len(risen)} of your repeating payments went up:", {"head": ["Payment", "Now", "Went up by", "Since"], "rows": [
                [one["name"], rupees(one["amount"]), rupees(one["rise"]["by"]), short_date(one["rise"]["since"])] for one in risen]}),
            finding("suggestion", "I can write a message asking for a better price.", choices=[f"Negotiate my {one['name']}" for one in risen[:4]])]


def message(item):
    rise, rent = item["rise"], bool(re.search(r"\brent\b", item["name"], re.I))
    often = {"weekly": "a week", "fortnightly": "every two weeks", "monthly": "a month", "quarterly": "every three months", "yearly": "a year"}.get(item["often"], "")
    cost = f"{rupees(item['amount'])} {often}".strip()
    if rent:
        text = f"Hello,\n\nI hope you're well. I pay {cost} in rent, always through the same account. " + (
            f"It went up by {rupees(rise['by'])} in {date.fromisoformat(rise['since']):%B %Y}. " if rise else "") + \
            "I'd like to stay for longer. Could we keep the rent as it was, or agree on a smaller increase?\n\nThank you."
    elif re.search(r"\b(?:loan|emi)\b", item["name"], re.I):
        text = f"Hello,\n\nI repay {cost} on my loan ({item['name']}). Could you tell me whether a lower interest rate is available to me, and any charge for changing to it? Please also send the amount still owed.\n\nThank you."
    else:
        text = f"Hello,\n\nI'm a customer of {item['name']} and pay {cost}. " + (
            f"The price went up by {rupees(rise['by'])} in {date.fromisoformat(rise['since']):%B %Y}. " if rise else "") + \
            "Before I decide whether to continue, could you tell me about any better price, smaller plan or offer for existing customers?\n\nThank you."
    return [finding("suggestion", text, copy=True),
            finding("note", "Read it, change what isn't right and send it yourself. I can't send it. Never add a password, PIN or OTP."),
            *([finding("estimate", f"Going back to the old price would save you about {rupees(saving(item))} a year.")] if rise else [])]


def saving(item):
    return item["rise"]["by"] * item["yearly"] // max(1, item["amount"])
