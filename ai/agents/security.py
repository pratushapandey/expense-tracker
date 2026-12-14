"""A second look at what a model wrote, before anyone sees it. It has no tools.

It is an extra layer only. Permissions and approvals are enforced in ai/security whatever this says.
"""

import re

from ai.security.guard import holds_secret, suspicious

CLAIM = re.compile(r"\b(?:i|we)(?:'ve| have)?(?: just| already| now)* (?:paid|transferred|sent|approved|deleted|removed|changed|added|created|set up|saved|updated|logged|recharged)\b"
                   r"|\b(?:payment|transfer|request) (?:is|was|has been) (?:made|sent|approved|done|completed?)\b", re.I)


def numbers(text):
    return {found.replace(",", "").rstrip(".").removesuffix(".00").lstrip("0") or "0" for found in re.findall(r"\d[\d,]*(?:\.\d+)?", text)}


def problem(reply, sources, general=False):
    """Why a reply can't be used, or None. Every number in it must be in the sources."""
    if not reply or len(reply) > 3000:
        return "length"
    if holds_secret(reply) or suspicious(reply):
        return "unsafe text"
    if re.search(r"https?://|www\.", reply, re.I):
        return "a link"
    if CLAIM.search(reply):
        return "claimed to have done something"
    if not general and not numbers(reply) <= numbers(sources):
        return "a number that isn't in the records"
    return None
