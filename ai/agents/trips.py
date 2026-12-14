"""Groups and trips in plain words: who paid, who owes whom and why, and a summary to share. The figures are the Groups page's own."""

import re

from ai.agents.base import Job, finding
from app import rupees, short_date

ASKED = r"\bwho (?:all )?(?:owes?|paid|has to pay|needs to pay|should pay)\b|\bowes? (?:me|us|whom|who)\b|\b(?:do|does) \w+ owe\b.*\b(?:group|trip|\w+)\b.*\bgroup\b|\bsettle up\b|\bhow (?:do|should|can) we (?:settle|split)\b" \
        r"|\bsummar\w+\b.*\b(?:trip|group)\b|\b(?:trip|group)\b.*\bsummary\b|\b(?:my|our|the)\b.*\b(?:trip|group)\b.*\b(?:spent|cost so far|paid|balances?|settle\w*|owes?)\b|\bhow much (?:did|have) we spen[dt]\b"


def reply(text, task):
    groups = Job("finance", "", task).use("get_groups")
    if not groups:
        return [finding("note", "You aren't in any groups yet. Start one under Groups and trips, add what each person paid, and I can work out who owes what.")]
    chosen = [group for group in groups if re.search(rf"\b{re.escape(group['name'].split()[0])}\b", text, re.I)] or groups
    if len(chosen) > 1:
        return [finding("record", "Here is where each group stands:", {"head": ["Group", "Spent", "Still to settle"], "rows": [
                    [group["name"], rupees(group["spent"]), "; ".join(move(one) for one in group["moves"]) or "Nothing"] for group in chosen[:10]]}),
                finding("suggestion", "Which one shall I explain?", choices=[f"Who owes what in {group['name']}?" for group in chosen[:4]])]
    return explain(chosen[0], bool(re.search(r"\bsummar|\bshare\b|\bmessage\b", text, re.I)))


def move(one):
    return f"{one['from']} {'pay' if one['from'] == 'You' else 'pays'} {'you' if one['to'] == 'You' else one['to']} {rupees(one['amount'])}"


def explain(group, summary):
    if not group["spent"]:
        return [finding("note", f"Nothing has been added to {group['name']} yet.")]
    people = group["people"]
    found = [finding("record", f"{group['name']}: {rupees(group['spent'])} spent by {len(people)} {'person' if len(people) == 1 else 'people'}." + (
        f" That's {rupees(abs(group['budget'] - group['spent']))} {'under' if group['budget'] >= group['spent'] else 'over'} the {rupees(group['budget'])} budget." if group["budget"] else ""),
        {"head": ["Who", "Paid", "Their share"], "rows": [[one["name"], rupees(one["paid"]), rupees(one["share"])] for one in people]})]
    if not group["moves"]:
        found.append(finding("record", "Everyone is even, so nobody owes anything."))
    for one in group["moves"]:
        found.append(finding("record", move(one) + "."))
    if group["moves"]:
        found.append(finding("note", "Why: whoever paid less than their share owes the difference, and whoever paid more gets it back." + (" Payments already marked as settled are counted." if group["settled"] else "") + " Record a payment on the group's page once it's made."))
    if summary:
        lines = [f"{group['name']}: {rupees(group['spent'])} in all", *(f"- {row['note']}: {rupees(row['amount'])}, paid by {row['by']}, {short_date(row['date'])}" for row in group["largest"]),
                 *(f"- and {group['count'] - len(group['largest'])} more" for _ in [0] if group["count"] > len(group["largest"])),
                 "To settle up:" if group["moves"] else "All settled.", *(f"- {move(one).replace('You pay', group['me'] + ' pays').replace('pays you', 'pays ' + group['me'])}" for one in group["moves"])]
        text = "\n".join(line.replace("paid by You", f"paid by {group['me']}") for line in lines)
        found.append(finding("suggestion", text, copy=True))
    else:
        found.append(finding("suggestion", "Want something to send to the others?", choices=[f"Summarise {group['name']}" + ("" if re.search(r"\b(?:trip|group)\b", group["name"], re.I) else " trip" if group["kind"] == "Trip" else " group") + " to share"]))
    return found
