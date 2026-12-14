"""Email reminders for bills, card payments and a low balance. Off until someone turns them on."""

import contextvars
import threading
import time
from datetime import date, datetime, timedelta

from flask import abort, flash, g, redirect, render_template, request, url_for
from itsdangerous import BadSignature, URLSafeSerializer

import budget
import mailer
from account_pages import next_due
from app import INDIA, app, current_balance, login_required, moment, optional_threshold, rupees, short_date, user_accounts
from database.db import get_db

AHEAD = 2  # days of warning before a payment is due


def signer():
    return URLSafeSerializer(app.config["SECRET_KEY"], salt="stop-reminders")


@app.route("/account/reminders", methods=["POST"])
@login_required
def save_reminders():
    low, valid = optional_threshold(request.form.get("low"))
    if not valid:
        flash("Enter the low balance amount as a number, such as 2000, or leave it empty.", "error")
    else:
        bills = "bills" in request.form
        over, over_valid = optional_threshold(request.form.get("over") or "500")
        if not over_valid:
            flash("Enter the alert amount as a number, such as 500.", "error")
            return redirect(url_for("account", _anchor="alerts"))
        over = over if "alerts" in request.form else None
        with get_db() as db:
            db.execute("UPDATE users SET remind_bills = ?, remind_low = ?, alert_over = ? WHERE id = ?", (bills, low, over, g.user["id"]))
        flash("Email alerts saved.")
    return redirect(url_for("account", _anchor="alerts"))


def remind_about_bills():
    with get_db() as db:
        db.execute("UPDATE users SET remind_bills = 1 WHERE id = ?", (g.user["id"],))


@app.route("/reminders/stop/<token>", methods=["GET", "POST"])
def stop_reminders(token):
    """The link in every reminder. It works without signing in, and asks first so mail scanners can't trigger it."""
    try:
        owner = signer().loads(token)
    except BadSignature:
        abort(404)
    if request.method == "POST":
        with get_db() as db:
            db.execute("UPDATE users SET remind_bills = 0, remind_low = NULL, alert_over = NULL WHERE id = ?", (owner,))
    return render_template("reminders_stop.html", done=request.method == "POST")


def alert(amount, name, what="Payment"):
    """Email the signed-in person about a single transaction above the amount they chose (₹500 unless changed)."""
    if g.user["alert_over"] is None or amount <= g.user["alert_over"]:
        return
    site = app.config["SITE_URL"]
    mailer.send(app, g.user["email"], f"{what} of {rupees(amount)} logged in Cashlume", render_template(
        "alert_email.txt", name=g.user["name"], what=what, amount=amount, about=name, over=g.user["alert_over"],
        when=moment(int(time.time())), link=site + url_for("transactions"),
        stop=site + url_for("stop_reminders", token=signer().dumps(g.user["id"]))))


def due_payments(today):
    """Unpaid bills and card payments due within the next few days, as (key, line) pairs."""
    last = today + timedelta(days=AHEAD)
    bills = budget.bills_this_month(get_db(), g.user["id"], today)
    if last.month != today.month:
        bills += budget.bills_this_month(get_db(), g.user["id"], last)
    when = lambda due: "today" if due == today else "tomorrow" if due == today + timedelta(days=1) else f"on {short_date(due)}"
    found = [(f"bill:{bill['id']}:{bill['due']}", f"{bill['name']}: {rupees(bill['amount'])}, due {when(bill['due'])}")
             for bill in bills if not bill["paid"] and today <= bill["due"] <= last]
    for plan in get_db().execute("SELECT * FROM recharges WHERE user_id = ? AND ends BETWEEN ? AND ?",
                                 (g.user["id"], today.isoformat(), last.isoformat())):
        found.append((f"recharge:{plan['id']}:{plan['ends']}", f"{plan['name']}: {plan['operator']} recharge ends {when(date.fromisoformat(plan['ends']))}"))
    for pocket in get_db().execute("SELECT * FROM pockets WHERE user_id = ? AND due BETWEEN ? AND ?",
                                   (g.user["id"], today.isoformat(), last.isoformat())):
        found.append((f"pocket:{pocket['id']}:{pocket['due']}", f"Pocket money for {pocket['name']}: {rupees(pocket['amount'])}, due {when(date.fromisoformat(pocket['due']))}"))
    for card in user_accounts():
        due = card["due_day"] and card["value"] > 0 and next_due(card["due_day"], today)
        if due and due <= last:
            found.append((f"card:{card['id']}:{due}", f"{card['name']}: payment due {when(due)}. You owe {rupees(card['value'])}"))
    return found


