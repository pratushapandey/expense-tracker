"""The scam checker's tricks in Hindi, Marathi, Bengali, Tamil, Telugu, Gujarati, Kannada and Malayalam, and Hindi typed in English letters.

Each trick is two lists of words that must turn up together, in either order, because word order differs between these languages.
A word matches from its beginning, so endings don't matter. A word marked with "=" must match whole, because it's short or starts other words.
"""

import re

from textwords import MARKS, tidy, words_in

SECRET = """otp= pin= cvv= password passcode ओटीपी पिन= सीवीवी पासवर्ड ওটিপি পিন= সিভিভি পাসওয়ার্ড ஓடிபி ஓ.டி.பி கடவுச்சொல் பாஸ்வேர்ட் ఓటీపీ ఓటిపి పిన్= సీవీవీ పాస్‌వర్డ్
ઓટીપી પિન= સીવીવી પાસવર્ડ ಒಟಿಪಿ ಪಿನ್= ಸಿವಿವಿ ಪಾಸ್‌ವರ್ಡ್ ഒടിപി പിൻ= സിവിവി പാസ്‌വേഡ് പാസ്‌വേർഡ്"""
TELL = """batao= bataiye= bataye= batana= batayen= bhejo= bhejiye= bolo= बता शेयर साझा भेज सांगा कळवा पाठव शेअर শেয়ার পাঠান পাঠাও জানান বলুন দিন= பகிர சொல்ல அனுப்ப தெரிவி షేర్ చెప్ప పంప తెలియజే తెలుప
શેર= મોકલ જણાવ આપો= કહો= ಹಂಚಿ ಶೇರ್ ಕಳುಹಿಸಿ ಕಳಿಸಿ ತಿಳಿಸಿ ಹೇಳಿ ನೀಡಿ പങ്കിട പങ്കുവ ഷെയർ അയക്ക അയയ്ക്ക അയച്ച പറയ നൽക അറിയിക്ക"""
# In the same sentence these turn it into good advice: "OTP किसी को न बताएं".
NEVER = re.compile(r"(?:mat|na|nahi|nahin|never|not|don't|न|ना|नहीं|नहि|मत|नका|नये|না|নয|કદી|ન|ના|નહીં|નહિ)|.*(?:வேண்டாம்|கூடாது|ாதீர்கள்|ாதீர்|వద్దు|కండి|కూడదు|రాదు|ಬೇಡಿ|ಬೇಡ|ಬಾರದು|ರದು|രുത്|രുതേ)")

