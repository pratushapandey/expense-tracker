"""Countries, their calling codes, and checking mobile numbers against them."""
import re
from functools import lru_cache

import phonenumbers
from phonenumbers import PhoneNumberFormat, PhoneNumberType
from phonenumbers.geodata.locale import LOCALE_DATA

UNNAMED = {"AC": "Ascension Island", "TA": "Tristan da Cunha", "XK": "Kosovo"}
MOBILE = {PhoneNumberType.MOBILE, PhoneNumberType.FIXED_LINE_OR_MOBILE}


def name_of(code):
    if code in UNNAMED:
        return UNNAMED[code]
    names = LOCALE_DATA[code]
    name = names["en"]
    return names[name[1:]] if name.startswith("*") else name


@lru_cache
def countries():
    """Every country as code, name, calling code and an example number, by name."""
    found = []
    for code in phonenumbers.SUPPORTED_REGIONS:
        example = phonenumbers.example_number_for_type(code, PhoneNumberType.MOBILE)
        found.append({"code": code, "name": name_of(code), "dial": f"+{phonenumbers.country_code_for_region(code)}",
                      "example": phonenumbers.format_number(example, PhoneNumberFormat.NATIONAL) if example else ""})
    return sorted(found, key=lambda country: country["name"])


def parse_mobile(text, country):
    """A mobile number from that country with its calling code, such as +919876543210, or None."""
    text = (text or "").strip()
    if country not in phonenumbers.SUPPORTED_REGIONS or not re.fullmatch(r"\+?[\d\s().-]{4,25}", text):
        return None
    try:
        number = phonenumbers.parse(text, country)
    except phonenumbers.NumberParseException:
        return None
    if number.country_code != phonenumbers.country_code_for_region(country):
        return None
    if country == "IN":  # the whole range in use, so a newly opened series is never turned away
        good = re.fullmatch(r"[6-9]\d{9}", str(number.national_number))
    else:
        good = phonenumbers.is_valid_number_for_region(number, country) and phonenumbers.number_type(number) in MOBILE
    return phonenumbers.format_number(number, PhoneNumberFormat.E164) if good else None


def without_code(phone):
    """The number as people write it at home, for showing beside its calling code."""
    return phonenumbers.format_number(phonenumbers.parse(phone), PhoneNumberFormat.NATIONAL).removeprefix("0") if phone else ""
