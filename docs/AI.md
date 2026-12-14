# Cashlume's assistant

A set of agents inside the Flask app. They read the signed-in person's records through approved tools, and prepare changes that the person approves. Cashlume works the same without them.

## What was there before

- Flask, Jinja, plain JavaScript and SQLite, with the money sums in `budget.py`, `forecast.py`, `insights.py` and `statements.py`.
- An assistant that was off, sent data to Anthropic and kept no history. Its receipt reader and Claude connection are still used when a site chooses Claude.
- Saving a bill, budget, goal or expense was written inside each form's route. Those lines are now small functions (`save_bill`, `save_monthly_budget`, `save_goal`, `save_expense`) that the form and the assistant both call.

## How a question is answered

```
question → check → route → agents, one after another → answer
            │        │         │                          │
      refuse payments, │   each uses only its         a model may word it;
      secrets, others' │   own tools                  every number is checked
      data, code       patterns, then a model
```

1. **Check** (`ai/security/guard.py`): fixed patterns refuse payments, secrets, other people's data, code and deletion before any model is involved.
2. **Understand** (`ai/orchestration/understand.py`): a follow-up is filled in from the question before it, and a question in another language is put into English by `AI_TRANSLATE_MODEL`. Only choosing and looking up use the result. The person's own words are kept, and answered in their language. A translation that changes a number is thrown away, and the translated question goes through the same refusals. Claude is never asked to do this, because it costs money.
3. **Route** (`ai/orchestration/router.py`): patterns choose the agents. A model is asked only if none match.
4. **Work** (`ai/agents/`): agents return findings marked as record, estimate, prediction, suggestion or note. Every figure comes from Cashlume's own functions.
5. **Answer**: English questions about someone's records always get fixed wording, because a model can use the right numbers in a wrong sentence. A model words general answers ("What is SIP?") and answers in other languages. If its reply has a number that isn't in them, a link, a secret or a claim to have done something, the fixed wording is shown instead.

`ai/orchestration/graph.py` is the LangGraph workflow. Progress is saved after each step in `cashlume-ai-progress.db`, so **Try again** continues from the last finished step. It's deleted when the task ends.

| Agent | File | Does |
|---|---|---|
| Orchestrator | `orchestration/` | Chooses agents, runs them, combines results, handles failures |
| Personal finance | `agents/finance.py` | Spending, income, accounts, net worth, subscriptions, unusual payments, health score |
| Budget | `agents/budget_agent.py` | What's left, limits, affordability, suggested budgets |
| Forecasting | `agents/forecast_agent.py` | 30-day balance, month end, next month |
| Documents | `agents/document.py` | Statements and receipts |
| Automation | `agents/automation.py` | Prepares one change for approval |
| Reporting | `agents/reporting.py` | A period in numbers, with a chart |
| Research | `agents/research.py` | Wikipedia, Wikivoyage, weather and exchange rates. Can't read records |
| Planner | `agents/planner.py`, `agents/trip.py` | Money AI Team's conversation: goals, itineraries and any other question. Uses the other agents, and has no tools of its own |
| Security | `agents/security.py` | Checks a model's wording. Has no tools, and is never the only check |

## The three pages

AI has its own highlighted menu with Autopilot and Money AI Team, a section on the home page and a box at the top of the dashboard. `AI_PAGES` in `app.py` lists the pages.

- **Assistant:** a chat panel on every page, never a page of its own (`static/js/bot.js`).
  - Before sign-in, or before someone agrees, it calls `/api/v1/ai/guide`. `ai/guide.py` explains how Cashlume works, gives examples, and asks for a login when a question is about the person's own money. It has no access to records and saves no questions.
  - After that it calls `/api/v1/ai/chat` and answers from their records. It keeps no past chats: New chat deletes the current one, and a chat left alone for 30 minutes is deleted. Memory, the activity list and turning it off are on the Money AI Team page.
