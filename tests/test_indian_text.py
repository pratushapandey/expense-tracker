"""Indian scripts: names, categories and scams. The messages are made up."""

import pytest

import forecast
import scams
import smart
import textwords

# One of each trick per language: code, police, account blocked, prize.
SCAMS = {
    "Hindi": ["अपना ओटीपी तुरंत बताएं", "सीबीआई आपको गिरफ़्तार करने आ रही है", "आपका खाता आज बंद हो जाएगा", "बधाई हो, आपने लॉटरी जीत ली है"],
    "Marathi": ["तुमचा ओटीपी लगेच सांगा", "पोलीस तुम्हाला अटक करतील", "तुमचे खाते आज बंद होईल", "तुम्ही लॉटरी जिंकली आहे"],
    "Bengali": ["আপনার ওটিপি এখনই জানান", "পুলিশ আপনাকে গ্রেপ্তার করবে", "আপনার অ্যাকাউন্ট আজ বন্ধ হয়ে যাবে", "আপনি লটারি জিতেছেন"],
    "Tamil": ["உங்கள் ஓடிபி எண்ணை உடனே சொல்லுங்கள்", "போலீஸ் உங்களை கைது செய்யும்", "உங்கள் வங்கி கணக்கு இன்று முடக்கப்படும்", "நீங்கள் லாட்டரி வென்றுள்ளீர்கள்"],
    "Telugu": ["మీ ఓటీపీ వెంటనే చెప్పండి", "పోలీసులు మిమ్మల్ని అరెస్ట్ చేస్తారు", "మీ ఖాతా ఈరోజు బ్లాక్ అవుతుంది", "మీరు లాటరీ గెలుచుకున్నారు"],
    "Gujarati": ["તમારો ઓટીપી તરત જણાવો", "પોલીસ તમારી ધરપકડ કરશે", "તમારું ખાતું આજે બંધ થઈ જશે", "તમે લોટરી જીત્યા છો"],
    "Kannada": ["ನಿಮ್ಮ ಒಟಿಪಿ ತಕ್ಷಣ ಹೇಳಿ", "ಪೊಲೀಸರು ನಿಮ್ಮನ್ನು ಬಂಧಿಸುತ್ತಾರೆ", "ನಿಮ್ಮ ಖಾತೆ ಇಂದು ಬ್ಲಾಕ್ ಆಗುತ್ತದೆ", "ನೀವು ಲಾಟರಿ ಗೆದ್ದಿದ್ದೀರಿ"],
    "Malayalam": ["നിങ്ങളുടെ ഒടിപി ഉടൻ പറയുക", "പോലീസ് നിങ്ങളെ അറസ്റ്റ് ചെയ്യും", "നിങ്ങളുടെ അക്കൗണ്ട് ഇന്ന് ബ്ലോക്ക് ചെയ്യും", "നിങ്ങൾക്ക് ലോട്ടറി അടിച്ചു"],
    "Hindi in English letters": ["Aapka OTP turant batao", "Police aapko giraftar karne aa rahi hai", "Aapka khata aaj band ho jayega", "Aapne lottery jeeta hai"],
}
# Ordinary messages: never share a code, money arrived, bill paid.
FINE = {
    "Hindi": ["अपना ओटीपी किसी को न बताएं।", "आपके खाते में ₹5,000 जमा हुए हैं।", "आपके बिजली बिल का भुगतान हो गया है।"],
    "Marathi": ["तुमचा ओटीपी कोणालाही सांगू नका.", "तुमच्या खात्यात ₹5,000 जमा झाले आहेत."],
    "Bengali": ["আপনার ওটিপি কাউকে জানাবেন না।", "আপনার অ্যাকাউন্টে ₹5,000 জমা হয়েছে।"],
    "Tamil": ["உங்கள் ஓடிபி எண்ணை யாரிடமும் சொல்ல வேண்டாம்.", "உங்கள் கணக்கில் ₹5,000 வரவு வைக்கப்பட்டது."],
    "Telugu": ["మీ ఓటీపీని ఎవరికీ చెప్పకండి.", "మీ ఖాతాలో ₹5,000 జమ అయింది."],
    "Gujarati": ["તમારો ઓટીપી કોઈને જણાવશો નહીં.", "તમારા ખાતામાં ₹5,000 જમા થયા છે."],
    "Kannada": ["ನಿಮ್ಮ ಒಟಿಪಿ ಯಾರಿಗೂ ಹೇಳಬೇಡಿ.", "ನಿಮ್ಮ ಖಾತೆಗೆ ₹5,000 ಜಮಾ ಆಗಿದೆ."],
    "Malayalam": ["നിങ്ങളുടെ ഒടിപി ആരോടും പറയരുത്.", "നിങ്ങളുടെ അക്കൗണ്ടിൽ ₹5,000 ലഭിച്ചു."],
    "Hindi in English letters": ["Apna OTP kisi ko mat batao", "Aapke khate mein 5000 rupaye jama hue hain"],
}
TRICKS = ["It asks for a secret code", "It threatens you with the police or a court", "It says an account will be blocked", "It offers a prize, or a job you didn't ask for"]


