"""Tutorials: a short video and written steps for every feature.

Each step is spoken in the video, shown as a written step, and used as a subtitle, so the three always match. TOUR is the same for the
video on the home page.
static/video/tutorials/times.json says when each step is spoken. tools/record_tutorials.py makes the videos and that file.
"""

import json
from pathlib import Path

from flask import abort, render_template

import languages
from app import AI_PAGES, FEATURES, app, language

VIDEOS = Path(app.static_folder) / "video" / "tutorials"
STEPS = {
    "autopilot": ["Open Cashlume AI and choose Autopilot.", "Each card is a job that runs by itself. Turn on the ones you want.", "Find my bills looks for payments that repeat every month.",
                  "When a job wants to change something, it waits for you here. Press Approve if it's right.", "Turn a job off at any time."],
    "money-ai-team": ["Open Cashlume AI and choose Money AI Team.", "Type what you want, in your own words.", "It asks for anything it needs to know. Just type your answer.",
                      "It works out a plan and shows every change it would make.", "Keep chatting to change the plan. Here, we ask for more time.", "Press Do all for me, or approve each change yourself."],
    "assistant": ["Press the chat button at the bottom of any page.", "Ask a question about your money. The answer comes from your own records.", "Ask how any feature works, too.",
                  "It can prepare a change, such as a new bill. Nothing is saved until you approve."],
    "monthly-story": ["Open Monthly story. It starts with this month.", "Read what changed since the month before, and why.", "Try the one thing it suggests.", "Press Month before to read an older month."],
    "scam-check": ["Open Scam checker and paste the message you received.", "Press Check it to see its warning signs.", "Follow the steps it gives you. It can't prove that a message is safe."],
    "safe-to-spend": ["Open Safe to spend today to see one number for the day.", "It's your budget, minus what you've spent and the bills still to come, shared over the days left.", "Drag the slider to see what extra spending today would do."],
    "can-i-afford-it": ["Open Can I afford it and type a price.", "You see straight away whether it fits, and what's left for the rest of the month.", "Try a bigger price. It tells you when to wait."],
    "pay": ["Open Pay with UPI. Scan a QR code, or choose UPI ID.", "Type the UPI ID, the name and the amount.", "Press Continue to pay. You approve the payment in your own UPI app, never here.", "Come back and confirm you paid. It's logged for you."],
    "bank-transfer": ["Open Bank transfer, and type who you're paying.", "Type the account number twice, then the IFSC. Cashlume checks both.", "Enter the amount. You send the money in your own bank app, and log it here."],
    "recharge": ["Open Mobile recharge and choose the operator.", "Type the number, the plan price and how many days it lasts.", "Recharge with your operator, then log it. You'll see when the plan ends."],
    "add-expense": ["Open Add an expense and enter the amount.", "Choose a category, and add a note if you like.", "Press Add expense. It's saved, and your numbers update."],
    "accounts": ["Open Accounts and cards to see every balance together.", "To add one, choose a bank account or a credit card.", "Type the bank, a nickname and today's balance, then press Add it.", "When you log spending, the balance moves by itself."],
    "income": ["Open Income and type what came in.", "Choose where it came from, then press Add income.", "You see how much you've kept this month, next to what you spent."],
    "transactions": ["Open All transactions to see everything in one list.", "Search by note, category, tag or amount.", "Show only money in or money out, or choose dates."],
    "goals": ["Open Savings goals. Each goal shows how much you've saved.", "To start one, type a name, a target and a date.", "Cashlume works out how much to put aside each month.", "Add money to a goal whenever you save some."],
    "pocket-money": ["Open Pocket money and type your child's name.", "Choose weekly or monthly, and the amount.", "Press Set it up. Cashlume keeps track of what's due and what you've given."],
    "bills": ["Open Bills to see what's due this month on a calendar.", "Press a day, then type the bill's name and amount.", "Press the button to add it. Its money is set aside, so you don't spend it by mistake."],
    "recurring": ["Open Recurring payments. Cashlume finds payments that repeat.", "See what they cost in a day, a month or a year.", "Untick one to see what you'd save without it."],
    "forecast": ["Open the 30-day forecast and type your balance today.", "The line shows your likely balance, with bills and income included.", "Drag the slider to see what spending less each day would do."],
    "insights": ["Open Health score to see how your money habits are doing.", "Each part shows why it got its score, and one tip.", "Start a no-spend challenge to save on one category."],
    "net-worth": ["Open Net worth and loans to see what you own and what you owe.", "Add a savings account, an investment or a loan.", "For a loan, drag the slider to see how paying more clears it sooner."],
    "cibil-score": ["Open CIBIL score, and type the score from your latest report.", "Press Save score. Add a new one each time you check, to see how it moves.", "Below, see what usually helps a score."],
    "future": ["Open the Future simulator to see where your habits lead.", "Drag a slider to spend less, or to save for longer.", "The total changes as you move it. You can turn the result into a goal."],
    "split": ["Open Split with friends and type the total bill.", "Choose how many people are sharing it.", "Type your UPI ID and press Show QR code. Friends scan it to pay their share."],
    "groups": ["Open Groups and trips. Make a group for a trip, a home or friends.", "Type a name and the other people, then create the group.", "Add shared costs inside it, and see who owes whom."],
    "charts": ["Open Spending charts to see where your money went.", "Press a category to see only that one.", "Change the dates to look at any period."],
    "budget": ["Open Budget and limits, and set an amount for the month.", "Give any category its own limit with its slider.", "Press Save budget. Cashlume warns you before you go over."],
    "currency": ["Open the Currency converter and type an amount.", "Choose the currency. You see the value in rupees.", "Log it as an expense if you spent it."],
    "reports": ["Open Reports and choose your dates. It starts with this financial year.", "See what came in, what went out and where it went.", "Print it, save it as a PDF, or download it for Excel."],
    "import": ["Open Import a statement to bring in many payments at once.", "Choose a PDF, Excel or CSV file from your bank or UPI app, or paste the text.", "Check the list it finds. Nothing is added until you say so."],
    "export": ["Open Download your data and choose the dates.", "Pick one category, or keep them all.", "Press Download. The file opens in Excel or Google Sheets."],
}
# The "See how it works" video on the home page.
TOUR = ["This is Cashlume. It shows what's safe to spend, before you spend it.",
        "Your dashboard has everything on one page: what's left, what you've spent and your next bill.",
        "Safe to spend gives you one number for today. Drag the slider to see what extra spending does to the rest of your month.",
        "Thinking of buying something? Type the price, and you get a clear answer.",
        "Add what you spend in seconds. Type a name, and the category is picked for you.",
        "Keep your bank accounts and cards together, with their balances, limits and due dates.",
        "Tap a day to add a bill. Its money is set aside, so you don't spend it by mistake.",
        "To pay with UPI, scan a code or type the UPI ID and the amount.",
        "You approve the payment in your own UPI app. Say it went through, and it joins your expenses.",
        "Split a bill with friends, and show a QR code for each share.",
        "The forecast warns you about a shortage before it happens.",
        "Charts show where your money went. Press a category to look closer.",
        "Ask the assistant anything, in your own words. Once you allow it, it answers from your records.",
        "Give the Money AI Team a goal, and it works out a plan. Nothing changes until you approve it.",
        "Got a strange message? The scam checker shows its warning signs, and what to do.",
        "And you can use Cashlume in your own language.",
        "Ready to take control? Create your free account, and see your number for today."]