- **Autopilot** (`/autopilot`, signed-in people only): six jobs in `ai/services/automations.py`: watch my money (daily, on at the start), weekly summary and find my bills (Mondays), month-end report, plan my budget and savings nudge (the 1st). They use ordinary sums and no tokens. One that wants a change leaves an approval that lasts a week.
- **Money AI Team** (`/money-ai-team`, signed-in people only): the person types a goal, and `agents/planner.py` makes the plan.
  - It has its own chat, kept apart from the assistant's. Each conversation keeps its facts in `ai_threads.facts`. What Cashlume doesn't know is asked, one question at a time.
  - At any point the person can ask something else: a sum, a question about their records, a change, how a feature works, or anything general. It answers, then repeats its open question once.
  - Trips get an itinerary and a split of the budget (`agents/trip.py`), then a saving plan. Savings goals with that name or place count towards it. Otherwise it asks how much of the account balance to use. Income and spending told in a chat from the last 90 days are reused, and it says so.
  - If something in it breaks, the person still gets an answer, and the error is logged.
  - It knows five kinds of goal: save (or buy), less, loan, bills and budget. Patterns choose the kind. A model is asked only when none fits, and it never supplies an amount.
  - It has no tools of its own. It works through the finance, budget and automation agents, with their permissions, so the list of helpers shown is the list that ran.
  - Every change is an ordinary approval. "Do all for me" presses Approve on exactly the changes on the screen, in order, and the server checks each seal separately. There is no approval that covers future changes.
  - Plans count the salary typed in the question, usual spending, bills and what other goals already need.
  - **How it differs from Autopilot:** Autopilot repeats fixed jobs on a schedule. The team handles one goal, once, and may ask to switch on an Autopilot job for the repeating part.

Jobs run when someone opens an AI page, and every half hour from 8:00 to 21:00 while the server is running. A site with no visitors can schedule `flask --app app ai-checks`.

## Permissions

All tool calls go through `ai/tools/registry.py`. The lists are in `ai/security/policy.py`.

| Risk | Examples | What happens |
|---|---|---|
| Low | Reading, forecasts, reports | Runs |
| Medium | `create_bill_reminder`, `turn_on_bill_reminders`, `update_budget`, `set_category_limit`, `create_savings_goal`, `move_goal_date`, `add_expense`, `create_user_notification`, `switch_on_autopilot`, `add_tax_tag` | Waits for approval |
| High | Deleting, bulk changes, email or phone changes | Refused. No such tool exists |
| Prohibited | Payments, OTPs, PINs, passwords, secrets, SQL, Python | Refused and logged. No such tool exists |

- Tools take no user id. They work for the person Cashlume signed in. Unknown arguments are refused.
- An approval is sealed (HMAC) to one person, one tool and the exact values. It lasts 30 minutes (a week for a job) and works once. Only the Approve button's own request can use it; nothing typed in the chat can.
- `update_budget` also covers creating a budget, because Cashlume has one monthly budget per person.

## Memory

- **Short-term:** the last six messages of a conversation.
- **Long-term:** only what the person asks it to remember (`ai_memories`), up to 100 items. "Forget about …" deletes one when exactly one fits.  Found by meaning with an embedding model, or by shared words without one. Memories are never counted as records.
- Passwords, PINs, OTPs and card numbers that the patterns recognise aren't stored. Patterns can miss unusual wording.

## Knowledge base (RAG)

`ai/knowledge/` finds passages that fit a question and gives them to the model with it.

- **What's in it:** `files/money.md`, `files/travel.md`, `files/general.md` (India, papers and services, health basics, study, work, home) and `files/trips.md` (21 places with days and rough daily costs), plus the help centre, the feature guide and the tutorial steps. Only general text, never anyone's records.
- **How it searches:** shared words, plus meaning when `nomic-embed-text` is installed. Each passage is measured once and saved in `ai_knowledge`.
- **Without a model:** the best passage is the answer.
- **Looking things up:** a general question that no passage fits well goes to the `research` agent (`ai/agents/research.py`, tools in `ai/tools/looking.py`): Wikipedia, Wikivoyage for places, open-meteo.com for weather, and the Currency page's daily rates. These are free and need no key. Google search needs one.
  - **What leaves the server:** a few search words or a place name. Never a question about the person's own money, an amount, a long number, an email address or anything that looks like a secret. The agent can't use any tool that reads records.
  - **What comes back is untrusted:** paragraphs that read like instructions are dropped, the rest is given to the model as data, and the source is named under the answer.
  - **If a site is down or asks us to slow down,** the chat answers without it. `AI_WEB=no` turns lookups off.
- **To add to it:** edit a file in `files/`. Each `##` heading is one passage. The places' costs are our own rough estimates, so review them now and then.

Sums (EMI, SIP, percentages, plain arithmetic) are worked out in `agents/sums.py`, not by a model.

## Answers worked out in code