def send_due(today):
    """Email everyone who has something new to hear about. Returns how many emails went out."""
    sent = 0
    for user in get_db().execute("SELECT * FROM users WHERE NOT frozen AND (remind_bills OR remind_low IS NOT NULL)").fetchall():
        g.user = user
        news = due_payments(today) if user["remind_bills"] else []
        balance = current_balance()
        if user["remind_low"] and balance is not None and balance < user["remind_low"]:
            year, week, _ = today.isocalendar()
            news.append((f"low:{year}-{week}", f"Your balance is about {rupees(balance)}, below the {rupees(user['remind_low'])} you set"))
        # Claim each item first, so two server processes never send the same reminder.
        with get_db() as db:
            fresh = [(key, line) for key, line in news
                     if db.execute("INSERT OR IGNORE INTO reminders VALUES (?, ?, ?)", (user["id"], key, int(time.time()))).rowcount]
        if not fresh:
            continue
        site = app.config["SITE_URL"]
        body = render_template("reminder_email.txt", name=user["name"], lines=[line for _, line in fresh], link=site + url_for("bills"),
                               stop=site + url_for("stop_reminders", token=signer().dumps(user["id"])))
        if mailer.send(app, user["email"], "A reminder from Cashlume", body, wait=True):
            sent += 1
        else:  # let the next round try again
            with get_db() as db:
                db.executemany("DELETE FROM reminders WHERE user_id = ? AND key = ?", [(user["id"], key) for key, _ in fresh])
    with get_db() as db:
        db.execute("DELETE FROM reminders WHERE at < ?", (int(time.time()) - 90 * 86400,))
    return sent


def run_reminders():
    if not app.config["SMTP_HOST"]:
        return 0
    with app.test_request_context(base_url=app.config["SITE_URL"]):
        return send_due(datetime.now(INDIA).date())


@app.cli.command("send-reminders")
def send_reminders():
    """Send any reminders that are due now."""
    print(f"{run_reminders()} sent")


def run_automations():
    if app.config["AI_ENABLED"]:
        from ai.services import checks
        with app.test_request_context(base_url=app.config["SITE_URL"]):
            checks.look_for_everyone()


def run_due_jobs():
    if 8 <= datetime.now(INDIA).hour < 21:
        for job in (run_reminders, run_automations):
            try:
                job()
            except Exception:  # one bad round must not stop the rest
                app.logger.exception("A background job failed")


def keep_reminding():
    while True:
        run_due_jobs()
        time.sleep(1800)


starting = threading.Lock()
next_round = 0  # only used without threads


@app.before_request
def start_reminders():
    """Start on the first visit, because a web server's worker processes begin after this file is read."""
    global next_round
    if app.testing or not (app.config["SMTP_HOST"] or app.config["AI_ENABLED"]):
        return
    if not app.config["BACKGROUND_THREADS"]:
        if request.endpoint != "static" and time.time() > next_round:
            next_round = time.time() + 1800  # set first, so a slow round isn't started twice
            contextvars.Context().run(run_due_jobs)  # apart from this visit, so it never mixes with the person signed in
    elif starting.acquire(blocking=False):
        threading.Thread(target=keep_reminding, daemon=True).start()  # the lock is never released, so this runs once
