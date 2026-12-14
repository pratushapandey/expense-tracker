"""Private demo accounts, nothing left in the browser, and one-off big days kept out of the forecast."""

import time
from datetime import date, timedelta

import pytest

import app as site
import forecast
import insights
import learning
import mailer
from database.db import get_db
from test_app import client, join, post, rows  # noqa: F401

TODAY = date(2026, 6, 15)


def spending(amounts, category="Food"):
    """One row for each day up to yesterday. Amounts in rupees."""
    return [{"date": (TODAY - timedelta(days=len(amounts) - n)).isoformat(), "amount": amount * 100, "category": category, "name": "Shop", "is_bill": False}
            for n, amount in enumerate(amounts) if amount]


def demo_client():
    other = site.app.test_client()
    other.get("/")
    post(other, "/demo")
    return other


# ---- Forecast ----

def test_one_huge_day_is_not_a_habit():
    usual = [400, 500, 600, 500] * 15
    plain = spending(usual)
    huge = plain + [{**plain[30], "amount": 8000000, "category": "Health"}]
    before, after = forecast.usual_daily(plain, [], TODAY)[0], forecast.usual_daily(huge, [], TODAY)[0]
    assert before == 50000 and after <= before * 1.05  # it used to add about ₹1,333 a day
    last = date(2026, 6, 30)
    for way in learning.WAYS:
        found = {row["category"]: row["total"] for row in insights.predict_categories(huge, [], TODAY, last, way)}
        assert found.get("Health", 0) < 50000 and found["Food"] > 600000, way


def test_money_already_spent_still_counts():
    huge = spending([500] * 40) + [{"date": "2026-06-10", "amount": 8000000, "category": "Health"}]
    found = {row["category"]: row for row in insights.predict_categories(huge, [row for row in huge if row["date"] >= "2026-06-01"], TODAY, date(2026, 6, 30))}
    assert found["Health"]["spent"] == 8000000 <= found["Health"]["total"] < 8100000


@pytest.mark.parametrize("amounts", [
    [100] * 6 + [3000],  # a weekly shop among small teas
    [900, 0, 0, 700, 0, 0, 0],  # spends on fewer than half the days, where the plain median is zero
    [300, 300, 300, 300, 300, 1800, 1800]])
def test_real_habits_are_not_cut(amounts):
    days = amounts * 8
    assert learning.steady(days) == days


def test_few_records_are_left_alone():
    assert learning.steady([]) == [] and learning.steady([0, 5, 900]) == [0, 5, 900]


# ---- Cache ----

def test_records_are_never_kept_by_the_browser(client):  # noqa: F811
    assert client.get("/about").headers["Cache-Control"] == "private, no-cache"
    assert client.get("/groups/join/secret").headers["Cache-Control"] == "no-store"
    assert "no-store" not in client.get("/static/css/style.css").headers.get("Cache-Control", "")
    join(client)
    for path in ("/dashboard", "/about", "/transactions", "/account", "/export/expenses.csv", "/accounts/live"):
        assert client.get(path).headers["Cache-Control"] == "no-store", path


# ---- Demo ----

def test_each_visitor_has_their_own_demo(client):  # noqa: F811
    one, two = demo_client(), demo_client()
    assert "trying the demo" in one.get("/dashboard").text and "Rent" in one.get("/transactions").text
    post(one, "/expenses/add", amount="77", category="Food", note="Only in mine")
    assert "Only in mine" in one.get("/transactions").text and "Only in mine" not in two.get("/transactions").text
    assert len(rows("SELECT 1 FROM users")) == 2
    post(one, "/demo/leave", to="register")
    assert one.get("/account").status_code == 302 and len(rows("SELECT 1 FROM users")) == 1
    assert not rows("SELECT 1 FROM expenses WHERE note = 'Only in mine'") and len(rows("SELECT 1 FROM groups")) == 1
    post(two, "/logout")
    assert not rows("SELECT 1 FROM users") and not rows("SELECT 1 FROM expenses") and not rows("SELECT 1 FROM groups")


def test_the_demo_cannot_send_email_or_change_sign_in(client, monkeypatch):  # noqa: F811
    demo = demo_client()
    email = rows("SELECT email FROM users")[0]["email"]
    for path in ("/settings/details", "/security/email/start", "/security/codes/start", "/security/freeze", "/account/reminders", "/feedback"):
        answer = post(demo, path, email="me@example.com", name="Me", phone="9876543210", country="IN", message="Hi", rating="5")
        assert "switched off in the demo" in answer.text, path
    assert rows("SELECT email, frozen FROM users")[0]["email"] == email and not rows("SELECT 1 FROM feedback")
    monkeypatch.setitem(site.app.config, "SMTP_HOST", "mail.example.com")
    assert mailer.send(site.app, email, "Hello", "Hello", wait=True) is False


def test_old_demos_go_and_real_accounts_stay(client):  # noqa: F811
    join(client)
    demo_client()
    with site.app.app_context(), get_db() as db:
        db.execute("UPDATE users SET password_hash = ? WHERE email LIKE 'demo-%'", (f"{site.DEMO}{int(time.time()) - 90000}",))
    demo_client()
    found = [row["email"] for row in rows("SELECT email FROM users")]
    assert len(found) == 2 and "asha@example.com" in found
    assert post(client, "/demo/leave").status_code == 404 and "trying the demo" not in client.get("/dashboard").text


def test_a_real_account_cannot_pretend_to_be_a_demo(client):  # noqa: F811
    join(client, "demo-1@demo.invalid")
    demo_client()
    assert "trying the demo" not in client.get("/dashboard").text and len(rows("SELECT 1 FROM users")) == 2


def test_demos_are_limited(client):  # noqa: F811
    for _ in range(10):
        demo_client()
    other = site.app.test_client()
    other.get("/")
    assert "demo is busy" in post(other, "/demo").text and len(rows("SELECT 1 FROM users")) == 10
