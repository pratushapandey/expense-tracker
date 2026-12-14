"""Remembers which category someone picks for a name, so the next one is filled in for them.

What they chose last always wins, then how they logged similar names before, then common Indian shops. Only when none of those knows
the name does a small model (learning.py) try. It all works from the signed-in person's own expenses.
"""

import time
from collections import Counter, defaultdict
from datetime import date

from flask import g, jsonify, request

import forecast as ahead
import learning
from app import app, categories, expenses_between
from database.db import get_db
from textwords import words_in

COMMON = {
    "Food": "dmart swiggy zomato restaurant cafe food dominos pizza bakery blinkit zepto instamart bigbasket grocer grocery groceries kirana supermarket dmart tea coffee hotel lunch dinner breakfast snacks vegetables milk rice atta dal bread eggs curd paneer butter fruit sugar salt",
    "Shopping": "amazon flipkart myntra ajio meesho nykaa store mart fashion decathlon croma shirt tshirt jeans kurta saree dress shoes sandals socks towel",
    "Travel": "uber ola rapido irctc railway metro petrol fuel indigo makemytrip redbus fastag toll hpcl bpcl iocl airlines parking auto cab taxi",
    "Bills": "airtel jio vodafone electricity bescom recharge broadband gas water insurance lic rent emi netflix spotify hotstar dth act",
    "Health": "pharmacy apollo hospital clinic medical medplus pharmeasy gym diagnostics doctor dental medicine paracetamol crocin dolo tablet tablets capsule capsules syrup bandage",
}
# The everyday ones in the languages of the Language menu.
COMMON_INDIAN = {
    "Food": """दूध सब्जी सब्जियां फल चावल आटा दाल चाय कॉफी खाना नाश्ता राशन किराना होटल मिठाई अंडे दही पनीर भाजी दूध दुध तांदूळ चहा जेवण नाश्ता
        দুধ সবজি ফল চাল আটা ডাল চা কফি খাবার নাস্তা মুদি মিষ্টি ডিম দই মাছ பால் காய்கறி பழம் அரிசி மாவு பருப்பு டீ தேநீர் காபி உணவு சாப்பாடு மளிகை முட்டை தயிர் இனிப்பு
        పాలు కూరగాయలు పండ్లు బియ్యం పిండి పప్పు టీ కాఫీ భోజనం టిఫిన్ కిరాణా గుడ్లు పెరుగు స్వీట్లు દૂધ શાકભાજી શાક ફળ ચોખા લોટ દાળ ચા કોફી જમવાનું નાસ્તો કરિયાણું મીઠાઈ ઈંડા દહીં
        ಹಾಲು ತರಕಾರಿ ಹಣ್ಣು ಅಕ್ಕಿ ಹಿಟ್ಟು ಬೇಳೆ ಚಹಾ ಟೀ ಕಾಫಿ ಊಟ ತಿಂಡಿ ದಿನಸಿ ಮೊಟ್ಟೆ ಮೊಸರು ಸಿಹಿ പാൽ പച്ചക്കറി പഴം അരി മാവ് പരിപ്പ് ചായ കാപ്പി ഭക്ഷണം ഊണ് പലചരക്ക് മുട്ട തൈര്""",
    "Shopping": """कपड़े जूते साड़ी कुर्ता चप्पल कपडे बूट साडी কাপড় জামা জুতা জুতো শাড়ি துணி ஆடை செருப்பு புடவை சேலை బట్టలు చెప్పులు చీర చొక్కా કપડાં જૂતા સાડી ચંપલ
        ಬಟ್ಟೆ ಚಪ್ಪಲಿ ಸೀರೆ ಅಂಗಿ വസ്ത്രം തുണി ചെരുപ്പ് സാരി""",
    "Travel": """पेट्रोल डीजल ऑटो टैक्सी बस ट्रेन मेट्रो रिक्शा टोल पार्किंग डिझेल रिक्षा রিকশা পেট্রোল ডিজেল অটো ট্যাক্সি বাস ট্রেন মেট্রো பெட்ரோல் டீசல் ஆட்டோ டாக்ஸி பேருந்து பஸ் ரயில் மெட்ரோ
        పెట్రోల్ డీజిల్ ఆటో టాక్సీ బస్సు రైలు మెట్రో પેટ્રોલ ડીઝલ ઓટો ટેક્સી બસ ટ્રેન મેટ્રો રિક્ષા ಪೆಟ್ರೋಲ್ ಡೀಸೆಲ್ ಆಟೋ ಟ್ಯಾಕ್ಸಿ ಬಸ್ ರೈಲು ಮೆಟ್ರೋ പെട്രോൾ ഡീസൽ ഓട്ടോ ടാക്സി ബസ് ട്രെയിൻ മെട്രോ""",
    "Bills": """बिजली किराया रिचार्ज गैस बीमा वीज भाडे विमा রিচার্জ বিদ্যুৎ বাড়িভাড়া গ্যাস বীমা மின்சாரம் மின்கட்டணம் வாடகை ரீசார்ஜ் காப்பீடு கேஸ் విద్యుత్ కరెంట్ కరెంటు అద్దె రీఛార్జ్ గ్యాస్ బీమా
        વીજળી ભાડું રિચાર્જ ગેસ વીમો ವಿದ್ಯುತ್ ಕರೆಂಟ್ ಬಾಡಿಗೆ ರೀಚಾರ್ಜ್ ಗ್ಯಾಸ್ ವಿಮೆ വൈദ്യുതി കറന്റ് വാടക റീചാർജ് ഗ്യാസ് ഇൻഷുറൻസ്""",
    "Health": """दवा दवाई दवाइयां डॉक्टर अस्पताल क्लिनिक औषध औषधे डॉक्टर रुग्णालय ওষুধ ঔষধ ডাক্তার হাসপাতাল மருந்து மருத்துவர் டாக்டர் மருத்துவமனை మందులు మందు డాక్టర్ ఆసుపత్రి
        દવા દવાઓ ડૉક્ટર ડોક્ટર હોસ્પિટલ ಔಷಧ ಔಷಧಿ ಮಾತ್ರೆ ಡಾಕ್ಟರ್ ವೈದ್ಯರು ಆಸ್ಪತ್ರೆ മരുന്ന് ഡോക്ടർ ആശുപത്രി""",
}
COMMON = {category: set(words_in(f"{hints} {COMMON_INDIAN[category]}")) for category, hints in COMMON.items()}
# Words that say nothing about what was bought, so they never decide a category.
DULL = set("payment payments paid order orders online store shop india private limited bill with from the and for via transfer sent received bank card cash home office friend friends".split())


