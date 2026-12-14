"""Records the tutorial videos from the real app, with the spoken steps from tutorials.py.

    <python with the packages below> tools/record_tutorials.py [slug ...]        how-it-works is the video on the home page

It needs Google Chrome, and: pip install websocket-client imageio-ffmpeg kokoro-onnx soundfile
Put kokoro-v1.0.int8.onnx and voices-v1.0.bin (github.com/thewh1teagle/kokoro-onnx) in the folder named by KOKORO_DIR.
None of this is needed to run Cashlume. The site runs on a temporary database with the demo account, so no real records are shown.
"""

import base64
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from datetime import date, timedelta
from pathlib import Path

import imageio_ffmpeg
import soundfile
import websocket
from kokoro_onnx import Kokoro

ROOT = Path(__file__).parent.parent
OUT = ROOT / "static" / "video" / "tutorials"
WORK = Path(tempfile.mkdtemp(prefix="tutorials-"))
PYTHON = ROOT / ".venv" / "bin" / "python"
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
SITE, PORT = "http://127.0.0.1:5078", 9478
WIDTH, HEIGHT = 1200, 675

SERVER = f'''
import sys; sys.path.insert(0, {str(ROOT)!r})
from app import app
from database.db import get_db, init_db, seed_db
app.config.update(DATABASE={str(WORK / "demo.db")!r}, SMTP_HOST=None, LOG_DIR={str(WORK / "logs")!r})
with app.app_context():
    init_db(); seed_db("demo@example.com", "demo-password"); db = get_db()
    db.execute("UPDATE users SET phone = '+919000000000', country = 'IN'")
    db.execute("UPDATE holdings SET bank = 'Sunrise Bank' WHERE kind = 'Bank account'")
    db.execute("UPDATE holdings SET bank = 'Lotus Card' WHERE kind = 'Credit card'")
    db.commit()
app.run(port=5078)
'''
# A drawn pointer, because a headless browser doesn't have one.
OVERLAY = r'''
addEventListener('DOMContentLoaded', () => {
    if (top !== window) return;
    const style = document.createElement('style');
    style.textContent = 'html{scrollbar-width:none;scroll-behavior:smooth}#V{position:fixed;left:0;top:0;width:32px;z-index:2147483647;pointer-events:none;margin:0;padding:0;border:0;background:none;overflow:visible;inset:0 auto auto 0;filter:drop-shadow(0 4px 6px rgba(26,16,53,.4))}';
    document.head.append(style);
    const hand = document.createElement('div');
    hand.id = 'V';
    hand.popover = 'manual';
    hand.innerHTML = '<svg viewBox="0 0 24 24"><path d="M4 2l15 11.5-6.8.9L8.8 21z" fill="#1a1035" stroke="#fff" stroke-width="1.6" stroke-linejoin="round"/></svg>';
    document.body.append(hand);
    hand.showPopover();
    let [x, y] = JSON.parse(sessionStorage.Vp || '[900,520]');
    const put = () => hand.style.transform = `translate(${x - 5}px,${y - 3}px)`;
    put();
    const find = (q, text) => {
        const all = [...document.querySelectorAll(q)].filter(e => (e.checkVisibility() || e.matches('input')) && (!text || e.textContent.trim().startsWith(text)));
        let e = all[0];
        if (e && e.matches('input[type=radio],input[type=checkbox]') && e.closest('label')) e = e.closest('label');
        return e;
    };
    window.V = {
        // Bring it into view, and say where it is.
        async at(q, text) {
            const e = find(q, text);
            if (!e) return null;
            let r = e.getBoundingClientRect();
            if (r.top < 80 || r.bottom > innerHeight - 40) {
                e.scrollIntoView({ block: r.height > innerHeight - 160 ? 'start' : 'center', behavior: 'smooth' });
                let last;
                do { last = r.top; await new Promise(next => setTimeout(next, 120)); r = e.getBoundingClientRect(); } while (Math.abs(r.top - last) > 1);
            }
            return [r.left + Math.min(r.width / 2, 400), r.top + Math.min(r.height / 2, innerHeight / 3), r.left, r.width];
        },
        move(nx, ny, ms) {
            const a = x, b = y, start = performance.now();
            return new Promise(done => {
                const step = now => {
                    const k = Math.min(1, (now - start) / ms), e = k < .5 ? 4 * k * k * k : 1 - Math.pow(-2 * k + 2, 3) / 2;
                    x = a + (nx - a) * e; y = b + (ny - b) * e; put();
                    if (k < 1) requestAnimationFrame(step); else { sessionStorage.Vp = JSON.stringify([x, y]); done(); }
                };
                requestAnimationFrame(step);
            });
        },
        press() { hand.hidePopover(); hand.showPopover(); hand.firstChild.animate([{ transform: 'scale(1)' }, { transform: 'scale(.75)' }, { transform: 'scale(1)' }], 260); },
        top() { hand.hidePopover(); hand.showPopover(); },
    };
});'''