`agents/direct.py` answers common questions about the person's own money, such as "What should I cut first?", "Can I afford a ₹1 lakh holiday?" or "How long will my savings last?". Each starts with a verdict. The list is `QUESTIONS`: a pattern and a function. If a question isn't there and is about their money, `planner.talk` gives the model a short summary of their records (`picture`) and drops any sentence with an amount that isn't in them.

When a goal doesn't fit, `ways_to` in `agents/planner.py` works out what does: a cheaper version on the same date, or the full amount later, with other goals waiting or untouched. It picks one, says why when asked, and offers the rest as buttons. Letting other goals wait uses `move_goal_date`, which needs approval like any change.

## Tables

Added by `init_db()` with `CREATE TABLE IF NOT EXISTS`, so existing data isn't touched: `ai_threads`, `ai_messages`, `ai_tasks`, `ai_memories`, `ai_approvals`, `ai_tool_calls`, `ai_events`, `ai_notifications`, `ai_automations`, `ai_knowledge`, `ai_ratings`, `ai_documents`, `ai_document_parts`. `learned_categories` belongs to Smart categories. All but `ai_knowledge`, which holds general passages, belong to a user and are deleted with the account. Unused conversations go after `AI_KEEP_DAYS`, logs after 180 days.

## API

All under `/api/v1/ai`, as JSON. Each needs the session cookie and the person's agreement, except `/status`, `/guide` and `/speech`, which visitors can use too. Anything but GET needs the CSRF token in `X-CSRF-Token`. Errors look like `{"error": "..."}`.

| Method and path | Does |
|---|---|
| GET `/status` | Is a model running, and where |
| POST `/chat` `{message, thread_id?, agent?}` | Starts a task: `202 {task, thread}` |
| POST `/documents` (form: `file`, `thread_id?`, `password?`) | Reads a statement, receipt, agreement or policy |
| GET `/threads`, GET or DELETE `/threads/{id}` | Conversations |
| GET or POST `/memories`, DELETE `/memories/{id}` | Memory |
| GET `/tasks`, `/tasks/{id}`, POST `/tasks/{id}/retry` | Progress |
| GET `/approvals`, POST `/approvals/{id}/approve` or `/reject` | Changes |
| GET `/notifications`, POST `/notifications/seen` | Daily check and reminders |
| POST `/messages/{id}/rating` | 👍 or 👎 |
| POST `/speech` (a WAV file) | Speech to text. Nothing is saved |
| POST `/guide` `{message}` | How Cashlume works, for visitors |
| GET `/audit` | The person's own log |

Codes: 400 bad input or token, 401 not signed in, 403 not agreed, frozen or no phone number, 404 not found or someone else's, 409 already handled or busy, 413 too large, 422 unreadable, 429 too many, 503 no model for photos.

## Running a local model

Nothing here is needed for the assistant to work. Without a model it uses fixed English wording and can't read photos.

1. Install Ollama from ollama.com.
2. `ollama pull gemma3:4b` (about 3.4 GB). It answers questions and reads receipt photos. For memory by meaning: `ollama pull nomic-embed-text` (0.3 GB). For questions in other languages: `ollama pull translategemma:4b` (about 3.3 GB).
3. `flask --app app ai-status` shows whether it's found.

Compare models with `flask --app app ai-benchmark gemma3:4b qwen3:4b-instruct`. It scores routing, valid JSON, usable wording and speed on made-up figures. On a 16 GB M4 Mac in December 2026, `gemma3:4b` scored 5/6, 6/6 and 5/6 at 1.6 s each, and `qwen3:4b-instruct` scored 6/6, 6/6 and 4/6 at 1.1 s. Gemma was chosen for its better Hindi and Bengali, and because it reads photos.

## Using Claude cheaply

Set `AI_PROVIDER=anthropic` and `ANTHROPIC_API_KEY` in `.env`, then restart. Claude is asked only for questions the patterns don't understand, general money questions, replies in other languages, and receipt photos. Other questions cost nothing.

- One short earlier exchange is sent, and at most five rows of a table. Effort is low, and answers stop at 1,000 tokens.
- Photos are shrunk to 1,000 pixels in the browser first.
- Each person gets `AI_CLAUDE_DAILY` requests a day (20). After that, fixed wording is used.
- The tokens each request used are in the activity list. The model is Claude Haiku 5.5; `AI_CLAUDE_MODEL` changes it.

## Production

