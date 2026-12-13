# Setting up Cashlume

## Run it on your computer

    pip install -r requirements.txt
    cp .env.example .env
    python3 app.py

Open http://127.0.0.1:5001. Fill in `.env` as you go, and restart after each change. Git ignores `.env`, so never put real secrets in `.env.example`.

## Google sign-in

1. Open https://console.cloud.google.com/auth/clients and create a project if asked.
2. Fill in the consent screen: app name Cashlume, your support email, external users.
3. Create a client of type **Web application**.
4. Under **Authorised JavaScript origins**, add `http://localhost`, `http://localhost:5001` and, later, your live https address.
5. Copy the client ID into `.env` as `GOOGLE_CLIENT_ID`. The client secret isn't needed.
6. Restart and open **http://localhost:5001/login** (Google doesn't accept `127.0.0.1`).

## Password reset and reminder emails

Fill in the `SMTP_` settings from your email provider. With Gmail, use `smtp.gmail.com`, port 587, your address, and an app password made at https://myaccount.google.com/apppasswords, and set `MAIL_FROM` to the same address. To send from `support@cashlum.com`, you need to own that domain and have a mailbox for it.

Until this is set, reset links are printed in the terminal.

Reminders about bills, card payments and low balances use the same settings. The site checks every 30 minutes between 8 am and 9 pm Indian time while it's running, starting after its first visit. To send any that are due now, run `flask --app app send-reminders`.

Alerts about a single transaction above ₹500 use them too, and are sent as soon as it's logged.

## Reading feedback

Run `flask --app app feedback` to see what people sent from the Feedback page.

## Languages

English is written in the pages. Hindi and Bengali are in `static/js/lang-hi.js` and `static/js/lang-bn.js`, and `static/js/i18n.js` explains the format. If you change an English phrase, change it in both files too, or it will show in English. Ask a fluent speaker to read both before you open the site.

## Money assistant and receipt scanning

These use Claude, Anthropic's AI model, and are charged by use. They stay hidden until you turn them on.

1. Create an account at https://platform.claude.com and add credit. Set a monthly spend limit there too.
2. On your own computer, install Anthropic's `ant` tool and run `ant auth login`, or create an API key and put it in `.env` as `ANTHROPIC_API_KEY`. A hosted site needs the key.
3. Set `AI_ENABLED=yes` and restart.

Each person has to agree on the assistant page before anything is sent, and is limited to 20 requests an hour. The model is set by `MODEL` in `assistant_pages.py`.

## Exchange rates

Nothing to set up. Rates come from the European Central Bank through https://frankfurter.dev, which is free and needs no key.

## Legal pages

Fill in `COMPANY_ADDRESS`, `COMPANY_CITY` and `GRIEVANCE_OFFICER`. Ask a lawyer to read both pages before you open the site to the public.

## Put it online with Render

1. Push the project to GitHub.
2. At https://dashboard.render.com/blueprints, choose **New Blueprint Instance** and pick the repository. Render reads `render.yaml`.
3. Set `SITE_URL` to the address Render gives you, such as `https://cashlume.onrender.com`, and fill in the other settings. If the address turns out different, correct `SITE_URL`, or the site will refuse visitors.
4. Add the same address to Google's **Authorised JavaScript origins**.

This uses a paid plan with a disk. Check the current price before you confirm.
