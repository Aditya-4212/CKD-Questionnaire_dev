"""Languages a questionnaire can be generated in, and the fixed text of the respondent's screens.

Questions are written by Gemini directly in the chosen language (see services/analysis.py). This file
holds only the app's own words around them (Yes/No, buttons, consent tick box, printed-form headings),
so a respondent who reads only Odia never meets an English button. Have a native speaker check these
strings once before real fieldwork; edit them here if a word should be different in your area.
"""

# code: (English name, name in its own script, script name used in the Gemini prompt)
LANGUAGES: dict[str, tuple[str, str, str]] = {
    "en": ("English", "English", "Latin"),
    "te": ("Telugu", "తెలుగు", "Telugu"),
    "hi": ("Hindi", "हिन्दी", "Devanagari"),
    "kn": ("Kannada", "ಕನ್ನಡ", "Kannada"),
    "or": ("Odia", "ଓଡ଼ିଆ", "Odia"),
    "ta": ("Tamil", "தமிழ்", "Tamil"),
    "bn": ("Bengali", "বাংলা", "Bengali"),
    "ne": ("Nepali", "नेपाली", "Devanagari"),
}
LANGUAGE_CODES = tuple(LANGUAGES)

# Unicode block of each script, used to check that Gemini really wrote in the language asked for.
_SCRIPT_RANGES = {
    "hi": (0x0900, 0x097F), "ne": (0x0900, 0x097F), "bn": (0x0980, 0x09FF), "or": (0x0B00, 0x0B7F),
    "ta": (0x0B80, 0x0BFF), "te": (0x0C00, 0x0C7F), "kn": (0x0C80, 0x0CFF),
}


def label(code: str) -> str:
    english, native, _ = LANGUAGES.get(code, LANGUAGES["en"])
    return english if english == native else f"{english} ({native})"


def in_language(text: str, code: str) -> bool:
    """True if the letters of `text` are mostly in the script of language `code`.

    Latin letters are allowed in moderation (short forms such as UACR, CKD, mg/g). English text is not
    checked. Hindi and Nepali share the Devanagari script, so this cannot tell those two apart.
    """
    if code == "en" or code not in _SCRIPT_RANGES:
        return True
    low, high = _SCRIPT_RANGES[code]
    target = other = 0
    for ch in text:
        point = ord(ch)
        if low <= point <= high:
            target += 1
        elif ch.isalpha():
            other += 1
    return target > 0 and target >= 0.6 * (target + other)


_EN = {
    "yes": "Yes", "no": "No", "dont_know": "Don't know", "na": "Not applicable",
    "before_begin": "Before you begin",
    "agree": "I have read the information above and voluntarily agree to participate.",
    "area_type": "Area type", "area_not_recorded": "Prefer not to say",
    "rural": "Rural", "urban": "Urban", "tribal": "Tribal",
    "must_agree": "You must agree to participate before submitting answers. If you do not agree, choose "
                  "“I do not agree to participate” below.",
    "comment": "Additional comment (optional). Do not include your name, phone number or address.",
    "submit": "Submit response", "decline": "I do not agree to participate",
    "footer": "Participation is voluntary. Do not enter identifying information in comment fields.",
    "questions_n": "{n} questions",
    "remain": "Please answer all questions. {n} question(s) remain.",
    "consent_first": "Please read the consent statement and confirm that you agree before submitting.",
    "thanks": "Thank you",
    "declined_body": "You chose not to participate. No survey answers were collected.",
    "received": "Response received",
    "received_body": "Thank you for participating. Your anonymous response code is:",
    "keep_code": "Keep this code if the research team asks you about your submission.",
    "respondent_details": "Respondent details", "respondent_id": "Respondent ID", "date": "Date",
    "interviewer": "Interviewer / field worker", "consent": "Consent",
    "agree_short": "I agree to take part", "not_agree": "I do not agree",
    "signature": "Signature / thumb impression", "questions": "Questions", "answer": "Answer",
}