# (how serious, first list, second list, what it is, why it matters). The wording is shared with the English rules in scams.py.
TRICKS = [
    (3, SECRET, TELL, "It asks for a secret code"),
    (3, "qr scan स्कैन स्कॅन क्यूआर স্ক্যান ஸ்கேன் స్కాన్ સ્કેન ಸ್ಕ್ಯಾನ್ സ്കാൻ upi= pin= पिन= পিন= పిన్= પિન= ಪಿನ್= പിൻ=",
     "पाने= प्राप्त मिलेगा= मिलेंगे= मिळव মিলবে পেতে= পাবেন= பெற= பெறு பெறலாம் పొంద મેળવ ಪಡೆಯ ലഭിക്ക കിട്ടാൻ", "It says you must do something to receive money"),
    (3, "police cbi= customs trai= court पुलिस पोलीस पोलिस सीबीआई सीबीआय कस्टम कोर्ट अदालत न्यायालय পুলিশ সিবিআই কাস্টমস আদালত কোর্ট போலீஸ் காவல்துறை சிபிஐ நீதிமன்ற சுங்க పోలీస్ పోలీసు సీబీఐ సిబిఐ కోర్టు కస్టమ్స్ પોલીસ સીબીઆઈ કોર્ટ કસ્ટમ ಪೊಲೀಸ್ ಪೋಲಿಸ್ ಪೊಲೀಸ ಸಿಬಿಐ ನ್ಯಾಯಾಲಯ ಕೋರ್ಟ್ ಕಸ್ಟಮ್ಸ್ പോലീസ് പൊലീസ് സിബിഐ കോടതി കസ്റ്റംസ്",
     "arrest warrant drugs giraftar गिरफ्तार अरेस्ट वारंट वॉरंट अटक ड्रग्स मुकदमा गुन्हा গ্রেপ্তার গ্রেফতার অ্যারেস্ট ওয়ারেন্ট পরোয়ানা মামলা মাদক கைது வாரண்ட் பிடிவாரண்ட் வழக்கு போதை అరెస్ట్ వారెంట్ కేసు డ్రగ్స్ ધરપકડ વોરંટ ડ્રગ્સ ગુનો ಬಂಧನ ಬಂಧಿಸ ಅರೆಸ್ಟ್ ವಾರಂಟ್ ಪ್ರಕರಣ ಡ್ರಗ್ಸ್ അറസ്റ്റ് വാറണ്ട് വാറന്റ് കേസ് മയക്കുമരുന്ന്",
     "It threatens you with the police or a court"),
    (3, "screen स्क्रीन স্ক্রিন திரை ஸ்கிரீன் స్క్రీన్ સ્ક્રીન ಸ್ಕ್ರೀನ್ ಪರದೆ സ്ക്രീൻ",
     "share शेयर शेअर साझा শেয়ার பகிர ஷேர் షేర్ શેર= ಹಂಚಿ ಶೇರ್ പങ്കിട ഷെയർ", "It wants you to install an app or share your screen"),
    (2, "khata= account kyc= sim= खाता= खाते= खात्याचे= केवाईसी केवायसी सिम= अकाउंट एटीएम अॅकाउंट অ্যাকাউন্ট একাউন্ট কেওয়াইসি কেওয়াইসি সিম= কার্ড கணக்கு கேஒய்சி கேவைசி சிம்= கார்டு ఖాతా అకౌంట్ కేవైసీ కేవైసి సిమ్= కార్డు ખાતું= ખાતુ= એકાઉન્ટ કેવાયસી સિમ= કાર્ડ ಖಾತೆ ಕೆವೈಸಿ ಸಿಮ್= ಕಾರ್ಡ್ അക്കൗണ്ട് കെവൈസി സിം= കാർഡ്",
     "band= bandh= block ब्लॉक बंद= बन्द= निलंबित फ्रीज गोठव ব্লক বন্ধ= স্থগিত முடக்க பிளாக் நிறுத்தப்படும் బ్లాక్ నిలిపి మూసి స్తంభి બંધ= બ્લોક સ્થગિત ಬ್ಲಾಕ್ ಸ್ಥಗಿತ ನಿರ್ಬಂಧ ಮುಚ್ಚ ബ്ലോക്ക് മരവിപ്പ റദ്ദ",
     "It says an account will be blocked"),
    (2, "bijli बिजली वीज= विजेचे বিদ্যুৎ மின்சார విద్యుత్ కరెంట్ કરંટ વીજળી ವಿದ್ಯುತ್ ಕರೆಂಟ್ വൈദ്യുതി കറന്റ്",
     "kat= kaat= band= कट= काट कटेगी= खंडित तोड বিচ্ছিন্ন কেটে துண்டி నిలిపి కట్ తొలగి કપાઈ કાપી કાપવામાં ಕಡಿತ ಸ್ಥಗಿತ വിച്ഛേദ", "It says your supply will be cut"),
    (2, "lottery lucky kbc= लॉटरी लकी= इनाम बक्षीस লটারি পুরস্কার லாட்டரி பரிசு லக்கி లాటరీ బహుమతి లక్కీ લોટરી ઇનામ ಲಾಟರಿ ಬಹುಮಾನ ലോട്ടറി സമ്മാന",
     "jeeta jeete won= जीत जिंक मिला= मिली= निकली= लगी= लागली= জিতে পেয়েছেন வென்ற வெற்றி கிடைத்த విజేత గెలు వచ్చింది જીત્ય જીતી લાગી= ಗೆದ್ದ ಗೆಲ್ಲ ಬಂದಿದೆ നേടി ലഭിച്ച അടിച്ച",
     "It offers a prize, or a job you didn't ask for"),
    (2, "ghar= घर= घरबसल्या घरी= ঘরে= বাড়িতে வீட்டிலிருந்த வீட்டில் ఇంటి= ఇంట్లో ઘરે= ઘેર= ಮನೆಯಿಂದ ಮನೆಯಲ್ಲಿ വീട്ടിലിരുന്ന് വീട്ടിൽ",
     "kamao= kamaye= kamaiye= कमाएं कमाए कमाओ कमाइए कमायें कमवा আয়= রোজগার উপার্জন சம்பாதி సంపాది કમાઓ કમાવ ಗಳಿಸಿ ಸಂಪಾದಿ സമ്പാദി", "It promises easy money for small tasks"),
    (2, "guaranteed guarantee गारंटी गारंटीड हमी= खात्रीशीर গ্যারান্টি নিশ্চিত உத்தரவாத గ్యారెంటీ గ్యారంటీ ગેરંટી ગેરંટેડ ಗ್ಯಾರಂಟಿ ಖಚಿತ ഗ്യാരണ്ടി ഉറപ്പായ",
     "return profit munafa मुनाफा रिटर्न नफा परतावा মুনাফা রিটার্ন লাভ= லாபம் வருமானம் లాభం రిటర్న్ ఆదాయం નફો વળતર રિટર્ન ಲಾಭ ಆದಾಯ ലാഭം റിട്ടേൺ വരുമാനം", "It promises a guaranteed return"),
    (2, "galti= galati= गलती= ग़लती= चुकून= चुकीने= ভুল= ভুলবশত ভুলে= தவறுதலாக தவறாக పొరపాటున పొరపాటు ભૂલથી= ತಪ್ಪಾಗಿ ತಪ್ಪಿ അബദ്ധത്തിൽ തെറ്റായി",
     "wapas= vapas= वापस लौटा परत= ফেরত திருப்பி திரும்ப తిరిగి వాపస్ પાછા= પાછી= પરત= ಹಿಂತಿರುಗಿಸಿ ವಾಪಸ್ തിരികെ തിരിച്ച", "It says money was sent to you by mistake"),
    (2, "fee= fees= charge registration processing फीस शुल्क रजिस्ट्रेशन फी= ফি= চার্জ கட்டணம் ఫీజు રજિસ્ટ્રેશન ફી= ಶುಲ್ಕ ഫീസ്",
     "pehle= pahle= पहले= आधी= आगाऊ अग्रिम আগে= অগ্রিম முதலில் முன்பணம் ముందుగా ముందు= પહેલા= પહેલાં= અગાઉ ಮೊದಲು ಮುಂಗಡ ആദ്യം മുൻകൂ", "It asks you to pay first"),
    (1, "turant= jaldi= तुरंत तुरन्त फौरन ताबडतोब त्वरित लगेच এখনই= এখুনি অবিলম্বে জরুরি உடனடி உடனே వెంటనే తక్షణ તરત તાત્કાલિક ತಕ್ಷಣ ಕೂಡಲೇ ഉടൻ ഉടനെ ഉടനടി", None, "It rushes you"),
]


