"""Tax helper: payments that may count for income tax, and the papers to keep. It looks at names only, and never says what someone can claim.

No limits are written here, because they change. Review SECTIONS after each Union Budget.
Last checked December 2026: the Income-tax Act 2025 applies to income from 1 April 2026, with section 123 for 80C and 126 for 80D.
"""

import re
from datetime import date, timedelta

from ai.agents.base import Job, finding
from app import rupees, short_date
from data_pages import TAX_TAGS, year_start

# (tag or None, name people know, words in a payment's name, papers to keep)
SECTIONS = [
    ("80d", "Health insurance (80D, now 126)", r"health ins\w*|medical ins\w*|mediclaim|star health|care health|niva bupa|health policy|preventive check", "Premium receipt. Don't pay in cash."),
    (None, "Education loan interest (80E)", r"(?:education|study|student) loan", "Interest certificate from the bank."),
    (None, "Home loan interest and principal", r"(?:home|housing) loan", "Interest certificate, which shows interest and principal apart."),
    (None, "NPS (80CCD)", r"nps|national pension", "Yearly NPS statement."),
    ("80c", "Savings and life cover (80C, now 123)", r"lic|life ins\w*|term ins\w*|ppf|elss|nsc|sukanya|tax saver|tuition|school fees?|college fees?", "Premium receipt, passbook or fund statement. For fees, the receipt showing tuition apart."),
    ("hra", "Rent (HRA)", r"(?:house |flat |room |pg )?rent", "Rent receipts, the rent agreement and the landlord's PAN if your employer asks."),
    ("donation", "Donations (80G)", r"donat\w*|charity|pm ?cares|relief fund", "Stamped receipt with the charity's 80G number."),
]
NOT_RENT = re.compile(r"\b(?:car|bike|scooter|cab|rental|dvd|movie|costume)\b", re.I)
ASKED = r"\btax(?:es)?\b.*\b(?:payments?|deductions?|deduct\w*|claim\w*|save|saving|documents?|papers?|proofs?|receipts?|help\w*|count|year|exempt\w*|tag)\b|\b(?:claim|deduct\w*|tag|count|save)\b.*\btax(?:es)?\b|\b(?:which|what|my) (?:payments?|expenses?)\b.*\btax(?:es)?\b|\bmy (?:80[cdg]+|hra)\b|\btax helper\b"


def section(row):
    """Which part a payment may belong to. A tag the person chose always wins."""
    tags = row["tags"].split()
    for one in SECTIONS:
        if one[0] and one[0] in tags:
            return one
    if set(tags) & set(TAX_TAGS) or row["category"] in ("Food", "Travel") or NOT_RENT.search(row["name"]):
        return None
    return next((one for one in SECTIONS if re.search(rf"\b(?:{one[2]})\b", row["name"], re.I)), None)


def reply(text, task):
    today, last = date.today(), bool(re.search(r"\b(?:last|previous) (?:financial |tax )?year\b", text, re.I))
    start = year_start(today)
    end = today
    if last:
        start, end = date(start.year - 1, 4, 1), start - timedelta(days=1)
    label = f"1 April {start.year} to {short_date(end)} {end.year}"
    job, found = Job("finance", "", task), {}
    for row in job.use("get_named_payments", start=start, end=end):
        if one := section(row):
            found.setdefault(one[1], (one, []))[1].append(row)
    if not found:
        return [finding("note", f"I couldn't find payments that look tax-related from {label}. I look for names such as LIC, PPF, health insurance, rent and donations, so add the name when you log one."), *care()]
    if re.search(r"\btag\b", text, re.I):
        return tagged(found, task)
    untagged = sum(1 for one, rows in found.values() for row in rows if one[0] and one[0] not in row["tags"].split())
    return [finding("estimate", f"These payments from {label} may matter for tax. I went by their names, so check each one:", {
                "head": ["May count as", "Payments", "Total"], "rows": [[name, str(len(rows)), rupees(sum(row["amount"] for row in rows))] for name, (_, rows) in found.items()]}),
            finding("suggestion", "Papers to keep:", {"head": ["For", "Keep"], "rows": [[name, one[3]] for name, (one, _) in found.items()]}),
            *([finding("suggestion", f"{untagged} of them {'has' if untagged == 1 else 'have'} no tax tag yet. With one, Reports adds them up for you.", choices=["Tag my tax payments"])] if untagged else []), *care()]


def tagged(found, task):
    """One approval for each payment, five at a time, so each can be looked at."""
    waiting = [(one[0], row) for one, rows in found.values() if one[0] for row in rows if one[0] not in row["tags"].split()]
    if not waiting:
        return [finding("record", "All the payments I found already have their tax tag.")]
    job = Job("automation", "", task)
    for tag, row in waiting[:5]:
        job.use("add_tax_tag", payment=row["id"], tag=tag, name=row["name"][:80], amount=row["amount"], day=row["date"])
    more = len(waiting) - 5
    return [finding("note", "Here's what I'll do. Nothing changes until you press Approve." + (f" {more} more after these: ask again when you're done." if more > 0 else ""), approvals=job.approvals)]


def care():
    return [finding("note", "Most of these count only under the old tax regime, and limits and section numbers change. This is general information, not tax advice. Check incometax.gov.in or ask a tax professional before you file.")]
