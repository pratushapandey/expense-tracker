"""Exchange rates in rupees: the European Central Bank's daily figures, through frankfurter.dev (free, no key)."""

import json
import ssl
import time
import urllib.request

import certifi
from flask import render_template

from app import app
from database.db import get_db

SOURCE = "https://api.frankfurter.dev/v1/latest?base=EUR"
NAMES = {"USD": "US dollar", "EUR": "Euro", "GBP": "British pound", "AUD": "Australian dollar", "CAD": "Canadian dollar",
         "SGD": "Singapore dollar", "JPY": "Japanese yen", "CHF": "Swiss franc", "CNY": "Chinese yuan", "HKD": "Hong Kong dollar",
         "NZD": "New Zealand dollar", "THB": "Thai baht", "MYR": "Malaysian ringgit", "IDR": "Indonesian rupiah", "KRW": "South Korean won",
         "ZAR": "South African rand", "SEK": "Swedish krona", "NOK": "Norwegian krone", "DKK": "Danish krone", "TRY": "Turkish lira",
         "PHP": "Philippine peso", "MXN": "Mexican peso", "BRL": "Brazilian real", "PLN": "Polish zloty", "CZK": "Czech koruna",
         "HUF": "Hungarian forint", "ILS": "Israeli shekel"}
tried = 0.0


def download():
    """Every rate as rupees for one unit, and the day it is from. Nothing about the visitor is sent."""
    secure = ssl.create_default_context(cafile=certifi.where())
    with urllib.request.urlopen(urllib.request.Request(SOURCE, headers={"User-Agent": "personal-finance-site/1.0"}), timeout=5, context=secure) as answer:
        data = json.load(answer)
    rupee = float(data["rates"]["INR"])
    rates = {"EUR": rupee, **{code: rupee / float(rate) for code, rate in data["rates"].items() if code in NAMES}}
    return rates, str(data["date"])


def rates_now():
    """Saved rates, refreshed every six hours. If the source is down, the last ones stay, with their date."""
    global tried
    db, now = get_db(), time.time()
    newest = db.execute("SELECT MAX(fetched) FROM rates").fetchone()[0] or 0
    if now - newest > 6 * 3600 and now - tried > 600:
        tried = now
        try:
            rates, day = download()
            with db:
                db.executemany("INSERT OR REPLACE INTO rates VALUES (?, ?, ?, ?)", [(code, rate, day, int(now)) for code, rate in rates.items()])
        except (OSError, ValueError, KeyError, TypeError, ZeroDivisionError):
            app.logger.warning("Exchange rates could not be updated")
    return {row["code"]: dict(row) for row in db.execute("SELECT * FROM rates")}


@app.route("/currency")
def currency():
    found = rates_now()
    rates = [{**found[code], "name": name} for code, name in NAMES.items() if code in found]
    return render_template("currency.html", rates=rates)
