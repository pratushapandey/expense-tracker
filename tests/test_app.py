import html
import io
import json
import re
import time
from dataclasses import replace
from datetime import date, timedelta
from pathlib import Path

import anthropic
import httpx2
import pytest
from flask import url_for

import app as site
import budget
import countries
import currency_pages
import forecast
import insights as maths
import languages
import mailer
import reminder_pages
import security_pages
import statements
import tutorials
import xlsx
from app import FEATURES, app, parse_amount, rupees
from group_pages import equal_shares, settle
from database.db import get_db, init_db


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    def no_network():
        raise OSError("Tests don't use the network")
    monkeypatch.setattr(currency_pages, "download", no_network)


@pytest.fixture
def client(tmp_path):
    app.config.update(TESTING=True, DATABASE=str(tmp_path / "test.db"), LOG_DIR=str(tmp_path / "logs"), SMTP_HOST=None, SMTP_USER=None, SMTP_PASSWORD=None,
                      TRUSTED_HOSTS=None, SESSION_COOKIE_SECURE=False)
    with app.app_context():
        init_db()
    return app.test_client()


def post(client, url, **data):
    client.get("/login")
    with client.session_transaction() as session:
        token = session.setdefault("csrf", "test-token")
    return client.post(url, data={**data, "csrf_token": token}, follow_redirects=True)


def join(client, email="asha@example.com"):
    return post(client, "/register", country="IN", phone="9876543210", name="Asha", email=email, password="long-password")


def rows(sql):
    with app.app_context():
        return [dict(r) for r in get_db().execute(sql)]


def set_up(client, monthly, spending=(), bills=()):
    join(client)
    post(client, "/budget", monthly_budget=monthly)
    with app.app_context():
        db = get_db()
        with db:
            db.executemany("INSERT INTO expenses (user_id, amount, category, date) VALUES (1, ?, 'Food', ?)", spending)
            db.executemany("INSERT INTO bills (user_id, name, amount, due_day) VALUES (1, 'Bill', ?, ?)", bills)


def summary(day):
    with app.app_context():
        db = get_db()
        return budget.summarise(db, db.execute("SELECT * FROM users").fetchone(), day)


def test_money():
    assert parse_amount("1,250.50") == 125050
    assert [parse_amount(x) for x in ("0", "-5", "abc", "1.234", "", None, "1e5", "999999999")] == [None] * 8
    assert [rupees(x) for x in (0, 99, 100000, 12500050, -50000)] == ["₹0", "₹0.99", "₹1,000", "₹1,25,000.50", "-₹500"]


def test_register_sign_out_and_sign_in(client):
    assert b"Safe to spend" in join(client).data
    assert rows("SELECT password_hash FROM users")[0]["password_hash"] != "long-password"
    post(client, "/logout")
    assert b"data-guest" in client.get("/dashboard").data
    assert b"match" in post(client, "/login", email="asha@example.com", password="wrong").data
    post(client, "/login", email="ASHA@example.com", password="long-password")
    assert b"data-guest" not in client.get("/dashboard").data


def test_duplicate_email_and_short_password(client):
    join(client)
    post(client, "/logout")
    assert b"already has an account" in join(client, "Asha@Example.com").data
    assert b"at least 8" in post(client, "/register", country="IN", phone="9876543210", name="B", email="b@example.com", password="short").data


def test_posts_need_a_csrf_token(client):
    join(client)
    assert client.post("/expenses/add", data={"amount": "10", "category": "Food"}).status_code == 400
    assert rows("SELECT * FROM expenses") == []


def test_add_edit_delete_expense(client):
    join(client)
    post(client, "/expenses/add", amount="250", category="Food", note="<script>x</script>")
    page = client.get("/charts").data
    assert b"<script>x" not in page and b"&lt;script&gt;x" in page
    post(client, "/expenses/1/edit", amount="300", category="Travel", date=date.today().isoformat())
    assert rows("SELECT amount, category FROM expenses") == [{"amount": 30000, "category": "Travel"}]
    for bad in ({"amount": "0"}, {"category": "Nope"}, {"date": "2999-01-01"}):
        post(client, "/expenses/add", **{"amount": "5", "category": "Food", **bad})
    assert len(rows("SELECT * FROM expenses")) == 1
    post(client, "/expenses/1/delete")
    assert rows("SELECT * FROM expenses") == []


def test_people_cannot_touch_each_others_data(client):
    join(client)
    post(client, "/expenses/add", amount="250", category="Food")
    post(client, "/bills/add", name="Phone", amount="399", due_day="5")
    post(client, "/logout")
    join(client, "other@example.com")
    assert client.get("/expenses/1/edit").status_code == 404
    for url in ("/expenses/1/edit", "/expenses/1/delete", "/bills/1/pay", "/bills/1/delete"):
        assert post(client, url, amount="1", category="Food").status_code == 404
    assert post(client, "/split", expense_id="1", people="2").status_code == 404
    assert client.get("/split?expense_id=1").status_code == 404
    assert len(rows("SELECT * FROM expenses")) == len(rows("SELECT * FROM bills")) == 1


def test_safe_to_spend(client):
    # April has 30 days. 30,000 - 2,000 spent - 1,000 bill = 27,000 over the 20 days from the 11th.
    set_up(client, "30000", [(200000, "2026-04-05")], [(100000, 20)])
    s = summary(date(2026, 4, 11))
    assert (s.left, s.daily, s.today, s.unpaid, s.days_after) == (2700000, 135000, 135000, 100000, 19)


def test_spending_today_uses_todays_share(client):
    set_up(client, "3000", [(15000, "2026-04-01")])
    s = summary(date(2026, 4, 1))
    assert (s.daily, s.today) == (10000, -5000)


def test_paying_a_bill_does_not_change_safe_to_spend(client):
    set_up(client, "30000", bills=[(100000, 28)])
    before = summary(date.today())
    post(client, "/bills/1/pay")
    post(client, "/bills/1/pay")  # a second click must not pay twice
    after = summary(date.today())
    assert (before.left, before.today) == (after.left, after.today)
    assert after.unpaid == 0 and len(rows("SELECT * FROM expenses")) == 1
    post(client, "/bills/1/delete")
    assert summary(date.today()).today == before.today


@pytest.mark.parametrize("amount, level", [(50000, "yes"), (100000, "yes"), (500000, "careful"), (3000001, "no")])
def test_check(client, amount, level):
    set_up(client, "30000")
    assert budget.check(summary(date(2026, 4, 1)), amount, rupees)[0] == level


def test_check_on_last_day_and_over_budget(client):
    set_up(client, "1000", [(150000, "2026-04-02")])
    assert budget.check(summary(date(2026, 4, 30)), 100, rupees)[0] == "no"
    assert "used up" in budget.check(summary(date(2026, 4, 10)), 100, rupees)[1]


def test_check_endpoint(client):
    assert client.get("/check?amount=5").json["level"] == "info"
    join(client)
    assert "Set a monthly budget" in client.get("/check?amount=5").json["message"]
    post(client, "/budget", monthly_budget="30000")
    assert client.get("/check?amount=1").json["level"] == "yes"
    assert client.get("/check?amount=x").status_code == 400


def test_split_keeps_every_paisa(client):
    join(client)
    post(client, "/expenses/add", amount="100", category="Food", note="Pizza")
    post(client, "/split", expense_id="1", people="3", amount="999999")
    assert rows("SELECT amount, note FROM expenses") == [{"amount": 3334, "note": "Pizza (split 3 ways)"}]


@pytest.mark.parametrize("query", ["", "?range=week", "?range=last-month", "?range=year", "?range=bad",
                                   "?from=2020-01-01&to=2026-01-01", "?from=2026-03-09&to=2026-01-02", "?from=x&to=y",
                                   "?from=0001-01-01&to=9999-12-31", "?from=2024-01-31&to=2026-02-28"])
def test_date_ranges(client, query):
    join(client)
    with app.app_context(), get_db() as db:
        db.executemany("INSERT INTO expenses (user_id, amount, category, date) VALUES (1, 100, 'Food', ?)",
                       [("2020-01-01",), ("2024-02-29",), ("2025-12-31",), (date.today().isoformat(),)])
    assert client.get("/charts" + query).status_code == 200


def test_export_blocks_formulas(client):
    join(client)
    post(client, "/expenses/add", amount="5", category="Food", note="=1+1")
    assert "'=1+1" in client.get("/expenses.csv").data.decode()


def test_delete_account_removes_everything(client):
    join(client)
    post(client, "/expenses/add", amount="5", category="Food")
    post(client, "/account/delete", password="wrong")
    assert len(rows("SELECT * FROM users")) == 1
    post(client, "/account/delete", password="long-password")
    assert rows("SELECT * FROM users") == rows("SELECT * FROM expenses") == []


@pytest.mark.parametrize("url", ["/", "/login", "/register", "/pay", "/dashboard", "/terms", "/privacy", "/cookies", "/help",
                                 "/forgot-password"])
def test_public_pages(client, url):
    page = client.get(url)
    assert page.status_code == 200
    for link in re.findall(r'(?:href|src)="(/static/[^"]+)"', page.data.decode()):
        assert client.get(link).status_code == 200


def test_daily_amount_is_whole_rupees(client):
    set_up(client, "10000")
    assert summary(date(2026, 4, 1)).today == 33300  # 10,000 / 30 is 333.33


@pytest.mark.parametrize("slug", FEATURES)
def test_guests_can_open_features_and_return_after_signing_in(client, slug):
    url = page_of(slug)
    assert f'href="{url}"' in client.get("/").data.decode()
    page = client.get(url)
    assert page.status_code == 200 and b"data-guest" in page.data
    assert f'data-needs-login="{slug}"'.encode() in page.data or slug == "recurring" and b"feature=recurring" in page.data or slug in ("scam-check", "monthly-story")  # nothing there needs an account
    page = client.get(f"/login?feature={slug}").data.decode()
    assert "Sign in to continue" in page and f"/register?feature={slug}" in page
    assert post_only(client, f"/register?feature={slug}", country="IN", phone="9876543210", name="A", email="a@example.com",
                     password="long-password").location == url
    assert b"data-guest" not in client.get(url).data
    post(client, "/logout")
    assert post_only(client, f"/login?feature={slug}", email="a@example.com",
                     password="long-password").location == url


@pytest.mark.parametrize("url, slug", [("/budget/monthly", "safe-to-spend"), ("/expenses/add", "add-expense"),
                                       ("/bills/add", "bills"), ("/budget", "budget"), ("/split", "split"), ("/income/add", "income"), ("/goals/add", "goals"),
                                       ("/categories/add", "transactions"), ("/forecast/balance", "forecast")])
def test_guests_must_sign_in_to_submit(client, url, slug):
    answer = post_only(client, url, amount="250", category="Food", monthly_budget="30000", name="Phone", due_day="5")
    assert answer.location == f"/login?feature={slug}"
    assert rows("SELECT * FROM expenses") == rows("SELECT * FROM bills") == []


def test_guest_links_that_need_an_account(client):
    assert client.get("/charts?range=week").location == "/login?feature=charts"
    assert client.get("/expenses.csv").location == "/login?feature=export"
    assert client.get("/expenses/1/edit").location == "/login"


def page_of(slug):
    with app.test_request_context():
        return url_for(FEATURES[slug]["page"])


def post_only(client, url, **data):
    client.get("/login")
    with client.session_transaction() as session:
        token = session["csrf"]
    return client.post(url, data={**data, "csrf_token": token})


