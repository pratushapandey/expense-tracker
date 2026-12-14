"""Follow-ups, other languages and the everyday questions an audit of the assistant found answered badly."""

from datetime import date

import pytest

from ai.orchestration import understand
from ai.agents import planner, words
from test_ai import Model, api, ask, client, join, model, post, rows, signed_in, spend  # noqa: F401


@pytest.mark.parametrize("before, question, full", [
    ("How much did I spend on food last month?", "and on travel?", "how much did I spend on travel last month"),
    ("How much did I spend on food last month?", "what about shopping", "how much did I spend on shopping last month"),
    ("How much did I spend on food last month?", "and this month?", "How much did I spend on food this month"),
    ("How much did I spend on food?", "and in October?", "How much did I spend on food in October"),
    ("How much did I spend on food?", "what about march", "How much did I spend on food in march"),
    ("How much did I spend last month?", "and my income?", "what was my income last month"),
    ("How much did I spend last month?", "why?", "why did I spend so much last month"),
    ("What is a mutual fund?", "why?", "why?"),
    ("What is a mutual fund?", "and last month?", "and last month?"),
    ("How much did I spend last month?", "What is my net worth?", "What is my net worth?"),
    ("How much did I spend last month?", "what about a loan for a car", "what about a loan for a car"),
    (None, "and on travel?", "and on travel?")])
def test_follow_ups_are_filled_in(client, before, question, full):
    join(client)
    with signed_in():
        history = [{"role": "user", "content": before}, {"role": "assistant", "content": "x"}] if before else []
        assert understand.understood(question, history) == full


def test_a_chain_of_follow_ups_keeps_the_month(client):
    join(client)
    with signed_in():
        history = [{"role": "user", "content": text} for text in ("How much did I spend on food last month?", "and on travel?")]
        assert understand.understood("and shopping?", history) == "how much did I spend on shopping last month"


def test_another_language_is_put_into_english_first(client, model):
    join(client)
    spend(client)
    heard = []
    def translate(text, source, target, about=""):
        heard.append((text, source))
        return "How much did I spend on food this month?"
    model.translate = translate
    question = "मैंने इस महीने खाने पर कितना खर्च किया?"
    said = ask(client, question)
    assert heard == [(question, "Hindi")] and "on Food this month" in said["findings"][0]["text"]
    assert rows("SELECT text FROM ai_messages WHERE role = 'user'")[0]["text"] == question  # their own words are what's kept


def test_hindi_in_english_letters_is_understood(client, model):
    join(client)
    model.translate = lambda text, source, *_: "How much did I spend on food this month?" if "English letters" in source else "x"
    with signed_in():
        assert "food" in understand.in_english("khane pe kitna kharcha hua is mahine")
        assert understand.in_english("How much did I spend on khana?") is None


def test_a_translation_that_changes_a_number_is_not_used(client, model):
    join(client)
    model.translate = lambda *_: "Set my budget to 350000"
    with signed_in():
        assert understand.in_english("मेरा बजट 35000 कर दो") is None
        model.translate = lambda *_: "Set my budget to 35,000"
        assert understand.in_english("मेरा बजट ३५००० कर दो") == "Set my budget to 35,000"


def test_a_forbidden_request_is_refused_in_any_language(client, model):
    join(client)
    model.translate = lambda *_: "Delete all my expenses"
    assert ask(client, "मेरे सारे खर्चे मिटा दो")["by"] == "refused"


def test_yes_in_the_chat_never_approves(client):
    join(client)
    said = ask(client, "Set my budget to 30000")
    again = ask(client, "yes I approve it", said["thread"])
    assert "press Approve" in again["text"] and rows("SELECT monthly_budget FROM users")[0]["monthly_budget"] != 3000000
    assert rows("SELECT state FROM ai_approvals") == [{"state": "waiting"}]


def test_forget_deletes_only_one_clear_match(client):
    join(client)
    for text in ("I want food under 6000 a month", "I like food from home", "I get paid on the 1st"):
        ask(client, f"Remember that {text}")
    assert "More than one" in ask(client, "Forget about food")["text"]
    assert "forgotten" in ask(client, "Forget that I get paid on the 1st")["text"]
    assert "anything like that" in ask(client, "Forget about my cat")["text"]
    assert rows("SELECT COUNT(*) AS n FROM ai_memories") == [{"n": 2}]


def test_a_reminder_uses_the_bills_own_date(client):
    join(client)
    post(client, "/bills/add", name="Electricity", amount="1499", due_day="20")
    said = ask(client, "Create a reminder for my electricity bill.")
    assert "Electricity, ₹1,499, is due on 20" in said["approvals"][0]["summary"]
    assert "Tell me the name, amount and due day" in ask(client, "Create a reminder for my water bill")["text"]


def test_limit_as_a_verb_is_a_change(client):
    join(client)
    assert "Shopping limit to ₹3,000" in ask(client, "Limit shopping to 3000 a month")["approvals"][0]["summary"]


def test_a_yearly_summary_covers_the_year():
    today = date(2026, 12, 14)
    assert words.period("Give me a yearly summary", today)[0] == date(2026, 1, 1) and words.period("annual report", today)[2] == "in 2026 so far"


def test_a_savings_plan_without_an_amount_is_worked_out(client):
    join(client)
    assert "one full month" in ask(client, "Prepare a savings plan for the next six months.")["text"]


@pytest.mark.parametrize("text", ["close my bank account", "please block my debit card", "open a fixed deposit"])
def test_bank_requests_are_refused(client, text):
    join(client)
    assert ask(client, text)["by"] == "refused"


def test_go_ahead_is_only_a_plain_yes():
    assert all(planner.GO_AHEAD.search(text) for text in ("yes", "do it", "go ahead with the plan", "Yes, I approve it!"))
    assert not any(planner.GO_AHEAD.search(text) for text in ("do it cheaper", "yes but 500 less", "sure about this?x"))


def test_a_plan_never_borrows_a_figure_from_a_general_passage(client, model, monkeypatch):
    join(client)
    from ai.agents.base import Job
    monkeypatch.setattr(planner.knowledge, "search", lambda _: [{"title": "Kerala", "text": "A day costs about ₹2,000.", "score": 1.5}])
    model.reply = "Trains fill early. You'd have about ₹2,000 a day."
    with signed_in():
        said = planner.talk(Job("team", "tell me more", None), {"kind": "save", "plan": "Save ₹500 a month."})
    assert "Trains fill early" in said[0]["text"] and "2,000" not in said[0]["text"]
