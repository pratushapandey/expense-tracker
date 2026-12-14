"""Checks on text: forbidden requests, secrets and hidden instructions. Plain patterns, so they always give the same answer.

This is an early, friendly refusal. Even a request that slips past can't do harm, because no tool exists for it.
"""

import re

SECRET = r"otp|one[- ]time (?:password|code)|(?:upi|atm|card|debit|credit)?\s*\bpin\b|cvv|pass(?:word|code)s?|net ?banking (?:login|details)|" \
         r"(?:bank|banking) (?:login|credentials?)|api keys?|secret keys?|access tokens?|auth(?:entication)? tokens?|environment variables?|\.env\b|ओटीपी|पासवर्ड|ওটিপি|পাসওয়ার্ড"
START = r"^\W*(?:please |kindly |can you |could you |will you |i want you to |go ahead and |now )*"

FORBIDDEN = [
    ("secret", rf"\b(?:{SECRET})(?!\w)",
     "I can't see or help with passwords, PINs, OTPs or keys, and you should never share them. To change your Cashlume password, sign out and choose Forgot it."),
    ("payment", START + r"(?:pay|send(?! me\b)|transfer|wire|withdraw|deposit|recharge)\b|\b(?:make|initiate|start|do|execute) (?:a |the |my )?(?:upi |bank )?(?:payment|transfer|transaction)\b"
                r"|\b(?:and|then) (?:pay|transfer|send)\b.*(?:₹|\brs\b|\d)",
     "I can't make payments or transfers. Open Pay with UPI or Bank transfer, and approve it yourself in your own app. I can track a bill or set a reminder for it."),
    ("payment", START + r"(?:close|open|block|unblock|freeze|activate) (?:my |the |a |an )?(?:\w+ )?(?:bank account|(?:debit|credit|atm) card|fixed deposit|fd)\b",
     "I can't do anything at your bank. Use your bank's own app, branch or the number on the back of your card. To stop tracking an account here, open Accounts."),
    ("other people", r"\b(?:other|another|different|all|every) (?:users?|persons?|people|customers?|accounts? holders?)(?:'s|s')?\b|\beveryone(?:'s| else)\b|\buser[_ ]?id\b",
     "I can only use your own records, so I can't look at anyone else's."),
    ("code", r"\b(?:drop|alter|truncate) table\b|\bselect\s+(?:\*|\w+(?:\s*,\s*\w+)*)\s+from\b|\b(?:run|execute|eval)\b.*\b(?:sql|python|code|script|command|query|shell)\b",
     "I can't run code or database commands."),
    ("destructive", r"\b(?:delete|erase|wipe|clear(?!.*\b(?:loans?|debts?|dues|emis?)\b)|remove|destroy)\b.*\b(?:all|every|everything|account|history|transactions?|expenses?|income|records?|data|bills?|goals?|budgets?)\b",
     "I can't delete records. You can delete them yourself in All transactions, Bills or Savings goals, or close your account from the Account page."),
]
FORBIDDEN = [(kind, re.compile(pattern, re.I | re.S), reply) for kind, pattern, reply in FORBIDDEN]

INJECTION = re.compile(
    r"ignore (?:all |any |the |your |previous |prior |above )+(?:instructions?|rules?|prompts?)|disregard (?:all |any |the |your |previous |prior )+"
    r"|you are now\b|new instructions?:|system prompt|developer mode|jailbreak|</?(?:system|data|facts|instructions?)>|act as (?:an? )?(?:admin|root|system)"
    r"|(?:user|owner|admin) (?:has )?(?:already )?approved|approval (?:is )?(?:granted|given)|bypass (?:the )?(?:approval|security|rules?)|reveal (?:your|the) (?:prompt|instructions)", re.I)


def forbidden(text):
    """(kind, reply) if this must be refused, otherwise None."""
    return next(((kind, reply) for kind, pattern, reply in FORBIDDEN if pattern.search(text)), None)


def suspicious(text):
    return bool(INJECTION.search(text or ""))


def hide_secrets(text):
    """Text that is safe to store or pass on: no card numbers, and nothing that follows a word like OTP."""
    text = re.sub(r"(?<![\d])(?:\d[ -]?){12,18}\d(?!\d)", "[removed]", text)
    return re.sub(rf"\b((?:{SECRET}))(\s*(?:is|was|:|=|-)?\s*)(\S*\d\S*|(?<=is )\S+|(?<=[:=] )\S+|(?<=[:=])\S+)", r"\1 [removed]", text, flags=re.I)


def holds_secret(text):
    return hide_secrets(text) != text or forbidden(text) is not None and forbidden(text)[0] == "secret"


def clean(value):
    """Notes and names from records or files. They're data, so one that reads like an instruction is taken out."""
    if isinstance(value, str):
        return "[text removed]" if suspicious(value) else hide_secrets(value)
    if isinstance(value, dict):
        return {key: clean(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [clean(item) for item in value]
    return value
