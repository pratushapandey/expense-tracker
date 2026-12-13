"""SQLite storage. Amounts are whole paise, so totals never pick up rounding errors."""

import sqlite3
from datetime import date, timedelta

from flask import current_app, g
from werkzeug.security import generate_password_hash

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    email TEXT NOT NULL UNIQUE COLLATE NOCASE,
    password_hash TEXT NOT NULL,
    monthly_budget INTEGER,
    google_id TEXT
);
CREATE TABLE IF NOT EXISTS attempts (
    key TEXT NOT NULL,
    at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS attempts_by_key ON attempts (key);
CREATE TABLE IF NOT EXISTS limits (
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    category TEXT NOT NULL,
    amount INTEGER NOT NULL,
    PRIMARY KEY (user_id, category)
);
CREATE TABLE IF NOT EXISTS bills (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    amount INTEGER NOT NULL,
    due_day INTEGER NOT NULL CHECK (due_day BETWEEN 1 AND 31)
);
CREATE TABLE IF NOT EXISTS expenses (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    amount INTEGER NOT NULL CHECK (amount > 0),
    category TEXT NOT NULL,
    date TEXT NOT NULL,
    note TEXT NOT NULL DEFAULT '',
    source TEXT NOT NULL DEFAULT 'manual',
    is_bill INTEGER NOT NULL DEFAULT 0,
    bill_id INTEGER REFERENCES bills(id) ON DELETE SET NULL
);
CREATE INDEX IF NOT EXISTS expenses_by_date ON expenses (user_id, date);
"""


def get_db():
    """One connection per request, with named columns and foreign keys on."""
    if "db" not in g:
        g.db = sqlite3.connect(current_app.config["DATABASE"])
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


def close_db(_error=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db():
    db = get_db()
    db.executescript(SCHEMA)
    # Databases made before Google sign-in existed don't have this column yet.
    if "google_id" not in [column["name"] for column in db.execute("PRAGMA table_info(users)")]:
        db.execute("ALTER TABLE users ADD COLUMN google_id TEXT")
    db.execute("CREATE UNIQUE INDEX IF NOT EXISTS users_by_google ON users (google_id)")
    db.commit()


def seed_db(email, password):
    """Create a demo account with a few weeks of sample spending."""
    db = get_db()
    today = date.today()
    with db:
        db.execute("DELETE FROM users WHERE email = ?", (email,))
        user_id = db.execute(
            "INSERT INTO users (name, email, password_hash, monthly_budget) VALUES (?, ?, ?, ?)",
            ("Asha Rao", email, generate_password_hash(password), 3500000),
        ).lastrowid
        db.executemany(
            "INSERT INTO limits VALUES (?, ?, ?)",
            [(user_id, "Food", 900000), (user_id, "Shopping", 600000), (user_id, "Travel", 400000)],
        )
        db.executemany(
            "INSERT INTO bills (user_id, name, amount, due_day) VALUES (?, ?, ?, ?)",
            [(user_id, "Electricity", 149900, 20), (user_id, "Phone", 39900, 24), (user_id, "Streaming", 64900, 28)],
        )
        sample = [("Food", 32000, "Groceries"), ("Travel", 12000, "Cab"), ("Food", 18000, "Lunch"),
                  ("Shopping", 129900, "Shirt"), ("Food", 45000, "Dinner"), ("Health", 38000, "Pharmacy")]
        for days in range(44, 0, -1):
            category, amount, note = sample[days % len(sample)]
            db.execute(
                "INSERT INTO expenses (user_id, amount, category, date, note) VALUES (?, ?, ?, ?, ?)",
                (user_id, amount, category, (today - timedelta(days=days)).isoformat(), note),
            )