def test_unknown_feature_cannot_redirect_elsewhere(client):
    assert post_only(client, "/register?feature=//evil.example", country="IN", phone="9876543210", name="A", email="a@example.com",
                     password="long-password").location == "/dashboard"


def test_split_a_new_bill_logs_only_your_share(client):
    join(client)
    post(client, "/split", amount="1240", people="4", category="Food", note="Pizza night")
    assert rows("SELECT amount, note FROM expenses") == [{"amount": 31000, "note": "Pizza night (split 4 ways)"}]
    for bad in ({"people": "1"}, {"people": "21"}, {"amount": "0"}, {"people": "x"}):
        post(client, "/split", **{"amount": "100", "people": "2", "category": "Food", **bad})
    assert len(rows("SELECT * FROM expenses")) == 1


def test_monthly_budget_keeps_category_limits(client):
    join(client)
    post(client, "/budget", monthly_budget="30000", limit_Food="5000")
    post(client, "/budget/monthly", monthly_budget="40000")
    assert rows("SELECT category, amount FROM limits") == [{"category": "Food", "amount": 500000}]
    assert rows("SELECT monthly_budget FROM users") == [{"monthly_budget": 4000000}]


def test_download_can_be_filtered(client):
    set_up(client, "30000", [(100, "2026-01-05"), (200, "2026-02-05")])
    post(client, "/expenses/add", amount="3", category="Travel")
    lines = client.get("/expenses.csv?from=2026-02-01&category=Food").data.decode().splitlines()
    assert lines[1:] == ["2026-02-05,Food,2.00,,"]
    assert len(client.get("/expenses.csv").data.decode().splitlines()) == 4


@pytest.mark.parametrize("url", ["/dashboard", "/safe-to-spend", "/can-i-afford-it?amount=50", "/pay", "/bills", "/split",
                                 "/charts", "/budget", "/export", "/income", "/transactions", "/goals", "/expenses/add?amount=99.5&category=Travel", "/account"])
def test_pages_with_and_without_data(client, url):
    join(client)
    assert client.get(url).status_code == 200
    post(client, "/budget", monthly_budget="1000", limit_Food="100")
    for amount, category in (("2500", "Food"), ("99.50", "Travel")):
        post(client, "/expenses/add", amount=amount, category=category)
    for day in ("1", "15", "31"):
        post(client, "/bills/add", name="Bill", amount="399", due_day=day)
    post(client, "/bills/1/pay")
    assert client.get(url).status_code == 200


# ---- Password reset ----

@pytest.fixture
def inbox(monkeypatch):
    sent = []
    monkeypatch.setattr(mailer, "send", lambda app, to, subject, body: sent.append((to, body)))
    return sent


def reset_link(body):
    return re.search(r"/reset-password/\S+", body).group()


def test_password_reset(client, inbox):
    join(client)
    other = app.test_client()
    post(other, "/login", email="asha@example.com", password="long-password")
    post(client, "/logout")
    post(client, "/forgot-password", email="ASHA@example.com")
    to, body = inbox[0]
    link = reset_link(body)
    assert to == "asha@example.com" and f"{app.config['SITE_URL']}/reset-password/" in body
    assert client.get(link).status_code == 200
    assert b"at least 8" in post(client, link, password="short").data
    assert b"signed in" in post(client, link, password="brand-new-password").data
    assert b"data-guest" in other.get("/dashboard").data          # other devices are signed out
    assert client.get(link).location == "/forgot-password"        # the link works once
    post(client, "/logout")
    assert b"match" in post(client, "/login", email="asha@example.com", password="long-password").data
    assert b"data-guest" not in post(client, "/login", email="asha@example.com", password="brand-new-password").data


def test_reset_reveals_nothing_and_is_limited(client, inbox):
    join(client)
    post(client, "/logout")
    pages = [post(client, "/forgot-password", email=e).data.replace(e.encode(), b"") for e in ("asha@example.com", "no@example.com")]
    assert pages[0] == pages[1] and len(inbox) == 1
    for _ in range(5):
        post(client, "/forgot-password", email="asha@example.com")
    assert len(inbox) == 3


def test_reset_link_expires_and_cannot_be_forged(client, inbox, monkeypatch):
    join(client)
    post(client, "/logout")
    post(client, "/forgot-password", email="asha@example.com")
    link = reset_link(inbox[0][1])
    assert client.get(link[:-2] + "xx").location == "/forgot-password"
    now = site.time.time()
    monkeypatch.setattr("itsdangerous.timed.time.time", lambda: now + 31 * 60)
    assert client.get(link).location == "/forgot-password"


def test_password_guessing_is_limited(client):
    join(client)
    post(client, "/logout")
    for _ in range(10):
        assert b"match" in post(client, "/login", email="asha@example.com", password="wrong-password").data
    assert b"Too many tries" in post(client, "/login", email="asha@example.com", password="long-password").data


def test_account_without_a_password_can_be_deleted(client):
    join(client)
    with app.app_context(), get_db() as db:
        db.execute("UPDATE users SET password_hash = ?", (site.NO_PASSWORD + "x",))
        mark = site.fingerprint(db.execute("SELECT * FROM users").fetchone())
    with client.session_transaction() as session:
        session["password"] = mark
    post(client, "/account/delete", email="wrong@example.com")
    assert len(rows("SELECT * FROM users")) == 1
    post(client, "/account/delete", email="asha@example.com")
    assert rows("SELECT * FROM users") == []


def test_old_databases_are_upgraded(tmp_path):
    app.config["DATABASE"] = str(tmp_path / "old.db")
    with app.app_context():
        get_db().execute("CREATE TABLE users (id INTEGER PRIMARY KEY, name TEXT, email TEXT, password_hash TEXT, monthly_budget INTEGER)")
        init_db()
        init_db()
        assert "google_id" in get_db().execute("SELECT * FROM users LIMIT 1").description[5]


def test_error_pages(client):
    page = client.get("/nothing-here")
    assert page.status_code == 404 and b"find that page" in page.data
    assert b"frame-ancestors 'none'" in page.headers["Content-Security-Policy"].encode()


def test_other_addresses_are_refused(client):
    app.config["TRUSTED_HOSTS"] = ["cashlume.example"]
    assert client.get("/login", headers={"Host": "evil.example"}).status_code == 400
    assert client.get("/login", headers={"Host": "cashlume.example"}).status_code == 200


def test_mail_is_encrypted_and_sent(monkeypatch):
    steps = []

    class Server:
        def __init__(self, host, port, timeout): steps.append((host, port))
        def __enter__(self): return self
        def __exit__(self, *_): pass
        def starttls(self, context): steps.append("encrypted")
        esmtp_features = {"auth": " LOGIN PLAIN"}
        def ehlo(self): pass
        def auth_plain(self): pass
        def auth(self, how, answer): steps.append((self.user, self.password))
        def send_message(self, message): steps.append((message["To"], message.get_content().strip()))

    class Now:
        def __init__(self, target, daemon): self.start = target

    monkeypatch.setattr(mailer.smtplib, "SMTP", Server)
    monkeypatch.setattr(mailer.threading, "Thread", Now)
    monkeypatch.setitem(app.config, "SMTP_HOST", "mail.example")
    monkeypatch.setitem(app.config, "SMTP_PORT", 587)
    monkeypatch.setitem(app.config, "SMTP_USER", "me")
    monkeypatch.setitem(app.config, "SMTP_PASSWORD", "pw")
    mailer.send(app, "asha@example.com", "Hello", "Body ₹")
    assert steps == [("mail.example", 587), "encrypted", ("me", "pw"), ("asha@example.com", "Body ₹")]


# ---- Income, transactions and goals ----

def test_income(client):
    join(client)
    post(client, "/income/add", amount="52000", source="Salary", note="=cmd")
    for bad in ({"amount": "0"}, {"source": "Lottery"}, {"date": "2999-01-01"}):
        post(client, "/income/add", **{"amount": "5", "source": "Gift", **bad})
    assert [r["amount"] for r in rows("SELECT amount FROM income")] == [5200000]
    post(client, "/expenses/add", amount="13000", category="Food")
    page = client.get("/income").data.decode()
    assert "kept ₹39,000" in page and "75%" in page
    assert "Salary,52000.00,'=cmd" in client.get("/income.csv").data.decode()
    post(client, "/income/1/delete")
    assert rows("SELECT * FROM income") == []


def test_monthly_totals_cross_the_year(client):
    join(client)
    with app.app_context(), get_db() as db:
        db.executemany("INSERT INTO income (user_id, amount, source, date) VALUES (1, ?, 'Gift', ?)",
                       [(100, "2025-11-30"), (200, "2025-12-31"), (300, "2026-01-01"), (9, "2025-10-31")])
    with app.test_request_context():
        site.g.user = {"id": 1}
        assert site.monthly_totals("income", date(2026, 1, 31), 3) == [
            {"label": "Nov", "total": 100}, {"label": "Dec", "total": 200}, {"label": "Jan", "total": 300}]


def test_tags_and_repeat_warning(client):
    join(client)
    entry = dict(amount="250", category="Food", note="Lunch", tags="#Office, lunch  LUNCH")
    assert b"exactly like it" not in post(client, "/expenses/add", **entry).data
    assert b"exactly like it" in post(client, "/expenses/add", **entry).data
    assert rows("SELECT DISTINCT tags FROM expenses") == [{"tags": "office lunch"}]
    assert b'data-tag="office"' in client.get("/transactions").data


def test_own_categories(client):
    join(client)
    for name in ("Petrol", "petrol", "food", "<b>", "", "x" * 21):
        post(client, "/categories/add", name=name)
    assert [r["name"] for r in rows("SELECT name FROM categories")] == ["Petrol"]
    post(client, "/expenses/add", amount="500", category="Petrol")
    post(client, "/budget", monthly_budget="9000", limit_Petrol="2000")
    for url in ("/charts", "/transactions", "/dashboard", "/budget", "/export", "/pay", "/expenses/add"):
        assert b"Petrol" in client.get(url).data or url == "/pay"
    post(client, "/logout")
    join(client, "other@example.com")
    assert b"Petrol" not in client.get("/expenses/add").data
    assert post(client, "/categories/delete", name="Petrol").status_code == 404
    post(client, "/logout")
    post(client, "/login", email="asha@example.com", password="long-password")
    assert post(client, "/categories/delete", name="Food").status_code == 404
    post(client, "/categories/delete", name="Petrol")
    assert rows("SELECT category FROM expenses") == [{"category": "Other"}] and rows("SELECT * FROM limits") == []


def test_goals(client, monkeypatch):
    join(client)
    today = date.today()
    due = date(today.year + 1, today.month, 1)
    post(client, "/goals/add", name="Trip", target="1000", due=due.isoformat())
    for bad in ({"name": ""}, {"target": "0"}, {"due": "2020-01-01"}):
        post(client, "/goals/add", **{"name": "Bad", "target": "10", **bad})
    assert len(rows("SELECT * FROM goals")) == 1
    months = 12 + (1 >= today.day)
    assert f"Save ₹{-(-1000 // months)} a month" in client.get("/goals").data.decode()
    post(client, "/goals/1/move", amount="400", direction="in")
    assert b"only has" in post(client, "/goals/1/move", amount="401", direction="out").data
    post(client, "/goals/1/move", amount="100", direction="out")
    assert b"fully saved" in post(client, "/goals/1/move", amount="700", direction="in").data
    assert rows("SELECT SUM(amount) AS s FROM goal_moves") == [{"s": 100000}]


