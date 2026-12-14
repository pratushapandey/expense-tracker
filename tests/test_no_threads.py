"""Some hosts don't let a website start threads. Everything must still work there."""

import re
import threading
import time

import pytest

import mailer
import reminder_pages
from app import app
from database.db import get_db, init_db


@pytest.fixture
def client(tmp_path):
    app.config.update(TESTING=True, DATABASE=str(tmp_path / "test.db"), LOG_DIR=str(tmp_path / "logs"), SMTP_HOST=None, SMTP_USER=None, SMTP_PASSWORD=None,
                      TRUSTED_HOSTS=None, SESSION_COOKIE_SECURE=False)
    with app.app_context():
        init_db()
    return app.test_client()


def token(client, page):
    return re.search(r'name="csrf_token" value="([^"]+)"', client.get(page).text)[1]


@pytest.fixture
def no_threads(monkeypatch):
    def refuse(self):
        raise AssertionError("a thread was started")
    monkeypatch.setitem(app.config, "BACKGROUND_THREADS", False)
    monkeypatch.setitem(app.config, "TESTING", False)
    monkeypatch.setattr(threading.Thread, "start", refuse)


def test_jobs_run_during_a_visit_and_only_once(client, no_threads, monkeypatch):
    ran = []
    monkeypatch.setattr(reminder_pages, "next_round", 0)
    monkeypatch.setattr(reminder_pages, "run_due_jobs", lambda: ran.append(1))
    assert client.get("/").status_code == 200 and client.get("/help").status_code == 200
    assert ran == [1] and reminder_pages.next_round > time.time()


def test_a_real_round_does_not_disturb_the_visit(client, no_threads, monkeypatch):
    monkeypatch.setattr(reminder_pages, "next_round", 0)
    assert client.get("/").status_code == 200


def test_email_is_sent_straight_away(no_threads, monkeypatch):
    sent = []

    class Server:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

        def send_message(self, message):
            sent.append(message["To"])
    monkeypatch.setitem(app.config, "SMTP_HOST", "mail.example.com")
    monkeypatch.setattr(mailer, "connect", lambda config: Server())
    assert mailer.send(app, "asha@example.com", "Hello", "Hi") and sent == ["asha@example.com"]


def test_the_assistant_answers(client, no_threads, monkeypatch):
    monkeypatch.setitem(app.config, "TESTING", True)  # for signing up only
    signed_up = client.post("/register", data={"name": "Asha", "email": "asha@example.com", "country": "IN", "phone": "9876543210", "password": "long-enough-password", "csrf_token": token(client, "/register")})
    assert signed_up.status_code == 302
    with app.app_context(), get_db() as db:
        db.execute("UPDATE users SET ai_ok = 1")
    monkeypatch.setitem(app.config, "TESTING", False)
    monkeypatch.setattr(reminder_pages, "next_round", time.time() + 999)
    headers = {"X-CSRF-Token": token(client, "/dashboard")}
    for question, expected in (("EMI for 5 lakh at 10% for 3 years", "16,13"), ("I spent 250 on lunch", "250")):
        task = client.post("/api/v1/ai/chat", json={"message": question}, headers=headers).get_json()["task"]
        shown = client.get(f"/api/v1/ai/tasks/{task}").get_json()
        assert shown["state"] != "failed" and expected in str(shown) + client.get(f"/api/v1/ai/threads/{shown['thread']}").text
