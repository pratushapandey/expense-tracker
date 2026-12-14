# Cashlume roadmap

Numbers refer to the 283-item feature list.

## Working now
- **Accounts:** sign-up and sign-in (1), password reset (6, 10), log out and sign-out of other devices after a password change (part of 9), deletion and export (12, 274, 275). Reset emails work once the email settings are added.
- **Money in and out:** expenses (13), income (14, 246), cash (16), confirmed UPI payments (part of 17, 240), custom categories (20), notes and tags (24), repeat warning (26), search and filters (27, 28), weekly to yearly reports (29).
- **Budgets:** monthly and category budgets (69, 72), over-limit warnings on screen (75), usage (76), daily allowance and safe to spend (77, 78, 160), affordability check (67, 167).
- **Savings:** several goals, targets, dates, progress and monthly amounts (81–85), emergency fund calculator and progress (86, 87).
- **Bills:** tracking with due dates on screen (94–99, 101).
- **Recurring payments:** detection, price rises, possible duplicates, yearly cost (93, 102–104).
- **Forecast:** 7, 15 and 30 days (49–52), with adjustable everyday spending and an on-screen shortage warning (part of 261).
- **Charts and reports:** income, expenses, categories, date ranges, in against out (119–121, 124, 129), CSV (133).
- **Payments:** UPI links and QR codes that open the person's own UPI app (182), equal splitting (221, 222).
- **Protection:** rate limits (215, 216), server-side ownership checks (214), consent and privacy pages (266, 267), Indian number format (249).

- **Health score and insights:** score, savings rate, unusual spending, month-end predictions by category, no-spend challenges (40, 54, 61, 62, 65, 79).
- **Net worth and loans:** assets, investments, cards and loans entered by hand, payoff date, interest, monthly history (127, 135–137, 139–141, 144–158).
- **Future simulator:** income, spending, growth and inflation over 1 to 30 years (56, 66, 68, 159, 161).
- **Groups:** custom splits, trips, shared and family budgets, invites, settling up (223, 224, 228–230, 232, 233, 236).
- **Reports:** PDF, Excel, April to March year, tax and GST tags (131, 132, 248, 251, 252).
- **Statement import:** CSV, Excel, PDF or pasted text, with review and repeat check (15, 22, 241–243).
- **Accounts and cards:** bank accounts and credit cards with live balances as payments are logged, card limits and due dates, transfers between own accounts (part of 18, 137).
- **Location check:** asked on each UPI payment, with a warning when it's far from earlier ones (194, 207).
- **Account and settings:** name, email, country and required mobile number, with language, security, cookies, feedback and About under Settings. The number isn't verified yet (see Mobile OTP).
- **Languages:** English, Hindi and Bengali. The legal pages and emails are in English.
- **Single transaction alerts:** an email for anything logged above ₹500, or another amount.
- **Bank transfer and mobile recharge:** prepared and logged here, completed in the person's bank app or on the operator's site.
- **Pocket money, CIBIL score history (typed in), About and Feedback.**
- **Currency:** daily European Central Bank rates (235).
- **Email reminders:** bills, card payments and low balance (part of 254–265). Needs the email settings.
- **Money assistant and receipt scanning** (part of 32–48 and 105–118): built, with approvals, memory and daily checks. Tested with stand-in models only. Receipt photos and freer answers need a local model: see `docs/AI.md`.
- **Newer AI parts:** voice in the chats (43), remembered categories, a monthly story, a scam checker, questions about a loan or insurance PDF, and ratings on answers. See `docs/AI.md`.
- **Machine learning:** a category model, a forecast that tests itself, unusual payments, and `flask ml-report` to measure them.
- **Latest AI parts:** what-if questions, early warnings before a limit, a tax helper, messages about price rises, group summaries, receipts split by category, and `flask ai-quality` to score the answers.
- **Security:** two-step sign-in, passkeys, devices, new-device email, freeze, activity log (3, 4, 7–9, 199, 208, 209, 217).

## Next, with no outside accounts needed
- Shared savings goals and view-only group members (226, 227).
- Importing more bank layouts, once there are real statements to test with.
- Trip costs in other currencies with a rate typed by hand (234).

## Needs a paid service
- **Mobile OTP** (part of 2): an SMS provider, and sender registration in India.
- **Push notifications** (part of 254–265): the site online over https.

## Needs a licence or a regulated partner
Code alone can't provide these legally.
- **Wallet, adding and withdrawing money** (175–177, 183, 184): an RBI authorisation for prepaid payment instruments, or a licensed partner.
- **Paying inside Cashlume with a UPI PIN** (178–181, 197): NPCI approval through a sponsor bank.
- **Automatic bank data** (18, 250, 270, 271): the Account Aggregator network, open to regulated firms or through a partner.
- **Recharging inside Cashlume:** an agreement with a recharge provider, and a payment company to collect the money.
- **Fetching a CIBIL score:** an agreement with TransUnion CIBIL or an authorised partner, and the person's consent each time.
- **Storing cards** (187): tokenisation through a PCI DSS compliant payment company.
- **Compliance sign-off and penetration tests** (278–283): qualified professionals.