def test_income_and_goals_are_private(client):
    join(client)
    post(client, "/income/add", amount="5", source="Gift")
    post(client, "/goals/add", name="Trip", target="1000")
    post(client, "/logout")
    join(client, "other@example.com")
    for url in ("/income/1/delete", "/goals/1/move", "/goals/1/delete"):
        assert post(client, url, amount="1", direction="in").status_code == 404
    assert b'class="goal' not in client.get("/goals").data.replace(b'class="goal-grid', b"")


# ---- Recurring payments and the forecast ----

def paid(name, amounts, *days):
    return [{"name": name, "amount": amount, "date": day, "is_bill": 0} for amount, day in zip(amounts, days)]


def only(rows_, today):
    found = forecast.find_repeats(rows_, today)
    assert len(found) <= 1
    return found[0] if found else None


def test_months_keep_to_the_last_day():
    assert forecast.add_months(date(2026, 1, 31), 1) == date(2026, 2, 28)
    assert forecast.add_months(date(2026, 2, 28), 1, 31) == date(2026, 3, 31)
    assert forecast.add_months(date(2026, 12, 5), 1) == date(2027, 1, 5)
    assert forecast.add_months(date(2026, 1, 5), -1) == date(2025, 12, 5)


def test_finds_a_monthly_payment_and_its_price_rise():
    rows_ = paid("Netflix Jan", [100, 100, 150], "2026-01-31", "2026-02-28", "2026-03-31")
    rows_[1]["name"] = "netflix"
    item = only(rows_, date(2026, 4, 2))
    assert (item["cadence"], item["amount"], item["due"]) == ("monthly", 150, date(2026, 4, 30))
    assert item["rise"] == {"by": 50, "since": date(2026, 3, 31)}
    assert forecast.yearly_cost(item) == 1800
    assert only(rows_, date(2026, 6, 1)) is None  # stopped


def test_ordinary_shopping_is_not_a_repeat():
    today = date(2026, 3, 1)
    every = lambda gap: [(today - timedelta(days=gap * n)).isoformat() for n in range(5, 0, -1)]
    assert only(paid("Cab", [100] * 5, *every(6)), today) is None
    assert only(paid("Cab", [100] * 5, *every(7)), today)["cadence"] == "weekly"
    assert only(paid("Groceries", [100, 300, 120, 500, 90], *every(7)), today) is None
    assert only(paid("Rent", [100, 100], "2026-01-05", "2026-02-05"), today) is None
    assert only(paid("", [100] * 5, *every(7)), today) is None


def test_lookalikes():
    items = [{"name": name} for name in ("Music", "Music family", "Gym")]
    forecast.mark_lookalikes(items)
    assert [item["twin"] for item in items] == ["Music family", "Music", None]


def test_usual_spending_leaves_out_repeats_and_bills():
    today = date(2026, 3, 1)
    rows_ = paid("Lunch", [10000] * 10, *[(today - timedelta(days=n)).isoformat() for n in range(1, 11)])
    rows_ += paid("Rent", [900000], "2026-02-25") + [{**paid("Phone", [50000], "2026-02-26")[0], "is_bill": 1}]
    assert forecast.usual_daily(rows_, [{"key": "rent"}], today) == (10000, 10)
    assert forecast.usual_daily(paid("Lunch", [70000], "2026-02-28"), [], today) == (10000, 1)
    assert forecast.usual_daily([], [], today) == (0, 0)


def log_months(client, name, amount, ahead_days, count=3):
    due = date.today() + timedelta(days=ahead_days)
    for back in range(count, 0, -1):
        post(client, "/expenses/add", amount=amount, category="Other", note=name, date=forecast.add_months(due, -back).isoformat())
    return due


def outlook_now():
    with app.test_request_context():
        site.g.user = get_db().execute("SELECT * FROM users WHERE id = 1").fetchone()
        return site.outlook(date.today())


def test_balance_moves_only_with_new_entries(client):
    join(client)
    post(client, "/expenses/add", amount="999", category="Food")
    assert outlook_now()["line"] is None
    for bad in ("", "-5", "abc"):
        post(client, "/forecast/balance", balance=bad)
    assert outlook_now()["balance"] is None
    post(client, "/forecast/balance", balance="0")
    assert outlook_now()["balance"] == 0
    post(client, "/forecast/balance", balance="10,000")
    post(client, "/expenses/add", amount="500", category="Food")
    post(client, "/income/add", amount="200", source="Gift")
    post(client, "/expenses/add", amount="70", category="Food", date=(date.today() - timedelta(days=2)).isoformat())
    assert outlook_now()["balance"] == 970000
    post(client, "/expenses/2/delete")
    post(client, "/expenses/1/delete")
    assert outlook_now()["balance"] == 1020000


def test_forecast_counts_a_payment_once_and_warns(client):
    join(client)
    log_months(client, "Rent", "9000", 5)
    post(client, "/forecast/balance", balance="8000")
    result = outlook_now()
    rent = [event for event in result["events"] if event["name"] == "Rent"]
    assert [event["day"] for event in rent] == [5] and result["daily"] == 0
    assert result["short"] == date.today() + timedelta(days=5) and result["line"][-1] == -100000
    assert "Short from" in client.get("/dashboard").data.decode()
    post(client, "/recurring/bill", key="rent")
    assert [event["day"] for event in outlook_now()["events"]] == [5]
    assert client.get("/recurring").data.decode().count('class="repeat"') == 1


def test_a_payment_made_this_month_becomes_a_paid_bill(client, monkeypatch):
    class Day(date):
        @classmethod
        def today(cls): return cls(2026, 3, 20)
    monkeypatch.setattr(site, "date", Day)
    join(client)
    for month in (1, 2, 3):
        post(client, "/expenses/add", amount="500", category="Other", note="Gym", date=f"2026-0{month}-10")
    assert post(client, "/recurring/bill", key="nope").status_code == 404
    post(client, "/recurring/bill", key="gym")
    assert rows("SELECT name, amount, due_day FROM bills") == [{"name": "Gym", "amount": 50000, "due_day": 10}]
    assert [r["bill_id"] for r in rows("SELECT bill_id FROM expenses ORDER BY date")] == [None, None, 1]
    with app.test_request_context():
        site.g.user = {"id": 1}
        assert [item["due"] for item in site.repeating(Day.today())] == [date(2026, 4, 10)]


def test_hiding_a_repeat(client):
    join(client)
    log_months(client, "Dinner", "900", 4)
    assert b'class="repeat"' in client.get("/recurring").data
    post(client, "/recurring/hide", key="dinner")
    assert b'class="repeat"' not in client.get("/recurring").data and outlook_now()["events"] == []
    post(client, "/recurring/show")
    assert b'class="repeat"' in client.get("/recurring").data


def test_income_in_the_forecast(client):
    join(client)
    today = date.today()
    post(client, "/income/add", amount="30000", source="Salary", date=(today - timedelta(days=10)).isoformat())
    post(client, "/income/add", amount="500", source="Gift")
    assert [(e["name"], e["amount"], e["about"]) for e in outlook_now()["events"]] == [("Salary", 3000000, "Assumed monthly")]
    with app.app_context(), get_db() as db:
        db.execute("UPDATE income SET date = ? WHERE source = 'Salary'", ((today - timedelta(days=33)).isoformat(),))
    result = outlook_now()
    assert [item["name"] for item in result["late"]] == ["Salary"]
    assert all(event["day"] > 20 for event in result["events"])


def test_old_databases_gain_the_balance_columns(tmp_path):
    app.config["DATABASE"] = str(tmp_path / "old.db")
    with app.app_context():
        db = get_db()
        db.executescript("""CREATE TABLE users (id INTEGER PRIMARY KEY, name TEXT, email TEXT, password_hash TEXT, monthly_budget INTEGER);
            CREATE TABLE expenses (id INTEGER PRIMARY KEY, user_id INTEGER, amount INTEGER, category TEXT, date TEXT, note TEXT DEFAULT '',
                source TEXT, is_bill INTEGER DEFAULT 0, bill_id INTEGER);
            CREATE TABLE income (id INTEGER PRIMARY KEY, user_id INTEGER, amount INTEGER, source TEXT, date TEXT, note TEXT DEFAULT '');
            INSERT INTO income VALUES (1, 1, 5, 'Gift', '2026-01-01', '');""")
        init_db()
        assert db.execute("SELECT since_balance FROM income").fetchone()[0] == 1
        assert {"balance", "balance_date"} <= {column[0] for column in db.execute("SELECT * FROM users").description}


# ---- Health score, net worth and the simulator ----

def facts(**changes):
    return {"earned": None, "spent": 0, "reserve": None, "budget": None, "used": 0, "elapsed": 0.5, "emi": 0,
            "debts_known": False, "bills": False, "overdue": 0, **changes}


def test_health_score_only_counts_what_is_known():
    assert maths.health(facts(), rupees)["score"] is None
    assert maths.health(facts(earned=100, spent=80), rupees)["score"] is None
    good = maths.health(facts(earned=100, spent=80, reserve=240, budget=100, used=50, debts_known=True, bills=True), rupees)
    assert good["score"] == 100 and len(good["checks"]) == 5 and not any(c["tip"] for c in good["checks"])
    bad = maths.health(facts(earned=100, spent=150, reserve=0, budget=100, used=90, emi=60, debts_known=True, bills=True, overdue=3), rupees)
    assert bad["score"] == 0


def test_unusual_spending():
    today = date(2026, 5, 20)
    rows_ = [{"category": "Food", "amount": 20000, "date": f"2026-04-{day:02d}"} for day in range(1, 7)]
    big = {"category": "Food", "amount": 90000, "date": "2026-05-10"}
    assert [r["times"] for r in maths.unusual(rows_ + [big], today)] == [4]
    assert maths.unusual(rows_[:4] + [big], today) == []
    assert maths.unusual(rows_ + [{**big, "amount": 59900}], today) == []


def test_loan_payoff():
    assert maths.payoff(120000, 0, 10000) == {"months": 12, "interest": 0}
    assert maths.payoff(10000000, 1200, 100000) is None
    # ₹1,00,000 at 12% paid at ₹8,885 a month is the standard one-year loan.
    result = maths.payoff(10000000, 1200, 888500)
    assert result["months"] == 12 and 660000 < result["interest"] < 662500


def test_category_predictions():
    today = date(2026, 4, 11)
    rows_ = [{"category": "Food", "amount": 10000, "date": f"2026-04-{day:02d}"} for day in range(1, 11)]
    assert maths.predict_categories(rows_, rows_, today, date(2026, 4, 30)) == [{"category": "Food", "spent": 100000, "total": 290000}]


def test_challenge(client):
    join(client)
    assert b"Choose how long" in post(client, "/insights/challenge", days="5").data
    post(client, "/insights/challenge", days="7", category="Food")
    post(client, "/expenses/add", amount="50", category="Travel")
    assert b"is-slip" not in client.get("/insights").data
    post(client, "/expenses/add", amount="50", category="Food")
    assert b"is-slip" in client.get("/insights").data
    post(client, "/logout")
    join(client, "other@example.com")
    assert post(client, "/insights/challenge/1/delete").status_code == 404


