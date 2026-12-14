"""The languages in the Language menu. One is offered once static/js/lang-<code>.js is complete.

Hindi and Bengali are written by hand. The others are translated by a local AI model: see tools/translate.py.
"""

import json
from functools import lru_cache
from pathlib import Path

JS = Path(__file__).parent / "static" / "js"
NAMES = {
    "en": "English", "hi": "हिन्दी", "bn": "বাংলা", "ta": "தமிழ்", "te": "తెలుగు", "mr": "मराठी", "gu": "ગુજરાતી", "kn": "ಕನ್ನಡ", "ml": "മലയാളം", "pa": "ਪੰਜਾਬੀ", "ur": "اردو",
    "ar": "العربية", "bg": "Български", "ca": "Català", "cs": "Čeština", "da": "Dansk", "de": "Deutsch", "el": "Ελληνικά", "es": "Español", "et": "Eesti", "fa": "فارسی", "fi": "Suomi",
    "fil": "Filipino", "fr": "Français", "he": "עברית", "hr": "Hrvatski", "hu": "Magyar", "id": "Bahasa Indonesia", "is": "Íslenska", "it": "Italiano", "ja": "日本語", "ko": "한국어",
    "lt": "Lietuvių", "lv": "Latviešu", "ms": "Bahasa Melayu", "nl": "Nederlands", "no": "Norsk", "pl": "Polski", "pt": "Português", "ro": "Română", "ru": "Русский", "sk": "Slovenčina", "sl": "Slovenščina",
    "sr": "Српски", "sv": "Svenska", "sw": "Kiswahili", "th": "ไทย", "tr": "Türkçe", "uk": "Українська", "vi": "Tiếng Việt", "zh": "简体中文", "zu": "isiZulu",
}
BY_HAND = ("en", "hi", "bn")
RIGHT_TO_LEFT = ("ar", "fa", "he", "ur")


@lru_cache(maxsize=200)
def finished(code, changed):
    with (JS / f"lang-{code}.js").open() as file:
        return "Complete." in file.readline()


def available():
    """{code: name}, with English and the Indian languages first."""
    found = {}
    for code, name in NAMES.items():
        path = JS / f"lang-{code}.js"
        if code in BY_HAND or path.exists() and finished(code, path.stat().st_mtime_ns):
            found[code] = name
    return found


@lru_cache(maxsize=60)
def read(code, changed):
    return json.loads((JS / f"lang-{code}.js").read_text().split("window.PHRASES = ")[1].rstrip(";\n"))


def phrase(text, code):
    """One phrase on the server, for video subtitles. English if it has no translation."""
    path = JS / f"lang-{code}.js"
    return read(code, path.stat().st_mtime_ns).get(text, text) if code != "en" and path.exists() else text
