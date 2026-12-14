# Setting up Cashlume

## Run it on your computer

    pip install -r requirements.txt
    cp .env.example .env
    python3 app.py

Open http://127.0.0.1:5001. Fill in `.env` as you go, and restart after each change. Git ignores `.env`, so never put real secrets in `.env.example`.

## Password reset and reminder emails

Fill in the `SMTP_` settings from your email provider. With Gmail, use `smtp.gmail.com`, port 587, your address, and an app password made at https://myaccount.google.com/apppasswords, and set `MAIL_FROM` to the same address. To send from `support@cashlum.com`, you need to own that domain and have a mailbox for it.

To check it, run `flask --app app test-email you@example.com`.

Once the settings are complete, everyone gets a code by email after their password, unless they use an authenticator app. If the mail server refuses the password in `.env`, the code is skipped for people who didn't set up email codes themselves.

Until this is set, reset links are printed in the terminal.

Reminders about bills, card payments and low balances use the same settings. The site checks every 30 minutes between 8 am and 9 pm Indian time while it's running, starting after its first visit. To send any that are due now, run `flask --app app send-reminders`.

Alerts about a single transaction above ₹500 use them too, and are sent as soon as it's logged.

## Reading feedback

Run `flask --app app feedback` to see what people sent from the Feedback page.

## Languages

English is written in the pages. Hindi and Bengali are in `static/js/lang-hi.js` and `static/js/lang-bn.js`, and `static/js/i18n.js` explains the format. If you change an English phrase, change it in both files too, or it will show in English. Ask a fluent speaker to read both before you open the site.

Other languages are translated on this computer with `ollama pull translategemma:4b` and `.venv/bin/python tools/translate.py`. It takes 10 to 15 minutes a language, fills in only what's missing, and can be stopped and started again. A language joins the menu when it's finished.

## Money assistant and receipt scanning

For the microphone in the chats, run `.venv/bin/pip install -r requirements-voice.txt`, then `.venv/bin/flask get-speech-model`. It downloads about 550 MB. Without it, the button isn't shown.

The assistant is on, and works without any setup using fixed wording. Nothing is sent to another company. Each person has to agree on the assistant page first.

For freer answers and receipt photos, run a model on this computer with [Ollama](https://ollama.com): see "Running a local model" in `docs/AI.md`. To use Claude instead, a paid outside service, set `AI_PROVIDER=anthropic` in `.env` and add a key. To hide the assistant, set `AI_ENABLED=no`.

## Exchange rates

Nothing to set up. Rates come from the European Central Bank through https://frankfurter.dev, which is free and needs no key.

## Legal pages

Fill in `COMPANY_ADDRESS`, `COMPANY_CITY` and `GRIEVANCE_OFFICER`. Ask a lawyer to read both pages before you open the site to the public.

## Put it online for free with PythonAnywhere

No payment card is needed, and the data is kept. Choose an all-lowercase username, because it becomes the address.

1. Create a **Beginner** account at https://www.pythonanywhere.com.
2. Open **Consoles**, then **Bash**, and run these one at a time:

   ```
   git clone --depth 1 https://github.com/pratushapandey/expense-tracker.git
   cd expense-tracker
   python3.13 -m venv .venv
   .venv/bin/pip install --no-cache-dir -r requirements.txt
   printf "SITE_URL=https://$USER.pythonanywhere.com\nBACKGROUND_THREADS=no\nAI_PROVIDER=none\n" > .env
   ```

3. Open **Web**, then **Add a new web app**, **Manual configuration** and **Python 3.13**.
4. On the Web page, set **Source code** to `/home/USERNAME/expense-tracker` and **Virtualenv** to `/home/USERNAME/expense-tracker/.venv`.
5. Open the **WSGI configuration file** there, delete everything in it, and save this:

   ```
   import os, sys
   folder = os.path.expanduser("~/expense-tracker")
   sys.path.insert(0, folder)
   os.chdir(folder)
   from app import app as application
   ```

6. Under **Static files**, add the URL `/static/` with the folder `/home/USERNAME/expense-tracker/static`. Turn on **Force HTTPS**.
7. Press **Reload**.

Email: add the `SMTP_` lines and `MAIL_FROM` to `.env` there, then reload. To update the site later, run `git pull` in the folder and reload. Free sites stop unless they're renewed from the Web page each month.

## Put it online with Render

1. Push the project to GitHub.
2. At https://dashboard.render.com/blueprints, choose **New Blueprint Instance** and pick the repository. Render reads `render.yaml`.
3. Set `SITE_URL` to the address Render gives you, such as `https://cashlume.onrender.com`, and fill in the other settings. If the address turns out different, correct `SITE_URL`, or the site will refuse visitors.

This uses a paid plan with a disk. Check the current price before you confirm.
