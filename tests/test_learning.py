"""The machine learning models, and where the site uses them."""

import random
from datetime import date, timedelta

import insights
import learning
import ml_report
import smart
from app import app
from test_app import client, join, post  # noqa: F401  client is a fixture

TODAY = date(2026, 6, 20)
MINE = [*smart.COMMON, "Other"]


def test_categories_survive_typing_mistakes_and_strangers_are_left_alone():
    score = ml_report.names()
    assert score["with model"]["right"] >= 40 > score["words"]["right"] and score["with model"]["wrong"] == 0
    assert score["with model"]["fooled"] <= 3


def test_a_choice_teaches_and_a_new_choice_unteaches():
    known = smart.Memory()
    assert smart.guess("Bluetokai roasters", known, MINE) == ("Other", None)
    known.choose("blue tokai roastery", "Food")
    assert smart.guess("Bluetokai roasters", known, MINE) == ("Food", "learned")
    known.choose("blue tokai roastery", "Shopping")
    assert smart.guess("Bluetokai roasters", known, MINE) == ("Shopping", "learned")
    assert min(min(counts.values(), default=0) for counts in known.models[True].grams.values()) >= 0


def test_the_past_is_never_guessed_with_later_knowledge():
    rows = [{"note": "Qwertyuiop", "category": "Food"}, {"note": "Qwertyuiop", "category": "Food"}]
    assert smart.track_record(rows, MINE) == {"tests": 2, "right": 1, "wrong": 0, "new": 1, "new_right": 0}


def test_the_forecast_learns_weekends_but_keeps_the_average_for_steady_or_new_people():
    def spend(length, usual):
        days = [TODAY - timedelta(days=n) for n in range(length, 0, -1)]
        return [{"date": day.isoformat(), "amount": usual(day), "category": "Food"} for day in days]
    weekends = spend(120, lambda day: 200000 if day.weekday() >= 5 else 20000)
    learned = learning.best_way(weekends, TODAY)
    assert learned["way"] == "weekday" and learned["off"]["weekday"] < learned["off"]["average"] / 2
    assert learning.best_way(spend(120, lambda day: 50000), TODAY)["way"] == "average"
    assert learning.best_way(weekends[-30:], TODAY) == {"way": "average", "tests": 0, "off": {}, "usual": 0}
    assert learning.best_way([], TODAY)["way"] == "average"
    # Sunday 21 and Saturday 27 to Sunday 28 are the only busy days left before the 28th.
    total = insights.predict_categories(weekends, [], TODAY, date(2026, 6, 28))[0]["total"]
    assert abs(total - (3 * 200000 + 5 * 20000)) < 80000


def test_odd_amounts_depend_on_how_steady_someone_is():
    steady, varied = [100000] * 10, [random.Random(n).randint(20000, 400000) for n in range(20)]
    assert learning.odd_amount(190000, steady) and not learning.odd_amount(110000, steady)
    assert not learning.odd_amount(400000, varied) and not learning.odd_amount(900000, steady[:5])


def test_the_site_shows_what_it_learned_only_to_its_owner(client):
    assert b"What Cashlume has learned" not in client.get("/insights").data
    join(client)
    assert b"What Cashlume has learned" not in client.get("/insights").data
    for n in range(12):
        post(client, "/expenses/add", amount="100", category="Food", note="Bluetokai roasters", date=(date.today() - timedelta(days=n)).isoformat())
    assert "got 11 of 12 right" in client.get("/insights").text
    assert client.get("/expenses/category?note=blue+tokaii").json == {"category": "Food", "why": "learned"}
    post(client, "/logout")
    join(client, "other@example.com")
    assert client.get("/expenses/category?note=blue+tokaii").json["category"] is None


def test_report_command(client):
    assert "Unusual payments" in app.test_cli_runner().invoke(args=["ml-report"]).output