def test_net_worth(client):
    join(client)
    post(client, "/net-worth/add", kind="Bank account", value="50,000")
    post(client, "/net-worth/add", kind="Loan", name="Bike", value="20000", rate="10.5", monthly="2000", due_day="5")
    for bad in ({"kind": "Yacht"}, {"value": ""}, {"value": "x"}, {"rate": "99"}):
        post(client, "/net-worth/add", **{"kind": "Loan", "value": "5", **bad})
    assert len(rows("SELECT * FROM holdings")) == 2
    assert rows("SELECT name, amount, due_day FROM bills") == [{"name": "Bike", "amount": 200000, "due_day": 5}]
    page = client.get("/net-worth").data.decode()
    assert "worth ₹30,000" in page and "Clear by" in page
    post(client, "/net-worth/2/update", value="0")
    assert rows("SELECT total FROM worth_history") == [{"total": 5000000}]
    assert "Cleared" in client.get("/net-worth").data.decode()
    for url in ("/dashboard", "/insights", "/future"):
        assert client.get(url).status_code == 200
    post(client, "/logout")
    join(client, "other@example.com")
    assert post(client, "/net-worth/1/update", value="1").status_code == 404
    assert post(client, "/net-worth/1/delete").status_code == 404


def test_demo_account_opens_every_page(client):
    with app.app_context():
        site.seed_db("demo@example.com", "demo-password")
    post(client, "/login", email="demo@example.com", password="demo-password")
    for item in FEATURES.values():
        with app.test_request_context():
            url = url_for(item["page"])
        assert client.get(url).status_code == 200


# ---- Groups ----

def test_settling_clears_every_balance():
    owed = {1: 5000, 2: -2000, 3: -4000, 4: 1000}
    moves = settle(owed)
    for payer, receiver, amount in moves:
        owed[payer] += amount
        owed[receiver] -= amount
    assert set(owed.values()) == {0} and len(moves) == 3
    assert equal_shares(1000, [1, 2, 3], 2) == {1: 333, 2: 334, 3: 333}
    assert equal_shares(1000, [1, 2, 3], 9) == {1: 334, 2: 333, 3: 333}


def test_group_costs_and_settling(client):
    join(client)
    post(client, "/groups/add", name="Goa", kind="Trip", people="Priya, Ravi", budget="5000")
    assert [r["name"] for r in rows("SELECT name FROM members")] == ["Asha", "Priya", "Ravi"]
    post(client, "/groups/1/expense", amount="900", note="Dinner", paid_by="1", how="equal", with_1="1", with_2="1", with_3="1", log="1", category="Food")
    assert rows("SELECT amount, note FROM expenses") == [{"amount": 30000, "note": "Dinner (Goa)"}]
    assert b"add up to" in post(client, "/groups/1/expense", amount="100", paid_by="2", how="custom", share_1="60", share_2="30").data
    post(client, "/groups/1/expense", amount="100", paid_by="2", how="custom", share_1="60", share_2="40")
    for bad in ({"paid_by": "99"}, {"amount": "0"}, {"date": "2999-01-01"}):
        post(client, "/groups/1/expense", **{"amount": "5", "paid_by": "1", "how": "equal", "with_1": "1", **bad})
    assert len(rows("SELECT * FROM group_expenses")) == 2
    page = client.get("/groups/1").data.decode()
    assert "owed ₹540" in page and "Priya pays Asha" in page
    post(client, "/groups/1/settle", **{"from": "3", "to": "1", "amount": "30000"})
    assert b"changed" in post(client, "/groups/1/settle", **{"from": "3", "to": "1", "amount": "30000"}).data
    post(client, "/groups/1/settle", **{"from": "2", "to": "1", "amount": "24000"})
    assert b"Everyone is even" in client.get("/groups/1").data


def test_joining_a_group(client):
    join(client)
    post(client, "/groups/add", name="Flat", kind="Home", people="Ravi")
    token = rows("SELECT token FROM groups")[0]["token"]
    post(client, "/logout")
    join(client, "stranger@example.com")
    for url in ("/groups/1/expense", "/groups/1/settle", "/groups/1/person", "/groups/1/delete", "/groups/1/new-link"):
        assert post(client, url).status_code == 404
    assert client.get("/groups/1").status_code == 404 and client.get("/groups/join/wrong").status_code == 404
    post(client, "/logout")
    assert b"Join Flat" in client.get(f"/groups/join/{token}").data
    assert b"Who are you?" in join(client, "ravi@example.com").data
    post(client, f"/groups/join/{token}", member="2")
    assert rows("SELECT user_id FROM members ORDER BY id") == [{"user_id": 1}, {"user_id": 3}]
    assert client.get("/groups/1").status_code == 200
    assert post(client, "/groups/1/delete").status_code == 404
    post(client, "/account/delete", password="long-password")
    assert rows("SELECT name, user_id FROM members WHERE id = 2") == [{"name": "Ravi", "user_id": None}]
    post(client, "/login", email="asha@example.com", password="long-password")
    post(client, "/account/delete", password="long-password")
    assert rows("SELECT * FROM groups") == [] and rows("SELECT * FROM group_shares") == []


# ---- Reports and import ----

def test_financial_year_report(client):
    from data_pages import year_start
    assert [year_start(date(2026, 3, 31)), year_start(date(2026, 4, 1))] == [date(2025, 4, 1), date(2026, 4, 1)]
    join(client)
    post(client, "/expenses/add", amount="1500", category="Health", note="=1+1", tags="80d", date="2025-04-01")
    post(client, "/expenses/add", amount="99", category="Food", date="2025-03-31")
    post(client, "/income/add", amount="5000", source="Salary", date="2025-04-02")
    url = "?range=custom&from=2025-04-01&to=2026-03-31"
    page = client.get("/reports" + url).data.decode()
    assert "₹1,500" in page and "80D health insurance" in page and "₹99" not in page
    book = client.get("/report.xlsx" + url)
    table = statements.from_xlsx(book.data)
    assert ["Money out", "1500.00"] in table and ["80D health insurance", "1500.00"] in table


def test_excel_round_trip():
    data = xlsx.workbook({"Sheet": [["Date", "Narration", "Debit"], [date(2026, 1, 5), "A & B <x>\x01", 12345]]})
    assert statements.read("a.xlsx", data) == [{"date": "2026-01-05", "name": "A & B <x>", "amount": 12345, "kind": "out"}]


def test_reading_bank_csv():
    text = """Account,XX12
Date,Narration,Chq./Ref.No.,Value Dt,Withdrawal Amt.,Deposit Amt.,Closing Balance
01/11/25,UPI-SWIGGY-swiggy@ybl-HDFC0001234-512345678901-Order,1,01/11/25,"1,250.50",,9000
02/11/25,SALARY NOV,2,02/11/25,,"52,000.00",61000
Total,,,,1250.50,52000,"""
    assert statements.read("a.csv", text.encode()) == [
        {"date": "2025-11-02", "name": "SALARY NOV", "amount": 5200000, "kind": "in"},
        {"date": "2025-11-01", "name": "SWIGGY", "amount": 125050, "kind": "out"}]
    typed = "Transaction Date;Description;Amount;Dr/Cr\n5-Nov-2025;Tea;20.00;DR\n06 Nov 2025 10:30 AM;Refund;15;CR"
    assert [(r["name"], r["amount"], r["kind"]) for r in statements.read("b.csv", typed.encode())] == [("Refund", 1500, "in"), ("Tea", 2000, "out")]


def test_reading_upi_app_text():
    text = """Transaction statement
01 Nov, 2025 - 30 Nov, 2025
Sent ₹270 Received ₹500
01 Nov, 2025
08:15 PM
Paid to Corner Cafe
UPI Transaction ID: 530512345678
Paid by HDFC Bank 1234
₹250
Nov 03, 2025
09:00 am
Received from Priya Shah CREDIT ₹500
Transaction ID T25
Nov 04, 2025 Paid to Metro DEBIT ₹20"""
    assert [(r["date"], r["name"], r["amount"], r["kind"]) for r in statements.read(text=text)] == [
        ("2025-11-04", "Metro", 2000, "out"), ("2025-11-03", "Priya Shah", 50000, "in"), ("2025-11-01", "Corner Cafe", 25000, "out")]


def pdf(lines):
    body = "BT /F1 12 Tf 50 700 Td 14 TL " + " ".join(f"({line}) Tj T*" for line in lines) + " ET"
    parts = ["<</Type/Catalog/Pages 2 0 R>>", "<</Type/Pages/Kids[3 0 R]/Count 1>>",
             "<</Type/Page/Parent 2 0 R/MediaBox[0 0 600 800]/Contents 4 0 R/Resources<</Font<</F1 5 0 R>>>>>>",
             f"<</Length {len(body)}>>stream\n{body}\nendstream", "<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>"]
    out, places = "%PDF-1.4\n", []
    for n, part in enumerate(parts, 1):
        places.append(len(out))
        out += f"{n} 0 obj{part}endobj\n"
    table = "".join(f"{place:010d} 00000 n \n" for place in places)
    return (out + f"xref\n0 6\n0000000000 65535 f \n{table}trailer<</Size 6/Root 1 0 R>>\nstartxref\n{len(out)}\n%%EOF").encode()


def test_unreadable_files_and_pdfs():
    assert statements.read("a.pdf", pdf(["01 Nov 2025", "Paid to Cafe", "Rs. 250.00"]))[0]["amount"] == 25000
    for name, data in (("a.csv", b"hello"), ("a.xlsx", b"PK broken"), ("a.pdf", b"%PDF broken"), ("a.xls", b"\xd0\xcf"), ("", b""), ("a.csv", b"\x00\xff" * 50)):
        with pytest.raises(statements.Unreadable):
            statements.read(name, data)


def test_import_review_and_save(client):
    assert b"You need an account" in post(client, "/import", text="01 Nov 2025 Paid to Cafe Rs. 5").data
    join(client)
    post(client, "/expenses/add", amount="20", category="Travel", note="Metro", date="2025-11-04")
    csv_text = b"Date,Narration,Debit,Credit\n04/11/2025,Metro,20,\n04/11/2025,Metro,20,\n05/11/2025,Swiggy,300,\n06/11/2025,Salary,,50000\n"
    page = post(client, "/import", file=(io.BytesIO(csv_text + b" " * 100_000), "bank.csv")).data.decode()
    assert page.count("Looks already logged") == 1 and page.count("<option selected>Travel") == 2
    assert "<option selected>Food" in page and "<option selected>Salary" in page
    good = [{"date": "2025-11-05", "amount": 30000, "kind": "out", "name": "Swiggy", "group": "Food"},
            {"date": "2025-11-06", "amount": 5000000, "kind": "in", "name": "Salary", "group": "Salary"}]
    for change in ({"amount": -5}, {"amount": True}, {"group": "Nope"}, {"date": "2999-01-01"}, {"date": 5}):
        assert b"nothing was saved" in post(client, "/import/save", picked=json.dumps([good[1], {**good[0], **change}])).data
    assert b"nothing was saved" in post(client, "/import/save", picked="{}").data
    assert rows("SELECT * FROM income") == []
    assert b"1 expense and 1 income entry added" in post(client, "/import/save", picked=json.dumps(good)).data


# ---- Security ----