TOUR_SLUG = "how-it-works"
NAMES = {**AI_PAGES, "assistant": {"name": "Cashlume Assistant", "about": "Ask anything, on any page", "page": None}, **FEATURES}


def times():
    path = VIDEOS / "times.json"
    return json.loads(path.read_text()) if path.exists() else {}


def shown():
    """AI first, then the features by name. A tutorial without its video yet still has its steps."""
    ai = [slug for slug in (*AI_PAGES, "assistant") if app.config["AI_ENABLED"]]
    return ai, sorted(FEATURES, key=lambda slug: FEATURES[slug]["name"])


@app.route("/tutorials")
def tutorials():
    ai, rest = shown()
    return render_template("tutorials.html", ai=ai, rest=rest, names=NAMES, times=times())


@app.route("/tutorials/<slug>")
def tutorial(slug):
    ai, rest = shown()
    order = [*ai, *rest]
    if slug not in order:
        abort(404)
    return render_template("tutorial.html", slug=slug, item=NAMES[slug], steps=STEPS[slug], timing=times().get(slug), names=NAMES, following=order[(order.index(slug) + 1) % len(order)])


@app.route("/tutorials/<slug>/<code>.vtt")
def subtitles(slug, code):
    """Made from the translated steps, so every language has subtitles without a file of its own."""
    timing, said = times().get(slug), {**STEPS, TOUR_SLUG: TOUR}.get(slug)
    if not said or not timing or code not in languages.available():
        abort(404)
    clock = lambda seconds: f"{int(seconds // 3600):02}:{int(seconds // 60) % 60:02}:{seconds % 60:06.3f}"
    cues = [f"{clock(start)} --> {clock(end)}\n{languages.phrase(step, code)}" for step, (start, end) in zip(said, timing["steps"])]
    return app.response_class("WEBVTT\n\n" + "\n\n".join(cues) + "\n", mimetype="text/vtt")
