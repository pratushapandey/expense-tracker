"""Turns a short recording into text with Whisper, on this computer. The sound is never saved and never sent anywhere.

It's optional. Without the package or the model file there's simply no microphone button:
    .venv/bin/pip install -r requirements-voice.txt
    .venv/bin/flask get-speech-model
"""

import hashlib
import io
import os
import re
import threading
import urllib.request
import wave
from importlib.util import find_spec
from pathlib import Path

from flask import current_app

from ai.model_provider import in_use

NAME = "ggml-large-v3-turbo-q5_0.bin"
SOURCE = "https://huggingface.co/ggerganov/whisper.cpp/resolve/main/" + NAME
CHECKSUM = "394221709cd5ad1f40c46e6031ca61bce88931e6e088c188294c6d5a55ffa7e2"
RATE, LONGEST, IDLE = 16000, 30, 300  # samples a second, seconds in one recording, and seconds before the model leaves memory
HINT = "₹250, ₹1,500, Swiggy, UPI, EMI, SIP."  # so amounts are written with digits
lock = threading.Lock()
loaded = {"model": None, "timer": None}


class NotHeard(Exception):
    """The message is safe to show."""


def file():
    return Path(os.environ.get("DATA_DIR") or current_app.instance_path) / "speech" / NAME


def ready():
    return find_spec("pywhispercpp") is not None and file().exists()


def unload():
    with lock:
        loaded["model"] = None


def model():
    """Loaded on the first recording, and let go after five quiet minutes, because it takes about 1 GB of memory."""
    if loaded["timer"]:
        loaded["timer"].cancel()
    if not loaded["model"]:
        from pywhispercpp.model import Model
        loaded["model"] = Model(str(file()), print_progress=False, print_realtime=False, redirect_whispercpp_logs_to=None)
    loaded["timer"] = threading.Timer(IDLE, unload)
    loaded["timer"].daemon = True
    loaded["timer"].start()
    return loaded["model"]


def samples(data):
    """The sound as numbers from -1 to 1. Only the plain format our own page records is accepted."""
    import numpy
    try:
        with wave.open(io.BytesIO(data)) as sound:
            if (sound.getnchannels(), sound.getsampwidth(), sound.getframerate()) != (1, 2, RATE) or sound.getnframes() > RATE * (LONGEST + 2):
                raise ValueError
            return numpy.frombuffer(sound.readframes(sound.getnframes()), numpy.int16).astype(numpy.float32) / 32768
    except (wave.Error, EOFError, ValueError):
        raise NotHeard("That recording couldn't be read. Please try again.") from None


def listen(data):
    """What was said, in the language it was said in."""
    sound = samples(data)
    if len(sound) < RATE // 3 or abs(sound).max() < 0.01:  # given silence, Whisper makes up a "Thank you."
        raise NotHeard("I didn't hear anything. Check your microphone and try again.")
    if not lock.acquire(timeout=20):
        raise NotHeard("I'm still listening to someone else. Please try again in a moment.")
    try:
        in_use()
        text = "".join(part.text for part in model().transcribe(sound, language="auto", audio_ctx=1500 if len(sound) > RATE * 14 else 768, initial_prompt=HINT))
    finally:
        lock.release()
    text = re.sub(r"\[[^\]]*\]|\([^)]*\)", "", text).strip()
    if not re.search(r"\w", text):
        raise NotHeard("I didn't catch that. Please try again.")
    return text[:1000]


def download():
    """Fetch the model once, and keep it only if it's exactly the file we expect."""
    path = file()
    path.parent.mkdir(parents=True, exist_ok=True)
    part, seen = path.with_suffix(".part"), hashlib.sha256()
    with urllib.request.urlopen(SOURCE, timeout=60) as reply, part.open("wb") as out:
        while piece := reply.read(1 << 20):
            seen.update(piece)
            out.write(piece)
    if seen.hexdigest() != CHECKSUM:
        part.unlink()
        raise SystemExit("The download didn't match its checksum, so it was deleted.")
    part.replace(path)
    return path
