"""The Account page, language, the About page and feedback."""

import re
import sqlite3
import time
from urllib.parse import urlsplit

import click
from flask import flash, g, redirect, render_template, request, session, url_for

import mailer
import security_pages
import languages
from app import FEATURES, NO_PASSWORD, allowed, app, count_attempt, login_required, moment, record
from countries import countries, parse_mobile, without_code
from database.db import get_db

KINDS = ["Suggestion", "Problem", "Question", "Praise"]


@app.route("/account")
@login_required
def account():
    places = get_db().execute("SELECT COUNT(*) FROM expenses WHERE user_id = ? AND lat IS NOT NULL", (g.user["id"],)).fetchone()[0]
    return render_template("account.html", countries=countries(), without_code=without_code, places=places, has_password=not g.user["password_hash"].startswith(NO_PASSWORD))


@app.route("/profile")
@app.route("/settings")
def settings():
    return redirect(url_for("account", _anchor="settings"))


@app.route("/settings/details", methods=["POST"])
@login_required
def save_details():
    name, email = request.form.get("name", "").strip()[:80], request.form.get("email", "").strip()
    country = request.form.get("country")
    phone = parse_mobile(request.form.get("phone"), country)
    new_email = email.lower() != g.user["email"].lower()
    if not name:
        flash("Enter your name.", "error")
    elif not phone:
        flash("Enter a mobile number that matches the country you chose.", "error")
    elif len(email) > 254 or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        flash("Enter a valid email address.", "error")
    elif new_email and not security_pages.confirmed():
        pass  # it has already said why
    else:
        try:
            with get_db() as db:
                db.execute("UPDATE users SET name = ?, country = ?, phone = ?, email = ? WHERE id = ?", (name, country, phone, email, g.user["id"]))
                if new_email:  # codes sent to the old address must not count for the new one
                    db.execute("DELETE FROM email_codes WHERE user_id = ?", (g.user["id"],))
        except sqlite3.IntegrityError:
            flash("That email already belongs to another account.", "error")
            return redirect(url_for("account"))
        if new_email:
            if g.user["two_email"]:  # the new address hasn't been shown to receive codes yet
                security_pages.turn_off(g.user, "email")
                if not security_pages.email_ready():
                    flash("Email codes are off, because your email changed. Turn them on again under Security.")
            record(g.user["id"], "Changed the email address")
            mailer.send(app, g.user["email"], "Your Cashlume email was changed",
                        f"Hi {g.user['name']},\n\nYour Cashlume account now uses a different email address, changed on {moment(int(time.time()))}.\n\n"
                        "If this wasn't you, reply to this email straight away.\n\nCashlume\n")
        flash("Your details are saved.")
        heading = session.pop("heading", None)
        if heading and not g.user["phone"]:  # they were on their way somewhere when we asked for the number
            return redirect(heading)
    return redirect(url_for("account"))


@app.route("/language", methods=["POST"])
def set_language():
    lang = request.form.get("lang")
    if lang in languages.available():
        session["lang"] = lang
        if g.user:
            with get_db() as db:
                db.execute("UPDATE users SET lang = ? WHERE id = ?", (lang, g.user["id"]))
    # Back to the same page, using only its path so this can't send anyone to another site.
    page = urlsplit(request.referrer or "")
    path = "/" + page.path.lstrip("/\\")
    return redirect(path + (f"?{page.query}" if page.query else ""))


@app.route("/about")
def about():
    return render_template("about.html", count=len(FEATURES))


@app.route("/feedback", methods=["GET", "POST"])
def feedback():
    if request.method == "POST":
        rating, kind = request.form.get("rating", type=int), request.form.get("kind")
        message, key = request.form.get("message", "").strip()[:2000], f"feedback:{request.remote_addr}"
        if rating not in range(1, 6) or kind not in KINDS or not message:
            flash("Choose a rating and write a few words.", "error")
        elif not allowed(key, 5, 60):
            flash("You've sent a lot of feedback. Please try again in an hour.", "error")
        else:
            count_attempt(key)
            with get_db() as db:
                db.execute("INSERT INTO feedback (user_id, rating, kind, message, at) VALUES (?, ?, ?, ?, ?)",
                           (g.user and g.user["id"], rating, kind, message, int(time.time())))
            if app.config["SMTP_HOST"]:
                mailer.send(app, app.config["MAIL_FROM"], f"Feedback: {kind}, {rating} out of 5",
                            f"{message}\n\nFrom: {g.user['email'] if g.user else 'a guest'}\n")
            flash("Thank you. We read every message.")
            return redirect(url_for("feedback"))
    return render_template("feedback.html", kinds=KINDS)


@app.cli.command("feedback")
def show_feedback():
    """Print the feedback people have sent, newest first."""
    for row in get_db().execute("SELECT f.*, u.email FROM feedback f LEFT JOIN users u ON u.id = f.user_id ORDER BY f.id DESC"):
        print(f"{moment(row['at'])} | {row['rating']}/5 | {row['kind']} | {row['email'] or 'guest'}\n{row['message']}\n")


@app.cli.command("test-email")
@click.argument("to")
def test_email(to):
    """Send a test email, to check the SMTP settings."""
    if not app.config["SMTP_HOST"]:
        print("Email isn't set up yet. Fill in the SMTP_ lines in .env first.")
    elif mailer.send(app, to, "Cashlume email works", "This is a test from Cashlume. Alerts and password resets will arrive like this.\n", wait=True):
        print(f"Sent to {to}. If it isn't in the inbox, look in spam.")
    else:
        print("It couldn't be sent. The reason is above. With Gmail, check the address and that you used an app password.")
