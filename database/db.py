"""SQLite storage. Amounts are whole paise, so totals never pick up rounding errors."""

import sqlite3
from datetime import date, timedelta

from flask import current_app, g
from werkzeug.security import generate_password_hash

from forecast import add_months

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    email TEXT NOT NULL UNIQUE COLLATE NOCASE,
    password_hash TEXT NOT NULL,
    monthly_budget INTEGER,
    google_id TEXT,
    balance INTEGER,
    balance_date TEXT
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
    bill_id INTEGER REFERENCES bills(id) ON DELETE SET NULL,
    tags TEXT NOT NULL DEFAULT '',
    since_balance INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS categories (
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    name TEXT NOT NULL COLLATE NOCASE,
    color TEXT NOT NULL,
    PRIMARY KEY (user_id, name)
);
CREATE TABLE IF NOT EXISTS income (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    amount INTEGER NOT NULL CHECK (amount > 0),
    source TEXT NOT NULL,
    date TEXT NOT NULL,
    note TEXT NOT NULL DEFAULT '',
    since_balance INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS not_repeating (
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    key TEXT NOT NULL,
    PRIMARY KEY (user_id, key)
);
CREATE INDEX IF NOT EXISTS income_by_date ON income (user_id, date);
CREATE TABLE IF NOT EXISTS goals (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    target INTEGER NOT NULL CHECK (target > 0),
    due TEXT
);
CREATE TABLE IF NOT EXISTS goal_moves (
    id INTEGER PRIMARY KEY,
    goal_id INTEGER NOT NULL REFERENCES goals(id) ON DELETE CASCADE,
    amount INTEGER NOT NULL,
    date TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS moves_by_goal ON goal_moves (goal_id);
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
    # Add columns that older databases don't have yet.
    for table, column, kind in (
            ("users", "google_id", "TEXT"), ("expenses", "tags", "TEXT NOT NULL DEFAULT ''"),
            ("users", "balance", "INTEGER"), ("users", "balance_date", "TEXT"),
            ("expenses", "since_balance", "INTEGER NOT NULL DEFAULT 1"),
            ("income", "since_balance", "INTEGER NOT NULL DEFAULT 1")):
        if column not in [row["name"] for row in db.execute(f"PRAGMA table_info({table})")]:
            db.execute(f"ALTER TABLE {table} ADD COLUMN {column} {kind}")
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
        db.executemany(
            "INSERT INTO income (user_id, amount, source, date, note) VALUES (?, ?, ?, ?, ?)",
            [(user_id, 5200000, "Salary", today.replace(day=1).isoformat(), "Monthly salary"),
             (user_id, 5200000, "Salary", (today.replace(day=1) - timedelta(days=1)).replace(day=1).isoformat(), "Monthly salary"),
             (user_id, 850000, "Freelance", (today - timedelta(days=20)).isoformat(), "Logo design")],
        )
        for name, target, due, saved in (("Goa trip", 4000000, today + timedelta(days=150), 1650000),
                                         ("Emergency fund", 9000000, None, 2700000)):
            goal = db.execute("INSERT INTO goals (user_id, name, target, due) VALUES (?, ?, ?, ?)",
                              (user_id, name, target, due and due.isoformat())).lastrowid
            db.execute("INSERT INTO goal_moves (goal_id, amount, date) VALUES (?, ?, ?)", (goal, saved, today.isoformat()))
        sample = [("Food", 32000, "Groceries"), ("Travel", 12000, "Cab"), ("Food", 18000, "Lunch"),
                  ("Shopping", 129900, "Shirt"), ("Food", 45000, "Dinner"), ("Health", 38000, "Pharmacy")]
        for days in range(44, 0, -1):
            category, amount, note = sample[days % len(sample)]
            db.execute(
                "INSERT INTO expenses (user_id, amount, category, date, note) VALUES (?, ?, ?, ?, ?)",
                (user_id, amount, category, (today - timedelta(days=days)).isoformat(), note),
            )
        for name, category, prices, ahead in (("Rent", "Bills", [1200000] * 4, 6), ("Gym", "Health", [150000] * 4, 11),
                                              ("Music", "Other", [11900, 11900, 14900], 3)):
            for back, amount in zip(range(len(prices), 0, -1), prices):
                db.execute("INSERT INTO expenses (user_id, amount, category, date, note) VALUES (?, ?, ?, ?, ?)",
                           (user_id, amount, category, add_months(today + timedelta(days=ahead), -back).isoformat(), name))
        db.execute("UPDATE users SET balance = 2850000, balance_date = ? WHERE id = ?", (today.isoformat(), user_id))
        for table in ("expenses", "income"):
            db.execute(f"UPDATE {table} SET since_balance = 0 WHERE user_id = ?", (user_id,))
