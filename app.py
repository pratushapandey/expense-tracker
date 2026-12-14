import csv
import hashlib
import json
import io
import os
import re
import secrets
import sqlite3
import sys
import time
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from functools import wraps
from urllib.parse import urlsplit

from dotenv import load_dotenv
from flask import (Flask, Response, abort, flash, g, jsonify, redirect,
                   render_template, request, session, url_for)
from itsdangerous import BadSignature, URLSafeTimedSerializer
from markupsafe import Markup
from werkzeug.exceptions import SecurityError
from werkzeug.middleware.proxy_fix import ProxyFix
from werkzeug.security import check_password_hash, generate_password_hash

import budget
import forecast as ahead
import help_text
import languages
import mailer
import steps
from countries import countries, parse_mobile
from ai import config as ai_config
from database.db import close_db, get_db, init_db, seed_db

CATEGORIES = {
    "Food": "#e8743b",
    "Shopping": "#3b8ee8",
    "Travel": "#2f9e63",
    "Bills": "#6446be",
    "Health": "#d6498f",
    "Other": "#7a7391",
}
# Colours handed to categories that people add themselves.
MORE_COLORS = ["#0f8b8d", "#b07d00", "#8c5a3c", "#c0392b", "#4b6cb7", "#6b8e23"]
INCOME_SOURCES = ["Salary", "Freelance", "Business", "Interest", "Gift", "Refund", "Other"]
# The navbar's Features menu. "page" is the function that shows the feature.
FEATURES = {
    "safe-to-spend": {"name": "Safe to spend today", "about": "One number to check each morning", "page": "safe_to_spend"},
    "can-i-afford-it": {"name": "Can I afford it?", "about": "Check a price before you buy", "page": "afford"},
    "pay": {"name": "Pay with UPI", "about": "Scan, pay or get paid, and log it", "page": "pay"},
    "bank-transfer": {"name": "Bank transfer", "about": "Account and IFSC, checked and logged", "page": "bank_transfer"},
    "recharge": {"name": "Mobile recharge", "about": "Recharge, log it, know when it ends", "page": "recharge"},
    "add-expense": {"name": "Add an expense", "about": "Log cash, card or anything else", "page": "add_expense"},
    "accounts": {"name": "Accounts and cards", "about": "Balances that move as you spend", "page": "accounts"},
    "income": {"name": "Income", "about": "Money in against money out", "page": "income"},
    "transactions": {"name": "All transactions", "about": "Search, tag and tidy up", "page": "transactions"},
    "goals": {"name": "Savings goals", "about": "Trips, gadgets and an emergency fund", "page": "goals"},
    "pocket-money": {"name": "Pocket money", "about": "Allowances for children, week by week", "page": "pocket_money"},
    "bills": {"name": "Bills", "about": "See what's due and set it aside", "page": "bills"},
    "recurring": {"name": "Recurring payments", "about": "Subscriptions, price rises and repeats", "page": "recurring"},
    "forecast": {"name": "30-day forecast", "about": "See a shortage before it happens", "page": "forecast"},
    "insights": {"name": "Health score", "about": "Your habits, scored and explained", "page": "insights"},
    "net-worth": {"name": "Net worth and loans", "about": "What you own, owe and when it clears", "page": "worth"},
    "cibil-score": {"name": "CIBIL score", "about": "Track it and see what helps", "page": "credit_score"},
    "future": {"name": "Future simulator", "about": "Small changes over many years", "page": "future"},
    "split": {"name": "Split with friends", "about": "A UPI code for each person's share", "page": "split"},
    "groups": {"name": "Groups and trips", "about": "Shared costs, budgets and settling up", "page": "groups"},
    "monthly-story": {"name": "Monthly story", "about": "What changed, why and what to try", "page": "monthly_story"},
    "scam-check": {"name": "Scam checker", "about": "Paste a message, see the warning signs", "page": "scam_check"},
    "charts": {"name": "Spending charts", "about": "See where it went, for any dates", "page": "charts"},
    "budget": {"name": "Budget and limits", "about": "Cap the month or a single category", "page": "limits"},
    "currency": {"name": "Currency converter", "about": "Today's rates, in rupees", "page": "currency"},
    "reports": {"name": "Reports", "about": "PDF and Excel, April to March", "page": "reports"},
    "import": {"name": "Import a statement", "about": "From your bank or UPI app", "page": "statement"},
    "export": {"name": "Download your data", "about": "Expenses and income as CSV files", "page": "export"},
}
# AI has its own highlighted menu, in this order. Both need sign-in. The assistant is the chat button, not a page.
AI_PAGES = {
    "autopilot": {"name": "Autopilot", "about": "AI that does routine jobs on time", "page": "autopilot"},
    "money-ai-team": {"name": "Money AI Team", "about": "Say your goal, AI plans the rest", "page": "money_ai_team"},
}
CHAT = {"assistant": {"name": "the assistant", "page": "dashboard"}}
# Signed-in people without a mobile number can still reach these. Everything else asks for it first.
NO_PHONE_NEEDED = {"static", "landing", "login", "register", "logout", "account", "settings", "save_details", "set_language", "tutorials", "tutorial", "subtitles",
                   "about", "feedback", "help_centre", "terms", "privacy", "cookies", "delete_account", "security", "freeze", "freeze_code",
                   "sign_out_device", "waiting_sign_in", "answer_sign_in", "stop_reminders", "forgot_password", "reset_password", "healthz",
                   "robots", "sitemap", "favicon"}
INDIA = timezone(timedelta(hours=5, minutes=30))
ACCOUNT_KINDS = ("Bank account", "Credit card")
MAX_AMOUNT = 10_000_000_00  # one crore rupees, in paise


def load_secret_key(folder):
    """Use SECRET_KEY if it is set, otherwise create one and keep it out of Git."""
    if os.environ.get("SECRET_KEY"):
        return os.environ["SECRET_KEY"]
    path = os.path.join(folder, "secret_key")
    try:
        with open(path, "x") as file:
            file.write(secrets.token_hex(32))
        os.chmod(path, 0o600)
    except FileExistsError:
        pass
    with open(path) as file:
        return file.read()


load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"))

app = Flask(__name__)
data_dir = os.environ.get("DATA_DIR") or app.instance_path
os.makedirs(data_dir, exist_ok=True)
app.config.update(
    DATABASE=os.path.join(data_dir, "cashlume.db"),
    LOG_DIR=os.environ.get("LOG_DIR") or os.path.join(os.environ.get("DATA_DIR") or app.root_path, "logs"),
    SECRET_KEY=load_secret_key(data_dir),
    SITE_URL=(os.environ.get("SITE_URL") or "http://127.0.0.1:5001").rstrip("/"),
    SMTP_HOST=os.environ.get("SMTP_HOST"),
    SMTP_PORT=int(os.environ.get("SMTP_PORT") or 587),
    SMTP_USER=os.environ.get("SMTP_USER"),
    # Google shows app passwords with spaces in them, which aren't part of the password.
    SMTP_PASSWORD="".join(os.environ.get("SMTP_PASSWORD", "").split()) if os.environ.get("SMTP_HOST") == "smtp.gmail.com" else os.environ.get("SMTP_PASSWORD"),
    MAIL_FROM=os.environ.get("MAIL_FROM") or "support@cashlum.com",
    COMPANY_ADDRESS=os.environ.get("COMPANY_ADDRESS") or "[Registered address]",
    COMPANY_CITY=os.environ.get("COMPANY_CITY") or "[City, State]",
    GRIEVANCE_OFFICER=os.environ.get("GRIEVANCE_OFFICER") or "[Grievance Officer name]",
    AI_ENABLED=os.environ.get("AI_ENABLED", "").strip().lower() not in ("0", "no", "false", "off"),
    AI_SETTINGS=ai_config.load(),
    # Some hosts, such as PythonAnywhere, don't let a website use threads. Then replies, emails and due jobs run during a visit instead.
    BACKGROUND_THREADS=os.environ.get("BACKGROUND_THREADS", "").strip().lower() not in ("0", "no", "false", "off"),
    MAX_CONTENT_LENGTH=64 * 1024,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_HTTPONLY=True,
)
steps.follow(app)
if app.config["SITE_URL"].startswith("https://"):
    # Online, the host's proxy handles https and passes the visitor's details along.
    app.config.update(SESSION_COOKIE_SECURE=True, TRUSTED_HOSTS=[urlsplit(app.config["SITE_URL"]).hostname])
    app.wsgi_app = ProxyFix(app.wsgi_app)