class Film:
    """Chrome, driven and filmed."""

    def __init__(self):
        self.chrome = subprocess.Popen([CHROME, "--headless=new", "--mute-audio", f"--user-data-dir={WORK / 'chrome'}", f"--remote-debugging-port={PORT}", "--remote-allow-origins=*",
                                        f"--window-size={WIDTH},{HEIGHT + 87}", "--force-device-scale-factor=1.6", "--hide-scrollbars", "about:blank"], stderr=subprocess.DEVNULL)
        for _ in range(80):
            try:
                tab = next(one for one in json.load(urllib.request.urlopen(f"http://127.0.0.1:{PORT}/json")) if one["type"] == "page")
                break
            except (OSError, StopIteration):
                time.sleep(0.25)
        self.socket = websocket.create_connection(tab["webSocketDebuggerUrl"], timeout=40)
        self.count, self.frames, self.filming, self.cut, self.errors = 0, [], False, 0, []
        self.call("Page.enable")
        self.call("Runtime.enable")
        self.call("Emulation.setDeviceMetricsOverride", width=WIDTH, height=HEIGHT, deviceScaleFactor=1.6, mobile=False)
        self.call("Browser.setDownloadBehavior", behavior="deny")
        self.call("Page.addScriptToEvaluateOnNewDocument", source=OVERLAY)

    def call(self, method, **params):
        self.count += 1
        mine = self.count
        self.socket.send(json.dumps({"id": mine, "method": method, "params": params}))
        while True:
            got = self.read()
            if got.get("id") == mine:
                return got.get("result", got)

    def read(self):
        got = json.loads(self.socket.recv())
        if got.get("method") == "Page.screencastFrame":
            frame = got["params"]
            self.count += 1
            self.socket.send(json.dumps({"id": self.count, "method": "Page.screencastFrameAck", "params": {"sessionId": frame["sessionId"]}}))
            if self.filming:
                name = f"{len(self.frames):05}.jpg"
                (self.folder / name).write_bytes(base64.b64decode(frame["data"]))
                self.frames.append((name, frame["metadata"]["timestamp"] - self.cut))
        elif got.get("method") == "Runtime.exceptionThrown":
            self.errors.append(str(got["params"])[:300])
        return got

    def hold(self, seconds):
        end = time.time() + seconds
        while (left := end - time.time()) > 0:
            self.socket.settimeout(left)
            try:
                self.read()
            except websocket.WebSocketTimeoutException:
                break
        self.socket.settimeout(40)

    def js(self, code):
        got = self.call("Runtime.evaluate", expression=code, returnByValue=True, awaitPromise=True, userGesture=True)
        if "exceptionDetails" in got:
            raise RuntimeError(f"{code[:120]}: {str(got['exceptionDetails'])[:300]}")
        return got.get("result", {}).get("value")

    def visit(self, path):
        self.call("Page.navigate", url=SITE + path)
        self.hold(1.6)

    def now(self):
        return time.time() - self.cut

    # ---- What a person does ----

    def move(self, where, text="", ms=650):
        spot = self.js(f"V.at({json.dumps(where)}, {json.dumps(text)})")
        if not spot:
            raise RuntimeError(f"Not on the page: {where} {text}")
        self.js(f"V.move({spot[0]}, {spot[1]}, {ms})")
        return spot

    def mouse(self, kind, x, y, **more):
        self.call("Input.dispatchMouseEvent", type=kind, x=x, y=y, **more)

    def click(self, where, text="", after=0.35):
        x, y, *_ = self.move(where, text)
        self.js("V.press()")
        self.mouse("mouseMoved", x, y)
        self.mouse("mousePressed", x, y, button="left", clickCount=1)
        self.mouse("mouseReleased", x, y, button="left", clickCount=1)
        self.hold(after)

    def type(self, where, text):
        self.click(where, after=0.1)
        self.js("document.activeElement.select?.()")
        for letter in text:
            self.call("Input.insertText", text=letter)
            self.hold(0.045)

    def set(self, where, value):
        """Lists and date boxes open windows that a recording can't show, so the value is set after pointing at it."""
        self.move(where)
        self.js(f"(() => {{ const e = document.querySelector({json.dumps(where)}); e.value = {json.dumps(value)}; for (const t of ['input', 'change']) e.dispatchEvent(new Event(t, {{ bubbles: true }})); }})()")
        self.hold(0.4)

    def drag(self, where, start, end, ms=1500):
        _, y, left, width = self.move(where)
        spot = lambda part: left + 14 + (width - 28) * part
        self.js(f"V.move({spot(start)}, {y}, 300)")
        self.mouse("mouseMoved", spot(start), y)
        self.mouse("mousePressed", spot(start), y, button="left", clickCount=1)
        steps = ms // 40
        for i in range(1, steps + 1):
            part = i / steps
            x = spot(start + (end - start) * part * part * (3 - 2 * part))
            self.js(f"V.move({x}, {y}, 1)")
            self.mouse("mouseMoved", x, y, button="left", buttons=1)
        self.mouse("mouseReleased", spot(end), y, button="left", clickCount=1)
        self.hold(0.3)

    def settle(self, busy):
        """Wait for an answer, and leave the waiting out of the film."""
        self.hold(0.7)
        self.filming, began = False, time.time()
        while self.js(f"!!document.querySelector({json.dumps(busy)})"):
            if time.time() - began > 120:
                raise RuntimeError("No answer came")
            self.hold(0.2)
        self.hold(0.3)
        self.cut += time.time() - began
        self.filming = True
        self.js("V.top()")
        self.hold(0.3)

    def open(self, name, menu="#features-menu"):
        self.click(f"{menu} summary", after=0.4)
        self.click(f"{menu} li a", name, after=1.4)


