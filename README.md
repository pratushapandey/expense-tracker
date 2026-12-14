# Cashlume

A personal expense tracker for India. It records spending and income, shows what is safe to spend today, warns about bills and shortages, and helps share costs with other people.

Cashlume doesn't hold or move money. You approve payments in your own UPI or banking app, and Cashlume keeps the record.

![Cashlume walkthrough](static/images/how-it-works-poster.webp)

## What it does

- **Every day:** log expenses and income, scan a UPI QR code, search all transactions, import a bank statement.
- **Planning:** budgets and limits, bills, savings goals, a 30-day forecast, "Can I afford it?" and a future simulator.
- **The full picture:** accounts and cards, net worth and loans, recurring payments, a health score, a monthly story, PDF and Excel reports.
- **Together:** split costs in groups and trips, and track pocket money.
- **Safety:** two-step sign-in, passkeys, account freeze and a scam message checker.

All 28 features are described in [CASHLUME_DETAILS.txt](CASHLUME_DETAILS.txt).

### Cashlume AI

- **Assistant:** answers questions about your money in a chat on every page, and prepares changes for you to approve. It also answers what-if questions, lists payments that may matter for tax, drafts messages about price rises, explains who owes what in a group, and splits a receipt by category.
- **Autopilot:** repeats small jobs, such as warning you before you pass a limit, finding bills or writing a month-end report.
- **Money AI Team:** turns a goal into a plan.

It can use a model on your own computer through [Ollama](https://ollama.com), so your records stay there. Nothing changes until you press Approve, and it has no way to make payments or read PINs and OTPs. Without a model, it uses fixed wording. See [docs/AI.md](docs/AI.md).

## Run it

You need Python 3.14. These commands are for macOS and Linux.

```bash
git clone https://github.com/pratushapandey/expense-tracker.git
cd expense-tracker
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
python app.py
```

Open http://127.0.0.1:5001. The database is created the first time it runs.

On the site, **Try the demo** opens a private account with made-up spending. To make a lasting one, run `flask seed-demo`. It prints the demo account's password.

### Optional extras

| For | Do this |
|---|---|
| The AI model | Install Ollama, then `ollama pull gemma3:4b` (3.4 GB) |
| Finding AI memories by meaning | `ollama pull nomic-embed-text` (0.3 GB) |
| AI questions in other languages | `ollama pull translategemma:4b` (3.3 GB) |
| The microphone in the chats | `pip install -r requirements-voice.txt`, then `flask get-speech-model` (550 MB) |
| Sending email | Fill in the `SMTP_` lines in `.env`. Until then, reset links are printed in the terminal |

`.env` holds your settings and secrets. Git ignores it, so never add real values to `.env.example`. [SETUP.md](SETUP.md) has more on setup.

## Useful commands

| Command | Does |
|---|---|
| `pytest` | Runs the tests |
| `flask ai-status` | Shows whether the AI model is ready |
| `flask ml-report` | Measures the machine learning models on made-up data |
| `flask ai-quality` | Asks the AI 150 fixed questions and scores the answers |
| `flask ai-checks` | Runs the AI's daily checks |
| `flask send-reminders` | Sends reminders that are due |
| `flask test-email you@example.com` | Checks the email settings |
| `flask feedback` | Shows feedback people have sent |

## Built with

Python, Flask, Jinja, SQLite and plain JavaScript. The assistant uses LangGraph and Pydantic.

| Folder or file | Holds |
|---|---|
| `app.py` and the `*_pages.py` files | The pages and their routes |
| `ai/` | The assistant: agents, tools, approvals, memory and knowledge base |
| `database/` | Tables and the demo data |
| `templates/`, `static/` | HTML, styles, scripts, images and videos |
| `tests/` | Automatic tests |
| `tools/` | Scripts that translate the site and record the videos |
| `docs/AI.md` | How the assistant works, and why |

## Before putting it online

There are settings for Docker (`Dockerfile`, `docker-compose.yml`) and Render (`render.yaml`), but neither has been tested yet. Use https, set `SITE_URL`, and read "Before opening it to the public" in [CASHLUME_DETAILS.txt](CASHLUME_DETAILS.txt).

## Good to know

- Forecasts, scores and AI answers are guides, not financial advice. The AI can be wrong.
- Cashlume doesn't connect to banks. Balances come from what you type, log or import.
- English is the original language. Hindi and Bengali were translated separately, and other languages are translated by a model and still being added.

What's planned next is in [ROADMAP.md](ROADMAP.md).