app.teardown_appcontext(close_db)
with app.app_context():
    init_db()


@app.cli.command("seed-demo")
def seed_demo():
    """Create a demo account filled with sample spending."""
    password = secrets.token_urlsafe(9)
    seed_db("demo@example.com", password)
    print(f"Sign in as demo@example.com with the password {password}")


# ------------------------------------------------------------------ #
# Helpers                                                             #
# ------------------------------------------------------------------ #

@app.template_filter()
def rupees(paise):
    """Format paise with Indian digit grouping, such as ₹1,25,000.50."""
    whole, part = divmod(abs(int(paise)), 100)
    digits = str(whole)
    head, tail = digits[:-3], digits[-3:]
    if head:
        tail = re.sub(r"(?<=\d)(?=(\d\d)+$)", ",", head) + "," + tail
    return ("-" if paise < 0 else "") + "₹" + tail + (f".{part:02d}" if part else "")


@app.template_filter()
def short_date(value):
    """Show a stored date as 5 Dec, adding the year if it isn't this year."""
    day = date.fromisoformat(value) if isinstance(value, str) else value
    return f"{day.day} {day:%b}" + ("" if day.year == date.today().year else f" {day.year}")


def parse_amount(text):
    """Turn text such as "1,250.50" into paise, or None if it is not a valid amount."""
    text = (text or "").replace(",", "").strip()
    if not re.fullmatch(r"\d{1,9}(\.\d{1,2})?", text, re.ASCII):
        return None
    try:
        paise = int(Decimal(text) * 100)
    except InvalidOperation:
        return None
    return paise if 0 < paise <= MAX_AMOUNT else None


def parse_phone(text):
    """An Indian mobile number as ten digits, or None. A +91 or 0 in front is fine."""
    digits = re.sub(r"^(\+?91|0)(?=\d{10}$)", "", re.sub(r"[\s()-]", "", text or ""))
    return digits if re.fullmatch(r"[6-9]\d{9}", digits, re.ASCII) else None


def amount_problem(otherwise, *texts):
    """What to tell someone whose amount was refused. A number that's too large isn't "below zero", so it gets its own message."""
    for text in texts:
        plain = (text or "").replace(",", "").strip()
        if re.fullmatch(r"\d+(\.\d*)?", plain, re.ASCII) and Decimal(plain) * 100 > MAX_AMOUNT:
            return "The most you can enter is ₹1,00,00,000 (one crore)."
    return otherwise


def optional_threshold(text):
    """(amount, valid) for a box that may be left empty."""
    if not (text or "").strip():
        return None, True
    amount = parse_amount(text)
    return amount, amount is not None


def parse_date(text):
    try:
        return date.fromisoformat(text or "")
    except ValueError:
        return None


def read_day(future="The date can't be in the future."):
    """(day, error) from a form. Only a form without a date box means today: a date we can't read is never swapped for another one."""
    if (text := request.form.get("date")) is None:
        return date.today(), None
    day = parse_date(text.strip())
    if day is None or day.year < 2000:
        return None, "Enter a real date from the year 2000 onwards."
    return (None, future) if day > date.today() else (day, None)


def csrf_token():
    if "csrf" not in session:
        session["csrf"] = secrets.token_urlsafe(32)
    return session["csrf"]


@app.context_processor
def template_helpers():
    return {
        "user": g.get("user"),
        "year": date.today().year,
        "categories": categories(),
        "features": FEATURES,
        "ai_pages": AI_PAGES | CHAT,
        "ai_menu": AI_PAGES if app.config["AI_ENABLED"] else {},
        "ai_news": ai_pages.news,
        "languages": languages.available(),
        "right_to_left": languages.RIGHT_TO_LEFT,
        "by_hand": languages.BY_HAND,
        "lang": language(),
        "my_accounts": user_accounts,
        "last_account": last_account,
        "csrf_token": csrf_token,
        "demo": is_demo(g.get("user")),
        "csrf_field": lambda: Markup('<input type="hidden" name="csrf_token" value="{}">').format(csrf_token()),
    }


def language():
    """The signed-in person's choice, or this browser's."""
    chosen = (g.user["lang"] if g.get("user") else None) or session.get("lang")
    return chosen if chosen in languages.available() else "en"


@app.before_request
def load_user():
    g.user = None
    if request.endpoint == "static":
        return
    if "user_id" in session:
        user = get_db().execute("SELECT * FROM users WHERE id = ?", (session["user_id"],)).fetchone()
        # Changing the password signs out every other device.
        if user and session.get("password") == fingerprint(user) and known_device(user["id"]):
            g.user = user
    if g.user and request.endpoint in ("statement", "save_import"):
        request.max_content_length = 6 * 1024 * 1024  # statements are larger than any other form
    if request.endpoint == "ai_speech":
        request.max_content_length = 1100 * 1024  # 30 seconds of sound, from visitors too
    if g.user and request.endpoint == "ai_document":
        request.max_content_length = 6 * 1024 * 1024
    if g.user and request.endpoint == "scan_receipt":
        request.max_content_length = 4 * 1024 * 1024
    if request.method not in ("GET", "HEAD", "OPTIONS"):
        sent = request.form.get("csrf_token") or request.headers.get("X-CSRF-Token", "")
        if not secrets.compare_digest(sent.encode(), session.get("csrf", "").encode()) or not sent:
            abort(400, "This page was open too long. Go back, refresh it and try again.")
    if g.user and g.user["frozen"] and (request.method not in ("GET", "HEAD", "OPTIONS") or request.endpoint in DOWNLOADS) \
            and request.endpoint not in ("freeze", "freeze_code", "logout", "sign_out_device"):
        if request.path.startswith("/api/"):
            return jsonify(error="Your account is frozen. Unfreeze it on the Security page first."), 403
        flash("Your account is frozen, so nothing was changed. Unfreeze it here first.", "error")
        return redirect(url_for("security"))
    if g.user and not g.user["phone"] and request.endpoint not in NO_PHONE_NEEDED and request.endpoint:
        if request.path.startswith("/api/"):
            return jsonify(error="Add your mobile number on the Account page first."), 403
        if request.method == "GET":
            session["heading"] = request.full_path.rstrip("?")
        flash("Add your mobile number to start using Cashlume.", "error")
        return redirect(url_for("account"))


@app.after_request
def tell_script_where_next(response):
    """save-password.js signs in with fetch, so it needs the next page's address instead of a redirect."""
    if request.headers.get("X-Sign-In") and 300 <= response.status_code < 400:
        response.status_code, response.data, response.mimetype = 200, json.dumps({"next": response.headers.pop("Location")}), "application/json"
    return response


DOWNLOADS = ("export_expenses", "export_income", "report_xlsx")


def device_hash(token):
    return hashlib.sha256(token.encode()).hexdigest()


def known_device(owner):
    """Signing a device out removes its row. Devices that haven't been used for 30 days are signed out too."""
    db, now = get_db(), int(time.time())
    row = db.execute("SELECT * FROM devices WHERE token_hash = ? AND user_id = ? AND seen > ?",
                     (device_hash(session.get("device", "")), owner, now - 30 * 86400)).fetchone()
    if row and now - row["seen"] > 600:
        with db:
            db.execute("UPDATE devices SET seen = ? WHERE id = ?", (now, row["id"]))
    return row is not None


def device_label(agent):
    """Turn a browser's long description into something like "Chrome on Mac"."""
    browser = next((name for mark, name in (("Edg", "Edge"), ("OPR/", "Opera"), ("SamsungBrowser", "Samsung Internet"), ("Firefox", "Firefox"),
                                            ("FxiOS", "Firefox"), ("CriOS", "Chrome"), ("Chrome", "Chrome"), ("Safari", "Safari")) if mark in agent), "A browser")
    system = next((name for mark, name in (("iPhone", "iPhone"), ("iPad", "iPad"), ("Android", "Android"), ("Windows", "Windows"),
                                           ("Mac OS", "Mac"), ("CrOS", "Chromebook"), ("Linux", "Linux")) if mark in agent), "an unknown device")
    return f"{browser} on {system}"


def record(owner, what):
    steps.write("account", what, person=owner)
    with get_db() as db:
        db.execute("INSERT INTO activity (user_id, what, at) VALUES (?, ?, ?)", (owner, what, int(time.time())))
        db.execute("DELETE FROM activity WHERE at < ?", (int(time.time()) - 180 * 86400,))