def ask(film, text):
    film.type("#bot-form [name=question]", text)
    film.click("#bot-send", after=0.1)
    film.settle("#bot-chat .ai-working")


def tell(film, text):
    film.type("#team-form [name=goal]", text)
    film.click("#team-send", after=0.1)
    film.settle("#team-chat .ai-working")


def pay_outside(film):
    if film.js("document.getElementById('place-skip').checkVisibility()"):
        film.click("#place-skip", after=0.5)


def paste(film):
    film.click("#import-form summary")
    film.click("#import-form textarea", after=0.1)
    day = date.today() - timedelta(days=2)
    film.call("Input.insertText", text="Date,Description,Debit,Credit\n" + "\n".join(f"{day:%d/%m/%Y},{what},{out},{into}" for what, out, into in (("CORNER CAFE", "240.00", ""), ("CITY METRO", "60.00", ""), ("FRESH MART", "870.00", ""))))
    film.hold(0.4)


later = lambda days: (date.today() + timedelta(days=days)).isoformat()
AI, TOUR = ".nav-ai", "how-it-works"
# One function for each step in tutorials.py. None means: keep showing the same thing.
ACTS = {
    "autopilot": [lambda f: f.open("Autopilot", AI), lambda f: f.move(".ai-jobs article:nth-child(2) h2"), lambda f: (f.click("#switch-find_bills button", after=1.2), f.click("[aria-label^='Run now: Find my bills']", after=1.5)),
                  lambda f: f.click("#waiting .ai-approval button", "Approve", after=1.5), lambda f: (f.click("#switch-find_bills button", after=1.2), f.move("#switch-find_bills"))],
    "money-ai-team": [lambda f: f.open("Money AI Team", AI), lambda f: tell(f, "I want to buy a laptop for 60000 in 6 months"), lambda f: tell(f, "I have 6000 saved"),
                      lambda f: (f.hold(1.5), f.js("document.getElementById('team-talk').scrollBy({top: 260, behavior: 'smooth'})"), f.hold(1.2)), lambda f: tell(f, "What if I take 9 months instead?"),
                      lambda f: (f.click("#team-chat > :last-child .ai-choose button", "Do all", after=2.5))],
    "assistant": [lambda f: f.click("#bot-button", after=0.7), lambda f: ask(f, "How much did I spend on food this month?"), lambda f: ask(f, "How do I split a bill with friends?"),
                  lambda f: (ask(f, "Add a bill Netflix 649 due on the 12th"), f.click("#bot-chat .ai-approval button", "Approve", after=1.2))],
    "safe-to-spend": [lambda f: f.open("Safe to spend"), lambda f: f.move("#safe-ring"), lambda f: f.drag("#what-range", 0, 0.35, 2200)],
    "can-i-afford-it": [lambda f: (f.open("Can I afford"), f.type("#afford-amount", "900"), f.click("#afford button", "Check it")), lambda f: f.move("#before-after"), lambda f: (f.type("#afford-amount", "45000"), f.click("#afford button", "Check it", after=1))],
    "pay": [lambda f: (f.open("Pay with UPI"), f.click("[data-tab=pay]")), lambda f: (f.type("#pay-id", "cornercafe@upi"), f.type("#pay-name", "Corner Cafe"), f.type("#pay-amount", "240")), lambda f: (f.click("#pay-submit", after=0.8), pay_outside(f)),
            lambda f: f.click("#checkout-done", after=1.8)],
    "bank-transfer": [lambda f: (f.open("Bank transfer"), f.type("#to-name", "Ravi Kumar")), lambda f: (f.type("#to-account", "12345678901"), f.type("#to-again", "12345678901"), f.type("#to-ifsc", "HDFC0001234")),
                      lambda f: (f.type("#to-amount", "2500"), f.click("#transfer-form .button-big", after=0.8), pay_outside(f), f.hold(1.2), f.click("#checkout-done", after=1.5))],
    "recharge": [lambda f: (f.open("Mobile recharge"), f.click("[name=operator][value=Jio]")), lambda f: (f.type("#recharge-form [name=number]", "9000000000"), f.type("#recharge-form [name=amount]", "299"), f.type("#recharge-form [name=days]", "28")),
                 lambda f: (f.move("#operator-link"), f.hold(0.6), f.click("#recharge-form .button-big", after=1.8))],
    "add-expense": [lambda f: (f.open("Add an expense"), f.click("[data-add='100']"), f.click("[data-add='100']"), f.click("[data-add='50']")), lambda f: (f.click("#expense-form [name=category][value=Food]"), f.type("#expense-form [name=note]", "Lunch with Priya")),
                    lambda f: f.click("#expense-form .button-big", after=1.8)],
    "accounts": [lambda f: (f.open("Accounts and cards"), f.move("#accounts [data-total=left]")), lambda f: f.click("#account-form [value='Bank account']"), lambda f: (f.type("#account-form [name=bank]", "Hill Bank"), f.type("#account-form [name=name]", "Everyday"),
                 f.type("#account-form [name=value]", "12000"), f.click("#account-form .button-big", after=1.5)), lambda f: f.move("#accounts [data-total=bank]")],
    "income": [lambda f: (f.open("Income"), f.type("#income-form [name=amount]", "12000")), lambda f: (f.click("#income-form [value=Freelance]"), f.click("#income-form .button-big", after=1.5)), lambda f: f.move("main h1")],
    "transactions": [lambda f: f.open("All transactions"), lambda f: f.type("#find", "food"), lambda f: (f.js("document.getElementById('find').value = ''; document.getElementById('find').dispatchEvent(new Event('input', {bubbles: true}))"), f.click("[data-kind=in]", after=1), f.click("[data-kind=out]", after=0.8))],
    "goals": [lambda f: (f.open("Savings goals"), f.move("form[action='/goals/1/move']")), lambda f: (f.type("#goal-form [name=name]", "New phone"), f.type("#goal-form [name=target]", "30000"), f.set("#goal-form [name=due]", later(180))),
              lambda f: (f.move("#goal-note"), f.hold(1), f.click("#goal-form .button-big", after=1.5)), lambda f: (f.type("form[action='/goals/1/move'] [name=amount]", "500"), f.click("form[action='/goals/1/move'] [value=in]", after=1.3))],
    "pocket-money": [lambda f: (f.open("Pocket money"), f.type("#pocket-form [name=name]", "Anya")), lambda f: (f.click("#pocket-form [value=weekly]"), f.type("#pocket-form [name=amount]", "200")), lambda f: f.click("#pocket-form .button-big", after=1.8)],
    "bills": [lambda f: (f.open("Bills"), f.move("#calendar")), lambda f: (f.click("#calendar [data-day='27']"), f.type("#bill-form [name=name]", "Wi-Fi"), f.type("#bill-form [name=amount]", "799")), lambda f: f.click("#bill-form .button-big", after=1.8)],
    "recurring": [lambda f: f.open("Recurring payments"), lambda f: (f.click("[data-share]", "A day", after=0.9), f.click("[data-share]", "A year", after=0.9)), lambda f: f.click("#repeats article:nth-child(2) .repeat-keep", after=1.2)],
    "forecast": [lambda f: (f.open("30-day forecast"), f.type("#balance-form [name=balance]", "24000"), f.click("#balance-form .button-big", after=1.3)), lambda f: f.move("#ahead-plot"), lambda f: f.drag("#ahead-daily", 0.35, 0.1, 1800)],
    "insights": [lambda f: f.open("Health score"), lambda f: f.move("main h2", "Safety net"), lambda f: (f.click("#challenge-form [value='7']"), f.set("#challenge-form [name=category]", "Food"), f.click("#challenge-form .button", after=1.3))],
    "net-worth": [lambda f: (f.open("Net worth"), f.move("main h1")), lambda f: (f.move("#kind"), f.type("#holding-form [name=name]", "Emergency savings"), f.type("#holding-form [name=value]", "25000"), f.click("#holding-form .button-big", after=1.3)), lambda f: f.drag("main input.slider", 0, 0.5, 2000)],
    "cibil-score": [lambda f: (f.open("CIBIL score"), f.type("#score-form [name=score]", "742")), lambda f: f.click("#score-form .button-big", after=1.5), lambda f: f.move("main h2", "What usually helps")],
    "future": [lambda f: (f.open("Future simulator"), f.move("#future-total")), lambda f: (f.drag("#cut", 0.2, 0.5), f.drag("#length", 0.3, 0.6)), lambda f: f.move("#future-goal")],
    "split": [lambda f: (f.open("Split with friends"), f.type("#split-amount", "1240")), lambda f: f.click("#split-form [data-step='1']", after=0.9), lambda f: (f.type("#split-upi", "demo@upi"), f.click("#split-show", after=1.5))],
    "groups": [lambda f: (f.open("Groups and trips"), f.click("#group-form [value=Trip]")), lambda f: (f.type("#group-form [name=name]", "Manali trip"), f.type("#group-form [name=people]", "Priya, Ravi"), f.click("#group-form .button-big", after=1.4)),
               lambda f: (f.type("#share-form [name=amount]", "1200"), f.type("#share-form [name=note]", "Dinner"), f.click("#share-form .button-big", after=1.3), f.move("main h2", "Who's where"))],
    "charts": [lambda f: (f.open("Spending charts"), f.move("#bars")), lambda f: f.click("#legend li:nth-child(2) button", after=1.2), lambda f: (f.set("#dates-form [name=from]", later(-60)), f.click("#dates-form button", after=1.5))],
    "budget": [lambda f: (f.open("Budget and limits"), f.drag("#monthly-range", 0.3, 0.4, 1200)), lambda f: f.drag("#range-Food", 0.25, 0.15, 1300), lambda f: f.click("#limits-form .button-big", after=1.5)],
    "currency": [lambda f: (f.open("Currency converter"), f.type("#foreign", "50")), lambda f: (f.set("#code", "EUR"), f.move("#rupees-out")), lambda f: f.move("#currency-form .button-big")],
    "reports": [lambda f: (f.open("Reports"), f.move(".dates [name=from]")), lambda f: f.move("main :is(h2, h3, caption, th)", "Where it went"), lambda f: (f.move("#print"), f.hold(0.8), f.move("#xlsx-form button"))],
    "import": [lambda f: f.open("Import"), paste, lambda f: f.click("#import-form .button-big", after=1.8)],
    "export": [lambda f: (f.open("Download your data"), f.set("#export-form [name=from]", later(-40))), lambda f: f.set("#export-form [name=category]", "Food"), lambda f: f.move("#export-form .button-big")],
}


