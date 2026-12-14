"""Try Cashlume without an account. Each visitor gets a private made-up account, so nobody sees or spoils anyone else's.

A demo account has no password, so it can't be signed in to again. It goes when the visitor leaves, or after a day.
"""

import secrets
import time

from flask import abort, flash, g, redirect, request, session, url_for

import ai_pages
from app import DEMO, allowed, app, count_attempt, is_demo, sign_in
from database.db import get_db, seed_db

LASTS, MOST = 86400, 100  # seconds, and how many at once
# These send email, change how someone signs in, or could lock a visitor out.
CLOSED_MODULES, CLOSED = ("security_pages", "reminder_pages"), ("save_details", "feedback")


def remove(user):
    ai_pages.forget_progress(user["id"])
    with get_db() as db:
        db.execute("DELETE FROM users WHERE id = ? AND password_hash LIKE ?", (user["id"], f"{DEMO}%"))
        db.execute("DELETE FROM groups WHERE id NOT IN (SELECT group_id FROM members WHERE user_id IS NOT NULL)")


def demos():
    return get_db().execute("SELECT id, password_hash FROM users WHERE password_hash LIKE ?", (f"{DEMO}%",)).fetchall()


def sweep():
    for user in demos():
        if int(user["password_hash"].removeprefix(DEMO)) < time.time() - LASTS:
            remove(user)


@app.route("/demo", methods=["POST"])
def start_demo():
    if g.user:
        return redirect(url_for("dashboard"))
    sweep()
    key = f"demo:{request.remote_addr}"
    if not allowed(key, 10, 60) or len(demos()) >= MOST:
        flash("The demo is busy right now. Try again in an hour, or create a free account.", "error")
        return redirect(url_for("login"))
    count_attempt(key)
    email = f"demo-{secrets.token_hex(8)}@demo.invalid"  # .invalid can never be a real address
    seed_db(email, secrets.token_urlsafe(24))
    with get_db() as db:
        db.execute("UPDATE users SET password_hash = ?, lang = ? WHERE email = ?", (f"{DEMO}{int(time.time())}", session.get("lang"), email))
    sign_in(get_db().execute("SELECT id FROM users WHERE email = ?", (email,)).fetchone()["id"])
    return redirect(url_for("dashboard"))


@app.route("/demo/leave", methods=["POST"])
def leave_demo():
    if not is_demo(g.user):
        abort(404)
    remove(g.user)
    lang = session.get("lang")
    session.clear()
    if lang:
        session["lang"] = lang
    return redirect(url_for("register" if request.form.get("to") == "register" else "landing"))


@app.before_request
def keep_the_demo_safe():
    if request.method != "POST" or not is_demo(g.get("user")) or not request.endpoint:
        return None
    module = app.view_functions[request.endpoint].__module__
    if request.endpoint in CLOSED or module in CLOSED_MODULES:
        why = "That's switched off in the demo. Create a free account to use it."
    elif app.config["AI_SETTINGS"].outside and module in ("ai_pages", "assistant_pages"):  # strangers shouldn't run up the site owner's bill
        why = "The assistant is switched off in the demo. Create a free account to use it."
    else:
        return None
    if request.path.startswith("/api/") or request.is_json or "json" in request.headers.get("Accept", ""):
        return {"error": why}, 403
    flash(why, "error")
    return redirect(url_for("dashboard"))