@app.template_filter()
def moment(seconds):
    """When something happened, in Indian time."""
    when = datetime.fromtimestamp(seconds, INDIA)
    return f"{when.day} {when:%b %Y, %H:%M} IST"


def ask_to_sign_in():
    """Send a guest to sign in, remembering the feature so they come straight back to it."""
    slug = {"set_budget": "safe-to-spend", "add_expense": "add-expense", "add_bill": "bills", "split": "split",
            "charts": "charts", "limits": "budget", "export_expenses": "export",
            "export_income": "export", "add_income": "income", "add_category": "transactions", "add_goal": "goals",
            "set_balance": "forecast", "start_challenge": "insights", "add_holding": "net-worth",
            "add_account": "accounts", "move_money": "accounts", "add_recharge": "recharge", "add_pocket": "pocket-money", "add_score": "cibil-score", "ask": "assistant", "allow_assistant": "assistant", 
            "autopilot": "autopilot", "switch_automation": "autopilot", "run_automation": "autopilot", "money_ai_team": "money-ai-team",
            "add_group": "groups", "report_xlsx": "reports"}.get(request.endpoint)
    return redirect(url_for("login", feature=slug))


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if g.user is None:
            return ask_to_sign_in()
        return view(*args, **kwargs)
    return wrapped


def user_id():
    """The signed-in person's id. It's None for guests, which matches no rows."""
    return g.user["id"] if g.get("user") else None


def wanted_feature():
    """The feature someone was heading for when asked to sign in, or None."""
    slug = request.args.get("feature")
    return slug if slug in FEATURES or app.config["AI_ENABLED"] and slug in AI_PAGES | CHAT else None


def after_sign_in():
    if session.get("joining"):  # they followed a group invite
        return redirect(url_for("join_group", token=session.pop("joining")))
    slug = wanted_feature()
    if slug in CHAT:  # they asked for something in the chat, so it opens for them
        return redirect(url_for("dashboard", _anchor="chat"))
    return redirect(url_for((FEATURES | AI_PAGES)[slug]["page"] if slug else "dashboard"))


def fingerprint(user):
    """Changes whenever the password does, without giving anything away about it."""
    return hashlib.sha256(user["password_hash"].encode()).hexdigest()[:20]


def sign_in(new_id):
    user = get_db().execute("SELECT * FROM users WHERE id = ?", (new_id,)).fetchone()
    joining, lang = session.get("joining"), session.get("lang")
    session.clear()
    if lang:
        session["lang"] = lang
    if joining:
        session["joining"] = joining
    session["user_id"] = new_id
    session["password"] = fingerprint(user)
    session["device"] = secrets.token_urlsafe(24)
    name = device_label(request.user_agent.string)
    with get_db() as db:
        db.execute("DELETE FROM devices WHERE seen < ?", (int(time.time()) - 30 * 86400,))
        db.execute("INSERT INTO devices (user_id, token_hash, name, seen) VALUES (?, ?, ?, ?)",
                   (new_id, device_hash(session["device"]), name, int(time.time())))
    before = [row["what"] for row in get_db().execute("SELECT what FROM activity WHERE user_id = ? AND what LIKE 'Signed in on %'", (new_id,))]
    record(new_id, f"Signed in on {name}")
    if before and f"Signed in on {name}" not in before:
        mailer.send(app, user["email"], "New sign-in to your Cashlume account", render_template(
            "new_device_email.txt", name=user["name"], device=name, when=moment(int(time.time())),
            link=app.config["SITE_URL"] + url_for("security")))


def finish_sign_in(row_id):
    """Sign in, or ask for a code first if two-step sign-in is on."""
    row = get_db().execute("SELECT * FROM users WHERE id = ?", (row_id,)).fetchone()
    if security_pages.ways(row):
        security_pages.begin_second_step(row)
        return redirect(url_for("second_step", feature=wanted_feature()))
    sign_in_keeping_messages(row_id)
    return after_sign_in()


def allowed(key, limit, minutes):
    """Has this key been counted fewer than `limit` times recently?"""
    db = get_db()
    with db:
        db.execute("DELETE FROM attempts WHERE at < ?", (int(time.time()) - 3600,))
    count = db.execute("SELECT COUNT(*) FROM attempts WHERE key = ? AND at > ?",
                       (key, int(time.time()) - minutes * 60)).fetchone()[0]
    return count < limit


def count_attempt(*keys):
    with get_db() as db:
        db.executemany("INSERT INTO attempts VALUES (?, ?)", [(key, int(time.time())) for key in keys])


def read_expense():
    """Read the expense form. Returns (values, error)."""
    amount = parse_amount(request.form.get("amount"))
    category = request.form.get("category")
    day, wrong_day = read_day()
    if amount is None:
        return None, amount_problem("Enter an amount above zero, such as 250 or 99.50.", request.form.get("amount"))
    if category not in categories():
        return None, "Choose a category."
    if wrong_day:
        return None, wrong_day
    return {"amount": amount, "category": category, "date": day.isoformat(),
            "note": request.form.get("note", "").strip()[:80], "tags": read_tags(request.form.get("tags", ""))}, None


def read_tags(text):
    """Tidy "#Office, lunch lunch" into "office lunch"."""
    return " ".join(dict.fromkeys(re.findall(r"[\w-]{1,20}", text.lower())[:8]))


def categories():
    """The built-in categories plus any the signed-in person has added, with their colours."""
    if "categories" not in g:
        added = get_db().execute("SELECT name, color FROM categories WHERE user_id = ? ORDER BY rowid", (user_id(),))
        g.categories = CATEGORIES | dict(added.fetchall())
    return g.categories


def own_row(table, row_id):
    """Fetch a row that belongs to the signed-in person, or stop with a 404."""
    assert table in ("expenses", "bills", "income", "goals", "holdings", "challenges", "transfers", "recharges", "pockets")
    row = get_db().execute(f"SELECT * FROM {table} WHERE id = ? AND user_id = ?", (row_id, g.user["id"])).fetchone()
    return row or abort(404)


@app.after_request
def protect(response):
    """Tell browsers to run only our own scripts, and never to show us inside another site."""
    response.headers["Content-Security-Policy"] = "; ".join([
        "default-src 'self'", "script-src 'self'", "frame-src 'none'", "connect-src 'self'",
        "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com",
        "font-src 'self' https://fonts.gstatic.com", "img-src 'self' data: blob:", "media-src 'self' blob:",
        "object-src 'none'", "base-uri 'self'", "form-action 'self'", "frame-ancestors 'none'"])
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    if request.endpoint not in ("static", "robots", "sitemap", "favicon", "subtitles"):
        # Records and secret links are never kept by the browser, so the Back button shows nothing after signing out.
        private = g.get("user") or "user_id" in session or not seo.describe()["address"]
        response.headers["Cache-Control"] = "no-store" if private else "private, no-cache"
    if app.config["SESSION_COOKIE_SECURE"]:
        response.headers["Strict-Transport-Security"] = "max-age=31536000"
    return response


@app.errorhandler(400)
@app.errorhandler(404)
@app.errorhandler(413)
@app.errorhandler(500)
def show_error(error):
    if isinstance(error, SecurityError):  # the request named some other website, so no links can be built
        return "Unknown address", 400
    if request.path.startswith("/api/"):
        return jsonify(error=error.description if error.code == 400 else {404: "Not found.", 413: "That file is too large."}.get(error.code, "Something went wrong.")), error.code
    return render_template("error.html", error=error), error.code


# ------------------------------------------------------------------ #
# Public pages                                                        #
# ------------------------------------------------------------------ #

@app.route("/")
def landing():
    return render_template("landing.html")


@app.route("/help")
def help_centre():
    return render_template("help.html", topics=help_text.TOPICS)


@app.route("/cookies")
def cookies():
    return render_template("cookies.html")


@app.route("/terms")
def terms():
    return render_template("terms.html")


@app.route("/privacy")
def privacy():
    return render_template("privacy.html")


# ------------------------------------------------------------------ #
# Accounts                                                            #
# ------------------------------------------------------------------ #