def finder(text):
    """One pattern for a list of words."""
    parts = [re.escape(tidy(word.removesuffix("="))) + (rf"(?![^\W_]|[{MARKS}])" if word.endswith("=") else "") for word in text.split()]
    return re.compile(rf"(?:(?<![^\W_])(?<![{MARKS}]))(?:{'|'.join(parts)})", re.I)


TRICKS = [(weight, finder(first), second and finder(second), what) for weight, first, second, what in TRICKS]


def advice(sentence):
    """"Never share your OTP" is good advice, not a trick."""
    return any(NEVER.fullmatch(word) for word in words_in(sentence))


HINDI = re.compile(r"\b(?:hai|hain|ho|hoga|karo|karen|kare|kijiye|aapka|aapke|aapki|apka|apna|liye|mein|batao|bataiye|bhejo|turant|paise|wapas|khata)\b", re.I)


def found(text):
    """[(how serious, what it is)] for the tricks in a message. Plain English is left to the rules in scams.py."""
    if text.isascii() and not HINDI.search(text):
        return []
    text = tidy(text)
    sentences = [part for part in re.split(r"[।॥!?\n]|\.(?!\w)", text) if part.strip()]
    signs = []
    for weight, first, second, what in TRICKS:
        if what == "It asks for a secret code":
            hit = any(first.search(part) and second.search(part) and not advice(part) for part in sentences)
        elif what == "It threatens you with the police or a court":  # often spread over several sentences
            hit = first.search(text) and second.search(text)
        else:
            hit = any(first.search(part) and (second is None or second.search(part)) for part in sentences)
        if hit:
            signs.append((weight, what))
    return signs