# ---- The video on the home page ----

IMAGES = ROOT / "static" / "images"
CARD = """<!doctype html><meta charset="utf-8"><link href="https://fonts.googleapis.com/css2?family=Nunito:wght@600;700;800&display=swap" rel="stylesheet"><style>#V{display:none!important}*{margin:0;box-sizing:border-box}html{zoom:.625;overflow:hidden}
body{width:1920px;height:1080px;background:#fef9f5;font-family:Nunito,sans-serif;color:#1a1035;position:relative;overflow:hidden}h1{font-weight:800;letter-spacing:-.03em}p{color:#4b3f72;font-weight:600}.b{position:absolute;background:#efe7fc;border-radius:50%%}
small{position:absolute;right:120px;bottom:60px;font-size:28px;color:#6b5f8f}.k{display:inline-block;background:#6446be;color:#fff;font-weight:700;border-radius:99px;padding:26px 78px;font-size:40px;margin-top:56px}</style>%s<small>Filmed in Cashlume with sample data</small>"""


def card(film, last=False):
    picture = lambda name: "data:image/webp;base64," + base64.b64encode((IMAGES / name).read_bytes()).decode()
    inside = (f"""<div class="b" style="width:900px;height:900px;right:-200px;top:-150px"></div><div class="b" style="width:600px;height:600px;left:-250px;bottom:-250px"></div><div style="position:absolute;inset:0;display:grid;place-content:center;justify-items:center;text-align:center">
<img src="{picture('hero-wallet.webp')}" style="height:210px"><h1 style="font-size:112px;margin-top:24px">Ready to take control?</h1><p style="font-size:46px;margin-top:16px">Create your free account and see your number for today.</p><span class="k">Get Started</span></div>"""
              if last else f"""<div class="b" style="width:1100px;height:1100px;right:-250px;top:-120px"></div><img src="{picture('hero-scene.webp')}" style="position:absolute;right:90px;top:130px;height:820px"><div style="position:absolute;left:130px;top:330px">
<img src="{picture('hero-wallet.webp')}" style="height:130px"><h1 style="font-size:150px">Cashlume</h1><p style="font-size:52px;line-height:1.35">Know what's safe to spend,<br>before you spend it.</p></div>""")
    page = WORK / "card.html"
    page.write_text(CARD % inside)
    film.call("Page.navigate", url=page.as_uri())
    film.hold(0.8)