@app.route("/register", methods=["GET", "POST"])
def register():
    if g.user:
        return after_sign_in()
    error = None
    if request.method == "POST":
        name = request.form.get("name", "").strip()[:80]
        email = request.form.get("email", "").strip()
        password, country = request.form.get("password", ""), request.form.get("country")
        phone = parse_mobile(request.form.get("phone"), country)
        if not name:
            error = "Enter your name."
        elif len(email) > 254 or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
            error = "Enter a valid email address."
        elif not phone:
            error = "Enter a mobile number that matches the country you chose."
        elif not 8 <= len(password) <= 200:
            error = "Use a password with at least 8 characters."
        else:
            try:
                with get_db() as db:
                    new_id = db.execute(
                        "INSERT INTO users (name, email, country, phone, password_hash, lang) VALUES (?, ?, ?, ?, ?, ?)",
                        (name, email, country, phone, generate_password_hash(password), session.get("lang"))).lastrowid
            except sqlite3.IntegrityError:
                error = "That email already has an account. Sign in instead."
            else:
                return finish_sign_in(new_id)  # the emailed code also proves the address is theirs
    return render_template("register.html", error=error, countries=countries(), wanted=wanted_feature()), 400 if error else 200


@app.route("/login", methods=["GET", "POST"])
def login():
    if g.user:
        return after_sign_in()
    error = None
    if request.method == "POST":
        email = request.form.get("email", "").strip()
        keys = f"login:{request.remote_addr}:{email.lower()}", f"login:{request.remote_addr}"
        row = get_db().execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
        if not (allowed(keys[0], 10, 15) and allowed(keys[1], 300, 15)):
            error = "Too many tries. Wait 15 minutes, or reset your password."
        elif row and check_password_hash(row["password_hash"], request.form.get("password", "")):
            return finish_sign_in(row["id"])
        else:
            count_attempt(*keys)
            error = "That email and password don't match."
    return render_template("login.html", error=error, wanted=wanted_feature()), 400 if error else 200


# Marks an account that has no password. This can never match one.
NO_PASSWORD = "none:"
DEMO = NO_PASSWORD + "demo:"  # followed by when it was made


def is_demo(user):
    return bool(user) and user["password_hash"].startswith(DEMO)


def sign_in_keeping_messages(new_id):
    messages = session.get("_flashes")
    sign_in(new_id)
    if messages:
        session["_flashes"] = messages


def reset_tokens():
    return URLSafeTimedSerializer(app.config["SECRET_KEY"], salt="password-reset")


@app.route("/forgot-password", methods=["GET", "POST"])
def forgot_password():
    email = request.form.get("email", "").strip()
    if request.method == "POST":
        keys = f"reset:{email.lower()}", f"reset:{request.remote_addr}"
        if allowed(keys[0], 3, 60) and allowed(keys[1], 100, 60):
            count_attempt(*keys)
            row = get_db().execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
            if row:
                token = reset_tokens().dumps([row["id"], fingerprint(row)])
                mailer.send(app, row["email"], "Reset your Cashlume password", render_template(
                    "reset_email.txt", name=row["name"],
                    link=app.config["SITE_URL"] + url_for("reset_password", token=token)))
    # The answer is the same either way, so nobody can use this page to find out who has an account.
    return render_template("forgot.html", sent=request.method == "POST", email=email)


@app.route("/reset-password/<token>", methods=["GET", "POST"])
def reset_password(token):
    try:
        row_id, mark = reset_tokens().loads(token, max_age=30 * 60)
        row = get_db().execute("SELECT * FROM users WHERE id = ?", (row_id,)).fetchone()
    except BadSignature:
        row = None
    if row is None or fingerprint(row) != mark:  # a used link stops matching
        flash("That link has expired or was already used. Ask for a new one.", "error")
        return redirect(url_for("forgot_password"))
    error = None
    if request.method == "POST":
        password = request.form.get("password", "")
        if 8 <= len(password) <= 200:
            with get_db() as db:
                db.execute("UPDATE users SET password_hash = ? WHERE id = ?", (generate_password_hash(password), row_id))
                db.execute("DELETE FROM devices WHERE user_id = ?", (row_id,))
            record(row_id, "Changed the password")
            flash("Your password is changed. Any other devices were signed out.")
            return finish_sign_in(row_id)
        error = "Use a password with at least 8 characters."
    return render_template("reset.html", error=error, email=row["email"]), 400 if error else 200


@app.route("/logout", methods=["POST"])
def logout():
    if is_demo(g.user):
        return demo_pages.leave_demo()  # it has no password, so nobody could come back to it
    with get_db() as db:
        db.execute("DELETE FROM devices WHERE token_hash = ?", (device_hash(session.get("device", "")),))
    session.clear()
    return redirect(url_for("landing"))


@app.route("/account/delete", methods=["POST"])
@login_required
def delete_account():
    if g.user["password_hash"].startswith(NO_PASSWORD):
        sure = request.form.get("email", "").strip().lower() == g.user["email"].lower()
    else:
        sure = check_password_hash(g.user["password_hash"], request.form.get("password", ""))
    if not sure:
        flash("That doesn't match, so nothing was deleted.", "error")
        return redirect(url_for("account"))
    ai_pages.forget_progress()
    with get_db() as db:
        db.execute("DELETE FROM users WHERE id = ?", (g.user["id"],))
        # Groups stay for the other people in them, but not when nobody is left.
        db.execute("DELETE FROM groups WHERE id NOT IN (SELECT group_id FROM members WHERE user_id IS NOT NULL)")
    session.clear()
    flash("Your account and all its data have been deleted.")
    return redirect(url_for("login"))


# ------------------------------------------------------------------ #
# Features: one page each                                             #
# ------------------------------------------------------------------ #
# Guests can open these pages and fill in the forms. They're asked to sign in when they submit.

def month_summary():
    return budget.summarise(get_db(), g.user, date.today()) if g.user else None


def expenses_between(start, end):
    return get_db().execute(
        "SELECT * FROM expenses WHERE user_id = ? AND date BETWEEN ? AND ? ORDER BY date DESC, id DESC",
        (user_id(), start.isoformat(), end.isoformat())).fetchall()


def recent_expenses(order="id DESC"):
    return get_db().execute(f"SELECT * FROM expenses WHERE user_id = ? ORDER BY {order} LIMIT 5", (user_id(),)).fetchall()


def spent_by_category(today):
    first, last = budget.month_bounds(today)
    return dict(get_db().execute(
        "SELECT category, SUM(amount) FROM expenses WHERE user_id = ? AND date BETWEEN ? AND ? GROUP BY category",
        (user_id(), first.isoformat(), last.isoformat())).fetchall())


def category_limits():
    return dict(get_db().execute("SELECT category, amount FROM limits WHERE user_id = ?", (user_id(),)).fetchall())


def sample_expenses(today):
    """Made-up spending, so guests can try the charts and download pages. Always labelled as a sample."""
    pattern = [("Food", 32000, "Groceries"), ("Travel", 18000, "Cab"), ("Food", 24000, "Lunch"),
               ("Shopping", 89900, "T-shirt"), ("Bills", 39900, "Phone recharge"), ("Food", 56000, "Dinner out"),
               ("Health", 38000, "Pharmacy"), ("Travel", 45000, "Train"), ("Other", 25000, "Gift")]
    return [{"id": None, "category": category, "amount": amount, "note": note, "source": "manual", "is_bill": 0,
             "date": (today - timedelta(days=days)).isoformat()}
            for days in range(30) for category, amount, note in (pattern[days * 4 % 9], pattern[days * 7 % 9])[:1 + days % 2]]


@app.route("/dashboard")
def dashboard():
    today = date.today()
    first, _ = budget.month_bounds(today)
    month = expenses_between(first, today)
    daily = [0] * today.day
    for row in month:
        daily[int(row["date"][8:]) - 1] += row["amount"]
    bills = budget.bills_this_month(get_db(), user_id(), today)
    return render_template(
        "dashboard.html", summary=month_summary(), daily=daily, total=sum(daily), recent=recent_expenses("date DESC, id DESC"),
        outlook=outlook(today) if g.user else None, ai_waiting=len(ai_pages.automations.waiting()) if g.user and app.config["AI_ENABLED"] else 0,
        health=money.health_now(today) if g.user else None, worth=money.worth_now() if g.user else None,
        yearly=sum(item["yearly"] for item in repeating(today)) if g.user else None,
        goals=goals_so_far()[:3], earned=monthly_totals("income", today, 1)[0]["total"],
        next_bill=next((b for b in bills if not b["paid"]), None), bill_count=len(bills),
        spent=spent_by_category(today), limits=category_limits())


@app.route("/safe-to-spend")
def safe_to_spend():
    today = date.today()
    first, last = budget.month_bounds(today)
    days = [0] * last.day
    for row in expenses_between(first, last):
        if not row["is_bill"]:
            days[int(row["date"][8:]) - 1] += row["amount"]
    return render_template("safe.html", summary=month_summary(), days=days, today=today)