def learn(note, category):
    """Called whenever someone saves an expense with a name. "Other" means they don't know, so it only undoes an older choice."""
    if not (key := ahead.key_for(note or "")):
        return
    with get_db() as db:
        if category == "Other":
            db.execute("DELETE FROM learned_categories WHERE user_id = ? AND name = ?", (g.user["id"], key))
        else:
            db.execute("INSERT OR REPLACE INTO learned_categories VALUES (?, ?, ?, ?)", (g.user["id"], key, category, int(time.time())))


class Memory:
    """What someone's choices say: whole names, words that nearly always meant one category, and the model for names nobody has seen."""

    def __init__(self):
        self.names, self.words = {}, defaultdict(Counter)
        self.models = {True: learning.Names(), False: learning.Names()}  # English letters and Indian scripts share nothing, so they learn apart
        for category, hints in COMMON.items():
            for word in hints:
                self.model(word).learn(word, category)

    def model(self, name):
        return self.models[name.isascii()]

    def choose(self, name, category):
        """The newest choice for a name replaces the older one."""
        before = self.names.get(name)
        if not name or before == category:
            return
        for chosen, times in ((before, -1), (category, 1)):
            if chosen:
                self.model(name).learn(name, chosen, 3 * times)  # their own choice counts for more than a common word
                for word in useful(name):
                    self.words[word][chosen] += times
        self.names[name] = category

    def word(self, word):
        counts = self.words.get(word)
        if counts and counts.total():
            category, times = counts.most_common(1)[0]
            return category if times / counts.total() >= 0.8 else None


def book():
    """Everything this person's own choices say."""
    known = Memory()
    if g.user:
        latest = {}
        for row in reversed(expenses_between(date.min, date.today())):
            if row["note"] and row["category"] != "Other":
                latest[ahead.key_for(row["note"])] = row["category"]
        latest.update({row["name"]: row["category"] for row in get_db().execute("SELECT * FROM learned_categories WHERE user_id = ? ORDER BY at", (g.user["id"],))})
        for name, category in latest.items():
            known.choose(name, category)
    return known


def track_record(rows, mine, most=300):
    """Go back to the start and guess each expense before learning from it. rows are oldest first. Nothing is guessed with later knowledge.

    "new" counts only names that had never been logged before, which is the hard part.
    """
    known, result = Memory(), {"tests": 0, "right": 0, "wrong": 0, "new": 0, "new_right": 0}
    for n, row in enumerate(rows):
        if not row["note"] or row["category"] == "Other" or row["category"] not in mine:
            continue
        name = ahead.key_for(row["note"])
        if n >= len(rows) - most:
            (found, why), fresh = guess(row["note"], known, mine), name not in known.names
            right = bool(why) and found == row["category"]
            result["tests"] += 1
            result["right"] += right
            result["wrong"] += bool(why) and not right
            result["new"] += fresh
            result["new_right"] += fresh and right
        known.choose(name, row["category"])
    return result


def useful(name):
    return {word for word in words_in(name) if len(word) > (3 if word.isascii() else 2) and word not in DULL}


def guess(name, known=None, mine=None):
    """(category, why). why is "yours", "similar", "common", "learned" for the model, or None when it's only a fallback."""
    known, mine = known if known is not None else book(), mine or categories()
    if (found := known.names.get(ahead.key_for(name))) in mine:
        return found, "yours"
    votes = Counter(category for word in useful(name) if (category := known.word(word)) in mine)
    if votes:
        return votes.most_common(1)[0][0], "similar"
    words = set(words_in(name))
    common = next((category for category, hints in COMMON.items() if words & hints), None)
    if common:
        return common, "common"
    return (found, "learned") if (found := known.model(name).guess(name, [c for c in mine if c != "Other"])) else ("Other", None)


@app.route("/expenses/category")
def suggest_category():
    """For the Add an expense form. Visitors get the common shops only."""
    category, why = guess(request.args.get("note", "")[:80])
    return jsonify(category=category if why else None, why=why)
