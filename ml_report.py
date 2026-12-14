"""Measures the models in learning.py: `flask ml-report`. It uses made-up names and made-up spending, never anybody's records.

NAMES weren't used to choose the model's settings, so this is a fair test. If you change a setting because of a result here, write new names.
"""

import math
import random
from datetime import date, timedelta

import click

import learning
import smart
from app import app

# name | the right category. Nothing after the bar means it should stay quiet.
NAMES = """Swigy order|Food
Zomato Gold|Food
Restraunt|Food
Caffe Coffee Day|Food
Pizzahut|Food
Vegitables|Food
Milk packet|Food
Dinning out|Food
Lunchbox|Food
Super market|Food
Bakary|Food
Big basket|Food
Fruits|Food
Amazon.in|Shopping
Flipkrt|Shopping
Ajio sale|Shopping
Nyka|Shopping
Shirts|Shopping
Fashon store|Shopping
Kurti|Shopping
Sandels|Shopping
Dresses|Shopping
Chromaa|Shopping
Uber trip|Travel
Uberauto|Travel
Ola ride|Travel
Petrol pump|Travel
Dieselfuel|Travel
Railway ticket|Travel
Fasttag|Travel
Metrorail|Travel
Red bus|Travel
Parkng|Travel
Airline|Travel
Electricty|Bills
Jiofiber|Bills
Airtel DTH|Bills
Netflix India|Bills
Insurance premium|Bills
Hotstr|Bills
Recharge mobile|Bills
Brodband|Bills
Vodaphone|Bills
Rental|Bills
Medicne|Health
Pharmacie|Health
Doctr|Health
Hospitl|Health
Dental care|Health
Appollo|Health
Gymnasium|Health
Diagnostics centre|Health
Crocine|Health
Clinik|Health
Suresh|
Kavita|
Rohan Das|
Meera aunty|
Imran|
Joseph|
Lakshmi|
Vikram Singh|
Pooja Nair|
Gurpreet|
Tuition|
Barber|
Carpenter|
Birthday gift|
Temple donation|
Maid|
Newspaper|
Stationery|
Toys|
Pet food shop|
Flowers|
Photocopy|
Courier|
Passport fee|
Lottery|
Chit fund|""".splitlines()


def names():
    """How the words alone do, and how they do with the model's help."""
    known, mine, result = smart.Memory(), list(smart.COMMON) + ["Other"], {}
    for label in ("words", "with model"):
        score = {"right": 0, "wrong": 0, "quiet": 0, "fooled": 0}
        for line in NAMES:
            name, right = line.split("|")
            found, why = smart.guess(name, known, mine)
            if label == "words" and why == "learned":
                found, why = "Other", None
            if right:
                score["right" if why and found == right else "wrong" if why else "quiet"] += 1
            else:
                score["fooled"] += bool(why)
        result[label] = score
    return result


def person(kind, rng, start, length):
    """Everyday spending of a made-up person, as rows."""
    rows = []
    for n in range(length):
        day, usual = start + timedelta(days=n), 500
        if kind == "weekends" and day.weekday() >= 5:
            usual = 1800
        if kind == "changed" and n > length * 0.7:
            usual = 1100
        if rng.random() < 0.85:
            rows.append({"date": day.isoformat(), "amount": round(usual * math.exp(rng.gauss(0, 0.5))) * 100, "category": "Food"})
    if kind == "one huge day":  # ₹80,000 within the last 60 days
        rows.append({"date": (start + timedelta(days=rng.randrange(85, 138))).isoformat(), "amount": 8000000, "category": "Health"})
    return rows


def days_ahead(people=60):
    """Choose a way from the first 140 days, then use it to predict the rest of a month that it never saw."""
    start, result = date(2026, 1, 1), {}
    for kind in ("weekends", "changed", "steady", "one huge day"):
        usual = chosen = used = 0
        for n in range(people):
            rows = person(kind, random.Random(f"{kind}{n}"), start, 151)
            today, last = start + timedelta(days=140), start + timedelta(days=150)
            past = [row for row in rows if row["date"] < today.isoformat()]
            actual = sum(row["amount"] for row in rows if today.isoformat() < row["date"] <= last.isoformat())
            way = learning.best_way(past, today)["way"]
            begin = today - timedelta(days=learning.WINDOW)
            usual += abs(learning.expected(past, begin, today, last, "average") - actual)
            chosen += abs(learning.expected(learning.calm(past, begin, today), begin, today, last, way) - actual)
            used += way != "average"
        result[kind] = {"average": usual / people / 100, "chosen": chosen / people / 100, "used": used, "people": people}
    return result


def odd(people=400):
    """Payments four times the usual should be noticed. Ordinary ones shouldn't."""
    rng, caught, false = random.Random(7), 0, 0
    for _ in range(people):
        before = [round(90000 * math.exp(rng.gauss(0, 0.3))) for _ in range(20)]
        caught += learning.odd_amount(360000, before)
        false += learning.odd_amount(round(90000 * math.exp(rng.gauss(0, 0.3))), before)
    return {"caught": caught / people, "false": false / people}


@app.cli.command("ml-report")
def show():
    """Measure the machine learning models on made-up data."""
    asked = sum(not line.endswith("|") for line in NAMES)
    click.echo(f"Categories, on {asked} names it should know and {len(NAMES) - asked} it shouldn't guess")
    for label, score in names().items():
        click.echo(f"  {label:11} {score['right']} right, {score['wrong']} wrong, {score['quiet']} left blank, {score['fooled']} guessed when it shouldn't")
    click.echo("\nNext 10 days of spending, average miss in rupees")
    for kind, score in days_ahead().items():
        click.echo(f"  {kind:12} plain average {score['average']:,.0f}, learned {score['chosen']:,.0f} (a new way was used for {score['used']} of {score['people']})")
    score = odd()
    click.echo(f"\nUnusual payments\n  {score['caught']:.0%} of payments four times the usual noticed, {score['false']:.1%} false alarms")