def code_now(offset=0):
    secret = rows("SELECT COALESCE(totp, totp_next) AS s FROM users WHERE id = 1")[0]["s"]
    return security_pages.code_at(secret, int(time.time()) // 30 + offset)


def turn_on_codes(client):
    post(client, "/security/codes/start", confirm="long-password")
    page = post(client, "/security/codes/on", code=code_now(-1)).data.decode()
    return re.findall(r"<li>([0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4})</li>", page)


def test_authenticator_codes_match_the_standard():
    # The published RFC 6238 example: at 59 seconds the code ends 287082.
    assert security_pages.code_at("GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ", 59 // 30) == "287082"


def test_two_step_sign_in(client):
    join(client)
    assert b"nothing changed" in post(client, "/security/codes/start", confirm="wrong").data
    codes = turn_on_codes(client)
    assert len(codes) == 8 and codes[0].encode() not in client.get("/security").data
    post(client, "/logout")
    assert b"One more step" in post(client, "/login", email="asha@example.com", password="long-password").data
    assert b"data-guest" in client.get("/dashboard").data
    assert b"right" in post(client, "/login/code", code="000000").data
    code = code_now()
    assert b"Safe to spend" in post(client, "/login/code", code=code).data
    post(client, "/logout")
    post(client, "/login", email="asha@example.com", password="long-password")
    assert b"already used" in post(client, "/login/code", code=code).data
    post(client, "/login/code", code=codes[0].upper().replace("-", " "))
    assert b"data-guest" not in client.get("/dashboard").data
    post(client, "/logout")
    post(client, "/login", email="asha@example.com", password="long-password")
    assert b"already used" in post(client, "/login/code", code=codes[0]).data
    for _ in range(9):
        post(client, "/login/code", code="1")
    assert b"Too many" in post(client, "/login/code", code=codes[1]).data


def test_password_reset_still_needs_the_second_step(client):
    join(client)
    turn_on_codes(client)
    post(client, "/logout")
    with app.app_context():
        row = get_db().execute("SELECT * FROM users").fetchone()
        token = site.reset_tokens().dumps([1, site.fingerprint(row)])
    assert b"One more step" in post(client, f"/reset-password/{token}", password="another-password").data
    assert b"data-guest" in client.get("/dashboard").data


def test_signing_out_devices_and_new_device_email(client, monkeypatch):
    sent = []
    monkeypatch.setattr(mailer, "send", lambda app, to, subject, body: sent.append((to, body)))
    join(client)
    phone = app.test_client()
    phone.environ_base["HTTP_USER_AGENT"] = "Mozilla/5.0 (iPhone) Safari"
    post(phone, "/login", email="asha@example.com", password="long-password")
    assert len(sent) == 1 and "Safari on iPhone" in sent[0][1]
    page = client.get("/security").data.decode()
    assert "Safari on iPhone" in page and "This device" in page
    other = rows("SELECT id FROM devices WHERE name = 'Safari on iPhone'")[0]["id"]
    post(client, "/security/device", id=other)
    assert b"data-guest" in phone.get("/dashboard").data and b"data-guest" not in client.get("/dashboard").data
    post(phone, "/login", email="asha@example.com", password="long-password")
    assert len(sent) == 1
    post(client, "/logout")
    join(client, "other@example.com")
    post(client, "/security/device", id=rows("SELECT id FROM devices WHERE name = 'Safari on iPhone'")[0]["id"])
    assert b"data-guest" not in phone.get("/dashboard").data


def test_freezing(client):
    join(client)
    post(client, "/security/freeze", confirm="long-password")
    assert b"frozen" in post(client, "/expenses/add", amount="5", category="Food").data
    assert rows("SELECT * FROM expenses") == []
    assert client.get("/expenses.csv").status_code == 302 and client.get("/dashboard").status_code == 200
    post(client, "/security/freeze", confirm="wrong")
    assert rows("SELECT frozen FROM users") == [{"frozen": 1}]
    post(client, "/security/freeze", confirm="long-password")
    post(client, "/expenses/add", amount="5", category="Food")
    assert len(rows("SELECT * FROM expenses")) == 1


def test_bad_passkeys_are_refused(client):
    join(client)
    assert b"doesn" in post(client, "/security/passkey/options", confirm="wrong").data
    assert b"challenge" in post(client, "/security/passkey/options", confirm="long-password").data
    for text in ("", "{}", "[]", '{"id": "x"}', "null"):
        assert post(client, "/security/passkey/add", credential=text).status_code == 400
        assert post(client, "/login/passkey", credential=text).status_code == 400


# ---- Accounts and cards ----

def live(client):
    return {item["id"]: item["value"] for item in client.get("/accounts/live").json["items"]}


def two_accounts(client):
    join(client)
    post(client, "/accounts/add", kind="Bank account", bank="HDFC Bank", last4="4821", value="10000")
    post(client, "/accounts/add", kind="Credit card", bank="ICICI Bank", last4="7730", value="2000", credit_limit="50000", due_day="18")


def test_account_balances_follow_what_is_logged(client):
    two_accounts(client)
    assert live(client) == {1: 1000000, 2: 200000}
    post(client, "/expenses/add", amount="500", category="Food", account="1")
    post(client, "/expenses/add", amount="300", category="Food", account="2", source="upi")
    post(client, "/income/add", amount="1000", source="Salary", account="1")
    assert live(client) == {1: 1050000, 2: 230000}
    post(client, "/accounts/move", **{"from": "1", "to": "2", "amount": "2300"})
    assert live(client) == {1: 820000, 2: 0}
    assert len(rows("SELECT * FROM expenses")) == 2  # paying the card isn't spending
    assert "₹8,200" in client.get("/accounts").data.decode() and "₹8,200" in client.get("/net-worth").data.decode()
    post(client, "/expenses/1/edit", amount="700", category="Food", date=date.today().isoformat(), account="1")
    assert live(client)[1] == 800000
    post(client, "/expenses/1/delete")
    post(client, "/accounts/move/1/delete")
    assert live(client) == {1: 1100000, 2: 230000}


def test_setting_a_balance_absorbs_what_was_logged(client):
    two_accounts(client)
    post(client, "/expenses/add", amount="500", category="Food", account="1")
    post(client, "/net-worth/1/update", value="9000", back="accounts")
    assert live(client)[1] == 900000
    post(client, "/expenses/1/delete")
    assert live(client)[1] == 900000
    post(client, "/expenses/add", amount="100", category="Food", account="1", date=(date.today() - timedelta(days=3)).isoformat())
    assert live(client)[1] == 900000  # from before the balance was typed, so it's already in it
    post(client, "/expenses/add", amount="100", category="Food", account="1")
    assert live(client)[1] == 890000


def test_full_card_numbers_are_refused(client):
    join(client)
    for wrong in ({"last4": "4111111111111111"}, {"name": "4111 1111 1111 1111"}, {"last4": "12"}, {"due_day": "40"}, {"value": ""}, {"kind": "Gold"}):
        post(client, "/accounts/add", **{"kind": "Credit card", "bank": "ICICI Bank", "value": "100", **wrong})
    assert rows("SELECT * FROM holdings") == []


def test_accounts_stay_private(client):
    two_accounts(client)
    post(client, "/expenses/add", amount="500", category="Food", account="1")
    post(client, "/logout")
    join(client, "ravi@example.com")
    post(client, "/expenses/add", amount="10", category="Food", account="1")
    assert rows("SELECT account_id FROM expenses WHERE user_id = 2") == [{"account_id": None}]
    assert live(client) == {} and b"HDFC Bank</b>" not in client.get("/accounts").data
    post(client, "/accounts/move", **{"from": "1", "to": "2", "amount": "5"})
    assert rows("SELECT * FROM transfers") == []


def test_removing_an_account_keeps_its_expenses(client):
    two_accounts(client)
    post(client, "/expenses/add", amount="500", category="Food", account="1")
    post(client, "/net-worth/1/delete", back="accounts")
    assert rows("SELECT amount, account_id FROM expenses") == [{"amount": 50000, "account_id": None}]


def test_imported_rows_can_join_an_account(client):
    two_accounts(client)
    row = {"date": date.today().isoformat(), "amount": 2500, "kind": "out", "name": "Tea", "group": "Food"}
    post(client, "/import/save", picked=json.dumps([row]), account="1")
    assert live(client)[1] == 997500


def test_older_databases_gain_the_new_columns(client):
    with app.app_context():
        db = get_db()
        db.executescript("DROP TABLE expenses; CREATE TABLE expenses (id INTEGER PRIMARY KEY, user_id INTEGER, amount INTEGER, category TEXT, "
                         "date TEXT, note TEXT DEFAULT '', source TEXT DEFAULT 'manual', is_bill INTEGER DEFAULT 0, bill_id INTEGER);"
                         "DROP TABLE holdings; CREATE TABLE holdings (id INTEGER PRIMARY KEY, user_id INTEGER, kind TEXT, name TEXT, value INTEGER, "
                         "rate INTEGER DEFAULT 0, monthly INTEGER DEFAULT 0, credit_limit INTEGER);"
                         "INSERT INTO holdings (user_id, kind, name, value) VALUES (1, 'Bank account', 'Old savings', 5000);")
        init_db()
    join(client)
    post(client, "/expenses/add", amount="10", category="Food", account="1")
    assert live(client) == {1: 4000}


# ---- Location on payments ----

def test_payment_locations_are_rounded_compared_and_deletable(client):
    join(client)
    here = {"lat": "12.971599", "lng": "77.594566"}
    assert post(client, "/pay/place", **here).json["level"] == "first"
    post(client, "/expenses/add", amount="50", category="Food", source="upi", **here)
    assert rows("SELECT lat, lng FROM expenses") == [{"lat": 12.97, "lng": 77.59}]
    assert post(client, "/pay/place", **here).json["level"] == "yes"
    far = post(client, "/pay/place", lat="28.61", lng="77.21").json
    assert far["level"] == "careful" and "1,740 km" in far["message"]
    for wrong in ({"lat": "nan", "lng": "1"}, {"lat": "91", "lng": "1"}, {}):
        assert post(client, "/pay/place", **wrong).status_code == 400
    post(client, "/expenses/add", amount="60", category="Food", **here)  # not a UPI payment
    assert rows("SELECT lat FROM expenses WHERE amount = 6000") == [{"lat": None}]
    post(client, "/pay/places/delete")
    assert rows("SELECT * FROM expenses WHERE lat IS NOT NULL") == []


# ---- Reminders ----

@pytest.fixture
def outbox(monkeypatch):
    sent = []
    monkeypatch.setattr(mailer, "refused", lambda config: False)
    monkeypatch.setattr(mailer, "send", lambda app, to, subject, body, wait=False: sent.append((to, body)) or True)
    return sent


def test_reminders_are_sent_once_and_can_be_stopped(client, outbox):
    two_accounts(client)
    day = date(2026, 4, 29)
    post(client, "/bills/add", name="Rent", amount="9000", due_day="1")
    post(client, "/bills/add", name="Phone", amount="399", due_day="20")
    assert run_on(day) == 0  # off until asked for
    post(client, "/account/reminders", bills="on", low="2000")
    assert run_on(day) == 1 and run_on(day) == 0
    to, body = outbox[-1]
    assert to == "asha@example.com" and "Rent: ₹9,000, due on 1 May" in body and "Phone" not in body
    assert run_on(date(2026, 4, 17)) == 1 and "ICICI Bank: payment due tomorrow. You owe ₹2,000" in outbox[-1][1]
    post(client, "/forecast/balance", balance="1500")
    assert run_on(day) == 1 and "below the ₹2,000" in outbox[-1][1]
    post(client, "/logout")
    link = re.search(r"/reminders/stop/\S+", body)[0]
    assert b"Turn off" in client.get(link).data and rows("SELECT remind_bills FROM users") == [{"remind_bills": 1}]
    post(client, link)
    assert rows("SELECT remind_bills, remind_low FROM users") == [{"remind_bills": 0, "remind_low": None}]
    assert client.get("/reminders/stop/made-up").status_code == 404


def run_on(day):
    with app.test_request_context():
        return reminder_pages.send_due(day)


def test_a_failed_reminder_is_tried_again(client, monkeypatch):
    join(client)
    post(client, "/bills/add", name="Rent", amount="9000", due_day="10")
    post(client, "/account/reminders", bills="on")
    monkeypatch.setattr(mailer, "send", lambda *a, **k: False)
    assert run_on(date(2026, 4, 10)) == 0
    monkeypatch.setattr(mailer, "send", lambda *a, **k: True)
    assert run_on(date(2026, 4, 10)) == 1


# ---- Currency ----

def test_rates_are_saved_and_survive_an_outage(client, monkeypatch):
    monkeypatch.setattr(currency_pages, "tried", 0)
    monkeypatch.setattr(currency_pages, "download", lambda: ({"USD": 92.5}, "2026-12-11"))
    assert b'data-rate="92.5"' in client.get("/currency").data
    def down():
        raise OSError
    with app.app_context():
        get_db().execute("UPDATE rates SET fetched = 0")
        get_db().commit()
    monkeypatch.setattr(currency_pages, "tried", 0)
    monkeypatch.setattr(currency_pages, "download", down)
    assert b'data-rate="92.5"' in client.get("/currency").data


# ---- Assistant ----

@pytest.fixture
def claude(monkeypatch):
    """The real library with a stand-in for the network, so the request it builds is the one checked."""
    asked, reply = [], {"text": "You spent ₹500.", "stop_reason": "end_turn"}
    def answer(request):
        asked.append((dict(request.headers), json.loads(request.content)))
        return httpx2.Response(200, json={"id": "msg_1", "type": "message", "role": "assistant", "model": "claude-opus-5-5", "stop_reason": reply["stop_reason"],
                                          "stop_sequence": None, "usage": {"input_tokens": 1, "output_tokens": 1}, "content": [{"type": "text", "text": reply["text"]}]})
    real = anthropic.Anthropic
    monkeypatch.setattr(anthropic, "Anthropic", lambda **options: real(
        api_key="test", http_client=anthropic.DefaultHttpxClient(transport=httpx2.MockTransport(answer)), **options))
    monkeypatch.setitem(app.config, "AI_ENABLED", True)
    monkeypatch.setitem(app.config, "AI_SETTINGS", replace(app.config["AI_SETTINGS"], provider="anthropic", claude_model="claude-opus-5-5"))
    monkeypatch.setitem(app.config, "AI_MODEL_PROVIDER", None)
    return asked, reply


def test_assistant_needs_agreement_and_leaves_out_personal_details(client, claude):
    asked, reply = claude
    two_accounts(client)
    post(client, "/expenses/add", amount="500", category="Food", note="Lunch", source="upi", lat="12.97", lng="77.59")
    assert post(client, "/assistant/ask", question="Food?").status_code == 429 and not asked
    post(client, "/assistant/allow", allow="yes")
    history = json.dumps([{"user": "Hi", "assistant": "Hello"}])
    assert post(client, "/assistant/ask", question="Food?", history=history).json == {"answer": "You spent ₹500."}
    headers, body = asked[0]
    sent = json.dumps(body, ensure_ascii=False)
    assert "Lunch" in sent and [turn["role"] for turn in body["messages"]] == ["user", "assistant", "user"]
    assert not any(secret in sent for secret in ("asha@example.com", "Asha", "4821", "7730", "12.97", "77.59"))
    assert body["fallbacks"] == "default" and "server-side-fallback-2026-07-01" in headers["anthropic-beta"]
    reply["stop_reason"] = "refusal"
    assert "error" in post(client, "/assistant/ask", question="Food?").json


def test_assistant_is_hidden_when_switched_off(client, monkeypatch):
    monkeypatch.setitem(app.config, "AI_ENABLED", False)
    join(client)
    assert client.get("/assistant").status_code == 404 and b"Scan a receipt" not in client.get("/expenses/add").data
    assert post(client, "/assistant/ask", question="Hi").status_code == 404


def test_receipt_fills_the_form_but_logs_nothing(client, claude):
    asked, reply = claude
    join(client)
    post(client, "/assistant/allow", allow="yes")
    found = {"is_receipt": True, "total": "1,249.50", "shop": "Big Store", "date": "2026-04-03", "category": "Shopping"}
    def scan(photo=b"\xff\xd8\xff photo"):
        return post(client, "/receipt", photo=(io.BytesIO(photo), "r.jpg"))
    reply["text"] = json.dumps(found)
    assert scan().json == {"amount": 124950, "note": "Big Store", "date": "2026-04-03", "category": "Shopping"}
    assert asked[0][1]["output_config"]["format"]["schema"]["properties"]["category"]["enum"][0] == "Food"
    for wrong in ({"is_receipt": False}, {"total": ""}, {"total": "-5"}):
        reply["text"] = json.dumps({**found, **wrong})
        assert scan().status_code == 422
    reply["text"] = json.dumps({**found, "date": "2999-01-01"})
    assert scan().json["date"] is None
    assert scan(b"%PDF").status_code == 400 and rows("SELECT * FROM expenses") == []
    assert scan(b"\xff\xd8\xff" + b"x" * 5_000_000).status_code == 413


# ---- Settings, alerts, feedback and language ----

def test_mobile_number_is_needed_before_any_feature(client):
    assert b"matches the country" in post(client, "/register", name="A", email="a@example.com", password="long-password").data and not rows("SELECT * FROM users")
    join(client)
    with app.app_context():  # as before this rule existed
        get_db().execute("UPDATE users SET phone = NULL")
        get_db().commit()
    for item in FEATURES.values():
        assert client.get(page_path(item["page"])).location == "/account"
    post(client, "/expenses/add", amount="50", category="Food")
    assert rows("SELECT * FROM expenses") == []
    assert client.get("/help").status_code == client.get("/account").status_code == 200
    client.get("/bills")
    assert post_only(client, "/settings/details", name="Asha", email="asha@example.com", country="IN", phone="+91 98765-43210").location == "/bills"
    assert rows("SELECT phone FROM users") == [{"phone": "+919876543210"}] and client.get("/bills").status_code == 200


def page_path(name):
    with app.test_request_context():
        return url_for(name)


def test_phone_numbers():
    assert [site.parse_phone(x) for x in ("98765 43210", "+919876543210", "09876543210", "9198765432")] == ["9876543210"] * 3 + ["9198765432"]
    assert [site.parse_phone(x) for x in ("", None, "12345", "5876543210", "98765432101", "९८७६५४३२१०")] == [None] * 6


def test_changing_email_needs_the_password_and_tells_the_old_address(client, outbox):
    join(client)
    details = {"name": "Asha R", "email": "new@example.com", "country": "IN", "phone": "9876543210"}
    post(client, "/settings/details", **details, confirm="wrong")
    assert rows("SELECT name, email FROM users") == [{"name": "Asha", "email": "asha@example.com"}]
    post(client, "/settings/details", **details, confirm="long-password")
    assert rows("SELECT name, email FROM users") == [{"name": "Asha R", "email": "new@example.com"}]
    assert outbox[-1][0] == "asha@example.com"


def test_alert_for_a_single_large_transaction(client, outbox):
    two_accounts(client)
    post(client, "/expenses/add", amount="500", category="Food")
    assert outbox == []
    post(client, "/expenses/add", amount="500.01", category="Food", note="Dinner")
    assert "Payment: ₹500.01\nFor: Dinner" in outbox[0][1] and len(outbox) == 1
    post(client, "/income/add", amount="900", source="Salary")
    post(client, "/bills/add", name="Rent", amount="9000", due_day="1")
    post(client, "/bills/1/pay")
    post(client, "/split", amount="3000", category="Food", people="2")
    assert [re.search(r"For: (.*)", body)[1] for _, body in outbox[1:]] == ["Salary", "Rent", "(split 2 ways)"]
    post(client, "/account/reminders", alerts="on", over="5000")
    post(client, "/expenses/add", amount="4000", category="Food")
    post(client, "/account/reminders")
    post(client, "/expenses/add", amount="9000", category="Food")
    assert len(outbox) == 4


def test_recharges(client, outbox):
    two_accounts(client)
    post(client, "/account/reminders", bills="on")
    plan = {"number": "9876543210", "operator": "Jio", "amount": "299", "days": "28", "name": "Mum", "account": "1"}
    for wrong in ({"number": "123"}, {"operator": "Nokia"}, {"days": "0"}, {"amount": "x"}):
        post(client, "/recharge/add", **{**plan, **wrong})
    assert rows("SELECT * FROM recharges") == []
    post(client, "/recharge/add", **plan)
    post(client, "/recharge/add", **{**plan, "days": "30"})
    ends = date.today() + timedelta(days=30)
    assert rows("SELECT name, ends FROM recharges") == [{"name": "Mum", "ends": ends.isoformat()}] and live(client)[1] == 1000000 - 59800
    run_on(ends - timedelta(days=1))
    assert "Mum: Jio recharge ends tomorrow" in outbox[-1][1]
    assert b"30 days left" in client.get("/recharge").data


def test_pocket_money(client):
    join(client)
    today = date.today()
    post(client, "/pocket-money/add", name="Anaya", amount="200", cadence="weekly", due=(today - timedelta(days=10)).isoformat())
    assert "late" in client.get("/pocket-money").data.decode()
    post(client, "/pocket-money/1/give")
    assert rows("SELECT due FROM pockets") == [{"due": (today + timedelta(days=4)).isoformat()}]
    post(client, "/pocket-money/1/give")  # early
    assert rows("SELECT due FROM pockets") == [{"due": (today + timedelta(days=11)).isoformat()}]
    post(client, "/pocket-money/1/spend", amount="60", note="Stickers")
    post(client, "/pocket-money/1/spend", amount="1000")
    assert rows("SELECT SUM(amount) AS left FROM pocket_moves") == [{"left": 34000}]
    assert rows("SELECT SUM(amount) AS spent FROM expenses") == [{"spent": 40000}]
    post(client, "/logout")
    join(client, "ravi@example.com")
    assert post(client, "/pocket-money/1/give").status_code == 404 and b"Anaya" not in client.get("/pocket-money").data


def test_cibil_score(client):
    join(client)
    today = date.today()
    for score in ("299", "901", "x"):
        post(client, "/cibil-score/add", score=score, date=today.isoformat())
    assert rows("SELECT * FROM scores") == []
    post(client, "/cibil-score/add", score="700", date=(today - timedelta(days=40)).isoformat())
    post(client, "/cibil-score/add", score="755", date=today.isoformat())
    page = client.get("/cibil-score").data.decode()
    assert "Strong" in page and "Up 55" in page


def test_bank_transfers_are_logged_without_the_account_number(client):
    join(client)
    page = client.get("/bank-transfer").data.decode()
    assert not re.search(r'id="to-(account|again|ifsc)"[^>]*\bname=', page)
    answer = post_only(client, "/expenses/add", amount="50", category="Other", note="Ravi", source="bank", lat="12.971", lng="77.594")
    assert answer.location == "/bank-transfer" and rows("SELECT source, lat FROM expenses") == [{"source": "bank", "lat": 12.97}]


def test_feedback_and_about(client):
    assert str(len(FEATURES)) in client.get("/about").data.decode()
    post(client, "/feedback", rating="9", kind="Praise", message="Hi")
    post(client, "/feedback", rating="5", kind="Praise", message="")
    assert rows("SELECT * FROM feedback") == []
    for _ in range(7):
        post(client, "/feedback", rating="5", kind="Praise", message="Lovely")
    assert len(rows("SELECT * FROM feedback")) == 5
    assert "Lovely" in app.test_cli_runner().invoke(args=["feedback"]).output


def test_language_is_remembered(client):
    assert '<html lang="en">' in client.get("/").data.decode()
    post(client, "/language", lang="hi")
    assert '<html lang="hi">' in client.get("/").data.decode()
    join(client)
    assert rows("SELECT lang FROM users") == [{"lang": "hi"}]
    post(client, "/language", lang="bn")
    post(client, "/language", lang="xx")
    post(client, "/logout")
    page = post(client, "/login", email="asha@example.com", password="long-password").data.decode()
    assert '<html lang="bn">' in page and "js/lang-bn.js" in page
    client.get("/login")
    with client.session_transaction() as session:
        token = session["csrf"]
    answer = client.post("/language", data={"lang": "en", "csrf_token": token}, headers={"Referer": "http://evil.example//evil.example/x"})
    assert answer.location == "/evil.example/x"


def test_both_translations_cover_the_same_phrases():
    hindi, bengali = ({english: other for english, other in json.loads(Path(app.static_folder, "js", f"lang-{code}.js").read_text().split("window.PHRASES = ")[1].rstrip(";\n")).items()}
                      for code in ("hi", "bn"))
    assert hindi.keys() == bengali.keys()
    for words in (hindi, bengali):
        for english, other in words.items():
            assert len(re.findall(r"\{\*?\}", english)) == len(re.findall(r"\{\d?\}", other)), english


def test_machine_translations_keep_figures_and_placeholders():
    import tools.translate as tool
    for code in languages.available():
        if code in tool.LANGUAGES:
            assert all(tool.good(tool.numbered(english), other, tool.LANGUAGES[code][1]) for english, other in tool.read(code).items()), code
    assert set(tool.LANGUAGES) | set(languages.BY_HAND) == set(languages.NAMES)
    assert not tool.good("You spent {1} on {2}.", "Gastaste {1}.", "LATIN") and not tool.good("Pay in 3 days", "Paga en 5 días", "LATIN") and not tool.good("Bills", "рахунки", "LATIN")


def test_language_menu(client):
    page = client.get("/").data.decode()
    menu = page.split("nav-lang")[1].split("</details>")[0]
    assert all(f'value="{code}"' in menu for code in languages.available()) and "footer-lang" not in page
    with app.test_request_context():
        assert "xx" not in languages.available()


def test_tutorials_cover_everything(client, monkeypatch):
    assert set(tutorials.STEPS) == set(tutorials.NAMES)
    menu = client.get("/").data.decode().split('id="features-menu"')[1].split("</ul>")[0]
    assert menu.rindex("<li") == menu.index("<li data-last")  # at the end of Features
    page = client.get("/tutorials").data.decode()
    assert all(f'href="/tutorials/{slug}"' in page for slug in tutorials.STEPS)
    for slug, steps in tutorials.STEPS.items():
        assert html.escape(steps[0], quote=True).replace("&#x27;", "&#39;") in client.get(f"/tutorials/{slug}").data.decode()
    assert client.get("/tutorials/nothing").status_code == 404
    monkeypatch.setattr(tutorials, "times", lambda: {"bills": {"steps": [[0.5, 3], [3.2, 62.25], [63, 70]]}})
    page = client.get("/tutorials/bills").data.decode()
    assert 'src="/tutorials/bills/en.vtt"' in page and "data-subtitles" in page and tutorials.STEPS["bills"][0] in client.get("/tutorials/bills/en.vtt").text
    post(client, "/language", lang="hi")
    assert 'src="/tutorials/bills/hi.vtt" srclang="hi"' in client.get("/tutorials/bills").data.decode()
    said = client.get("/tutorials/bills/hi.vtt")
    assert said.mimetype == "text/vtt" and "00:00:03.200 --> 00:01:02.250" in said.text and re.search("[\u0900-\u097f]", said.text)


def test_mobile_numbers_by_country():
    good = {("IN", "98765 43210"): "+919876543210", ("IN", "+91 98765 43210"): "+919876543210", ("GB", "07400 123456"): "+447400123456",
            ("US", "(201) 555-0123"): "+12015550123", ("AE", "050 123 4567"): "+971501234567", ("BD", "01812-345678"): "+8801812345678"}
    assert {key: countries.parse_mobile(key[1], key[0]) for key in good} == good
    for country, text in (("GB", "9876543210"), ("IN", "+447400123456"), ("IN", "12345"), ("XX", "9876543210"), (None, "9876543210"), ("US", ""), ("GB", None), ("IN", "98765abcde")):
        assert countries.parse_mobile(text, country) is None
    listed = {c["code"]: c for c in countries.countries()}
    assert listed["IN"]["dial"] == "+91" and listed["NP"]["name"] == "Nepal" and all(c["name"] and "*" not in c["name"] for c in listed.values())
    assert all(countries.parse_mobile(c["example"], code) for code, c in listed.items() if c["example"])


def test_country_is_saved_and_shown(client):
    post(client, "/register", name="A", email="a@example.com", country="GB", phone="07400 123456", password="long-password")
    assert rows("SELECT country, phone FROM users") == [{"country": "GB", "phone": "+447400123456"}]
    assert re.search(r'value="GB"[^>]* selected', client.get("/account").data.decode())
    assert b"7400" not in client.get("/recharge").data  # recharges are for Indian numbers
    post(client, "/settings/details", name="A", email="a@example.com", country="AE", phone="07400 123456")
    assert rows("SELECT country FROM users") == [{"country": "GB"}]


def test_older_numbers_become_indian(client):
    join(client)
    with app.app_context():
        get_db().execute("UPDATE users SET country = NULL, phone = '9876543210'")
        get_db().commit()
        init_db()
        init_db()
    assert rows("SELECT country, phone FROM users") == [{"country": "IN", "phone": "+919876543210"}]


def test_account_page_holds_the_settings(client):
    join(client)
    page = client.get("/account").data.decode()
    group = page.split('id="settings"')[1].split("</section>")[0]
    assert all(link in group for link in ('href="/security"', 'href="/feedback"', 'href="/about"', 'action="/language"', "data-cookie-settings"))
    assert client.get("/settings").location == client.get("/profile").location == "/account#settings"


def test_cookie_choices_are_offered_everywhere(client):
    for url in ("/", "/cookies", "/pay"):
        page = client.get(url).data.decode()
        assert 'data-cookies="all">Accept all' in page and 'data-cookies="none">Only necessary' in page and "data-cookie-settings" in page


def test_features_are_listed_alphabetically(client):
    menu = client.get("/").data.decode().split('id="features-menu"')[1].split("</ul>")[0]
    names = [name.lower() for name in re.findall(r"<b>(.*?)</b>", menu)]
    assert names.pop() == "tutorials" and len(names) == len(FEATURES) and names == sorted(names)


def test_test_email_command(client, outbox):
    run = app.test_cli_runner().invoke
    assert "isn't set up" in run(args=["test-email", "a@example.com"]).output


# ---- Email codes and tap the number ----

def emailed_code(outbox):
    return next(re.search(r"code is (\d{6})", body)[1] for _, body in reversed(outbox) if "code is" in body)


def turn_on_email(client, outbox):
    post(client, "/security/email/start")
    return post(client, "/security/email/on", code=emailed_code(outbox)).data


def password_step(client):
    return post(client, "/login", email="asha@example.com", password="long-password").data


def test_email_codes(client, outbox):
    join(client)
    assert b'value="asha@example.com" readonly' in client.get("/security").data
    assert b"recovery codes now" in turn_on_email(client, outbox)
    old = emailed_code(outbox)
    post(client, "/logout")
    page = password_step(client)
    assert b"One more step" in page and b"asha@example.com" not in page
    code = emailed_code(outbox)
    assert all(code not in str(row) for row in rows("SELECT * FROM email_codes"))
    assert b"data-guest" in client.get("/dashboard").data
    wrong = "000000" if code != "000000" else "111111"
    assert b"right" in post(client, "/login/code", code=wrong).data
    if old != code:
        assert b"right" in post(client, "/login/code", code=old).data
    thief = app.test_client()  # knows the password and is told the code for someone else's browser
    password_step(thief)
    assert b"right" in post(thief, "/login/code", code=code).data
    post(client, "/login/code/way", way="email")
    newest = emailed_code(outbox)
    post(client, "/login/code", code=newest)
    assert b"data-guest" not in client.get("/dashboard").data
    assert rows("SELECT * FROM email_codes") == []


def test_email_codes_expire_and_are_limited(client, outbox):
    join(client)
    turn_on_email(client, outbox)
    post(client, "/logout")
    password_step(client)
    with app.app_context(), get_db() as db:
        db.execute("UPDATE email_codes SET at = at - 601")
    assert b"right" in post(client, "/login/code", code=emailed_code(outbox)).data
    for _ in range(8):
        post(client, "/login/code/way", way="email")
    assert sum("code is" in body for _, body in outbox) == 5


def test_changing_email_turns_email_codes_off(client, outbox):
    join(client)
    turn_on_email(client, outbox)
    new = dict(name="Asha", country="IN", phone="9876543210", email="new@example.com", confirm="long-password")
    assert b"Email codes are off" in post(client, "/settings/details", **new).data
    assert rows("SELECT two_email FROM users") == [{"two_email": 0}] and rows("SELECT * FROM recovery_codes") == []


def tap_sign_in(client, outbox):
    """One signed-in browser with tapping on, and a new one waiting for a tap."""
    join(client)
    assert b"Turn on email codes or" in post(client, "/security/tap/on", confirm="long-password").data
    turn_on_email(client, outbox)
    post(client, "/security/tap/on", confirm="long-password")
    laptop = app.test_client()
    page = password_step(laptop).decode()
    return laptop, int(re.search(r'tap-number">(\d\d)<', page)[1])


def test_tapping_the_right_number_signs_in(client, outbox):
    laptop, number = tap_sign_in(client, outbox)
    asked = client.get("/sign-in/waiting").get_json()
    assert set(asked) == {"id", "device", "choices"} and number in asked["choices"] and len(set(asked["choices"])) == 3
    assert b"Nobody has tapped" in post(laptop, "/login/code", way="tap").data
    assert laptop.get("/login/code/tapped").get_json() == {"state": "waiting"}
    post(laptop, "/sign-in/answer", id=asked["id"], number=number)  # the new browser can't approve itself
    assert laptop.get("/login/code/tapped").get_json() == {"state": "waiting"}
    assert b"Approved" in post(client, "/sign-in/answer", id=asked["id"], number=number).data
    assert app.test_client().get("/login/code/tapped").get_json() == {"state": "late"}
    post(laptop, "/login/code", way="tap")
    assert b"data-guest" not in laptop.get("/dashboard").data
    assert client.get("/sign-in/waiting").get_json() == {}


@pytest.mark.parametrize("wrong", (True, False))
def test_a_wrong_tap_or_no_blocks_the_sign_in(client, outbox, wrong):
    laptop, number = tap_sign_in(client, outbox)
    asked = client.get("/sign-in/waiting").get_json()
    other = next(choice for choice in asked["choices"] if choice != number)
    assert b"locked" in post(client, "/sign-in/answer", id=asked["id"], number=other if wrong else "").data
    assert b"ended" in post(client, "/sign-in/answer", id=asked["id"], number=number).data
    post(laptop, "/login/code", way="tap")
    assert b"data-guest" in laptop.get("/dashboard").data
    assert b"blocked on your other device" in laptop.get("/login/code").data


def test_taps_run_out_and_strangers_cannot_answer(client, outbox):
    laptop, number = tap_sign_in(client, outbox)
    asked = client.get("/sign-in/waiting").get_json()
    stranger = app.test_client()
    join(stranger, email="ravi@example.com")
    assert stranger.get("/sign-in/waiting").get_json() == {}
    assert b"ended" in post(stranger, "/sign-in/answer", id=asked["id"], number=number).data
    with app.app_context(), get_db() as db:
        db.execute("UPDATE sign_in_requests SET at = at - 121")
    assert b"ended" in post(client, "/sign-in/answer", id=asked["id"], number=number).data
    assert laptop.get("/login/code/tapped").get_json() == {"state": "late"}
    post(laptop, "/login/code/way", way="email")
    post(laptop, "/login/code", code=emailed_code(outbox))
    assert b"data-guest" not in laptop.get("/dashboard").data


def test_turning_off_the_last_code_turns_tapping_off(client, outbox):
    tap_sign_in(client, outbox)
    post(client, "/security/codes/off", way="email", confirm="long-password")
    assert rows("SELECT two_email, two_tap FROM users") == [{"two_email": 0, "two_tap": 0}]


def test_password_saving_script_gets_the_next_page(client):
    join(client)
    post(client, "/logout")
    client.get("/login")
    with client.session_transaction() as session:
        token = session["csrf"]
    def sign_in(password):
        return client.post("/login?feature=bills", data={"csrf_token": token, "email": "asha@example.com", "password": password}, headers={"X-Sign-In": "1"})
    assert sign_in("wrong").status_code == 400
    reply = sign_in("long-password")
    assert reply.get_json() == {"next": "/bills"} and "Location" not in reply.headers and "Content-Security-Policy" in reply.headers
    assert b"data-guest" not in client.get("/dashboard").data


def test_everyone_gets_an_email_code_once_email_works(client, outbox):
    join(client)
    post(client, "/logout")
    app.config.update(SMTP_HOST="mail", SMTP_USER="me", SMTP_PASSWORD=None)  # half filled in: nobody is locked out
    password_step(client)
    assert b"data-guest" not in client.get("/dashboard").data
    post(client, "/logout")
    app.config["SMTP_PASSWORD"] = "secret"
    post(client, "/login", email="asha@example.com", password="wrong-password")
    assert outbox == []  # only the right password sends a code
    assert b"One more step" in password_step(client) and outbox[-1][0] == "asha@example.com"
    assert b"data-guest" in client.get("/dashboard").data
    post(client, "/login/code", code=emailed_code(outbox))
    assert b"data-guest" not in client.get("/dashboard").data
    assert b"only your password is needed" in client.get("/security").data
    other = app.test_client()
    assert b"One more step" in join(other, email="ravi@example.com").data
    post(other, "/login/code", code=emailed_code(outbox))
    assert b"data-guest" not in other.get("/dashboard").data


def test_a_code_that_could_not_be_sent_says_so(client, monkeypatch):
    join(client)
    post(client, "/logout")
    app.config.update(SMTP_HOST="mail", SMTP_USER="me", SMTP_PASSWORD="secret")
    monkeypatch.setattr(mailer, "refused", lambda config: False)
    monkeypatch.setattr(mailer, "send", lambda *args, **kwargs: False)
    page = password_step(client)
    assert b"couldn&#39;t send the email" in page and b"Sent to" not in page


def test_a_refused_mail_password_locks_nobody_out(client, monkeypatch):
    join(client)
    post(client, "/logout")
    app.config.update(SMTP_HOST="mail", SMTP_USER="me", SMTP_PASSWORD="wrong")
    tries = []

    def answer(error):
        def connect(config):
            tries.append(1)
            raise error
        monkeypatch.setattr(mailer, "connect", connect)
        mailer.last_check["for"] = None

    answer(OSError("offline"))  # a passing problem must not switch the second step off
    assert not mailer.refused(app.config)
    answer(mailer.smtplib.SMTPAuthenticationError(454, b"later"))
    assert not mailer.refused(app.config)
    answer(mailer.smtplib.SMTPAuthenticationError(535, b"no"))
    assert mailer.refused(app.config) and mailer.refused(app.config) and len(tries) == 3
    password_step(client)
    assert b"data-guest" not in client.get("/dashboard").data


def test_freezing_needs_the_password_and_the_second_step(client, outbox):
    frozen = lambda: rows("SELECT frozen FROM users WHERE id = 1")[0]["frozen"]
    join(client)
    post(client, "/security/freeze")
    assert not frozen()
    turn_on_email(client, outbox)
    for want in (1, 0):
        assert b"Confirm it" in post(client, "/security/freeze", confirm="long-password").data and frozen() != want
        code = emailed_code(outbox)
        assert b"right" in post(client, "/security/freeze/code", code="nope").data and frozen() != want
        post(client, "/security/freeze/code", code=code)
        assert frozen() == want
    post(client, "/security/freeze/code", code=code)  # nothing is waiting any more
    assert not frozen()


# ---- Scam checker, monthly story and remembered categories ----

@pytest.mark.parametrize("level, text", [
    ("high", "Dear customer your SBI account will be blocked today. Update PAN at http://sbi-kyc.xyz"), ("high", "Share the OTP you received to confirm delivery"),
    ("high", "Army officer here, scan this QR to receive advance payment"), ("high", "This is CBI officer. A parcel in your name has drugs, stay on video call"),
    ("high", "Hi mum, this is my new number, my phone broke. Please send 15000"), ("high", "You have won KBC lottery, pay processing fee Rs 9500"), ("high", "Install AnyDesk so we can process your refund"),
    ("some", "Your flight is on time. Web check-in: https://www.goindigo.in"),
    ("none", "Rs 500.00 debited from A/c XX1234 to SWIGGY. Not you? Call 18002586161"), ("none", "Your OTP for login is 482913. Do not share it with anyone."),
    ("none", "Your card ending 4821 expires in 01/27. A new card is on its way."), ("none", "Dinner at 8? I'll book the table")])
def test_scam_rules(client, level, text):
    import scams
    with app.app_context():
        assert scams.check(text, False)["level"] == level


def test_a_model_can_only_add_a_warning(client, monkeypatch):
    import scams
    class Says:
        sparing, scam = False, False
        available = lambda self: True
        def chat(self, system, messages, schema=None):
            assert "482913" not in messages[0]["content"]
            return {"scam": self.scam}
    model = Says()
    monkeypatch.setattr(scams, "provider", lambda: model)
    assert scams.check("Share the OTP you received")["level"] == "high" and scams.check("See you at 8. My OTP 482913")["level"] == "none"
    model.scam = True
    assert scams.check("Dinner at 8?")["level"] == "some"


def test_scam_page_works_without_an_account(client):
    page = post(client, "/scam-check", message="Share your OTP <script>alert(1)</script> to claim the prize").data
    assert b"This looks like a scam" in page and b"<script>alert" not in page and b"1930" in page
    assert b"Paste the message first" in post(client, "/scam-check", message=" ").data
    assert "never" not in client.get("/scam-check").data.decode().split("<h1")[1].split("</h1>")[0]


def test_monthly_story():
    import story
    row = lambda day, amount, category, note="", bill=0: {"date": day, "amount": amount * 100, "category": category, "note": note, "is_bill": bill}
    now = [row("2026-11-12", 6000, "Shopping", "Croma"), row("2026-11-02", 500, "Food", "Swiggy"), row("2026-11-09", 400, "Food", "swiggy"), row("2026-11-20", 500, "Food", "Swiggy")]
    then = [row("2026-10-04", 1000, "Shopping", "Shirt"), row("2026-10-09", 4000, "Food", "Groceries")]
    told = story.tell(date(2026, 11, 1), date(2026, 11, 30), False, now, then, [then, then], 10_000_00, {}, None, False)
    text = " ".join(told["lines"])
    for part in ("You spent ₹7,400 in November.", "₹2,400 more than in October", "Shopping went up the most, by ₹5,000.", "Croma: ₹6,000 on 12 Nov", "Food went down the most, by ₹2,600.", "Swiggy came to ₹1,400 over 3 payments", "you kept ₹2,600"):
        assert part in text
    assert "₹1,000 limit for Shopping" in told["try"][0]
    assert "over its limit" in story.tell(date(2026, 11, 1), date(2026, 11, 30), False, now, then, [then], 0, {"Food": 100000}, None, False)["try"][0]
    assert story.tell(date(2026, 11, 1), date(2026, 11, 30), False, [], [], [], 0, {}, None, False)["rows"] == []


def test_monthly_story_page(client):
    assert b"Sample data" in client.get("/monthly-story").data
    join(client)
    assert b"Nothing is logged" in client.get("/monthly-story").data
    assert client.get("/monthly-story?month=2026-01").status_code == 200
    assert client.get("/monthly-story?month=2999-01").status_code == client.get("/monthly-story?month=x").status_code == 404


def test_categories_are_remembered(client):
    look = lambda note: client.get("/expenses/category", query_string={"note": note}).json
    assert look("Blinkit") == {"category": "Food", "why": "common"} and look("Zzz") == {"category": None, "why": None}
    join(client)
    post(client, "/expenses/add", amount="300", category="Food", note="Blinkit")
    page = post(client, "/expenses/1/edit", amount="300", category="Shopping", date=date.today().isoformat(), note="Blinkit").data.decode()
    assert "Next time, Blinkit will go to Shopping." in page
    assert look("blinkit 12") == {"category": "Shopping", "why": "yours"} and look("Blinkit order") == {"category": "Shopping", "why": "similar"}
    post(client, "/expenses/add", amount="300", category="Other", note="Blinkit")
    assert rows("SELECT * FROM learned_categories") == []
    post(client, "/logout")
    join(client, email="b@example.com")
    assert look("Blinkit")["why"] == "common"  # one person's choices never reach another


def test_email_codes_can_be_turned_off(client, outbox):
    app.config.update(SMTP_HOST="mail", SMTP_USER="me", SMTP_PASSWORD="secret")
    join(client)
    post(client, "/login/code", code=emailed_code(outbox))
    assert b"doesn&#39;t match" in post(client, "/security/codes/off", way="email", confirm="wrong").data
    assert rows("SELECT email_off FROM users") == [{"email_off": 0}]
    turn_on_email(client, outbox)
    assert b"Two-step sign-in is off" in post(client, "/security/codes/off", way="email", confirm="long-password").data
    assert "were just turned off" in outbox[-1][1] and rows("SELECT * FROM recovery_codes") == []
    post(client, "/logout")
    sent = len(outbox)
    password_step(client)
    assert b"data-guest" not in client.get("/dashboard").data and not any("code is" in body for _, body in outbox[sent:])
    assert b"recovery codes now" in turn_on_email(client, outbox)
    post(client, "/logout")
    assert b"One more step" in password_step(client)
    post(client, "/login/code", code=emailed_code(outbox))
    with app.app_context(), get_db() as db:
        db.execute("UPDATE users SET totp = 'JBSWY3DPEHPK3PXP'")
    assert b"other steps still work" in post(client, "/security/codes/off", way="email", confirm="long-password").data
    assert len(rows("SELECT * FROM recovery_codes")) == 8  # still needed for the app