def to(film, path):
    film.call("Page.navigate", url=SITE + path)
    film.hold(1)


SCAM = "Dear customer, your bank account will be blocked today. Update your KYC at http://bit.ly/kyc-update"
ACTS[TOUR] = [
    lambda f: None,
    lambda f: (to(f, "/dashboard"), f.hold(0.4), f.js("scrollTo({top: 235, behavior: 'smooth'})"), f.hold(0.9), f.js("V.move(420, 330, 900)")),
    lambda f: (f.open("Safe to spend"), f.move("#safe-ring"), f.drag("#what-range", 0, 0.35, 2000)),
    lambda f: (f.open("Can I afford"), f.type("#afford-amount", "900"), f.click("#afford button", "Check it", after=1)),
    lambda f: (f.open("Add an expense"), f.click("[data-add='100']", after=0.15), f.click("[data-add='50']", after=0.15), f.type("#expense-form [name=note]", "Taxi"), f.hold(1), f.click("#expense-form .button-big", after=1)),
    lambda f: (f.open("Accounts and cards"), f.move("#accounts [data-total=left]")),
    lambda f: (f.open("Bills"), f.click("#calendar [data-day='27']"), f.type("#bill-form [name=name]", "Wi-Fi"), f.type("#bill-form [name=amount]", "799")),
    lambda f: (f.open("Pay with UPI"), f.hold(0.5), f.click("[data-tab=pay]"), f.type("#pay-id", "cornercafe@upi"), f.type("#pay-amount", "240")),
    lambda f: (f.click("#pay-submit", after=0.8), pay_outside(f), f.hold(1.5), f.click("#checkout-done", after=1.2)),
    lambda f: (f.open("Split with friends"), f.type("#split-amount", "1240"), f.type("#split-upi", "demo@upi"), f.click("#split-show", after=1.3)),
    lambda f: (f.click("#split-dialog button, dialog[open] button", "Done", after=0.4), f.open("30-day forecast"), f.move("#ahead-plot")),
    lambda f: (f.open("Spending charts"), f.move("#bars"), f.click("#legend li:nth-child(2) button", after=1)),
    lambda f: (f.click("#bot-button", after=0.6), ask(f, "How much did I spend on food this month?"), f.hold(1)),
    lambda f: (f.click("#bot-close", after=0.3), f.open("Money AI Team", AI), tell(f, "I want to buy a laptop for 60000 in 6 months. I have 6000 saved"), f.hold(1.5)),
    lambda f: (f.open("Scam checker"), f.click(".ticket [name=message]", after=0.1), f.call("Input.insertText", text=SCAM), f.hold(0.6), f.click(".ticket button", "Check it", after=1.5)),
    lambda f: (f.js("document.documentElement.style.scrollBehavior = 'auto'; scrollTo(0, 0)"), to(f, "/dashboard"), f.click(".nav-lang summary", after=0.7), f.click(".nav-lang button[value=hi]", after=1.8)),
    lambda f: card(f, last=True)]
