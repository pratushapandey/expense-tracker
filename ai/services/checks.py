"""Messages for the person, and a daily look through their records with ordinary sums and no model."""

import time
from datetime import date, timedelta

from flask import g

from ai.services.pace import passing_soon
from app import rupees, short_date
from database.db import get_db


def notify(key, text, day=None):
    """The key stops the same thing from being said twice."""
    with get_db() as db:
        db.execute("INSERT OR IGNORE INTO ai_notifications (user_id, key, text, day, at) VALUES (?, ?, ?, ?, ?)",
                   (g.user["id"], key, text, (day or date.today()).isoformat(), int(time.time())))


def look():
    """Tidy up, then run the jobs that are due. Safe to call often."""
    from ai.services import automations
    from ai.services.chat import delete_old
    with get_db() as db:
        db.execute("DELETE FROM ai_notifications WHERE user_id = ? AND day < ?", (g.user["id"], (date.today() - timedelta(days=60)).isoformat()))
    delete_old()
    automations.run_due()


def look_for_everyone():
    """Returns how many people were looked after."""
    people = get_db().execute("SELECT * FROM users WHERE ai_ok > 0 AND NOT frozen").fetchall()
    for user in people:
        g.user = user
        g.pop("categories", None)
        look()
    return len(people)


def watch(job, today):
    month, said = today.isoformat()[:7], []
    def tell(key, text):
        notify(key, text)
        said.append(text)
    status = job.use("get_budget_status")
    if status["left"] is not None and status["left"] < 0:
        tell(f"over:{month}", f"You're {rupees(-status['left'])} over this month's budget, with unpaid bills counted.")
    for row in status["limits"]:
        if row["spent"] > row["limit"]:
            tell(f"limit:{month}:{row['category']}", f"{row['category']} has gone {rupees(row['spent'] - row['limit'])} over its limit this month.")
    if today.day >= 5:  # the first days of a month say too little
        for one in passing_soon(job, today) or []:
            tell(f"soon:{one['key']}", one["text"])
    for item in job.use("get_recurring_payments"):
        if item["rise"]:
            tell(f"rise:{item['name']}:{item['amount']}", f"{item['name']} went up by {rupees(item['rise']['by'])} on {short_date(item['rise']['since'])}. I can write a message asking for a better price.")
    for bill in job.use("get_upcoming_bills"):
        if not bill["paid"] and bill["days"] <= 3:
            tell(f"bill:{bill['name']}:{bill['due']}", f"{bill['name']}, {rupees(bill['amount'])}, {'was' if bill['days'] < 0 else 'is'} due on {short_date(bill['due'])}.")
    for row in job.use("get_unusual_spending")[:3]:
        tell(f"odd:{row['date']}:{row['amount']}:{row['name']}", f"{row['name']} cost {rupees(row['amount'])} on {short_date(row['date'])}. You usually spend about {rupees(row['typical'])} on {row['category']}.")
    if short := job.use("get_forecast")["short"]:
        tell(f"short:{month}", f"You could run short of money around {short_date(short)}. This is a forecast, not a certainty.")
    return f"Found {len(said)} thing{'' if len(said) == 1 else 's'} worth knowing." if said else "All clear."


def shown():
    return [{"id": row["id"], "text": row["text"], "day": row["day"], "seen": bool(row["seen"])} for row in get_db().execute(
        "SELECT * FROM ai_notifications WHERE user_id = ? AND text != '' AND day <= ? ORDER BY day DESC, id DESC LIMIT 30", (g.user["id"], date.today().isoformat()))]


def seen():
    with get_db() as db:
        db.execute("UPDATE ai_notifications SET seen = 1 WHERE user_id = ? AND day <= ?", (g.user["id"], date.today().isoformat()))
