import re
from datetime import date

import pytest
from flask import url_for

import app as site
import budget
import mailer
from app import FEATURES, app, parse_amount, rupees
from database.db import get_db, init_db


@pytest.fixture
def client(tmp_path):
    app.config.update(TESTING=True, DATABASE=str(tmp_path / "test.db"), GOOGLE_CLIENT_ID=None, SMTP_HOST=None,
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
    return post(client, "/register", name="Asha", email=email, password="long-password")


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
    assert b"at least 8" in post(client, "/register", name="B", email="b@example.com", password="short").data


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
    assert f'data-needs-login="{slug}"'.encode() in page.data
    page = client.get(f"/login?feature={slug}").data.decode()
    assert "Sign in to continue" in page and f"/register?feature={slug}" in page
    assert post_only(client, f"/register?feature={slug}", name="A", email="a@example.com",
                     password="long-password").location == url
    assert b"data-guest" not in client.get(url).data
    post(client, "/logout")
    assert post_only(client, f"/login?feature={slug}", email="a@example.com",
                     password="long-password").location == url


@pytest.mark.parametrize("url, slug", [("/budget/monthly", "safe-to-spend"), ("/expenses/add", "add-expense"),
                                       ("/bills/add", "bills"), ("/budget", "budget"), ("/split", "split"), ("/income/add", "income"), ("/goals/add", "goals"),
                                       ("/categories/add", "transactions")])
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
    assert post_only(client, "/register?feature=//evil.example", name="A", email="a@example.com",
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
                                 "/charts", "/budget", "/export", "/income", "/transactions", "/goals", "/expenses/add?amount=99.5&category=Travel", "/profile"])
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


# ---- Google ----

@pytest.fixture
def google(client, monkeypatch):
    """Stand in for Google: the test decides what its signed token says."""
    app.config["GOOGLE_CLIENT_ID"] = "test-client"

    def sign_in(**changes):
        client.get("/login")
        with client.session_transaction() as session:
            token = {"sub": "g1", "email": "asha@example.com", "email_verified": True, "name": "Asha", "nonce": session["nonce"]}
        token.update(changes)
        monkeypatch.setattr(site, "read_google_token", lambda credential: token)
        return post_only(client, "/login/google?feature=bills", credential="x")
    return sign_in


def test_google_creates_an_account_once(client, google):
    assert google().location == "/bills"
    post(client, "/logout")
    assert google(email="changed@example.com").location == "/bills"
    assert len(rows("SELECT * FROM users")) == 1
    post(client, "/logout")
    assert b"match" in post(client, "/login", email="asha@example.com", password="none:").data


def test_google_needs_the_password_before_joining_an_existing_account(client, google):
    join(client)
    post(client, "/logout")
    assert google().location.startswith("/login?")
    assert rows("SELECT google_id FROM users") == [{"google_id": None}]
    post(client, "/login", email="asha@example.com", password="long-password")
    assert rows("SELECT google_id FROM users") == [{"google_id": "g1"}]
    post(client, "/logout")
    assert google().location == "/bills"


@pytest.mark.parametrize("changes", [{"nonce": "stolen"}, {"email_verified": False}])
def test_bad_google_sign_ins_are_refused(client, google, changes):
    assert google(**changes).location == "/login?feature=bills"
    assert rows("SELECT * FROM users") == []


def test_fake_google_token_is_refused(client):
    app.config["GOOGLE_CLIENT_ID"] = "test-client"
    assert site.read_google_token("not.a.token") is None
    assert b'id="google-button"' in client.get("/login").data
    app.config["GOOGLE_CLIENT_ID"] = None
    assert b'id="google-button"' not in client.get("/login").data
    assert post_only(client, "/login/google", credential="x").status_code == 404


def test_google_account_can_be_deleted_without_a_password(client, google):
    google()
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
        assert "google_id" in get_db().execute("SELECT * FROM users").description[-1]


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
        def login(self, user, password): steps.append((user, password))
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