@app.route("/can-i-afford-it")
def afford():
    return render_template("afford.html", summary=month_summary(), amount=parse_amount(request.args.get("amount")))


@app.route("/check")
def check():
    """Used by the Pay and "Can I afford it?" pages."""
    amount = parse_amount(request.args.get("amount"))
    if g.user is None:
        return jsonify(level="info", message="Sign in to check this against your budget.")
    if amount is None:
        return jsonify(level="info", message=amount_problem("Enter an amount above zero.", request.args.get("amount"))), 400
    summary = month_summary()
    if summary is None:
        return jsonify(level="info", message="Set a monthly budget to check this.")
    level, message = budget.check(summary, amount, rupees)
    return jsonify(level=level, message=message)


@app.route("/pay")
def pay():
    recent = get_db().execute(
        "SELECT * FROM expenses WHERE user_id = ? AND source = 'upi' ORDER BY date DESC, id DESC LIMIT 10",
        (user_id(),)).fetchall()
    return render_template("pay.html", recent=recent)


# ---- Charts ----

def chosen_range(today):
    """Work out the dates to show. Returns (preset name, first day, last day)."""
    first, _ = budget.month_bounds(today)
    start, end = parse_date(request.args.get("from")), parse_date(request.args.get("to"))
    if start and end:
        # Keep hand-edited addresses within sensible dates.
        start, end = (min(max(day, date(2000, 1, 1)), today) for day in sorted((start, end)))
        return "custom", start, end
    last_month = first - timedelta(days=1)
    presets = {
        "week": (today - timedelta(days=6), today),
        "last-month": (last_month.replace(day=1), last_month),
        "year": (today.replace(month=1, day=1), today),
    }
    name = request.args.get("range")
    return (name, *presets[name]) if name in presets else ("month", first, today)


def chart_bars(start, end):
    """Split the dates into days, months or years. Returns {start of the ISO date: label}."""
    days = (end - start).days + 1
    size, style = (10, "%d %b") if days <= 31 else (7, "%b %Y") if days <= 750 else (4, "%Y")
    step = 1 if days <= 750 else 28
    shown = [start + timedelta(days=n) for n in range(0, days, step)] + [end]
    return {day.isoformat()[:size]: day.strftime(style).lstrip("0") for day in shown}


@app.route("/charts")
def charts():
    today = date.today()
    if g.user is None:
        if "range" in request.args or "from" in request.args:
            return ask_to_sign_in()
        preset, start, end = "sample", today - timedelta(days=29), today
        expenses = sample_expenses(today)
    else:
        preset, start, end = chosen_range(today)
        expenses = expenses_between(start, end)
    bars = chart_bars(start, end)
    size = len(next(iter(bars)))
    position = {key: index for index, key in enumerate(bars)}
    return render_template(
        "charts.html", today=today, preset=preset, start=start, end=end, bars=list(bars.values()),
        days=(end - start).days + 1, expenses=[{**dict(row), "bar": position[row["date"][:size]]} for row in expenses])


# ---- Budget ----

@app.route("/budget", methods=["GET", "POST"])
def limits():
    if g.user is None and request.method == "POST":
        return ask_to_sign_in()
    db = get_db()
    if request.method == "POST":
        texts = {name: request.form.get(f"limit_{name}", "").strip() for name in categories()}
        amounts = {name: parse_amount(text) for name, text in texts.items() if text}
        monthly = parse_amount(request.form.get("monthly_budget"))
        if monthly is None or None in amounts.values():
            flash(amount_problem("Enter amounts above zero. Leave a category empty for no limit.", request.form.get("monthly_budget"), *texts.values()), "error")
        else:
            with db:
                db.execute("UPDATE users SET monthly_budget = ? WHERE id = ?", (monthly, g.user["id"]))
                db.execute("DELETE FROM limits WHERE user_id = ?", (g.user["id"],))
                db.executemany("INSERT INTO limits VALUES (?, ?, ?)",
                               [(g.user["id"], name, amount) for name, amount in amounts.items()])
            flash("Budget saved.")
            return redirect(url_for("limits"))
    return render_template("budget.html", limits=category_limits(), spent=spent_by_category(date.today()))


def save_monthly_budget(amount):
    with get_db() as db:
        db.execute("UPDATE users SET monthly_budget = ? WHERE id = ?", (amount, g.user["id"]))


def save_category_limit(category, amount):
    with get_db() as db:
        db.execute("INSERT OR REPLACE INTO limits VALUES (?, ?, ?)", (g.user["id"], category, amount))


@app.route("/budget/monthly", methods=["POST"])
@login_required
def set_budget():
    """Set only the monthly amount, leaving category limits alone."""
    monthly = parse_amount(request.form.get("monthly_budget"))
    if monthly is None:
        flash(amount_problem("Enter a monthly budget above zero.", request.form.get("monthly_budget")), "error")
    else:
        save_monthly_budget(monthly)
    return redirect(url_for("safe_to_spend"))


# ---- Expenses ----

def save_expense(values, source="manual", account=None, lat=None, lng=None):
    """Log an expense and send any alert. Returns whether an identical one was there already."""
    row = {**values, "user_id": g.user["id"], "source": source, "account": account, "lat": lat, "lng": lng}
    with get_db() as db:
        repeat = db.execute(
            """SELECT 1 FROM expenses WHERE user_id = :user_id AND amount = :amount AND category = :category
               AND date = :date AND note = :note""", row).fetchone()
        db.execute(
            """INSERT INTO expenses (user_id, amount, category, date, note, tags, source, account_id, lat, lng)
               VALUES (:user_id, :amount, :category, :date, :note, :tags, :source, :account, :lat, :lng)""", row)
    smart.learn(values["note"], values["category"])
    reminder_pages.alert(values["amount"], values["note"] or values["category"])
    return repeat is not None


@app.route("/expenses/add", methods=["GET", "POST"])
def add_expense():
    if request.method == "GET":
        category = request.args.get("category")
        return render_template("add.html", today=date.today(), yesterday=date.today() - timedelta(days=1),
                               amount=parse_amount(request.args.get("amount")), recent=recent_expenses(),
                               chosen=category if category in categories() else "Food", note=request.args.get("note", "")[:80])
    if g.user is None:
        return ask_to_sign_in()
    values, error = read_expense()
    source = request.form.get("source")
    source = source if source in ("upi", "bank") else "manual"
    if error:
        flash(error, "error")
    else:
        lat, lng = read_place() if source != "manual" else (None, None)
        repeat = save_expense(values, source, chosen_account(), lat, lng)
        flash(f"{rupees(values['amount'])} added to {values['category']}.")
        if repeat:
            flash("You already had one exactly like it. If it's a repeat, delete it in All transactions.", "error")
    return redirect(url_for({"upi": "pay", "bank": "bank_transfer"}.get(source, "add_expense")))


@app.route("/expenses/<int:id>/edit", methods=["GET", "POST"])
@login_required
def edit_expense(id):
    expense, error = own_row("expenses", id), None
    if request.method == "POST":
        values, error = read_expense()
        if not error:
            with get_db() as db:
                db.execute("UPDATE expenses SET amount = :amount, category = :category, date = :date, note = :note, "
                           "tags = :tags, moves_account = CASE WHEN account_id IS :account THEN moves_account ELSE 1 END, "
                           "account_id = :account WHERE id = :id", {**values, "id": id, "account": chosen_account()})
            smart.learn(values["note"], values["category"])
            moved = values["note"] and values["category"] not in (expense["category"], "Other")
            flash(f"Expense updated. Next time, {values['note']} will go to {values['category']}." if moved else "Expense updated.")
            return redirect(url_for("transactions"))
    return render_template("edit_expense.html", expense=expense, error=error, today=date.today()), 400 if error else 200


@app.route("/expenses/<int:id>/delete", methods=["POST"])
@login_required
def delete_expense(id):
    own_row("expenses", id)
    with get_db() as db:
        db.execute("DELETE FROM expenses WHERE id = ?", (id,))
    flash("Expense deleted.")
    return redirect(url_for("transactions"))


# ---- Split ----

