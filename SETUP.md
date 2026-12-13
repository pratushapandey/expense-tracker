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

## Password reset emails

Fill in the `SMTP_` settings from your email provider. With Gmail, use `smtp.gmail.com`, port 587, your address, and an app password made at https://myaccount.google.com/apppasswords, and set `MAIL_FROM` to the same address. To send from `support@cashlum.com`, you need to own that domain and have a mailbox for it.

Until this is set, reset links are printed in the terminal.

## Legal pages

Fill in `COMPANY_ADDRESS`, `COMPANY_CITY` and `GRIEVANCE_OFFICER`. Ask a lawyer to read both pages before you open the site to the public.

## Put it online with Render

1. Push the project to GitHub.
2. At https://dashboard.render.com/blueprints, choose **New Blueprint Instance** and pick the repository. Render reads `render.yaml`.
3. Set `SITE_URL` to the address Render gives you, such as `https://cashlume.onrender.com`, and fill in the other settings. If the address turns out different, correct `SITE_URL`, or the site will refuse visitors.
4. Add the same address to Google's **Authorised JavaScript origins**.

This uses a paid plan with a disk. Check the current price before you confirm.