- **Docker:** fill in `.env`, then `docker compose up -d --build`, and pull a model as shown in `docker-compose.yml`. Put an https proxy in front of port 8000 and set `SITE_URL`.
- **Small hosts:** `render.yaml` sets `AI_PROVIDER=none`, because a model doesn't fit on that plan.
- **Health:** `/healthz` covers the site and database. A missing model isn't a fault.
- **Step log:** `logs/` has one file a day with every page, agent, tool, approval and job. See `logs/README.md`.
- **Server output:** one JSON line per event, with no questions, notes or amounts. Watch for `"ai": "security"` and `"An agent failed"`.
- **Backups:** `sqlite3 cashlume.db ".backup copy.db"`. The progress file doesn't need one.
- **Secrets:** only in `.env` or the host's settings. No agent can read them.

## Decisions

| Decision | Why |
|---|---|
| SQLite stays | Fits one server, and moving would risk existing data. Move to PostgreSQL when you need several servers |
| Vectors are compared in Python, not pgvector | At most 100 short memories per person, and the parts of the one document attached to a chat |
| Two background threads, not Celery and Redis | One server. `start()` in `ai/services/chat.py` is the only place to change |
| Patterns before models | Faster, testable, and works with no model |
| Agents run one at a time | One local model answers one request at a time anyway |
| LangSmith tracing is forced off | It would send questions to an outside service |
| Agreeing to a local assistant doesn't count for an outside one | `users.ai_ok` is 2 for local, 1 for outside. Changing provider asks again |

## Limits

- General answers come from a small model (4 billion parameters). It can state wrong facts confidently, such as places that don't exist or old rules. They're labelled as general information. A bigger model, such as `gemma3:12b`, makes fewer mistakes but is slower and needs about 8 GB of memory.
- It can look up Wikipedia, Wikivoyage, the weather and daily exchange rates, but not live fares, shop prices, share prices or news.
- Ready-made itineraries are written in English.

- The fixed wording and patterns are English. Questions in other languages need a model, and take about 4 to 12 seconds. Without one, the assistant shows what it can do instead.
- Follow-ups about spending and income ("and on travel?", "and last month?", "why?") are filled in by fixed rules. Others depend on the model.
- If the server restarts during a question, it shows as interrupted after 10 minutes and can be tried again.
- Refusal patterns lean towards refusing, so a harmless question that starts with "Pay" may be turned down.
- A statement is checked in the chat, but saved through Import a statement.
- Tried with `gemma3:4b` through Ollama. Not tested: real Claude, Docker, PostgreSQL, many people at once, or an outside security review.

## Tests

`pytest` runs everything. `tests/test_ai_extras.py` covers the newer features and the quality check. `tests/test_ai_understanding.py` covers follow-ups and other languages. `tests/test_ai.py` covers the assistant with stand-in models: access, other people's data, permissions, approvals, refusals, hidden instructions, routing, failure and recovery, memory and deletion.

## Voice, ratings, documents and the two new pages

- **Voice** (`ai/speech.py`): optional. Visitors can use it too, up to 20 recordings an hour from one address and 200 from all visitors together (`ai_pages.py`). `pip install -r requirements-voice.txt`, then `flask get-speech-model` (about 550 MB, checked against its checksum). The page records up to 30 seconds and sends a plain WAV file to `/api/v1/ai/speech`. Whisper turns it into text in memory, and the words go into the box for the person to check. The model leaves memory after five quiet minutes. Browsers allow the microphone only on https or this computer. Listen uses only voices that are on the person's device.
- **Ratings** (`ai/services/ratings.py`): 👍 or 👎 under each answer. The question and answer are copied only if the person presses Share. `flask ai-ratings` shows the counts and what was shared, without names. Kept 180 days.
- **Documents** (`ai/services/documents.py`): Attach takes a PDF agreement or policy as well as a statement. Its text belongs to that chat and is deleted with it. The model gets the five parts that fit best and must copy the line it used. The code checks that the line is really in the document and that every number is in those parts. If not, the document's own words are shown instead. Lines that read like instructions are left out. A quote must also be about the subject asked (`SUBJECTS`): the model once answered a question about closing a loan early with the cancellation clause. If the figure, quote or subject is wrong, the document's own lines are shown instead. A question in another language is put into English by `AI_TRANSLATE_MODEL` (`translategemma:4b`) to search an English document. The answer stays in English, because a translation once turned a 4% foreclosure charge into 4% interest.
- **Scam checker** (`scams.py`): fixed rules first. A local model may add a warning, but can't remove one, and nothing is ever called safe. A paid outside model is never asked. Pasting "is this a scam: …" in either chat does the same, and the message isn't saved.
- **Monthly story** (`story.py`): every sentence and figure is worked out in code. No model is used.
- **Smart categories** (`smart.py`): the last choice for a name wins, then similar names, then common shops. It's counting, so it works without the assistant.

