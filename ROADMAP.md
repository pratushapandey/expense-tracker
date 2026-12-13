# Cashlume roadmap

Numbers refer to the 283-item feature list.

## Working now
- **Accounts:** sign-up and sign-in (1), password reset (6, 10), log out and sign-out of other devices after a password change (part of 9), deletion and export (12, 274, 275). Google sign-in and reset emails work once their settings are added.
- **Money in and out:** expenses (13), income (14, 246), cash (16), confirmed UPI payments (part of 17, 240), custom categories (20), notes and tags (24), repeat warning (26), search and filters (27, 28), weekly to yearly reports (29).
- **Budgets:** monthly and category budgets (69, 72), over-limit warnings on screen (75), usage (76), daily allowance and safe to spend (77, 78, 160), affordability check (67, 167).
- **Savings:** several goals, targets, dates, progress and monthly amounts (81–85), emergency fund calculator and progress (86, 87).
- **Bills:** tracking with due dates on screen (94–99, 101).
- **Recurring payments:** detection, price rises, possible duplicates, yearly cost (93, 102–104).
- **Forecast:** 7, 15 and 30 days (49–52), with adjustable everyday spending and an on-screen shortage warning (part of 261).
- **Charts and reports:** income, expenses, categories, date ranges, in against out (119–121, 124, 129), CSV (133).
- **Payments:** UPI links and QR codes that open the person's own UPI app (182), equal splitting (221, 222).
- **Protection:** rate limits (215, 216), server-side ownership checks (214), consent and privacy pages (266, 267), Indian number format (249).

## Next, with no outside accounts needed
1. **More forecasting:** predictions by category (54), future savings (56), longer what-if simulator (66, 161).
2. **Insights:** financial health score (61), savings rate (62), unusual spending (40, 65), habits, no-spend challenges (79, 80).
3. **Debt and net worth:** loans, EMI, interest, payoff date (135–143), assets, investments and net worth entered by hand (127, 145–159).
4. **Groups and trips:** custom splits, trip costs, settling up (223, 229–238), shared household budgets (224–227).
5. **Reports:** PDF and Excel (131, 132), April to March year (248), tax and GST labels (251, 252).
6. **Statement import:** bank, Google Pay, PhonePe and Paytm files (15, 241–243).
7. **Security:** authenticator-app 2FA (3), device list and alerts (7, 8, 208), passkeys for fingerprint and face (4), account freeze (199), activity log (217).

## Needs a paid service
- **AI assistant, summaries and voice** (32–48, 130, 162): an AI provider key, charged by use.
- **Receipt scanning** (105–118): an OCR or AI service, plus private file storage.
- **Mobile OTP** (part of 2): an SMS provider, and sender registration in India.
- **Reminders by email or push** (254–265): email settings and a scheduled job on the host.
- **Live exchange rates** (235): a rates provider.

## Needs a licence or a regulated partner
Code alone can't provide these legally.
- **Wallet, adding and withdrawing money** (175–177, 183, 184): an RBI authorisation for prepaid payment instruments, or a licensed partner.
- **Paying inside Cashlume with a UPI PIN** (178–181, 197): NPCI approval through a sponsor bank.
- **Automatic bank data** (18, 250, 270, 271): the Account Aggregator network, open to regulated firms or through a partner.
- **Storing cards** (187): tokenisation through a PCI DSS compliant payment company.
- **Compliance sign-off and penetration tests** (278–283): qualified professionals.