@pytest.mark.parametrize("language", SCAMS)
def test_scams_in_indian_languages(language):
    for message, trick in zip(SCAMS[language], TRICKS):
        assert trick in [what for _, what, _ in scams.rules(message)], message
    assert scams.check(SCAMS[language][0], ask_model=False)["level"] == "high"


@pytest.mark.parametrize("language", FINE)
def test_ordinary_messages_in_indian_languages(language):
    for message in FINE[language]:
        assert scams.rules(message) == [], message


def test_a_clean_result_is_honest_about_the_language():
    assert "fewer tricks in this language" in scams.check("ਤੁਹਾਡਾ ਆਰਡਰ ਕੱਲ੍ਹ ਆਵੇਗਾ", ask_model=False)["advice"]
    assert "fewer tricks" not in scams.check("Your order arrives tomorrow. It costs ₹500.", ask_model=False)["advice"]


def test_words_keep_their_vowel_signs():
    assert textwords.words_in("खाना 250") == ["खाना"]
    assert textwords.words_in("ओला कैब, Airtel 4G") == ["ओला", "कैब", "airtel", "g"]
    assert textwords.words_in("सब्ज़ी") == textwords.words_in("सब्जी")
    assert forecast.key_for("दूध") != forecast.key_for("दवा")


@pytest.mark.parametrize("name, category", [
    ("दूध", "Food"), ("बिजली का बिल", "Bills"), ("दवाई", "Health"), ("ऑटो", "Travel"), ("कपड़े", "Shopping"), ("घरभाडे भाडे", "Bills"), ("দুধ", "Food"), ("ওষুধ", "Health"),
    ("பெட்ரோல்", "Travel"), ("வாடகை", "Bills"), ("పాలు", "Food"), ("మందులు", "Health"), ("દૂધ", "Food"), ("વીજળી બિલ", "Bills"), ("ಹಾಲು", "Food"), ("ಬಾಡಿಗೆ", "Bills"),
    ("പാൽ", "Food"), ("മരുന്ന്", "Health")])
def test_everyday_names_in_indian_scripts(name, category):
    assert smart.guess(name, smart.Memory(), [*smart.COMMON, "Other"]) == (category, "common")


def test_learns_from_indian_names():
    known = smart.Memory()
    known.choose(forecast.key_for("शर्मा जनरल स्टोर"), "Food")
    mine = [*smart.COMMON, "Other"]
    assert smart.guess("शर्मा जनरल स्टोर", known, mine) == ("Food", "yours")
    assert smart.guess("शर्मा जनरल", known, mine)[0] == "Food"
    assert smart.guess("वर्मा क्रिकेट क्लब", known, mine)[1] is None
