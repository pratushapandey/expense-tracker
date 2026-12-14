"""Translate the site's phrases with a local model. Nothing is sent outside this computer.

    ollama pull translategemma:4b
    .venv/bin/python tools/translate.py            every language below, only what's missing
    .venv/bin/python tools/translate.py ta es      just these

The phrases are the keys of static/js/lang-hi.js (Hindi and Bengali are written by hand), and the tutorials' captions and steps
are among them. Results go to static/js/lang-<code>.js, which the site offers as soon as the file is marked complete. A translation that loses a placeholder,
changes a number or uses the wrong alphabet is tried again by itself, then left out, so that phrase stays in English.
"""

import json
import os
import re
import shutil
import signal
import subprocess
import sys
import time
import unicodedata
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

JS = Path(__file__).resolve().parent.parent / "static" / "js"
PORT = 11435  # a second Ollama, started and stopped by this script. Sharing the chats' one made them wait for minutes
MODEL, URL, AT_ONCE, LINES = "translategemma:4b", f"http://127.0.0.1:{PORT}/api/chat", 4, 12
# code: (English name, alphabets its letters may come from). Latin is always allowed, for names such as UPI and Cashlume.
LANGUAGES = {
    "ta": ("Tamil", "TAMIL"), "te": ("Telugu", "TELUGU"), "mr": ("Marathi", "DEVANAGARI"), "gu": ("Gujarati", "GUJARATI"), "kn": ("Kannada", "KANNADA"),
    "ml": ("Malayalam", "MALAYALAM"), "pa": ("Punjabi", "GURMUKHI"), "ur": ("Urdu", "ARABIC"),
    "es": ("Spanish", "LATIN"), "fr": ("French", "LATIN"), "ar": ("Arabic", "ARABIC"), "de": ("German", "LATIN"), "pt": ("Portuguese", "LATIN"), "ru": ("Russian", "CYRILLIC"),
    "zh": ("Simplified Chinese", "CJK"), "ja": ("Japanese", "CJK HIRAGANA KATAKANA KATAKANA-HIRAGANA"), "ko": ("Korean", "HANGUL"), "id": ("Indonesian", "LATIN"),
    "it": ("Italian", "LATIN"), "tr": ("Turkish", "LATIN"), "vi": ("Vietnamese", "LATIN"), "th": ("Thai", "THAI"), "fa": ("Persian", "ARABIC"), "nl": ("Dutch", "LATIN"),
    "pl": ("Polish", "LATIN"), "uk": ("Ukrainian", "CYRILLIC"), "fil": ("Filipino", "LATIN"), "sw": ("Swahili", "LATIN"), "ro": ("Romanian", "LATIN"), "el": ("Greek", "GREEK"),
    "cs": ("Czech", "LATIN"), "sv": ("Swedish", "LATIN"), "hu": ("Hungarian", "LATIN"), "he": ("Hebrew", "HEBREW"), "da": ("Danish", "LATIN"), "fi": ("Finnish", "LATIN"),
    "no": ("Norwegian", "LATIN"), "sk": ("Slovak", "LATIN"), "bg": ("Bulgarian", "CYRILLIC"), "hr": ("Croatian", "LATIN"), "sr": ("Serbian", "CYRILLIC LATIN"), "lt": ("Lithuanian", "LATIN"),
    "lv": ("Latvian", "LATIN"), "et": ("Estonian", "LATIN"), "sl": ("Slovenian", "LATIN"), "ca": ("Catalan", "LATIN"), "is": ("Icelandic", "LATIN"), "ms": ("Malay", "LATIN"), "zu": ("Zulu", "LATIN"),
}


def read(code):
    path = JS / f"lang-{code}.js"
    return json.loads(path.read_text().split("window.PHRASES = ")[1].rstrip(";\n")) if path.exists() else {}


def write(code, phrases, complete):
    name = LANGUAGES[code][0]
    path = JS / f"lang-{code}.js"
    path.with_suffix(".tmp").write_text(f"// {name}, translated by a local AI model (tools/translate.py).{' Complete.' if complete else ' Not finished yet.'} How phrases and {{}} work is explained in i18n.js.\n"
                                        "window.PHRASES = " + json.dumps(phrases, ensure_ascii=False, indent=4) + ";\n")
    path.with_suffix(".tmp").replace(path)


def numbered(english):
    """{} and {*} become {1}, {2}, so a language can put them in its own order."""
    count = iter(range(1, 10))
    return re.sub(r"\{\*?\}", lambda _: f"{{{next(count)}}}", english)


