"""Research: looks up general questions in public sources. It can't see anyone's records, and nobody's records are searched for."""

import re

from ai.agents import words
from ai.agents.base import Job, finding
from ai.security import guard
from ai.tools.registry import ToolError
from app import rupees, short_date

# What a lookup can help with. Jokes, writing, cooking and advice are better from the model itself.
FACTS = re.compile(r"\b(?:who|whom|whose|what|which|when|where|places? to|can|how (?:many|much|old|tall|far|long|big|high|deep|does|do|did|is|are|was)|capital|president|minister|history|population|founded|invented|discovered|tell me about|explain|define|meaning|difference|is|are|was|were|did|does)\b", re.I)
MAKE = re.compile(r"\b(?:joke|poem|story|write|draft|rewrite|translate|recipe|cook|caption|message|letter|email|name for|names? for|my|mine|our|should i|can you|could you|will you|idea|ideas|suggest|feel|feeling|hello|hi)\b", re.I)
NOISE = set("""a an the is are was were am be been do does did has have had i you we they he she it me us them this that these those there here of in on at to for from by with about into
and or but if then than so as what who whom whose which when where why how many much please tell explain define meaning mean means can could would should will shall may might give show know
today now currently latest current some any all more most very really just also too let lets want need find out work works working called between difference""".split())
CURRENCY = {"dollar": "USD", "dollars": "USD", "euro": "EUR", "euros": "EUR", "pound": "GBP", "pounds": "GBP", "dirham": "AED", "dirhams": "AED", "yen": "JPY", "yuan": "CNY", "franc": "CHF", "francs": "CHF", "baht": "THB", "ringgit": "MYR", "rupiah": "IDR"}
TRAVEL = re.compile(r"\b(?:visit|places? to (?:see|visit|go)|things to do|sightseeing|tourist|itinerary|beaches|travel(?:ling)? (?:to|in)|best time to)\b", re.I)


def search_words(question):
    """The subject words only. Names of people asking, amounts and long numbers never get this far."""
    found = [word for word in re.findall(r"[^\W_][\w'.-]*", re.sub(r"[₹$€£]\s*[\d,.]+", " ", question)) if word.lower().strip("'.") not in NOISE and not re.fullmatch(r"\d{5,}|[\d.,-]{6,}", word)]
    return " ".join(found[:10])[:100]


def may_search(question):
    from ai.agents import planner
    return bool(question.isascii() and len(question) <= 200 and (FACTS.search(question) or TRAVEL.search(question)) and not MAKE.search(question) and not planner.about_them(question)
                and not guard.suspicious(question) and not guard.holds_secret(question) and not guard.forbidden(question) and len(search_words(question)) > 2)


ASKS = re.compile(r"^\W*(?:please |hi,? |hey,? |tell me )*(?:(?:who|whom|whose|what|which|when|where|why|how)\b(?! about| if)|(?:the )?(?:best|top|famous|good) (?:\d+ )?(?:places?|things|beaches|time)\b|(?:places?|things) to )", re.I)


def asks(question):
    """Plainly a question of fact, such as "Who wrote the Mahabharata?", so no model has to guess who should answer."""
    return bool(ASKS.search(question)) and may_search(question)


def direct(question, task):
    """Findings for the weather or an exchange rate, or None."""
    job, text = Job("research", "", task), question.strip()
    if found := re.search(r"\b(?:weather|temperature|raining|rain|forecast)\b.*?\b(?:in|at|for|of) (?:(?:today|tomorrow|now) (?:in|at|for) )?([a-z][a-z .'-]{1,40}?)(?: (?:today|tomorrow|now|right now|this week|this weekend|like)\b.*)?\W*$", text, re.I):
        if not re.search(r"\b(?:spend\w*|money|month|balance|expenses?|season)\b", text, re.I):
            return tried(lambda: weather(job, found[1].strip()))
    codes = "|".join([*CURRENCY, "usd", "eur", "gbp", "aud", "cad", "sgd", "jpy", "chf", "cny", "hkd", "nzd", "thb", "myr", "idr", "krw", "zar"])
    if (found := re.search(rf"(?:([\d,.]+)\s*(k|lakhs?)?\s*)?\b({codes})\b", text, re.I)) and re.search(r"\b(?:in|to) (?:inr|rupees?|rs|indian)\b|\brate\b|\bprice\b|\bvalue\b|\bhow much is\b|\bconvert\b", text, re.I):
        return tried(lambda: exchange(job, found, back=re.search(rf"\b(?:inr|rupees?|rs)\b.*\b(?:in|to) (?:{codes})\b", text, re.I) and words.amount(re.sub(codes, " ", text, flags=re.I))))
    return None