UI: dict[str, dict[str, str]] = {
    "en": _EN,
    "te": {
        "yes": "అవును", "no": "కాదు", "dont_know": "తెలియదు", "na": "వర్తించదు",
        "before_begin": "మొదలుపెట్టే ముందు",
        "agree": "పైన ఉన్న సమాచారాన్ని నేను చదివాను, ఇష్టపూర్వకంగా పాల్గొనడానికి అంగీకరిస్తున్నాను.",
        "area_type": "ప్రాంతం రకం", "area_not_recorded": "చెప్పడం ఇష్టం లేదు",
        "rural": "గ్రామీణ", "urban": "పట్టణ", "tribal": "గిరిజన",
        "must_agree": "సమాధానాలు పంపే ముందు మీరు పాల్గొనడానికి అంగీకరించాలి. అంగీకరించకపోతే, క్రింద "
                      "“నేను పాల్గొనడానికి అంగీకరించను” ఎంచుకోండి.",
        "comment": "అదనపు వ్యాఖ్య (ఐచ్ఛికం). మీ పేరు, ఫోన్ నంబర్ లేదా చిరునామా రాయవద్దు.",
        "submit": "సమాధానాలు పంపండి", "decline": "నేను పాల్గొనడానికి అంగీకరించను",
        "footer": "పాల్గొనడం మీ ఇష్టం. వ్యాఖ్యలలో మిమ్మల్ని గుర్తించే వివరాలు రాయవద్దు.",
        "questions_n": "{n} ప్రశ్నలు",
        "remain": "దయచేసి అన్ని ప్రశ్నలకు సమాధానం ఇవ్వండి. ఇంకా {n} ప్రశ్న(లు) మిగిలి ఉన్నాయి.",
        "consent_first": "పంపే ముందు దయచేసి సమ్మతి వివరాలు చదివి, మీరు అంగీకరిస్తున్నట్లు నిర్ధారించండి.",
        "thanks": "ధన్యవాదాలు",
        "declined_body": "మీరు పాల్గొనకూడదని ఎంచుకున్నారు. ఎలాంటి సమాధానాలు సేకరించలేదు.",
        "received": "మీ సమాధానాలు అందాయి",
        "received_body": "పాల్గొన్నందుకు ధన్యవాదాలు. మీ అనామక కోడ్:",
        "keep_code": "పరిశోధన బృందం అడిగితే చెప్పడానికి ఈ కోడ్‌ను దాచుకోండి.",
        "respondent_details": "పాల్గొనేవారి వివరాలు", "respondent_id": "పాల్గొనేవారి ID", "date": "తేదీ",
        "interviewer": "ఇంటర్వ్యూ చేసినవారు", "consent": "సమ్మతి",
        "agree_short": "నేను పాల్గొనడానికి అంగీకరిస్తున్నాను", "not_agree": "నేను అంగీకరించను",
        "signature": "సంతకం / వేలిముద్ర", "questions": "ప్రశ్నలు", "answer": "సమాధానం",
    },
    "hi": {
        "yes": "हाँ", "no": "नहीं", "dont_know": "पता नहीं", "na": "लागू नहीं",
        "before_begin": "शुरू करने से पहले",
        "agree": "मैंने ऊपर दी गई जानकारी पढ़ ली है और मैं अपनी इच्छा से भाग लेने के लिए सहमत हूँ।",
        "area_type": "क्षेत्र का प्रकार", "area_not_recorded": "बताना नहीं चाहते",
        "rural": "ग्रामीण", "urban": "शहरी", "tribal": "आदिवासी",
        "must_agree": "उत्तर भेजने से पहले आपको भाग लेने के लिए सहमति देनी होगी। अगर आप सहमत नहीं हैं, तो नीचे "
                      "“मैं भाग लेने के लिए सहमत नहीं हूँ” चुनें।",
        "comment": "अतिरिक्त टिप्पणी (वैकल्पिक)। अपना नाम, फ़ोन नंबर या पता न लिखें।",
        "submit": "उत्तर भेजें", "decline": "मैं भाग लेने के लिए सहमत नहीं हूँ",
        "footer": "भाग लेना आपकी इच्छा पर है। टिप्पणी में अपनी पहचान बताने वाली जानकारी न लिखें।",
        "questions_n": "{n} प्रश्न",
        "remain": "कृपया सभी प्रश्नों के उत्तर दें। अभी {n} प्रश्न बाकी हैं।",
        "consent_first": "भेजने से पहले कृपया सहमति की जानकारी पढ़ें और पुष्टि करें कि आप सहमत हैं।",
        "thanks": "धन्यवाद",
        "declined_body": "आपने भाग न लेने का निर्णय लिया। कोई उत्तर एकत्र नहीं किया गया।",
        "received": "आपके उत्तर मिल गए",
        "received_body": "भाग लेने के लिए धन्यवाद। आपका गुमनाम कोड है:",
        "keep_code": "अगर शोध दल पूछे तो बताने के लिए यह कोड संभालकर रखें।",
        "respondent_details": "उत्तरदाता का विवरण", "respondent_id": "उत्तरदाता ID", "date": "तारीख",
        "interviewer": "साक्षात्कारकर्ता", "consent": "सहमति",
        "agree_short": "मैं भाग लेने के लिए सहमत हूँ", "not_agree": "मैं सहमत नहीं हूँ",
        "signature": "हस्ताक्षर / अंगूठे का निशान", "questions": "प्रश्न", "answer": "उत्तर",
    },
    "kn": {
        "yes": "ಹೌದು", "no": "ಇಲ್ಲ", "dont_know": "ಗೊತ್ತಿಲ್ಲ", "na": "ಅನ್ವಯಿಸುವುದಿಲ್ಲ",
        "before_begin": "ಪ್ರಾರಂಭಿಸುವ ಮೊದಲು",
        "agree": "ಮೇಲಿನ ಮಾಹಿತಿಯನ್ನು ನಾನು ಓದಿದ್ದೇನೆ ಮತ್ತು ಸ್ವಇಚ್ಛೆಯಿಂದ ಭಾಗವಹಿಸಲು ಒಪ್ಪುತ್ತೇನೆ.",
        "area_type": "ಪ್ರದೇಶದ ಪ್ರಕಾರ", "area_not_recorded": "ಹೇಳಲು ಇಷ್ಟವಿಲ್ಲ",
        "rural": "ಗ್ರಾಮೀಣ", "urban": "ನಗರ", "tribal": "ಬುಡಕಟ್ಟು",
        "must_agree": "ಉತ್ತರಗಳನ್ನು ಕಳುಹಿಸುವ ಮೊದಲು ನೀವು ಭಾಗವಹಿಸಲು ಒಪ್ಪಬೇಕು. ಒಪ್ಪದಿದ್ದರೆ, ಕೆಳಗೆ "
                      "“ನಾನು ಭಾಗವಹಿಸಲು ಒಪ್ಪುವುದಿಲ್ಲ” ಆಯ್ಕೆಮಾಡಿ.",
        "comment": "ಹೆಚ್ಚುವರಿ ಅಭಿಪ್ರಾಯ (ಐಚ್ಛಿಕ). ನಿಮ್ಮ ಹೆಸರು, ಫೋನ್ ಸಂಖ್ಯೆ ಅಥವಾ ವಿಳಾಸ ಬರೆಯಬೇಡಿ.",
        "submit": "ಉತ್ತರಗಳನ್ನು ಕಳುಹಿಸಿ", "decline": "ನಾನು ಭಾಗವಹಿಸಲು ಒಪ್ಪುವುದಿಲ್ಲ",
        "footer": "ಭಾಗವಹಿಸುವುದು ನಿಮ್ಮ ಇಚ್ಛೆ. ಅಭಿಪ್ರಾಯದಲ್ಲಿ ನಿಮ್ಮನ್ನು ಗುರುತಿಸುವ ವಿವರಗಳನ್ನು ಬರೆಯಬೇಡಿ.",
        "questions_n": "{n} ಪ್ರಶ್ನೆಗಳು",
        "remain": "ದಯವಿಟ್ಟು ಎಲ್ಲಾ ಪ್ರಶ್ನೆಗಳಿಗೆ ಉತ್ತರಿಸಿ. ಇನ್ನೂ {n} ಪ್ರಶ್ನೆ(ಗಳು) ಬಾಕಿ ಇವೆ.",
        "consent_first": "ಕಳುಹಿಸುವ ಮೊದಲು ದಯವಿಟ್ಟು ಒಪ್ಪಿಗೆಯ ಮಾಹಿತಿಯನ್ನು ಓದಿ, ನೀವು ಒಪ್ಪುತ್ತೀರಿ ಎಂದು ಖಚಿತಪಡಿಸಿ.",
        "thanks": "ಧನ್ಯವಾದಗಳು",
        "declined_body": "ನೀವು ಭಾಗವಹಿಸದಿರಲು ಆಯ್ಕೆ ಮಾಡಿದ್ದೀರಿ. ಯಾವುದೇ ಉತ್ತರಗಳನ್ನು ಸಂಗ್ರಹಿಸಿಲ್ಲ.",
        "received": "ನಿಮ್ಮ ಉತ್ತರಗಳು ತಲುಪಿವೆ",
        "received_body": "ಭಾಗವಹಿಸಿದ್ದಕ್ಕೆ ಧನ್ಯವಾದಗಳು. ನಿಮ್ಮ ಅನಾಮಧೇಯ ಕೋಡ್:",
        "keep_code": "ಸಂಶೋಧನಾ ತಂಡ ಕೇಳಿದರೆ ತಿಳಿಸಲು ಈ ಕೋಡ್ ಇಟ್ಟುಕೊಳ್ಳಿ.",
        "respondent_details": "ಉತ್ತರದಾರರ ವಿವರಗಳು", "respondent_id": "ಉತ್ತರದಾರರ ID", "date": "ದಿನಾಂಕ",
        "interviewer": "ಸಂದರ್ಶಕರು", "consent": "ಒಪ್ಪಿಗೆ",
        "agree_short": "ನಾನು ಭಾಗವಹಿಸಲು ಒಪ್ಪುತ್ತೇನೆ", "not_agree": "ನಾನು ಒಪ್ಪುವುದಿಲ್ಲ",
        "signature": "ಸಹಿ / ಹೆಬ್ಬೆರಳಿನ ಗುರುತು", "questions": "ಪ್ರಶ್ನೆಗಳು", "answer": "ಉತ್ತರ",
    },
    "or": {
        "yes": "ହଁ", "no": "ନା", "dont_know": "ଜଣା ନାହିଁ", "na": "ପ୍ରଯୁଜ୍ୟ ନୁହେଁ",
        "before_begin": "ଆରମ୍ଭ କରିବା ପୂର୍ବରୁ",
        "agree": "ମୁଁ ଉପରୋକ୍ତ ସୂଚନା ପଢ଼ିଛି ଏବଂ ସ୍ୱେଚ୍ଛାରେ ଭାଗ ନେବାକୁ ରାଜି ଅଛି।",
        "area_type": "ଅଞ୍ଚଳର ପ୍ରକାର", "area_not_recorded": "କହିବାକୁ ଚାହେଁ ନାହିଁ",
        "rural": "ଗ୍ରାମାଞ୍ଚଳ", "urban": "ସହରାଞ୍ଚଳ", "tribal": "ଆଦିବାସୀ",
        "must_agree": "ଉତ୍ତର ପଠାଇବା ପୂର୍ବରୁ ଆପଣଙ୍କୁ ଭାଗ ନେବାକୁ ରାଜି ହେବାକୁ ପଡ଼ିବ। ରାଜି ନ ହେଲେ, ତଳେ "
                      "“ମୁଁ ଭାଗ ନେବାକୁ ରାଜି ନୁହେଁ” ବାଛନ୍ତୁ।",
        "comment": "ଅତିରିକ୍ତ ମନ୍ତବ୍ୟ (ଇଚ୍ଛାଧୀନ)। ଆପଣଙ୍କ ନାମ, ଫୋନ ନମ୍ବର କିମ୍ବା ଠିକଣା ଲେଖନ୍ତୁ ନାହିଁ।",
        "submit": "ଉତ୍ତର ପଠାନ୍ତୁ", "decline": "ମୁଁ ଭାଗ ନେବାକୁ ରାଜି ନୁହେଁ",
        "footer": "ଭାଗ ନେବା ସ୍ୱେଚ୍ଛାକୃତ। ମନ୍ତବ୍ୟରେ ଆପଣଙ୍କ ପରିଚୟ ପ୍ରକାଶ କରୁଥିବା ସୂଚନା ଲେଖନ୍ତୁ ନାହିଁ।",
        "questions_n": "{n}ଟି ପ୍ରଶ୍ନ",
        "remain": "ଦୟାକରି ସମସ୍ତ ପ୍ରଶ୍ନର ଉତ୍ତର ଦିଅନ୍ତୁ। ଆଉ {n}ଟି ପ୍ରଶ୍ନ ବାକି ଅଛି।",
        "consent_first": "ପଠାଇବା ପୂର୍ବରୁ ଦୟାକରି ସମ୍ମତି ସୂଚନା ପଢ଼ନ୍ତୁ ଏବଂ ଆପଣ ରାଜି ଅଛନ୍ତି ବୋଲି ନିଶ୍ଚିତ କରନ୍ତୁ।",
        "thanks": "ଧନ୍ୟବାଦ",
        "declined_body": "ଆପଣ ଭାଗ ନ ନେବାକୁ ବାଛିଛନ୍ତି। କୌଣସି ଉତ୍ତର ସଂଗ୍ରହ କରାଯାଇ ନାହିଁ।",
        "received": "ଆପଣଙ୍କ ଉତ୍ତର ମିଳିଛି",
        "received_body": "ଭାଗ ନେଇଥିବାରୁ ଧନ୍ୟବାଦ। ଆପଣଙ୍କ ଗୋପନୀୟ କୋଡ୍:",
        "keep_code": "ଗବେଷଣା ଦଳ ପଚାରିଲେ କହିବା ପାଇଁ ଏହି କୋଡ୍ ରଖନ୍ତୁ।",
        "respondent_details": "ଉତ୍ତରଦାତାଙ୍କ ବିବରଣୀ", "respondent_id": "ଉତ୍ତରଦାତା ID", "date": "ତାରିଖ",
        "interviewer": "ସାକ୍ଷାତକାରକାରୀ", "consent": "ସମ୍ମତି",
        "agree_short": "ମୁଁ ଭାଗ ନେବାକୁ ରାଜି", "not_agree": "ମୁଁ ରାଜି ନୁହେଁ",
        "signature": "ଦସ୍ତଖତ / ଆଙ୍ଗୁଠି ଚିହ୍ନ", "questions": "ପ୍ରଶ୍ନ", "answer": "ଉତ୍ତର",
    },
    "ta": {
        "yes": "ஆம்", "no": "இல்லை", "dont_know": "தெரியாது", "na": "பொருந்தாது",
        "before_begin": "தொடங்கும் முன்",
        "agree": "மேலே உள்ள தகவலைப் படித்தேன்; விருப்பத்துடன் பங்கேற்க ஒப்புக்கொள்கிறேன்.",
        "area_type": "பகுதி வகை", "area_not_recorded": "சொல்ல விரும்பவில்லை",
        "rural": "கிராமம்", "urban": "நகரம்", "tribal": "பழங்குடி",
        "must_agree": "பதில்களை அனுப்பும் முன் பங்கேற்க ஒப்புக்கொள்ள வேண்டும். ஒப்புக்கொள்ளவில்லை என்றால், கீழே "
                      "“நான் பங்கேற்க ஒப்புக்கொள்ளவில்லை” என்பதைத் தேர்ந்தெடுக்கவும்.",
        "comment": "கூடுதல் கருத்து (விருப்பம்). உங்கள் பெயர், தொலைபேசி எண் அல்லது முகவரியை எழுத வேண்டாம்.",
        "submit": "பதில்களை அனுப்பு", "decline": "நான் பங்கேற்க ஒப்புக்கொள்ளவில்லை",
        "footer": "பங்கேற்பது உங்கள் விருப்பம். கருத்தில் உங்களை அடையாளம் காட்டும் தகவலை எழுத வேண்டாம்.",
        "questions_n": "{n} கேள்விகள்",
        "remain": "எல்லா கேள்விகளுக்கும் பதில் அளிக்கவும். இன்னும் {n} கேள்வி(கள்) மீதமுள்ளன.",
        "consent_first": "அனுப்பும் முன் ஒப்புதல் தகவலைப் படித்து, நீங்கள் ஒப்புக்கொள்வதை உறுதிசெய்யவும்.",
        "thanks": "நன்றி",
        "declined_body": "நீங்கள் பங்கேற்க வேண்டாம் எனத் தேர்ந்தெடுத்தீர்கள். எந்தப் பதிலும் சேகரிக்கப்படவில்லை.",
        "received": "உங்கள் பதில்கள் கிடைத்தன",
        "received_body": "பங்கேற்றதற்கு நன்றி. உங்கள் அடையாளமற்ற குறியீடு:",
        "keep_code": "ஆய்வுக் குழு கேட்டால் சொல்ல இந்தக் குறியீட்டை வைத்திருங்கள்.",
        "respondent_details": "பதிலளிப்பவர் விவரங்கள்", "respondent_id": "பதிலளிப்பவர் ID", "date": "தேதி",
        "interviewer": "நேர்காணல் செய்பவர்", "consent": "ஒப்புதல்",
        "agree_short": "நான் பங்கேற்க ஒப்புக்கொள்கிறேன்", "not_agree": "நான் ஒப்புக்கொள்ளவில்லை",
        "signature": "கையொப்பம் / கைரேகை", "questions": "கேள்விகள்", "answer": "பதில்",
    },
    "bn": {
        "yes": "হ্যাঁ", "no": "না", "dont_know": "জানি না", "na": "প্রযোজ্য নয়",
        "before_begin": "শুরু করার আগে",
        "agree": "আমি উপরের তথ্য পড়েছি এবং স্বেচ্ছায় অংশ নিতে রাজি আছি।",
        "area_type": "এলাকার ধরন", "area_not_recorded": "বলতে চাই না",
        "rural": "গ্রামীণ", "urban": "শহুরে", "tribal": "আদিবাসী",
        "must_agree": "উত্তর পাঠানোর আগে আপনাকে অংশ নিতে রাজি হতে হবে। রাজি না হলে, নিচে "
                      "“আমি অংশ নিতে রাজি নই” বেছে নিন।",
        "comment": "অতিরিক্ত মন্তব্য (ঐচ্ছিক)। আপনার নাম, ফোন নম্বর বা ঠিকানা লিখবেন না।",
        "submit": "উত্তর পাঠান", "decline": "আমি অংশ নিতে রাজি নই",
        "footer": "অংশ নেওয়া স্বেচ্ছামূলক। মন্তব্যে আপনার পরিচয় প্রকাশ করে এমন তথ্য লিখবেন না।",
        "questions_n": "{n}টি প্রশ্ন",
        "remain": "অনুগ্রহ করে সব প্রশ্নের উত্তর দিন। আরও {n}টি প্রশ্ন বাকি আছে।",
        "consent_first": "পাঠানোর আগে অনুগ্রহ করে সম্মতির তথ্য পড়ুন এবং নিশ্চিত করুন যে আপনি রাজি।",
        "thanks": "ধন্যবাদ",
        "declined_body": "আপনি অংশ না নেওয়া বেছে নিয়েছেন। কোনো উত্তর সংগ্রহ করা হয়নি।",
        "received": "আপনার উত্তর পাওয়া গেছে",
        "received_body": "অংশ নেওয়ার জন্য ধন্যবাদ। আপনার বেনামি কোড:",
        "keep_code": "গবেষণা দল জিজ্ঞেস করলে জানানোর জন্য এই কোডটি রেখে দিন।",
        "respondent_details": "উত্তরদাতার বিবরণ", "respondent_id": "উত্তরদাতার ID", "date": "তারিখ",
        "interviewer": "সাক্ষাৎকারগ্রহণকারী", "consent": "সম্মতি",
        "agree_short": "আমি অংশ নিতে রাজি", "not_agree": "আমি রাজি নই",
        "signature": "স্বাক্ষর / আঙুলের ছাপ", "questions": "প্রশ্ন", "answer": "উত্তর",
    },
    "ne": {
        "yes": "हो", "no": "होइन", "dont_know": "थाहा छैन", "na": "लागू हुँदैन",
        "before_begin": "सुरु गर्नुअघि",
        "agree": "मैले माथिको जानकारी पढेँ र स्वेच्छाले भाग लिन सहमत छु।",
        "area_type": "क्षेत्रको प्रकार", "area_not_recorded": "भन्न चाहन्नँ",
        "rural": "ग्रामीण", "urban": "सहरी", "tribal": "आदिवासी",
        "must_agree": "उत्तर पठाउनुअघि तपाईं भाग लिन सहमत हुनुपर्छ। सहमत हुनुहुन्न भने, तल "
                      "“म भाग लिन सहमत छैन” छान्नुहोस्।",
        "comment": "थप टिप्पणी (ऐच्छिक)। आफ्नो नाम, फोन नम्बर वा ठेगाना नलेख्नुहोस्।",
        "submit": "उत्तर पठाउनुहोस्", "decline": "म भाग लिन सहमत छैन",
        "footer": "भाग लिनु स्वैच्छिक हो। टिप्पणीमा आफ्नो पहिचान खुल्ने जानकारी नलेख्नुहोस्।",
        "questions_n": "{n} प्रश्न",
        "remain": "कृपया सबै प्रश्नको उत्तर दिनुहोस्। अझै {n} प्रश्न बाँकी छन्।",
        "consent_first": "पठाउनुअघि कृपया सहमतिको जानकारी पढ्नुहोस् र सहमत भएको पुष्टि गर्नुहोस्।",
        "thanks": "धन्यवाद",
        "declined_body": "तपाईंले भाग नलिने छान्नुभयो। कुनै उत्तर सङ्कलन गरिएन।",
        "received": "तपाईंको उत्तर प्राप्त भयो",
        "received_body": "भाग लिनुभएकोमा धन्यवाद। तपाईंको गोप्य कोड:",
        "keep_code": "अनुसन्धान टोलीले सोधेमा बताउन यो कोड राख्नुहोस्।",
        "respondent_details": "उत्तरदाताको विवरण", "respondent_id": "उत्तरदाता ID", "date": "मिति",
        "interviewer": "अन्तर्वार्ताकार", "consent": "सहमति",
        "agree_short": "म भाग लिन सहमत छु", "not_agree": "म सहमत छैन",
        "signature": "हस्ताक्षर / औँठाछाप", "questions": "प्रश्नहरू", "answer": "उत्तर",
    },
}


def ui(code: str) -> dict[str, str]:
    """The respondent-screen words for a language; any missing word falls back to English."""
    return {**_EN, **UI.get(code, {})}
