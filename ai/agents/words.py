"""Finding dates, amounts and categories in a question. Anything unclear gives None, so it's asked for and never guessed."""

import re
from datetime import date, timedelta

import forecast as ahead
from app import parse_amount

MONTHS = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]
MONTH = r"(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)(?:[a-z]*)"
MONEY = r"(?:₹|\brs\.?|\binr)\s*(\d[\d,]*(?:\.\d{1,2})?)\s*(k|thousand|lakhs?|lacs?)?(?![\w%])"
NUMBER = r"(?<![\d\-/.])(\d[\d,]*(?:\.\d{1,2})?)\s*(k|thousand|lakhs?|lacs?)?(?![\w%\-/])(?! (?:days?|weeks?|months?|years?|jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec))"
DATE = rf"\b\d{{4}}-\d\d-\d\d\b|\b\d{{1,2}}(?:st|nd|rd|th)? (?:of )?{MONTH}\b(?: \d{{4}})?|\b{MONTH} \d{{1,2}}(?:st|nd|rd|th)?\b(?:,? \d{{4}})?"


MONTHLY = re.compile(r"\b(?:a|per|each|every) month\b|\bmonthly\b|\bp\.?m\b|हर महीने|प्रति माह|প্রতি মাসে", re.I)
PAY = r"(?:salary|income|earnings|take[- ]home(?: pay)?|i (?:earn|make|get paid|get))"
GAP = r"(?:\s+(?:is|है|হল|হলো|of|are|was|about|around|nearly|roughly|only|just|rs\.?|inr)|\s*[:=])*\s*"


COUNTS = ["one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve"]
# The few words these sums depend on. \u0900-\u09ff covers both scripts.
HINDI_BENGALI = [(r"हर महीने|प्रति माह|हर माह|महीने में|প্রতি মাসে|মাসে", "a month"), (r"वेतन|सैलरी|तनख्वाह|বেতন|মাইনে", "salary"), (r"लाख|লাখ|লক্ষ", "lakh"),
                 (r"हज़ार|हज़ार|हजार|হাজার", "thousand"), (r"(?:बचा|जमा कर|জমা|বাঁচা)[\u0900-\u09ff]*", "save")]


def plain(text):
    """"50k/month" and "12 LPA" in the words that the patterns know."""
    for pattern, word in HINDI_BENGALI:
        text = re.sub(pattern, f" {word} ", text)
    text = re.sub(rf"\b({'|'.join(COUNTS)})(?= (?:day|week|month|year)s?\b)", lambda found: str(COUNTS.index(found[1].lower()) + 1), text, flags=re.I)
    text = re.sub(r"\s*/\s*(month|year)", r" per \1", text, flags=re.I)
    return re.sub(r"(\d)\s*lpa\b", r"\1 lakh per year", text, flags=re.I)