ACTS["monthly-story"] = [lambda f: f.open("Monthly story"), lambda f: f.move(".story-lines"), lambda f: f.move(".story-try"), lambda f: f.click(".story-nav a", "Month before", after=1.5)]
ACTS["scam-check"] = [lambda f: (f.open("Scam checker"), f.click(".ticket [name=message]", after=0.1), f.call("Input.insertText", text=SCAM), f.hold(0.5)), lambda f: f.click(".ticket button", "Check it", after=1.5), lambda f: f.move("main h2", "What to do now")]


def speak(voice, text, path):
    sound, rate = voice.create(text.replace("UPI", "U P I").replace("IFSC", "I F S C").replace("CIBIL", "Sibil").replace("CSV", "C S V").replace("QR", "Q R").replace("AI", "A I").replace("Cashlume", "Cash loom"), voice="af_heart", speed=1.0, lang="en-us")
    soundfile.write(path, sound, rate)
    return len(sound) / rate


def record(film, voice, slug, steps):
    film.folder = WORK / slug
    film.folder.mkdir()
    sounds = [film.folder / f"{i}.wav" for i in range(len(steps))]
    lengths = [speak(voice, step, path) for step, path in zip(steps, sounds)]
    if slug == TOUR:
        card(film)
        film.hold(1.5)  # its pictures and font
    else:
        film.visit("/dashboard")
        film.js("scrollTo({top: 0, behavior: 'instant'})")
    film.frames, film.cut, film.filming, film.errors = [], 0, True, []
    film.call("Page.startScreencast", format="jpeg", quality=92, maxWidth=1920, maxHeight=1080, everyNthFrame=1)
    film.hold(0.5)
    begins = []
    for act, length in zip(ACTS[slug], lengths, strict=True):
        begins.append(film.now())
        act(film)
        film.hold(max(0.3, begins[-1] + length + 0.35 - film.now()))
    film.hold(0.8)
    film.filming = False
    film.call("Page.stopScreencast")
    if film.errors:
        print("  page errors:", film.errors)
    frames, end = film.frames, film.now()
    first = frames[0][1]
    lines = [f"file '{film.folder / name}'\nduration {max(after - at, 0.001):.4f}" for (name, at), (_, after) in zip(frames, [*frames[1:], ("", end)])]
    (film.folder / "list.txt").write_text("\n".join(lines) + f"\nfile '{film.folder / frames[-1][0]}'\n")
    times = [[round(begin - first, 2), round(begin - first + length + 0.25, 2)] for begin, length in zip(begins, lengths)]
    sound_inputs = [part for path in sounds for part in ("-i", str(path))]
    delays = ";".join(f"[{i + 1}]adelay={int(start * 1000)}:all=1[s{i}]" for i, (start, _) in enumerate(times))
    mix = "".join(f"[s{i}]" for i in range(len(times))) + f"amix=inputs={len(times)}:normalize=0,apad[sound]"
    ffmpeg, size = imageio_ffmpeg.get_ffmpeg_exe(), "1920:1080" if slug == TOUR else "1600:900"
    video = OUT.parent / f"{TOUR}.mp4" if slug == TOUR else OUT / f"{slug}.mp4"
    subprocess.run([ffmpeg, "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(film.folder / "list.txt"), *sound_inputs, "-filter_complex",
                    f"[0]fps=30,scale={size},format=yuv420p,setsar=1[picture];{delays};{mix}", "-map", "[picture]", "-map", "[sound]", "-t", f"{end - first:.2f}", "-c:v", "libx264", "-preset", "slow", "-crf", "26",
                    "-c:a", "aac", "-b:a", "80k", "-ac", "1", "-movflags", "+faststart", str(video)], check=True)
    # The picture on the Tutorials page: near the end of the first step, when the feature is open.
    if slug != TOUR:  # the home page has its own picture
        subprocess.run([ffmpeg, "-y", "-loglevel", "error", "-ss", f"{times[1][0] - 0.2:.2f}", "-i", str(OUT / f"{slug}.mp4"), "-frames:v", "1", "-vf", "scale=960:-1", "-q:v", "5", str(OUT / f"{slug}.jpg")], check=True)
    shutil.rmtree(film.folder)
    path = OUT / "times.json"
    kept = json.loads(path.read_text()) if path.exists() else {}
    kept[slug] = {"seconds": round(end - first, 1), "steps": times}
    path.write_text(json.dumps(dict(sorted(kept.items())), indent=1) + "\n")


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    steps = json.loads(subprocess.run([PYTHON, "-c", "import json, app, tutorials; print('STEPS' + json.dumps({**tutorials.STEPS, tutorials.TOUR_SLUG: tutorials.TOUR}))"], cwd=ROOT, capture_output=True, text=True, check=True).stdout.split("STEPS")[1])
    models = Path(os.environ.get("KOKORO_DIR", "."))
    voice = Kokoro(str(models / "kokoro-v1.0.int8.onnx"), str(models / "voices-v1.0.bin"))
    wrong = []
    # A fresh copy of the demo for each video, so one doesn't show what another added.
    todo = list(sys.argv[1:] or steps)
    for slug in todo:
        for old in WORK.glob("demo.db*"):
            old.unlink()
        server = subprocess.Popen([PYTHON, "-c", SERVER], cwd=ROOT, env={**os.environ, "AI_PROVIDER": "none"}, stderr=subprocess.DEVNULL, stdout=subprocess.DEVNULL)
        film = None
        try:
            for _ in range(60):
                try:
                    urllib.request.urlopen(SITE + "/login")
                    break
                except OSError:
                    time.sleep(0.3)
            film = Film()
            film.visit("/login")
            film.js("localStorage['cashlume.cookies'] = JSON.stringify({version: 2, at: Date.now(), preferences: false})")
            film.visit("/login")
            film.js("document.getElementById('email').value = 'demo@example.com'; document.getElementById('password').value = 'demo-password'; document.querySelector('[data-save-password]').requestSubmit()")
            film.hold(2.5)
            if slug in ("autopilot", "money-ai-team", "assistant", TOUR):
                film.visit("/dashboard")
                film.js("document.getElementById('agree-form').requestSubmit()")
                film.hold(2)
                film.js("sessionStorage.clear()")
            record(film, voice, slug, steps[slug])
            print(slug, "done", flush=True)
        except (RuntimeError, subprocess.CalledProcessError, websocket.WebSocketException, OSError) as error:
            if isinstance(error, RuntimeError) or todo.count(slug) > 1:
                wrong.append(slug)
            else:
                todo.append(slug)  # Chrome itself stopped, so try once more at the end
            print(slug, "FAILED", error, flush=True)
            shutil.rmtree(WORK / slug, ignore_errors=True)
        finally:
            if film:
                film.chrome.terminate()
                film.chrome.wait()
            server.terminate()
            server.wait()
    shutil.rmtree(WORK, ignore_errors=True)
    print("Failed:", ", ".join(wrong) or "none")


if __name__ == "__main__":
    main()
