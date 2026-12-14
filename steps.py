"""The step-by-step log in the logs folder, one file a day. logs/README.md explains the lines.

Pass only fixed words, numbers and names from the code to write(). Nothing a person typed belongs here.
"""

import logging
import os
import time
import traceback
from datetime import datetime, timedelta, timezone

from flask import g, has_app_context

INDIA = timezone(timedelta(hours=5, minutes=30))
KEEP_DAYS = 30
site = None  # the Flask app, set by follow(). Background threads have no current_app.


def write(kind, *parts, person=None):
    """Add a line. A full disk or a read-only folder must never stop the site, so failures are ignored."""
    if site is None:
        return
    now, folder = datetime.now(INDIA), site.config["LOG_DIR"]
    if person is None and has_app_context() and g.get("user"):
        person = g.user["id"]
    words = [f"{now:%Y-%m-%d %H:%M:%S}", kind, *(str(part) for part in parts if part not in (None, "")), *([f"person {person}"] if person else [])]
    line = " | ".join(" ".join(word.replace("|", "/").split()) for word in words) + "\n"
    path = os.path.join(folder, f"{now:%Y-%m-%d}.log")
    try:
        os.makedirs(folder, mode=0o700, exist_ok=True)
        new = not os.path.exists(path)
        # One short write in append mode, so several server processes can share the file.
        with open(os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600), "a", encoding="utf-8") as file:
            file.write(line)
        if new:
            delete_old(folder, now)
    except OSError:
        pass


def delete_old(folder, now):
    oldest = f"{now - timedelta(days=KEEP_DAYS):%Y-%m-%d}.log"
    for name in os.listdir(folder):
        if name.endswith(".log") and name < oldest:
            os.remove(os.path.join(folder, name))


class Errors(logging.Handler):
    """Errors from anywhere in Cashlume. Only the kind and place are kept, because a message can contain what someone typed."""

    def emit(self, record):
        error = record.exc_info and record.exc_info[1]
        place = None
        if error and (frames := traceback.extract_tb(error.__traceback__)):
            ours = [frame for frame in frames if ".venv" not in frame.filename and "site-packages" not in frame.filename] or frames
            place = f"{os.path.basename(ours[-1].filename)}:{ours[-1].lineno} in {ours[-1].name}"
        write("error", str(record.msg).split("\n")[0].replace("%s", "…"), type(error).__name__ if error else None, place)


QUIET = {"static", "healthz", "ai_task", "waiting_sign_in"}  # these repeat every second or so, and say nothing new


def follow(app):
    """Log every page and every error."""
    global site
    site = app
    app.logger.addHandler(Errors(logging.ERROR))

    @app.before_request
    def start():
        g.started = time.perf_counter()

    @app.after_request
    def finish(response):
        from flask import request
        if request.endpoint not in QUIET:
            # The rule, not the address, because an address can hold a reset token.
            rule = request.url_rule.rule if request.url_rule else "unknown address"
            write("page", f"{request.method if request.url_rule else ''} {rule}", (request.endpoint or "").replace("_", " "), response.status_code,
                  f"{(time.perf_counter() - g.get('started', time.perf_counter())) * 1000:.0f} ms")
        return response