def income(text):
    """(what they say they earn in a month, the rest of the text). "Save 50K if my salary is 1 lakh" has two amounts, and they mustn't be mixed up."""
    text = plain(text)
    for pattern in (rf"\b(?:my |the |our )?{PAY}{GAP}(?P<sum>{MONEY}|{NUMBER})", rf"(?P<sum>{MONEY}|{NUMBER})\s*(?:rupees |rs )?(?:a month |per month |monthly )?(?:salary|income|take[- ]home)\b"):
        if found := re.search(pattern + r"(?P<year>\s*(?:a|per|each|every)\s+(?:year|annum)|\s*(?:yearly|annually))?(?P<month>\s*(?:a|per|each|every)\s+month|\s*monthly)?", text, re.I):
            paise = amount(found["sum"])
            return paise and (paise // 12 if found["year"] else paise), f"{text[:found.start()]} {text[found.end():]}"
    return None, text


def percent(text):
    found = re.search(r"\b(\d{1,2})\s*(?:%|per ?cent\b)", text, re.I)
    return int(found[1]) if found and int(found[1]) else None


def amount(text):
    """Paise. An amount with ₹ or Rs wins over a bare number."""
    text = plain(text)
    rest = re.sub(rf"{DATE}|\bday \d+|\bdue (?:on |by )?(?:the )?\d+(?:st|nd|rd|th)?", " ", text, flags=re.I)
    found = re.search(MONEY, rest, re.I) or re.search(NUMBER, rest, re.I)
    if not found:
        return None
    paise = parse_amount(found[1])
    times = {"k": 1000, "t": 1000, "l": 100000}[found[2][0].lower()] if found[2] else 1
    return paise and (paise * times if paise * times <= 10_000_000_00 else None)


def category(text, names):
    return next((name for name in sorted(names, key=len, reverse=True) if re.search(rf"\b{re.escape(name)}\b", text, re.I)), None)


def real(year, month, day):
    try:
        return date(year, month, day)
    except ValueError:
        return None


def day(text, today):
    """A single date. One without a year is the next to come."""
    text = plain(text).lower()
    if found := re.search(r"\b(\d{4})-(\d\d)-(\d\d)\b", text):
        return real(*map(int, found.groups()))
    for word, days in (("day after tomorrow", 2), ("tomorrow", 1), ("yesterday", -1), ("today", 0), ("next week", 7)):
        if word in text:
            return today + timedelta(days=days)
    if re.search(r"\bnext month\b", text):
        return ahead.add_months(today, 1)
    if found := re.search(r"\b(?:in|after|within|over)(?: the)?(?: next)?(?: about)? (\d{1,3}) (day|week|month|year)s?\b|\b(\d{1,3}) (day|week|month|year)s? (?:later|from now|from today|time)\b", text):
        found = [part for part in (None, *found.groups()) if part]
        found = [None, *found]
        count, unit = int(found[1]), found[2]
        return ahead.add_months(today, min(count, 600) * (12 if unit == "year" else 1)) if unit in ("month", "year") and count <= 50 else \
            today + timedelta(days=count * (7 if unit == "week" else 1))
    found = re.search(rf"\b(\d{{1,2}})(?:st|nd|rd|th)? (?:of )?{MONTH}\b(?: (\d{{4}}))?", text)
    number, month, year = found.groups() if found else (None, None, None)
    if not found and (found := re.search(rf"\b{MONTH} (\d{{1,2}})(?:st|nd|rd|th)?\b(?!\d)(?:,? (\d{{4}}))?", text)):
        month, number, year = found.groups()
    if found:
        month = MONTHS.index(month) + 1
        when = real(int(year) if year else today.year, month, int(number))
        return when if year or not when or when >= today else real(today.year + 1, month, int(number))
    if found := re.search(rf"\bby (?:the end of )?{MONTH}(?: (\d{{4}}))?\b", text):
        month = MONTHS.index(found[1]) + 1
        year = int(found[2]) if found[2] else today.year + (month < today.month)
        return ahead.add_months(date(year, month, 1), 1) - timedelta(days=1)
    if (number := due_day(text)) and (first := today.replace(day=1)):
        when = ahead.add_months(first, 0, number)
        return when if when >= today else ahead.add_months(first, 1, number)
    return None


def due_day(text):
    """A day of the month, from "due on 5", "on the 5th" or "5th of every month"."""
    found = re.search(r"\bdue (?:on |by )?(?:the )?(?:day )?(\d{1,2})\b|\b(?:on|by) (?:the )?(\d{1,2})(?:st|nd|rd|th)\b|\b(\d{1,2})(?:st|nd|rd|th)\b|\bday (\d{1,2})\b", text, re.I)
    number = found and int(next(part for part in found.groups() if part))
    return number if number and 1 <= number <= 31 else None


def period(text, today):
    """(start, end, label). This month unless the question says otherwise."""
    text, first = text.lower(), today.replace(day=1)
    before = first - timedelta(days=1)
    if "yesterday" in text:
        return today - timedelta(days=1), today - timedelta(days=1), "yesterday"
    if re.search(r"\btoday\b", text):
        return today, today, "today"
    if "last week" in text:
        monday = today - timedelta(days=today.weekday() + 7)
        return monday, monday + timedelta(days=6), "last week"
    if "this week" in text:
        return today - timedelta(days=today.weekday()), today, "this week"
    if found := re.search(r"\b(?:last|past) (\d{1,3}) (day|week|month)s?\b", text):
        count, unit = max(1, int(found[1])), found[2]
        start = ahead.add_months(today, -min(count, 120)) if unit == "month" else today - timedelta(days=count * (7 if unit == "week" else 1) - 1)
        return start, today, f"in the last {count} {unit}{'' if count == 1 else 's'}"
    if re.search(r"\b(?:last|previous) month\b", text):
        return before.replace(day=1), before, "last month"
    if re.search(r"\blast year\b", text):
        return date(today.year - 1, 1, 1), date(today.year - 1, 12, 31), f"in {today.year - 1}"
    if re.search(r"\b(?:this year|year so far|yearly|annual(?:ly)?|year(?:\'s)? (?:summary|report))\b", text):
        return today.replace(month=1, day=1), today, f"in {today.year} so far"
    if found := re.search(rf"\b(?:in|for|during|since) {MONTH}\b(?: (\d{{4}}))?", text):
        month = MONTHS.index(found[1]) + 1
        start = date(int(found[2]) if found[2] else today.year - (month > today.month), month, 1)
        end = today if "since" in text else ahead.add_months(start, 1) - timedelta(days=1)
        if start <= end:
            return start, end, f"{'since' if 'since' in text else 'in'} {start:%B %Y}"
    return first, today, "this month"
