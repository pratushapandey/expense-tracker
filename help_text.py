"""The help centre's questions and answers. The help page shows them, and the chat looks through them too."""

TOPICS = [
    ("Getting started", [
        ("How do I begin?", "Create an account, then open Safe to spend today and enter your monthly budget. Add your regular bills next, so they're set aside before you spend."),
        ("Do I need an account?", "Not to look around. You can open the features and fill in the forms without one. Autopilot and Money AI Team need you to sign in. For the rest, you'll be asked to sign in when you save, check or pay, and what you typed is kept."),
        ("How is safe to spend worked out?", "We take your monthly budget, subtract what you've spent and the bills you still have to pay, then divide the rest by the days left in the month. It's rounded down to a whole rupee."),
        ("I missed a few days. What now?", "Open Add an expense and choose the date you spent the money. Every total updates straight away."),
    ]),
    ("Planning ahead", [
        ("How does Cashlume find recurring payments?", "It looks for expenses with the same note, a similar amount and a regular gap. Most need three payments first, weekly ones need four and yearly ones need two. If it gets one wrong, choose Not a repeat."),
        ("How does the 30-day forecast work?", "It starts with the balance you enter, adds income that repeats, then takes off your bills, recurring payments and average everyday spending. It's an estimate, so check your bank before a big payment."),
        ("Do I have to update my balance?", "Not each time. It moves as you add expenses and income. If it drifts from your bank, enter it again."),
        ("Does a savings goal move my money?", "No. It only keeps count of what you've put aside. The money stays in your bank."),
    ]),
    ("Accounts and cards", [
        ("How do I add a bank account or card?", "Open Accounts and cards, choose the type, then enter the bank, the last 4 digits and the balance. Never enter a full card number, CVV or PIN."),
        ("How do the balances update?", "Choose the account when you log an expense, UPI payment or income, and its balance moves straight away. Pages you have open refresh within about 10 seconds."),
        ("Why doesn't my balance match my bank?", "Cashlume isn't connected to your bank, so it only knows what you log. Press Set balance to correct it."),
        ("I paid my card bill. Is that an expense?", "No, because the purchases were already counted. Use Moved money or paid a card bill, and both balances change."),
    ]),
    ("Net worth, groups and reports", [
        ("How is my health score worked out?", "From up to five checks: how much income you keep, how many months your savings cover, your budget, your loan payments and overdue bills. Checks without data are left out. It isn't a credit score and nobody else sees it."),
        ("Can friends join my group?", "Yes. Open the group and share its invite link. They'll see that group only, never your own expenses. They can also stay as just a name."),
        ("Does settling up send money?", "No. Pay each other as usual, then press Mark paid so the balances update."),
        ("How do I save a report as a PDF?", "Open Reports, choose the dates, press Print or save as PDF, then pick Save as PDF in the print window."),
        ("Which statements can I import?", "CSV and Excel (.xlsx) files from most banks, and PDF statements from UPI apps. Layouts differ, so check the list before you save. If a PDF won't read, copy its text and paste it."),
    ]),
    ("Paying with UPI", [
        ("Does Cashlume move my money?", "No. Cashlume prepares the payment and your own UPI app sends it, with your own PIN. We never see your PIN or full card details."),
        ("Why does it ask for my location when I pay?", "To warn you if a payment is being made far from where you usually pay. Only a rough area is saved, and you can choose Pay without location."),
        ("I paid, but it isn't in my expenses.", "Cashlume can't see your bank, so it asks whether the payment went through. Press Yes, log it, or add the expense yourself."),
        ("My payment failed but money left my account.", "Contact your UPI app or bank with the transaction reference. The payment is between them and the person you paid, so we can't trace or refund it."),
        ("Why won't the scanner work?", "Scanning works in Chrome on Android, and needs permission to use your camera. On other phones, choose UPI ID and type it in."),
        ("How do friends pay me back?", "Open Split with friends, enter the bill and your UPI ID, then show the QR code. Each friend scans it with their own UPI app."),
    ]),
    ("Your account", [
        ("I forgot my password.", "Choose Forgot it? on the sign-in page. We'll email you a link that works once, for 30 minutes."),
        ("How do I sign in with my fingerprint or face?", "Open Account, then Security, and add a passkey on each device you use. After that, choose Use a passkey when you sign in."),
        ("I lost the phone with my sign-in codes.", "Use one of the recovery codes you saved when you turned on two-step sign-in. Each works once. Without them, email us from your account's address."),
        ("Someone may be in my account.", "Open Account, then Security, and freeze it. That signs out other devices and blocks changes. Then reset your password."),
        ("Can you remind me about bills?", "Yes. Open Account, then Email alerts. You can hear about bills, recharges and card payments up to 2 days ahead, a low balance, and any single transaction above an amount you choose. It starts at ₹500."),
        ("How do I download my data?", "Open Download your data, choose the dates and category, and save the CSV file. It opens in Excel, Google Sheets or Numbers."),
        ("How do I delete my account?", "Open Account and choose Delete everything. Your expenses, bills and budget are removed straight away and can't be brought back."),
    ]),
    ("Cashlume Assistant", [
        ("How do I speak instead of typing?", "Press the microphone in the chat, speak for up to 30 seconds, then press it again. Your words appear in the box, so you can check them before you send. The recording isn't saved."),
        ("Can it answer questions about my loan or insurance papers?", "Yes. Open the chat, press Attach and choose the PDF, then ask your question. You'll see the exact line it used. The text is deleted with the chat. Scanned pages can't be read."),
        ("What do the thumbs under an answer do?", "They tell us if an answer helped. We see what you asked only if you press Share."),
        ("How does it choose a category for me?", "It remembers the category you last used for a name, then looks at similar names. Change it once, and it uses your choice next time."),
    ]),
    ("Privacy and cookies", [
        ("Who can see my expenses?", "They're tied to your account, and other users can't open them. We don't sell them or use them for advertising."),
        ("Is my camera recorded?", "No. The picture is read inside your browser to find a QR code. It isn't saved or sent to us."),
        ("How do I change my cookie choice?", "Press Cookie settings at the bottom of any page, change the switches and save."),
    ]),
]