@app.route("/split", methods=["GET", "POST"])
def split():
    """Log only the signed-in person's share, so friends' shares don't use up the budget.

    With expense_id, an expense that is already logged is cut down to that share.
    """
    if g.user is None and request.method == "POST":
        return ask_to_sign_in()
    chosen = request.values.get("expense_id", type=int)
    expense = own_row("expenses", chosen) if chosen and g.user else None
    if request.method == "GET":
        return render_template("split.html", expense=expense)

    values, error = read_expense()
    if expense:
        values, error = dict(expense), None
    people = request.form.get("people", type=int)
    if not error and (people is None or not 2 <= people <= 20 or values["amount"] < people):
        error = "Choose between 2 and 20 people."
    if error:
        flash(error, "error")
        return redirect(url_for("split", expense_id=chosen))
    # Friends pay whole paise and any remainder stays with the person who paid.
    share = values["amount"] - (values["amount"] // people) * (people - 1)
    note = f"{values['note']} (split {people} ways)".strip()
    with get_db() as db:
        if expense:
            db.execute("UPDATE expenses SET amount = ?, note = ? WHERE id = ?", (share, note, expense["id"]))
        else:
            db.execute("INSERT INTO expenses (user_id, amount, category, date, note) VALUES (?, ?, ?, ?, ?)",
                       (g.user["id"], share, values["category"], values["date"], note))
    flash(f"Saved. Your share is {rupees(share)}.")
    reminder_pages.alert(share, note)
    return redirect(url_for("split"))


# ---- Bills ----

@app.route("/bills")
def bills():
    today = date.today()
    first, last = budget.month_bounds(today)
    return render_template("bills.html", today=today, blanks=first.weekday(), last_day=last.day,
                           bills=budget.bills_this_month(get_db(), user_id(), today))


def save_bill(name, amount, due_day):
    with get_db() as db:
        db.execute("INSERT INTO bills (user_id, name, amount, due_day) VALUES (?, ?, ?, ?)", (g.user["id"], name, amount, due_day))


@app.route("/bills/add", methods=["POST"])
@login_required
def add_bill():
    name = request.form.get("name", "").strip()[:40]
    amount = parse_amount(request.form.get("amount"))
    due_day = request.form.get("due_day", type=int)
    if not name or amount is None or due_day is None or not 1 <= due_day <= 31:
        flash(amount_problem("Enter the bill's name, amount and a due day from 1 to 31.", request.form.get("amount")), "error")
    else:
        save_bill(name, amount, due_day)
        flash(f"{name} added. It's now set aside from your budget.")
    return redirect(url_for("bills"))


@app.route("/bills/<int:id>/pay", methods=["POST"])
@login_required
def pay_bill(id):
    own_row("bills", id)
    bill = next(b for b in budget.bills_this_month(get_db(), g.user["id"], date.today()) if b["id"] == id)
    if not bill["paid"]:
        with get_db() as db:
            db.execute("""INSERT INTO expenses (user_id, amount, category, date, note, is_bill, bill_id)
                          VALUES (?, ?, 'Bills', ?, ?, 1, ?)""",
                       (g.user["id"], bill["amount"], date.today().isoformat(), bill["name"], id))
        flash(f"{bill['name']} marked as paid.")
        reminder_pages.alert(bill["amount"], bill["name"])
    return redirect(url_for("bills"))


@app.route("/bills/<int:id>/delete", methods=["POST"])
@login_required
def delete_bill(id):
    own_row("bills", id)
    with get_db() as db:
        db.execute("DELETE FROM bills WHERE id = ?", (id,))
    flash("Bill removed. Payments you already logged are kept.")
    return redirect(url_for("bills"))


# ---- Recurring payments and the forecast ----

def named(rows):
    """Plain dicts with the name that repeats are matched on."""
    return [{**row, "name": row["note"]} for row in rows]


def sample_history(today):
    """Made-up repeating payments for guests. Always labelled as a sample."""
    plans = [("Rent", "Bills", [1200000] * 4, 5), ("Gym", "Health", [150000] * 4, 12),
             ("Video streaming", "Other", [49900, 49900, 49900, 64900], 8),
             ("Music", "Other", [11900] * 4, 3), ("Music family", "Other", [17900] * 3, 17)]
    return [{"id": None, "category": category, "amount": amount, "note": name, "is_bill": 0,
             "date": ahead.add_months(today + timedelta(days=due), -back).isoformat()}
            for name, category, prices, due in plans
            for back, amount in zip(range(len(prices), 0, -1), prices)]


def all_spending(today):
    return named(expenses_between(date.min, today) if g.user else sample_expenses(today) + sample_history(today))


def repeating(today, spending=None):
    """Bills and detected payments together, soonest first. A payment that is also a bill appears once, as the bill."""
    hidden = {row["key"] for row in get_db().execute("SELECT key FROM not_repeating WHERE user_id = ?", (user_id(),))}
    found = {item["key"]: item for item in ahead.find_repeats(spending or all_spending(today), today)}
    items = []
    for bill in budget.bills_this_month(get_db(), user_id(), today):
        match = found.pop(ahead.key_for(bill["name"]), None)
        due = ahead.add_months(bill["due"], 1, bill["due_day"]) if bill["paid"] else bill["due"]
        items.append({"key": None, "name": bill["name"], "cadence": "monthly", "amount": bill["amount"], "varies": False,
                      "rise": match and match["rise"], "due": due, "anchor": bill["due_day"], "bill": True})
    items += [{**item, "bill": False} for key, item in found.items() if key not in hidden]
    for item in items:
        item["yearly"] = ahead.yearly_cost(item)
    ahead.mark_lookalikes(items)
    return sorted(items, key=lambda item: item["due"])


@app.route("/recurring")
def recurring():
    today = date.today()
    hidden = get_db().execute("SELECT COUNT(*) FROM not_repeating WHERE user_id = ?", (user_id(),)).fetchone()[0]
    return render_template("recurring.html", items=repeating(today), hidden=hidden, today=today)


def detected(key):
    """One of the signed-in person's detected payments, or a 404."""
    return next((item for item in repeating(date.today()) if item["key"] and item["key"] == key), None) or abort(404)


@app.route("/recurring/bill", methods=["POST"])
@login_required
def repeat_to_bill():
    item, today = detected(request.form.get("key")), date.today()
    if item["cadence"] != "monthly":
        abort(404)
    with get_db() as db:
        bill = db.execute("INSERT INTO bills (user_id, name, amount, due_day) VALUES (?, ?, ?, ?)",
                          (g.user["id"], item["name"][:40], item["amount"], item["anchor"])).lastrowid
        # If this month's payment is already logged, the new bill starts out paid.
        for row in named(expenses_between(today.replace(day=1), today)):
            if ahead.key_for(row["name"]) == item["key"]:
                db.execute("UPDATE expenses SET bill_id = ?, is_bill = 1 WHERE id = ?", (bill, row["id"]))
    flash(f"{item['name']} is now a bill, so its money is set aside each month.")
    return redirect(url_for("recurring"))


@app.route("/recurring/hide", methods=["POST"])
@login_required
def hide_repeat():
    item = detected(request.form.get("key"))
    with get_db() as db:
        db.execute("INSERT OR IGNORE INTO not_repeating VALUES (?, ?)", (g.user["id"], item["key"]))
    flash(f"{item['name']} won't be treated as a repeating payment.")
    return redirect(url_for("recurring"))


@app.route("/recurring/show", methods=["POST"])
@login_required
def show_repeats():
    with get_db() as db:
        db.execute("DELETE FROM not_repeating WHERE user_id = ?", (g.user["id"],))
    flash("Hidden payments are back.")
    return redirect(url_for("recurring"))


def current_balance():
    """The balance the person gave us, moved by everything they have added since."""
    if not g.user:
        return 2600000
    if g.user["balance"] is None:
        return None
    moved = [get_db().execute(
        f"SELECT COALESCE(SUM(amount), 0) FROM {table} WHERE user_id = ? AND since_balance AND date >= ?",
        (g.user["id"], g.user["balance_date"])).fetchone()[0] for table in ("income", "expenses")]
    return g.user["balance"] + moved[0] - moved[1]


def with_live_values(rows):
    """Each account's typed balance, moved by everything logged against it since. A card's value is what is owed."""
    moved = dict(get_db().execute(
        """SELECT h.id, SUM(m.amount) FROM (
               SELECT account_id AS id, -amount AS amount, date FROM expenses WHERE user_id = :me AND moves_account AND account_id
               UNION ALL SELECT account_id, amount, date FROM income WHERE user_id = :me AND moves_account AND account_id
               UNION ALL SELECT from_id, -amount, date FROM transfers WHERE user_id = :me AND moves_from
               UNION ALL SELECT to_id, amount, date FROM transfers WHERE user_id = :me AND moves_to
           ) m JOIN holdings h ON h.id = m.id WHERE m.date >= h.value_date GROUP BY h.id""", {"me": user_id()}).fetchall())
    return [{**row, "value": row["value"] + moved.get(row["id"], 0) * (-1 if row["kind"] == "Credit card" else 1)} for row in rows]


def user_accounts():
    """The signed-in person's bank accounts and cards, with live balances."""
    return with_live_values(get_db().execute(
        f"SELECT * FROM holdings WHERE user_id = ? AND kind IN {ACCOUNT_KINDS} ORDER BY kind, id", (user_id(),)).fetchall())


def last_account():
    """The account used for the newest expense, so the next one starts with the same choice."""
    row = get_db().execute("SELECT account_id FROM expenses WHERE user_id = ? ORDER BY id DESC LIMIT 1", (user_id(),)).fetchone()
    return row and row["account_id"]


def chosen_account(field="account"):
    """The account picked in a form, if it is one of theirs."""
    picked = request.form.get(field, type=int)
    return picked if picked in [item["id"] for item in user_accounts()] else None


def read_place():
    """A location rounded to about a kilometre, or (None, None)."""
    lat, lng = (request.form.get(name, type=float) for name in ("lat", "lng"))
    if lat is None or lng is None or not (-90 <= lat <= 90 and -180 <= lng <= 180):
        return None, None
    return round(lat, 2), round(lng, 2)


def expected_income(today):
    """Repeating income. One recent salary is enough to assume another next month."""
    if not g.user:
        rows = [{"source": "Salary", "note": "", "amount": 4500000,
                 "date": ahead.add_months(today + timedelta(days=18), -back).isoformat()} for back in (1, 2)]
    else:
        rows = get_db().execute("SELECT * FROM income WHERE user_id = ? AND date <= ?",
                                (g.user["id"], today.isoformat())).fetchall()
    salary = [{**row, "name": "Salary"} for row in rows if row["source"] == "Salary"]
    others = [{**row, "name": row["note"] or row["source"]} for row in rows if row["source"] != "Salary"]
    found = ahead.find_repeats(salary, today, needed=2)
    if len(salary) == 1 and date.fromisoformat(salary[0]["date"]) > today - timedelta(days=35):
        last = date.fromisoformat(salary[0]["date"])
        found = [{"name": "Salary", "cadence": "monthly", "amount": salary[0]["amount"], "guess": True,
                  "due": ahead.add_months(last, 1), "anchor": last.day}]
    return found + ahead.find_repeats(others, today)


def outlook(today):
    """Everything the forecast needs: a starting balance, usual spending and what is due in or out."""
    spending = all_spending(today)
    repeats = repeating(today, spending)
    keyed = [{"key": ahead.key_for(item["name"])} for item in repeats]
    daily, days_seen = ahead.usual_daily(spending, keyed, today)
    events, late = [], []
    for item in repeats:
        for due in ahead.due_dates(item, today):
            overdue = due < today
            about = f"Was due {short_date(due)}" if overdue else "Bill" if item["bill"] else f"Repeats {item['cadence']}"
            events.append({"day": max(1, (due - today).days), "name": item["name"], "amount": -item["amount"], "about": about})
            # A late payment is counted once, as if it goes out tomorrow.
    for item in expected_income(today):
        for due in ahead.due_dates(item, today):
            if due <= today:  # it may never come, so it isn't counted until it is added
                late.append({"name": item["name"], "due": due})
                continue
            about = "Assumed monthly" if item.get("guess") else f"Repeats {item['cadence']}"
            events.append({"day": (due - today).days, "name": item["name"], "amount": item["amount"], "about": about})
    events.sort(key=lambda event: event["day"])
    balance = current_balance()
    line = None if balance is None else ahead.project(balance, daily, events)
    low = line and min(range(len(line)), key=line.__getitem__)
    short = next((day for day, amount in enumerate(line or []) if amount < 0), None)
    return {"balance": balance, "daily": daily, "days_seen": days_seen, "events": events, "late": late, "line": line,
            "low": line and {"amount": line[low], "date": today + timedelta(days=low)},
            "short": None if short is None else today + timedelta(days=short),
            # No year: 30 days can't be mixed up, and short labels fit under the chart on a phone.
            "labels": [f"{day.day} {day:%b}" for day in (today + timedelta(days=n) for n in range(ahead.HORIZON + 1))]}


@app.route("/forecast")
def forecast():
    return render_template("forecast.html", outlook=outlook(date.today()))


@app.route("/forecast/balance", methods=["POST"])
@login_required
def set_balance():
    text = request.form.get("balance", "").strip()
    balance = 0 if re.fullmatch(r"0+(\.0{1,2})?", text) else parse_amount(text)
    if balance is None:
        flash(amount_problem("Enter your balance, such as 18500. Use 0 if it's empty.", text), "error")
    else:
        with get_db() as db:
            db.execute("UPDATE users SET balance = ?, balance_date = ? WHERE id = ?",
                       (balance, date.today().isoformat(), g.user["id"]))
            # Everything logged so far is already part of this balance.
            for table in ("expenses", "income"):
                db.execute(f"UPDATE {table} SET since_balance = 0 WHERE user_id = ?", (g.user["id"],))
        flash("Balance saved. It moves by itself as you add expenses and income.")
    return redirect(url_for("forecast"))


# ---- Income ----

def monthly_totals(table, today, count):
    """Totals for the last `count` months, oldest first, including months with nothing in them."""
    assert table in ("expenses", "income")
    months, first = [], today.replace(day=1)
    for _ in range(count):
        months.append(first)
        first = (first - timedelta(days=1)).replace(day=1)
    found = dict(get_db().execute(
        f"SELECT substr(date, 1, 7), SUM(amount) FROM {table} WHERE user_id = ? AND date >= ? GROUP BY 1",
        (user_id(), months[-1].isoformat())).fetchall())
    return [{"label": f"{month:%b}", "total": found.get(month.isoformat()[:7], 0)} for month in reversed(months)]


def read_income():
    amount, (day, wrong_day) = parse_amount(request.form.get("amount")), read_day()
    if amount is None:
        return None, amount_problem("Enter an amount above zero, such as 25000.", request.form.get("amount"))
    if request.form.get("source") not in INCOME_SOURCES:
        return None, "Choose where the money came from."
    if wrong_day:
        return None, wrong_day
    return {"amount": amount, "source": request.form["source"], "date": day.isoformat(),
            "note": request.form.get("note", "").strip()[:80]}, None


@app.route("/income")
def income():
    today = date.today()
    months = [{"label": got["label"], "earned": got["total"], "spent": spent["total"]}
              for got, spent in zip(monthly_totals("income", today, 6), monthly_totals("expenses", today, 6))]
    recent = get_db().execute("SELECT * FROM income WHERE user_id = ? ORDER BY date DESC, id DESC LIMIT 12",
                              (user_id(),)).fetchall()
    return render_template("income.html", months=months, recent=recent, sources=INCOME_SOURCES, today=today)


@app.route("/income/add", methods=["POST"])
@login_required
def add_income():
    values, error = read_income()
    if error:
        flash(error, "error")
    else:
        with get_db() as db:
            db.execute("INSERT INTO income (user_id, amount, source, date, note, account_id) "
                       "VALUES (:user_id, :amount, :source, :date, :note, :account)",
                       {**values, "user_id": g.user["id"], "account": chosen_account()})
        flash(f"{rupees(values['amount'])} added from {values['source']}.")
        reminder_pages.alert(values["amount"], values["note"] or values["source"], "Money in")
    return redirect(url_for("income"))


@app.route("/income/<int:id>/delete", methods=["POST"])
@login_required
def delete_income(id):
    own_row("income", id)
    with get_db() as db:
        db.execute("DELETE FROM income WHERE id = ?", (id,))
    flash("Income entry deleted.")
    return redirect(url_for("transactions" if request.form.get("back") == "transactions" else "income"))


# ---- All transactions ----

@app.route("/transactions")
def transactions():
    today = date.today()
    if g.user:
        out = [dict(row) for row in expenses_between(date.min, today)]
        money_in = [dict(row) for row in get_db().execute("SELECT * FROM income WHERE user_id = ?", (g.user["id"],))]
    else:
        out = [{**row, "tags": ""} for row in sample_expenses(today)]
        money_in = [{"id": None, "amount": 4500000, "source": "Salary", "note": "Monthly salary",
                     "date": (today - timedelta(days=12)).isoformat()}]
    rows = [{**row, "kind": "out"} for row in out] + [
        {**row, "kind": "in", "category": row["source"], "tags": "", "is_bill": 0} for row in money_in]
    rows.sort(key=lambda row: (row["date"], row["id"] or 0))
    for row in rows:
        row["month"] = row["date"][:7]
        row["month_name"] = f"{date.fromisoformat(row['date']):%B %Y}"
    return render_template("transactions.html", rows=rows, own=[name for name in categories() if name not in CATEGORIES],
                           tags=sorted({tag for row in rows for tag in row["tags"].split()}))


@app.route("/categories/add", methods=["POST"])
@login_required
def add_category():
    name = " ".join(request.form.get("name", "").split())
    own = len(categories()) - len(CATEGORIES)
    if not re.fullmatch(r"\w[\w &-]{0,19}", name):
        flash("Use up to 20 letters, numbers or spaces for the name.", "error")
    elif name.lower() in [known.lower() for known in categories()]:
        flash(f"You already have {name}.", "error")
    elif own >= 12:
        flash("You can add up to 12 categories. Remove one first.", "error")
    else:
        with get_db() as db:
            db.execute("INSERT INTO categories VALUES (?, ?, ?)", (g.user["id"], name, MORE_COLORS[own % len(MORE_COLORS)]))
        flash(f"{name} is ready to use.")
    return redirect(url_for("transactions"))


@app.route("/categories/delete", methods=["POST"])
@login_required
def delete_category():
    name = request.form.get("name", "")
    if name in CATEGORIES or name not in categories():
        abort(404)
    mine = (g.user["id"], name)
    with get_db() as db:
        db.execute("UPDATE expenses SET category = 'Other' WHERE user_id = ? AND category = ?", mine)
        db.execute("DELETE FROM limits WHERE user_id = ? AND category = ?", mine)
        db.execute("DELETE FROM learned_categories WHERE user_id = ? AND category = ?", mine)
        db.execute("DELETE FROM categories WHERE user_id = ? AND name = ?", mine)
    flash(f"{name} removed. Its expenses moved to Other.")
    return redirect(url_for("transactions"))


# ---- Savings goals ----

def goals_so_far():
    """Every goal with what is saved and, if it has a date, what to put aside each month."""
    today, found = date.today(), []
    for row in get_db().execute(
            """SELECT goals.*, COALESCE((SELECT SUM(amount) FROM goal_moves WHERE goal_id = goals.id), 0) AS saved
               FROM goals WHERE user_id = ? ORDER BY id""", (user_id(),)):
        goal = {**row, "left": max(0, row["target"] - row["saved"]), "monthly": None}
        goal["percent"] = min(100, goal["saved"] * 100 // goal["target"])
        if goal["due"] and goal["left"]:
            due = date.fromisoformat(goal["due"])
            goal["late"] = due < today
            # Count this month too, and round up to a whole rupee so the goal is really met.
            months = max(1, (due.year - today.year) * 12 + due.month - today.month + (due.day >= today.day))
            goal["monthly"] = -(-goal["left"] // months // 100) * 100
        found.append(goal)
    return found


@app.route("/goals")
def goals():
    today = date.today()
    past = [month["total"] for month in monthly_totals("expenses", today, 4)[:-1] if month["total"]]
    return render_template("goals.html", goals=goals_so_far(), today=today,
                           typical=sum(past) // len(past) // 100 * 100 if past else None)


def save_goal(name, target, due):
    with get_db() as db:
        db.execute("INSERT INTO goals (user_id, name, target, due) VALUES (?, ?, ?, ?)", (g.user["id"], name, target, due and due.isoformat()))


def move_goal_due(name, due):
    """True if there was such a goal. What's saved and the target stay as they are."""
    with get_db() as db:
        return db.execute("UPDATE goals SET due = ? WHERE user_id = ? AND lower(name) = lower(?)", (due.isoformat(), g.user["id"], name)).rowcount > 0


@app.route("/goals/add", methods=["POST"])
@login_required
def add_goal():
    name, target = request.form.get("name", "").strip()[:40], parse_amount(request.form.get("target"))
    due = parse_date(request.form.get("due"))
    if not name or target is None:
        flash(amount_problem("Give your goal a name and a target above zero.", request.form.get("target")), "error")
    elif (request.form.get("due") or "").strip() and (due is None or due <= date.today()):
        flash("Choose a date in the future, or leave it empty.", "error")
    else:
        save_goal(name, target, due)
        flash(f"{name} is set up. Add your first savings to it.")
    return redirect(url_for("goals"))


@app.route("/goals/<int:id>/move", methods=["POST"])
@login_required
def move_goal_money(id):
    goal = own_row("goals", id)
    amount = parse_amount(request.form.get("amount"))
    saved = next(found["saved"] for found in goals_so_far() if found["id"] == id)
    taking = request.form.get("direction") == "out"
    if amount is None:
        flash(amount_problem("Enter an amount above zero.", request.form.get("amount")), "error")
    elif taking and amount > saved:
        flash(f"{goal['name']} only has {rupees(saved)} in it.", "error")
    else:
        with get_db() as db:
            db.execute("INSERT INTO goal_moves (goal_id, amount, date) VALUES (?, ?, ?)",
                       (id, -amount if taking else amount, date.today().isoformat()))
        if not taking and saved < goal["target"] <= saved + amount:
            flash(f"You did it! {goal['name']} is fully saved.")
        else:
            flash(f"{rupees(amount)} {'taken from' if taking else 'added to'} {goal['name']}.")
    return redirect(url_for("goals"))


@app.route("/goals/<int:id>/delete", methods=["POST"])
@login_required
def delete_goal(id):
    own_row("goals", id)
    with get_db() as db:
        db.execute("DELETE FROM goals WHERE id = ?", (id,))
    flash("Goal removed.")
    return redirect(url_for("goals"))


# ---- Download ----

@app.route("/export")
def export():
    today = date.today()
    rows = expenses_between(date.min, today) if g.user else sample_expenses(today)
    rows = [{key: row[key] for key in ("date", "category", "amount", "note")} for row in rows]
    return render_template("export.html", rows=rows, today=today,
                           earliest=rows[-1]["date"] if rows else today.isoformat())


@app.route("/expenses.csv")
@login_required
def export_expenses():
    start = parse_date(request.args.get("from")) or date.min
    end = parse_date(request.args.get("to")) or date.max
    category = request.args.get("category")
    rows = [row for row in reversed(expenses_between(start, end))
            if category not in categories() or row["category"] == category]
    return csv_file("cashlume-expenses.csv", ["Date", "Category", "Amount (INR)", "Note", "Tags"],
                    [[row["date"], row["category"], row["amount"], row["note"], row["tags"]] for row in rows])


@app.route("/income.csv")
@login_required
def export_income():
    rows = get_db().execute("SELECT * FROM income WHERE user_id = ? ORDER BY date, id", (g.user["id"],))
    return csv_file("cashlume-income.csv", ["Date", "Source", "Amount (INR)", "Note"],
                    [[row["date"], row["source"], row["amount"], row["note"]] for row in rows])


def csv_file(filename, header, rows):
    def cell(value):
        if isinstance(value, int):
            return f"{value / 100:.2f}"
        # A leading quote stops spreadsheets from running text as a formula.
        return "'" + value if value[:1] in ("=", "+", "-", "@", "\t", "\r") else value

    out = io.StringIO()
    csv.writer(out).writerows([header, *([cell(value) for value in row] for row in rows)])
    return Response("\ufeff" + out.getvalue(), mimetype="text/csv",
                    headers={"Content-Disposition": f"attachment; filename={filename}"})


# More pages live in their own files. They import from here, so this module has to be known as "app"
# even when it was started with "python3 app.py".
sys.modules.setdefault("app", sys.modules[__name__])
import account_pages  # noqa: E402, F401
import ai_pages  # noqa: E402, F401
import assistant_pages  # noqa: E402, F401
import currency_pages  # noqa: E402, F401
import demo_pages  # noqa: E402
import data_pages  # noqa: E402, F401
import group_pages  # noqa: E402, F401
import money_pages as money  # noqa: E402
import pocket_pages  # noqa: E402, F401
import reminder_pages  # noqa: E402
import score_pages  # noqa: E402, F401
import seo  # noqa: E402
import scams  # noqa: E402, F401
import security_pages  # noqa: E402, F401
import settings_pages  # noqa: E402, F401
import smart  # noqa: E402, F401
import ml_report  # noqa: E402, F401
import story  # noqa: E402, F401
import transfer_pages  # noqa: E402, F401
import tutorials  # noqa: E402, F401

if __name__ == "__main__":
    app.run(debug=True, port=5001)