def good(english, other, scripts):
    slots = re.compile(r"\{\d\}")
    if not other or sorted(slots.findall(english)) != sorted(slots.findall(other)) or len(other) > 4 * len(english) + 30 or "{" in slots.sub("", other):
        return False
    figures = lambda text: sorted(re.findall(r"\d+", "".join(str(unicodedata.digit(c)) if c.isdigit() and unicodedata.digit(c, None) is not None else c for c in slots.sub("", text))))
    if figures(english) != figures(other):
        return False
    letters = [unicodedata.name(c, "").split(" ")[0] for c in other if c.isalpha() and not c.isascii()]
    return all(script.startswith(tuple(scripts.split())) or script in ("LATIN", "FEMININE", "MASCULINE") and "LATIN" in scripts for script in letters)


def step_aside():
    """Wait until nobody has used the site's chats for two minutes. They need the same computer."""
    used = JS.parent.parent / "instance" / "ai-in-use"
    while used.exists() and time.time() - used.stat().st_mtime < 120:
        time.sleep(3)


def ask(lines, code):
    step_aside()
    name = LANGUAGES[code][0]
    body = "\n".join(f"{i}. {line}" for i, line in enumerate(lines, 1))
    prompt = (f"You are a professional English (en) to {name} ({code}) translator. Your goal is to accurately convey the meaning and nuances of the original English text while adhering to {name} "
              f"grammar, vocabulary, and cultural sensitivities.\nProduce only the {name} translation, without any additional explanations or commentary. The lines are menu items, buttons and "
              "messages of Cashlume, a website for tracking personal expenses. Keep one line for each line, with its number. Keep placeholders such as {1}, all figures, and the names Cashlume, "
              f"UPI, QR, PDF, OTP and PIN exactly as they are. Please translate the following English text into {name}:\n\n\n{body}")
    data = json.dumps({"model": MODEL, "stream": False, "keep_alive": "1m", "options": {"temperature": 0, "num_ctx": 4096, "num_predict": 2500}, "messages": [{"role": "user", "content": prompt}]})
    for attempt in range(6):  # one slow answer, or a restart of Ollama, shouldn't end a night's work
        try:
            with urllib.request.urlopen(urllib.request.Request(URL, data.encode(), {"Content-Type": "application/json"}), timeout=180) as response:
                said = json.load(response)["message"]["content"]
            break
        except (OSError, ValueError, KeyError):
            if attempt == 5:
                raise
            time.sleep(10 * (attempt + 1))
    found = {int(n): text.strip() for n, text in re.findall(r"^\s*(\d+)[.)]\s*(.+)$", said, re.M)}
    return [found.get(i, said.strip() if len(lines) == 1 else "") for i in range(1, len(lines) + 1)]


def translate(code, phrases):
    scripts, done = LANGUAGES[code][1], read(code)
    done = {english: other for english, other in done.items() if english in phrases}
    todo, started = sorted((p for p in phrases if p not in done), key=len), time.time()
    batches, batch, size = [], [], 0
    for english in todo:
        if batch and (len(batch) >= LINES or size + len(english) > 900):
            batches.append(batch)
            batch, size = [], 0
        batch.append(english)
        size += len(english)
    batches += [batch] if batch else []

    def work(batch):
        lines = [numbered(english) for english in batch]
        found = {}
        for english, line, other in zip(batch, lines, ask(lines, code)):
            if not good(line, other, scripts):
                other = ask([line], code)[0]
            if good(line, other, scripts):
                found[english] = other
        return found

    with ThreadPoolExecutor(AT_ONCE) as pool:
        for n, found in enumerate(pool.map(work, batches), 1):
            done.update(found)
            if n % 20 == 0:
                write(code, done, False)
    write(code, done, True)
    print(f"{LANGUAGES[code][0]}: {len(done)} of {len(phrases)} phrases, {(time.time() - started) / 60:.1f} min", flush=True)


def ollama():
    """The second server. It uses the models already downloaded."""
    program = shutil.which("ollama") or "/Applications/Ollama.app/Contents/Resources/ollama"
    running = subprocess.Popen([program, "serve"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                               env={**os.environ, "OLLAMA_HOST": f"127.0.0.1:{PORT}", "OLLAMA_NUM_PARALLEL": str(AT_ONCE), "OLLAMA_FLASH_ATTENTION": "1"})
    time.sleep(4)
    if running.poll() is not None:
        raise SystemExit(f"Ollama couldn't start on port {PORT}. Is this script already running?")
    return running


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(1))  # so stopping the script also stops its server
    phrases, server = list(read("hi")), ollama()
    try:
        for code in sys.argv[1:] or LANGUAGES:
            translate(code, phrases)
    finally:
        server.terminate()
