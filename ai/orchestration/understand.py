"""Turns what was typed into a full English question, so "and last month?" or a question in Hindi reaches the right agent.

Only choosing and looking up use the result. The person's own words are kept, shown and answered in their language."""

import re

from ai.agents import budget_agent, direct, words
from ai.model_provider import ModelDown, provider
from ai.services.documents import language
from app import categories

PERIOD = re.compile(rf"\b(?:in |over |for |during )?(?:the )?(?:last|past) \d+ (?:days?|weeks?|months?)\b|\b(?:in |for )?(?:this|last|previous) (?:week|month|year)\b|\b(?:today|yesterday)\b|\b(?:in|for|during|since) {words.MONTH}\b(?: \d{{4}})?", re.I)
MORE = re.compile(r"^\W*(?:(?:and|then|ok(?:ay)?|what about|how about)\b[\s,]*)+(?=\S)", re.I)
SPENDING = re.compile(r"\bspen[dt]\b|\bspending\b|\bexpenses?\b|\bincome\b|\bearn", re.I)
WHY = re.compile(r"^\W*(?:but |and |so )?why(?: (?:is (?:that|it|this)|so (?:much|high|low|many)|that much|this much))?\W*$", re.I)

# Hindi in English letters: "khane pe kitna kharcha hua". Two of these words are needed, so English isn't mistaken for it.
ROMAN = re.compile(r"\b(?:kitn[aei]|kharch[ae]?|kharcha|mahin[ae]|pichh?l[aei]|khan[ae]|mer[aei]|mujhe|maine|kya|kaise|kaha[an]?|karo|kar ?do|dikhao|batao|bachat|paise|hua|hai|tha|chahiye|lagao|jodo|hata ?do|aaj|kal)\b", re.I)


def digits(text):
    return sorted(str(int(number.replace(",", ""))) for number in re.findall(r"\d[\d,]*", text))


def in_english(question):
    """The question in English, or None. A translation that changed a number is never used, because it could end up in a change.
    A paid model isn't asked: it reads the question itself."""
    other = language(question) or len(ROMAN.findall(question)) > 1 and ("Hindi (written in English letters)",)
    if not other or provider().sparing or direct.asks(question) or budget_agent.is_saving(question):
        return None
    try:
        found = provider().translate(question, other[0], "English", "a question to a personal expense tracker")
    except ModelDown:
        return None
    found = " ".join(found.split())[:500] if isinstance(found, str) else ""
    return found if found and digits(found) == digits(question) else None


def carry_on(question, before):
    """A short follow-up, filled in from the question before it: "and on travel?" keeps the month, "and last month?" keeps the subject."""
    if not before or not SPENDING.search(before):
        return question
    period = PERIOD.search(before)
    if WHY.search(question):
        return f"why did I spend so much {period[0] if period else 'this month'}"
    rest, more = MORE.subn("", question)
    said = PERIOD.search(rest) or (re.fullmatch(rf"\W*(?:in )?{words.MONTH}(?: \d{{4}})?\W*", rest, re.I) if more else None)
    subject = PERIOD.sub(" ", rest).strip(" ?.!,") if said is None or said.re is PERIOD else ""
    if len(rest.split()) > 6 or not more and subject:
        return question
    when = said[0].strip(" ?.!,") if said else period[0] if period else ""
    if said and said.re is not PERIOD and not when.lower().startswith("in "):
        when = f"in {when}"
    if not subject:
        return f"{' '.join(PERIOD.sub(' ', before).split()).strip(' ?.!,')} {when}" if said else question
    if re.fullmatch(r"(?:my )?(?:income|earnings|salary)", subject, re.I):
        return f"what was my income {when}".strip()
    if re.match(r"(?:on|for) \S", subject, re.I) or words.category(subject, categories()):
        return f"how much did I spend on {re.sub(r'^(?:on|for) ', '', subject, flags=re.I)} {when}".strip()
    return question


def understood(question, history):
    """The question as the router and the agents should read it."""
    before = None
    for turn in history:
        if turn["role"] == "user":
            before = carry_on(turn["content"], before)
    return carry_on(in_english(question) or question, before)
