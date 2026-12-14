"""SQLite storage. Amounts are whole paise, so totals never pick up rounding errors."""

import secrets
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
    balance_date TEXT,
    totp TEXT,
    totp_next TEXT,
    totp_step INTEGER NOT NULL DEFAULT 0,
    two_email INTEGER NOT NULL DEFAULT 0,
    two_tap INTEGER NOT NULL DEFAULT 0,
    frozen INTEGER NOT NULL DEFAULT 0,
    remind_bills INTEGER NOT NULL DEFAULT 0,
    remind_low INTEGER,
    ai_ok INTEGER NOT NULL DEFAULT 0,
    country TEXT,
    phone TEXT,
    lang TEXT,
    alert_over INTEGER DEFAULT 50000
);
CREATE TABLE IF NOT EXISTS feedback (
    id INTEGER PRIMARY KEY,
    user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    rating INTEGER NOT NULL,
    kind TEXT NOT NULL,
    message TEXT NOT NULL,
    at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS recharges (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    number TEXT NOT NULL,
    operator TEXT NOT NULL,
    amount INTEGER NOT NULL,
    days INTEGER NOT NULL,
    ends TEXT NOT NULL,
    UNIQUE (user_id, number)
);
CREATE TABLE IF NOT EXISTS pockets (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    amount INTEGER NOT NULL CHECK (amount > 0),
    cadence TEXT NOT NULL,
    due TEXT NOT NULL,
    due_day INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS pocket_moves (
    id INTEGER PRIMARY KEY,
    pocket_id INTEGER NOT NULL REFERENCES pockets(id) ON DELETE CASCADE,
    amount INTEGER NOT NULL,
    note TEXT NOT NULL,
    date TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS scores (
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    date TEXT NOT NULL,
    score INTEGER NOT NULL CHECK (score BETWEEN 300 AND 900),
    PRIMARY KEY (user_id, date)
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
    since_balance INTEGER NOT NULL DEFAULT 1,
    account_id INTEGER REFERENCES holdings(id) ON DELETE SET NULL,
    moves_account INTEGER NOT NULL DEFAULT 1,
    lat REAL,
    lng REAL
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
    since_balance INTEGER NOT NULL DEFAULT 1,
    account_id INTEGER REFERENCES holdings(id) ON DELETE SET NULL,
    moves_account INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS devices (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    token_hash TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    seen INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS activity (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    what TEXT NOT NULL,
    at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS email_codes (
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    purpose TEXT NOT NULL,
    hash TEXT NOT NULL,
    at INTEGER NOT NULL,
    PRIMARY KEY (user_id, purpose)
);
CREATE TABLE IF NOT EXISTS sign_in_requests (
    id TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    device TEXT NOT NULL,
    number INTEGER NOT NULL,
    choices TEXT NOT NULL,
    state TEXT NOT NULL DEFAULT 'waiting',
    at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS ai_threads (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    title TEXT NOT NULL,
    at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS ai_threads_by_user ON ai_threads (user_id, at);
CREATE TABLE IF NOT EXISTS ai_tasks (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    thread_id INTEGER NOT NULL REFERENCES ai_threads(id) ON DELETE CASCADE,
    question TEXT NOT NULL,
    state TEXT NOT NULL DEFAULT 'running',
    step TEXT NOT NULL DEFAULT 'Thinking',
    steps TEXT NOT NULL DEFAULT '[]',
    error TEXT,
    at INTEGER NOT NULL,
    ended INTEGER
);
CREATE INDEX IF NOT EXISTS ai_tasks_by_user ON ai_tasks (user_id, at);
CREATE TABLE IF NOT EXISTS ai_messages (
    id INTEGER PRIMARY KEY,
    thread_id INTEGER NOT NULL REFERENCES ai_threads(id) ON DELETE CASCADE,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    task_id INTEGER REFERENCES ai_tasks(id) ON DELETE SET NULL,
    role TEXT NOT NULL,
    text TEXT NOT NULL,
    extra TEXT NOT NULL DEFAULT '{}',
    at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS ai_messages_by_thread ON ai_messages (thread_id, id);
CREATE TABLE IF NOT EXISTS learned_categories (
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    category TEXT NOT NULL,
    at INTEGER NOT NULL,
    PRIMARY KEY (user_id, name)
);
CREATE TABLE IF NOT EXISTS ai_ratings (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    message_id INTEGER NOT NULL,
    good INTEGER NOT NULL,
    reason TEXT,
    question TEXT,
    answer TEXT,
    at INTEGER NOT NULL,
    UNIQUE (user_id, message_id)
);
CREATE TABLE IF NOT EXISTS ai_documents (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    thread_id INTEGER NOT NULL REFERENCES ai_threads(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS ai_document_parts (
    id INTEGER PRIMARY KEY,
    document_id INTEGER NOT NULL REFERENCES ai_documents(id) ON DELETE CASCADE,
    page INTEGER NOT NULL,
    text TEXT NOT NULL,
    vector BLOB
);
CREATE INDEX IF NOT EXISTS ai_document_parts_by_document ON ai_document_parts (document_id);
CREATE TABLE IF NOT EXISTS ai_knowledge (
    key TEXT NOT NULL,
    model TEXT NOT NULL,
    vector BLOB NOT NULL,
    PRIMARY KEY (key, model)
);

CREATE TABLE IF NOT EXISTS ai_memories (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    kind TEXT NOT NULL,
    text TEXT NOT NULL,
    vector BLOB,
    vector_model TEXT,
    at INTEGER NOT NULL,
    UNIQUE (user_id, text)
);
CREATE TABLE IF NOT EXISTS ai_approvals (
    id TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    task_id INTEGER REFERENCES ai_tasks(id) ON DELETE SET NULL,
    agent TEXT NOT NULL,
    tool TEXT NOT NULL,
    args TEXT NOT NULL,
    summary TEXT NOT NULL,
    same TEXT NOT NULL,
    seal TEXT NOT NULL,
    state TEXT NOT NULL DEFAULT 'waiting',
    result TEXT,
    at INTEGER NOT NULL,
    expires INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS ai_approvals_by_user ON ai_approvals (user_id, at);
CREATE TABLE IF NOT EXISTS ai_tool_calls (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    task_id INTEGER,
    agent TEXT NOT NULL,
    tool TEXT NOT NULL,
    args TEXT NOT NULL,
    outcome TEXT NOT NULL,
    ms INTEGER NOT NULL,
    at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS ai_events (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    task_id INTEGER,
    kind TEXT NOT NULL,
    agent TEXT,
    what TEXT NOT NULL,
    detail TEXT NOT NULL,
    at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS ai_events_by_user ON ai_events (user_id, id);
CREATE TABLE IF NOT EXISTS ai_automations (
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    kind TEXT NOT NULL,
    is_on INTEGER NOT NULL DEFAULT 0,
    ran TEXT,
    result TEXT,
    PRIMARY KEY (user_id, kind)
);
CREATE TABLE IF NOT EXISTS ai_notifications (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    key TEXT NOT NULL,
    text TEXT NOT NULL,
    day TEXT NOT NULL,
    seen INTEGER NOT NULL DEFAULT 0,
    at INTEGER NOT NULL,
    UNIQUE (user_id, key)
);
CREATE TABLE IF NOT EXISTS recovery_codes (
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    hash TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS passkeys (
    id TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    public_key BLOB NOT NULL,
    uses INTEGER NOT NULL,
    name TEXT NOT NULL,
    added INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS groups (
    id INTEGER PRIMARY KEY,
    owner_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    name TEXT NOT NULL,
    kind TEXT NOT NULL,
    budget INTEGER,
    token TEXT NOT NULL UNIQUE
);
CREATE TABLE IF NOT EXISTS members (
    id INTEGER PRIMARY KEY,
    group_id INTEGER NOT NULL REFERENCES groups(id) ON DELETE CASCADE,
    user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    name TEXT NOT NULL,
    UNIQUE (group_id, user_id)
);
CREATE TABLE IF NOT EXISTS group_expenses (
    id INTEGER PRIMARY KEY,
    group_id INTEGER NOT NULL REFERENCES groups(id) ON DELETE CASCADE,
    paid_by INTEGER NOT NULL REFERENCES members(id) ON DELETE CASCADE,
    amount INTEGER NOT NULL CHECK (amount > 0),
    note TEXT NOT NULL,
    date TEXT NOT NULL,
    settles INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS group_shares (
    expense_id INTEGER NOT NULL REFERENCES group_expenses(id) ON DELETE CASCADE,
    member_id INTEGER NOT NULL REFERENCES members(id) ON DELETE CASCADE,
    amount INTEGER NOT NULL,
    PRIMARY KEY (expense_id, member_id)
);
CREATE TABLE IF NOT EXISTS challenges (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    days INTEGER NOT NULL,
    category TEXT NOT NULL DEFAULT '',
    start TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS holdings (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    kind TEXT NOT NULL,
    name TEXT NOT NULL,
    value INTEGER NOT NULL CHECK (value >= 0),
    rate INTEGER NOT NULL DEFAULT 0,
    monthly INTEGER NOT NULL DEFAULT 0,
    credit_limit INTEGER,
    bank TEXT NOT NULL DEFAULT '',
    last4 TEXT NOT NULL DEFAULT '',
    due_day INTEGER,
    value_date TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS transfers (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    from_id INTEGER NOT NULL REFERENCES holdings(id) ON DELETE CASCADE,
    to_id INTEGER NOT NULL REFERENCES holdings(id) ON DELETE CASCADE,
    amount INTEGER NOT NULL CHECK (amount > 0),
    date TEXT NOT NULL,
    moves_from INTEGER NOT NULL DEFAULT 1,
    moves_to INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS reminders (
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    key TEXT NOT NULL,
    at INTEGER NOT NULL,
    PRIMARY KEY (user_id, key)
);
CREATE TABLE IF NOT EXISTS rates (
    code TEXT PRIMARY KEY,
    rupees REAL NOT NULL,
    day TEXT NOT NULL,
    fetched INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS worth_history (
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    month TEXT NOT NULL,
    total INTEGER NOT NULL,
    PRIMARY KEY (user_id, month)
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
            ("ai_threads", "kind", "TEXT NOT NULL DEFAULT 'chat'"), ("ai_threads", "facts", "TEXT NOT NULL DEFAULT '{}'"),
            ("users", "google_id", "TEXT"), ("expenses", "tags", "TEXT NOT NULL DEFAULT ''"),
            ("users", "balance", "INTEGER"), ("users", "balance_date", "TEXT"),
            ("users", "totp", "TEXT"), ("users", "totp_next", "TEXT"), ("users", "totp_step", "INTEGER NOT NULL DEFAULT 0"),
            ("users", "frozen", "INTEGER NOT NULL DEFAULT 0"),
            ("expenses", "since_balance", "INTEGER NOT NULL DEFAULT 1"),
            ("income", "since_balance", "INTEGER NOT NULL DEFAULT 1"),
            ("users", "remind_bills", "INTEGER NOT NULL DEFAULT 0"), ("users", "remind_low", "INTEGER"),
            ("users", "ai_ok", "INTEGER NOT NULL DEFAULT 0"), ("users", "phone", "TEXT"), ("users", "country", "TEXT"),
            ("users", "two_email", "INTEGER NOT NULL DEFAULT 0"), ("users", "two_tap", "INTEGER NOT NULL DEFAULT 0"), ("users", "lang", "TEXT"),
            ("users", "email_off", "INTEGER NOT NULL DEFAULT 0"),  # they chose not to get a code by email at sign-in
            ("users", "alert_over", "INTEGER DEFAULT 50000"),
            ("expenses", "account_id", "INTEGER REFERENCES holdings(id) ON DELETE SET NULL"),
            ("expenses", "moves_account", "INTEGER NOT NULL DEFAULT 1"), ("expenses", "lat", "REAL"), ("expenses", "lng", "REAL"),
            ("income", "account_id", "INTEGER REFERENCES holdings(id) ON DELETE SET NULL"),
            ("income", "moves_account", "INTEGER NOT NULL DEFAULT 1"),
            ("holdings", "bank", "TEXT NOT NULL DEFAULT ''"), ("holdings", "last4", "TEXT NOT NULL DEFAULT ''"),
            ("holdings", "due_day", "INTEGER"), ("holdings", "value_date", "TEXT NOT NULL DEFAULT ''")):
        if column not in [row["name"] for row in db.execute(f"PRAGMA table_info({table})")]:
            db.execute(f"ALTER TABLE {table} ADD COLUMN {column} {kind}")
            if (table, column) == ("ai_threads", "kind"):  # goals given to Money AI Team before it had its own chat
                db.execute("""UPDATE ai_threads SET kind = 'team' WHERE id IN (SELECT thread_id FROM ai_tasks WHERE steps LIKE '%"team"%')""")
    # Numbers saved before countries were asked for are all Indian.
    db.execute("UPDATE users SET country = 'IN', phone = '+91' || phone WHERE phone NOT LIKE '+%'")
    db.execute("CREATE UNIQUE INDEX IF NOT EXISTS users_by_google ON users (google_id)")
    db.commit()


def seed_db(email, password):
    """Create a demo account with a few weeks of sample spending."""
    db = get_db()
    today = date.today()
    with db:
        db.execute("DELETE FROM users WHERE email = ?", (email,))
        user_id = db.execute(
            "INSERT INTO users (name, email, country, phone, password_hash, monthly_budget) VALUES (?, ?, 'IN', '+919000000000', ?, ?)",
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
        db.executemany("INSERT INTO holdings (user_id, kind, name, value, rate, monthly, credit_limit) VALUES (?, ?, ?, ?, ?, ?, ?)",
                       [(user_id, "Bank account", "Savings account", 2850000, 0, 0, None),
                        (user_id, "Mutual fund", "Index fund SIP", 8400000, 0, 300000, None),
                        (user_id, "EPF", "EPF", 14500000, 0, 0, None),
                        (user_id, "Loan", "Bike loan", 5200000, 1050, 420000, None),
                        (user_id, "Credit card", "Credit card", 860000, 0, 0, 8000000)])
        db.execute("UPDATE holdings SET bank = 'HDFC Bank', last4 = '4821', value_date = ? WHERE user_id = ? AND kind = 'Bank account'",
                   (today.isoformat(), user_id))
        db.execute("UPDATE holdings SET bank = 'ICICI Bank', last4 = '7730', due_day = 18, value_date = ? WHERE user_id = ? AND kind = 'Credit card'",
                   (today.isoformat(), user_id))
        trip = db.execute("INSERT INTO groups (owner_id, name, kind, budget, token) VALUES (?, 'Goa trip', 'Trip', 3000000, ?)",
                          (user_id, secrets.token_urlsafe(16))).lastrowid
        people = [db.execute("INSERT INTO members (group_id, user_id, name) VALUES (?, ?, ?)", (trip, who, name)).lastrowid
                  for who, name in ((user_id, "Asha"), (None, "Priya"), (None, "Ravi"))]
        for payer, amount, note in ((0, 960000, "Beach house"), (1, 360000, "Scooters"), (2, 210000, "Dinner")):
            cost = db.execute("INSERT INTO group_expenses (group_id, paid_by, amount, note, date) VALUES (?, ?, ?, ?, ?)",
                              (trip, people[payer], amount, note, today.isoformat())).lastrowid
            db.executemany("INSERT INTO group_shares VALUES (?, ?, ?)", [(cost, person, amount // 3) for person in people])
        db.execute("UPDATE users SET balance = 2850000, balance_date = ? WHERE id = ?", (today.isoformat(), user_id))
        for table in ("expenses", "income"):
            db.execute(f"UPDATE {table} SET since_balance = 0 WHERE user_id = ?", (user_id,))