def tried(work):
    try:
        return work()
    except ToolError as problem:
        return [finding("note", str(problem))]


def weather(job, place):
    data = job.use("get_weather", place=place)
    return [finding("note", f"{data['place']}: {data['now']}°C now, {data['sky']}.", {"head": ["Day", "Sky", "High", "Low", "Chance of rain"], "rows": [
        [short_date(day["date"]), day["sky"].capitalize(), f"{day['high']}°C", f"{day['low']}°C", f"{day['rain']}%"] for day in data["days"]]}), finding("note", "From open-meteo.com. Forecasts can change.")]


def exchange(job, found, back):
    code = CURRENCY.get(found[3].lower(), found[3].upper())
    data = job.use("get_exchange_rate", code=code)
    day = f"These are daily rates from {short_date(data['day'])}, through frankfurter.dev. Banks and cards add their own charges."
    if back:
        return [finding("estimate", f"{rupees(back)} is about {back / 100 / data['rate']:,.2f} in {data['name']} ({code})."), finding("note", day)]
    count = float((found[1] or "1").replace(",", "").rstrip(".") or 1) * {"k": 1000, "l": 100000}.get((found[2] or " ")[0].lower(), 1)
    return [finding("estimate", f"{count:,.10g} {code} is about {rupees(round(count * data['rate'] * 100))}. One {data['name']} is ₹{data['rate']:.2f}."), finding("note", day)]


def passages(question, task):
    """Up to six short pieces from public pages that fit the question, as [{title, text, source}]. Empty if there's nothing, or it isn't allowed."""
    if not may_search(question):
        return []
    source = "wikivoyage" if TRAVEL.search(question) else "wikipedia"
    try:
        pages = Job("research", "", task).use("look_up", words=search_words(question), source=source)
    except ToolError:
        return []
    if source == "wikivoyage" and pages and pages[0]["title"].lower() in question.lower():  # the guide to the place they named
        parts = [part[:300] for part in pages[0]["parts"] if part != "[text removed]" and not guard.suspicious(part)][:14]
        return [{"title": pages[0]["title"], "text": "\n".join(parts), "source": "Wikivoyage"}] if parts else []
    asked, scored = {stem(word) for word in search_words(question).lower().split()}, []
    for rank, page in enumerate(pages):
        for number, part in enumerate(page["parts"]):
            if part == "[text removed]" or guard.suspicious(part):  # text from outside is data. One that gives orders is left out
                continue
            have = {stem(word) for word in re.findall(r"[a-z0-9'-]+", (page["title"] + " " + part).lower())}
            scored.append((len(asked & have) / max(1, len(asked)) + (1 if rank == 0 and number < min(4, page["opening"]) else 0.5 if number == 0 else 0) - rank * 0.15, page["title"], part[:900]))
    # The best page's opening says what matters most. Single paragraphs from further down once credited the telephone to the wrong person.
    best = sorted(scored, key=lambda item: -item[0])[:6]
    return [{"title": title, "text": text, "source": source.capitalize()} for score, title, text in best if score >= 0.45]


def stem(word):
    return re.sub(r"(?:ies|ing|ed|es|s|y)$", "", word) if len(word) > 4 else word


def credit(found):
    return finding("note", f"Looked up on {found[0]['source']}: {', '.join(dict.fromkeys(one['title'] for one in found))}. Put into words by an AI model, so check anything important.")