## What-ifs, warnings, tax, prices, groups and receipt items

Code works out every figure here. No model is used, except to read a receipt photo.

- **What if** (`agents/whatif.py`): changes to income, a bill, a subscription, a category or one purchase, alone or together. It compares with the usual month and never saves anything.
- **Early warnings** (`services/pace.py`): the day a limit or the budget would be passed at the current pace. Watch my money checks this from the 5th of each month, and says each thing once a month. It also mentions a price rise once.
- **Tax helper** (`agents/tax.py`): finds payments by name and lists the papers to keep. "Tag my tax payments" prepares one approval for each payment, five at a time (`add_tax_tag`). It gives no limits or amounts to claim. Review `SECTIONS` after each Union Budget.
- **Messages about a price** (`agents/letters.py`): fixed wording, in English, with no personal details. The person copies and sends it.
- **Groups** (`agents/trips.py`): uses the Groups page's own sums, and only groups the person belongs to.
- **Receipt items** (`read_items` in `assistant_pages.py`): a mixed receipt becomes one request for each category, and they add up to exactly the total. If the items don't roughly add up, it stays one payment. A total the model misses is asked for once more, and one in another currency is refused.

## Checking the answers

`flask ai-quality` asks the 150 questions in `ai/quality.txt`, in nine languages and in Hindi typed in English letters, and lists wrong answers and what got worse since the last run. It takes about 4 minutes with `gemma3:4b`. Run it after changing a pattern, a prompt or a model. `--only hindi,tax` picks groups, and `--no-model` takes seconds.

It uses made-up records in a temporary folder. It checks fixed wording, tools and refusals, not whether a model's general answer is true. A few questions about "this month" can fail in the first days of a month, when the demo has little to show.

## Machine learning

`learning.py` holds three small models in plain Python, so they also run on free hosts. They train on the spot from the signed-in person's own records. No model file is stored, and nothing is learned across people.

- **Categories:** naive Bayes on three-letter groups. `smart.guess` asks it last, after the person's own choices, similar names and common shops. It answers only when at least half the letter groups are familiar and it's 80% sure, so it stays quiet for most unknown names.
- **Days ahead:** `best_way` hides five days at a time from the past and lets three ways predict them. Five, not seven, because busy weekends and quiet weekdays cancel out over a whole week. The plain average stays unless another way is at least 5% closer. The Health score page, `get_month_end_prediction` and early warnings all use the winner. The 30-day forecast still uses the plain average, with one-off big days cut.
- **Unusual payments:** a robust distance on a log scale, added to the older "three times the usual" rule.

`flask ml-report` measures them on made-up data, and the Health score page shows each person their own results. The names in `ml_report.py` weren't used to choose settings. Write new ones if you tune against them.

Limits: the spending in the report is simulated, so real results will differ. The forecast needs about seven weeks of records before it tests itself.

## Indian scripts

Python's `\w` leaves out vowel signs, so names in Indian scripts used to fall into pieces: "खाना" became "ख" and "न". `textwords.words_in` keeps them, and everything that compares names uses it. English letters and Indian scripts have separate category models, so words in one can't change guesses in the other.

`scam_words.py` gives the scam checker the same tricks in eight Indian languages, and in Hindi typed in English letters. Each trick is two lists of words that must appear together, in either order. The lists haven't been checked by native speakers, so a clean result in these languages says it proves less.

## One-off big days

`learning.ceiling` limits how much one day counts for in every forecast: the median of the days with spending, plus five times the median distance from it (MAD). A literal median + 5 × MAD over all days fails in two common cases, so there are two changes:

- Days without spending are left out. Otherwise someone who spends on fewer than half their days has a median of zero, and all their spending is cut.
- At most one day in twenty can be cut. Otherwise a weekly big shop among small daily purchases is treated as an accident.

Money already spent this month still counts in full. Only the days ahead change. If more than one day in twenty is a one-off, some of them still count.

## The demo

`POST /demo` makes a separate account for each visitor from `seed_db`, with no password. It's deleted when they leave, or when the next demo starts after a day. Security, reminder, feedback and account changes are closed in it, it never sends email, and the assistant is closed if an outside, paid model is in use. One address can start 10 an hour, and 100 can exist at once.
