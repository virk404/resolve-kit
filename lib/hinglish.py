"""Hinglish / Punjabi romanization with a natural-spelling word + loanword map.

Whisper transcribes Hindi speech in Devanagari (and Punjabi in Gurmukhi).  A
character-level transliterator turns that into something readable, but it gets
common words wrong ("kyaa", "kitanaa", "hain") and especially English loanwords
that Whisper writes phonetically in Devanagari ("ईज़ी" -> "ijee", "कलर्स" ->
"kalars", "कस्टमाइज़ेशन" -> "kastamaaijeshan").

This module fixes both:
  * ``WORDS``      - everyday Hindi words mapped to their natural Roman spelling
                     (what people actually type in chats / captions).
  * ``LOANWORDS``  - English words that Hindi speakers say in English, mapped back
                     to their English spelling (video, easy, colors, customize...).
  * a fallback transliterator with word-final schwa deletion for anything not in
    the maps, so unknown words still come out close to spoken Hinglish.

Everything is local, stdlib-only and deterministic.  Call ``romanize(text, mode)``
or ``ensure_latin(text, mode)``; ``transcribe.ensure_latin`` delegates here.
"""

from __future__ import annotations

import re
import unicodedata
from typing import Dict, Optional

# --------------------------------------------------------------------------
# Script tables
# --------------------------------------------------------------------------

_INDIC_RE = re.compile(r"[\u0900-\u097F\u0A00-\u0A7F]")
_DEV_RUN = re.compile(r"[\u0900-\u097F]+")
_GUR_RUN = re.compile(r"[\u0A00-\u0A7F]+")

_DEV_CONS = {
    "क": "k", "ख": "kh", "ग": "g", "घ": "gh", "ङ": "ng",
    "च": "ch", "छ": "chh", "ज": "j", "झ": "jh", "ञ": "ny",
    "ट": "t", "ठ": "th", "ड": "d", "ढ": "dh", "ण": "n",
    "त": "t", "थ": "th", "द": "d", "ध": "dh", "न": "n",
    "प": "p", "फ": "ph", "ब": "b", "भ": "bh", "म": "m",
    "य": "y", "र": "r", "ल": "l", "व": "v",
    "श": "sh", "ष": "sh", "स": "s", "ह": "h",
    "क़": "q", "ख़": "kh", "ग़": "g", "ज़": "z", "ड़": "r", "ढ़": "rh", "फ़": "f", "य़": "y",
    "क्ष": "ksh", "ज्ञ": "gy", "त्र": "tr", "श्र": "shr",
}
_DEV_VOWELS = {
    "अ": "a", "आ": "aa", "इ": "i", "ई": "ee", "उ": "u", "ऊ": "oo",
    "ऋ": "ri", "ए": "e", "ऐ": "ai", "ओ": "o", "औ": "au", "ऑ": "o", "ऎ": "e",
}
_DEV_MATRAS = {
    "ा": "aa", "ि": "i", "ी": "ee", "ु": "u", "ू": "oo", "ृ": "ri",
    "े": "e", "ै": "ai", "ो": "o", "ौ": "au", "ॉ": "o", "ॊ": "o", "ॅ": "e",
}
_DEV_SIGNS = {"ं": "n", "ँ": "n", "ः": "h", "्": "", "़": "", "ऽ": "a", "।": ".", "॥": "."}
_DEV_DIGITS = {"०": "0", "१": "1", "२": "2", "३": "3", "४": "4", "५": "5", "६": "6", "७": "7", "८": "8", "९": "9"}

_GUR_CONS = {
    "ਕ": "k", "ਖ": "kh", "ਗ": "g", "ਘ": "gh", "ਙ": "ng",
    "ਚ": "ch", "ਛ": "chh", "ਜ": "j", "ਝ": "jh", "ਞ": "ny",
    "ਟ": "t", "ਠ": "th", "ਡ": "d", "ਢ": "dh", "ਣ": "nn",
    "ਤ": "t", "ਥ": "th", "ਦ": "d", "ਧ": "dh", "ਨ": "n",
    "ਪ": "p", "ਫ": "ph", "ਬ": "b", "ਭ": "bh", "ਮ": "m",
    "ਯ": "y", "ਰ": "r", "ਲ": "l", "ਵ": "v", "ਸ": "s", "ਹ": "h",
    "ਸ਼": "sh", "ਜ਼": "z", "ਫ਼": "f", "ਜ਼": "z", "ਫ਼": "f", "ਲ਼": "l",
}
_GUR_VOWELS = {
    "ਅ": "a", "ਆ": "aa", "ਇ": "i", "ਈ": "ee", "ਉ": "u", "ਊ": "oo",
    "ਏ": "e", "ਐ": "ai", "ਓ": "o", "ਔ": "au", "ੳ": "a", "ਅਂ": "an",
}
_GUR_MATRAS = {
    "ਾ": "aa", "ਿ": "i", "ੀ": "ee", "ੁ": "u", "ੂ": "oo",
    "ੇ": "e", "ੈ": "ai", "ੋ": "o", "ੌ": "au",
}
_GUR_SIGNS = {"ੰ": "n", "ਂ": "n", "ਃ": "h", "੍": "", "ੱ": "", "਼": ""}

_VIRAMA = "\u094D"
_GUR_VIRAMA = "\u0A4D"


# --------------------------------------------------------------------------
# Word + loanword maps (keys are NFC-normalised Devanagari)
# --------------------------------------------------------------------------

def _nfc(text: str) -> str:
    return unicodedata.normalize("NFC", str(text or "")).replace("\u200c", "").replace("\u200d", "")


# Natural Roman spellings for high-frequency Hindi words.
_DEV_WORDS_RAW: Dict[str, str] = {
    # pronouns / particles
    "मैं": "main", "मैंने": "maine", "मुझे": "mujhe", "मुझको": "mujhko", "मेरा": "mera", "मेरी": "meri",
    "मेरे": "mere", "हम": "hum", "हमें": "humein", "हमारा": "hamara", "हमारी": "hamari", "हमारे": "hamare",
    "आप": "aap", "आपका": "aapka", "आपकी": "aapki", "आपके": "aapke", "आपको": "aapko", "आपसे": "aapse",
    "तुम": "tum", "तुम्हें": "tumhein", "तुम्हारा": "tumhara", "तुम्हारी": "tumhari", "तुम्हारे": "tumhare",
    "तू": "tu", "तेरा": "tera", "तेरी": "teri", "तेरे": "tere", "वो": "vo", "वह": "vo", "उस": "us",
    "उसे": "use", "उसका": "uska", "उसकी": "uski", "उसके": "uske", "उन": "un", "उन्हें": "unhein",
    "उनका": "unka", "उनकी": "unki", "उनके": "unke", "ये": "ye", "यह": "yeh", "इस": "is", "इसे": "ise",
    "इसका": "iska", "इसकी": "iski", "इसके": "iske", "इन": "in", "इन्हें": "inhein", "इनका": "inka",
    "जो": "jo", "जिस": "jis", "जिसे": "jise", "जिसका": "jiska", "जिन": "jin", "जिन्होंने": "jinhone",
    "कौन": "kaun", "क्या": "kya", "क्यों": "kyon", "कैसे": "kaise", "कैसा": "kaisa", "कैसी": "kaisi",
    "कहाँ": "kahan", "कहां": "kahan", "कब": "kab", "कितना": "kitna", "कितनी": "kitni", "कितने": "kitne",
    "इतना": "itna", "इतनी": "itni", "इतने": "itne", "जितना": "jitna", "जितनी": "jitni", "सब": "sab",
    "सबका": "sabka", "सबकी": "sabki", "सबके": "sabke", "सभी": "sabhi", "कोई": "koi", "कुछ": "kuch",
    "कुछ भी": "kuch bhi", "किसी": "kisi", "अपना": "apna", "अपनी": "apni", "अपने": "apne", "खुद": "khud",
    # be-verbs / helpers
    "है": "hai", "हैं": "hain", "हूँ": "hoon", "हूं": "hoon", "हो": "ho", "होता": "hota", "होती": "hoti",
    "होते": "hote", "होगा": "hoga", "होगी": "hogi", "होंगे": "honge", "था": "tha", "थी": "thi", "थे": "the",
    "हुआ": "hua", "हुई": "hui", "हुए": "hue", "रहा": "raha", "रही": "rahi", "रहे": "rahe", "रहें": "rahein",
    "गया": "gaya", "गई": "gayi", "गए": "gaye", "कर": "kar", "करना": "karna", "करनी": "karni",
    "करने": "karne", "करता": "karta", "करती": "karti", "करते": "karte", "करूँ": "karoon", "करूंगा": "karoonga",
    "करें": "karein", "करेंगे": "karenge", "किया": "kiya", "किए": "kiye", "कराया": "karaya",
    "देना": "dena", "दे": "de", "दो": "do", "दिया": "diya", "दिए": "diye", "देता": "deta", "देती": "deti",
    "देते": "dete", "ले": "le", "लेना": "lena", "लिया": "liya", "लिए": "liye", "लेता": "leta", "लेती": "leti",
    "लेते": "lete", "जाना": "jaana", "जा": "ja", "जाता": "jata", "जाती": "jati", "जाते": "jate",
    "आना": "aana", "आ": "aa", "आता": "aata", "आती": "aati", "आते": "aate", "आया": "aaya", "आई": "aayi",
    "आए": "aaye", "बनाना": "banana", "बना": "bana", "बनाया": "banaya", "बनता": "banta", "बनती": "banti",
    "बनते": "bante", "बोलना": "bolna", "बोला": "bola", "बोली": "boli", "बोले": "bole", "कहना": "kehna",
    "कहा": "kaha", "कही": "kahi", "कहे": "kahe", "कहते": "kehte", "सकता": "sakta", "सकती": "sakti",
    "सकते": "sakte", "सकें": "sakein", "पड़ेगा": "padega", "पड़ती": "padti", "चाहिए": "chahiye",
    "चाहता": "chahta", "चाहती": "chahti", "चाहते": "chahte", "पसंद": "pasand", "जरूरत": "zaroorat",
    # family / people / address
    "भाई": "bhai", "भाइयों": "bhaiyon", "दोस्त": "dost", "दोस्तों": "doston", "दोस्ती": "dosti",
    "लोग": "log", "लोगों": "logon", "बंदा": "banda", "बंदे": "bande", "आदमी": "aadmi", "औरत": "aurat",
    "लड़का": "ladka", "लड़की": "ladki", "लड़के": "ladke", "बच्चा": "baccha", "बच्चे": "bacche",
    "बच्चों": "bacchon", "भैया": "bhaiya", "दीदी": "didi", "अंकल": "uncle", "आंटी": "aunty",
    "जी": "ji", "सर": "sir", "मैडम": "madam", "यार": "yaar", "यारों": "yaaron", "दोस्तो": "dosto",
    "पापा": "papa", "मम्मी": "mummy", "माँ": "maa", "मां": "maa", "परिवार": "parivaar",
    # question / discourse words
    "और": "aur", "या": "ya", "लेकिन": "lekin", "मगर": "magar", "पर": "par", "परंतु": "parantu",
    "क्योंकि": "kyunki", "इसलिए": "isliye", "इसीलिए": "isiliye", "तो": "to", "तोह": "toh", "भी": "bhi",
    "ही": "hi", "तक": "tak", "से": "se", "में": "mein", "मैं": "main", "का": "ka", "की": "ki", "के": "ke",
    "को": "ko", "ने": "ne", "न": "na", "ना": "na", "नहीं": "nahi", "नही": "nahi", "मत": "mat", "बिल्कुल": "bilkul",
    "हाँ": "haan", "हां": "haan", "जी हाँ": "ji haan", "अरे": "are", "अर्रे": "arre", "अच्छा": "accha",
    "अच्छे": "acche", "अच्छी": "acchi", "ठीक": "theek", "थीक": "theek", "हम्म": "hmm", "हूँ ना": "hoon na",
    "बस": "bas", "फिर": "phir", "फ़िर": "phir", "अभी": "abhi", "अभी भी": "abhi bhi", "अब": "ab",
    "जब": "jab", "तब": "tab", "यहाँ": "yahan", "यहां": "yahan", "वहाँ": "wahan", "वहां": "wahan",
    "यहाँ तक": "yahan tak", "इधर": "idhar", "उधर": "udhar", "जैसे": "jaise", "वैसे": "vaise",
    "जैसा": "jaisa", "वैसा": "vaisa", "जैसी": "jaisi", "वैसी": "vaisi", "सिर्फ": "sirf", "सिर्फ़": "sirf",
    "सच में": "sach mein", "सच": "sach", "झूठ": "jhooth", "पक्का": "pakka", "शायद": "shayad",
    "ज़रूर": "zaroor", "जरूर": "zaroor", "बहुत": "bahut", "बहोत": "bahut", "थोड़ा": "thoda", "थोड़ी": "thodi",
    "थोड़े": "thode", "ज्यादा": "zyada", "ज़्यादा": "zyada", "कम": "kam", "जल्दी": "jaldi", "धीरे": "dheere",
    "फास्ट": "fast", "स्लो": "slow", "पूरा": "poora", "पूरी": "poori", "पूरे": "poore", "आधा": "adha",
    "आधी": "adhi", "अलग": "alag", "साफ": "saaf", "गंदा": "ganda", "नया": "naya", "नई": "nayi",
    "नए": "naye", "पुराना": "purana", "पुरानी": "purani", "पुराने": "purane", "बड़ा": "bada", "बड़ी": "badi",
    "बड़े": "bade", "छोटा": "chhota", "छोटी": "chhoti", "छोटे": "chhote", "लंबा": "lamba", "छोटू": "chhotu",
    # time
    "आज": "aaj", "कल": "kal", "परसों": "parson", "अभी": "abhi", "अभी-अभी": "abhi-abhi", "बाद": "baad",
    "पहले": "pehle", "पहला": "pehla", "पहली": "pehli", "पहले ही": "pehle hi", "आखिर": "akhir",
    "आखिरी": "aakhri", "आखिर में": "akhir mein", "शुरू": "shuru", "शुरुआत": "shuruaat", "अंत": "ant",
    "दिन": "din", "दिनों": "dinon", "रात": "raat", "सुबह": "subah", "शाम": "shaam", "दोपहर": "dopahar",
    "हफ्ता": "hafta", "हफ्ते": "haftе", "महीना": "mahina", "महीने": "mahine", "साल": "saal", "सालों": "saalon",
    "समय": "samay", "वक्त": "waqt", "घंटा": "ghanta", "घंटे": "ghante", "मिनट": "minute", "मिनटों": "minuton",
    "सेकंड": "second", "सेकंड्स": "seconds", "सेकण्ड": "second", "आजकल": "aajkal", "रोज़": "roz", "रोज": "roz",
    # common verbs
    "देखो": "dekho", "देखना": "dekhna", "देखा": "dekha", "देखी": "dekhi", "देखे": "dekhe", "देखते": "dekhte",
    "देखता": "dekhta", "देखती": "dekhti", "दिखता": "dikhta", "दिखती": "dikhti", "दिखे": "dikhe",
    "सुनो": "suno", "सुनना": "sunna", "सुना": "suna", "सुनी": "suni", "सुनते": "sunte", "सुनता": "sunta",
    "समझो": "samjho", "समझना": "samajhna", "समझा": "samajha", "समझी": "samajhi", "समझे": "samajhe",
    "समझते": "samajhte", "समझता": "samajhta", "समझती": "samajhti", "सोचो": "socho", "सोचना": "sochna",
    "सोचा": "socha", "सोचते": "sochte", "जानते": "jaante", "जानता": "jaanta", "जानती": "jaanti",
    "जानो": "jaano", "पता": "pata", "मालूम": "maloom", "लगता": "lagta", "लगती": "lagti", "लगते": "lagte",
    "लगा": "laga", "लगी": "lagi", "लगे": "lage", "मिला": "mila", "मिली": "mili", "मिले": "mile",
    "मिलता": "milta", "मिलती": "milti", "मिलते": "milte", "चलो": "chalo", "चलना": "chalna", "चला": "chala",
    "रखो": "rakho", "रखना": "rakhna", "रखा": "rakha", "रखी": "rakhi", "रखे": "rakhe", "रखते": "rakhte",
    "बताओ": "batao", "बताना": "batana", "बताया": "bataya", "बताते": "batate", "बता": "bata", "पूछो": "poochho",
    "पूछा": "poochha", "खोलो": "kholo", "खोलना": "kholna", "खोला": "khola", "बंद": "band", "चालू": "chaalu",
    "डालो": "daalo", "डालना": "daalna", "डाला": "daala", "निकालो": "nikaalo", "निकालना": "nikalna",
    "निकाला": "nikala", "जोड़ो": "jodo", "जोड़ना": "jodna", "जोड़ा": "joda", "काटो": "kaato", "काटना": "kaatna",
    "काटा": "kaata", "लगाओ": "lagao", "लगाना": "lagana", "लगाया": "lagaya", "बनाओ": "banao",
    "बनाना": "banana", "बनाया": "banaya", "चुनो": "chuno", "चुनना": "chunna", "चुना": "chuna",
    "इस्तेमाल": "istemal", "यूज़": "use", "यूज": "use", "ट्राय": "try", "चेक": "check", "क्लिक": "click",
    "दबाओ": "dabao", "दबाना": "dabana", "दबा": "daba", "खींचो": "kheencho", "खींचना": "kheenchna",
    "छोड़ो": "chhodo", "छोड़ना": "chhodna", "छोड़ा": "chhoda", "रुको": "ruko", "रुकना": "rukna",
    "चलाओ": "chalao", "चलाना": "chalana", "चलाया": "chalaya", "देख लो": "dekh lo", "ले लो": "le lo",
    "कर लो": "kar lo", "कर दो": "kar do", "बता दो": "bata do", "छोड़ दो": "chhod do", "रहने दो": "rehne do",
    # nouns: everyday + content creation
    "बात": "baat", "बातें": "baatein", "बातों": "baaton", "काम": "kaam", "कामों": "kaamon", "चीज़": "cheez",
    "चीज": "cheez", "चीजें": "cheezein", "चीज़ें": "cheezein", "घर": "ghar", "घरों": "gharon", "जगह": "jagah",
    "जगहों": "jagahon", "रास्ता": "rasta", "रास्ते": "raste", "दिल": "dil", "दिमाग": "dimaag",
    "आँख": "aankh", "आंख": "aankh", "आँखें": "aankhein", "हाथ": "haath", "हाथों": "haathon", "पैर": "pair",
    "पैसे": "paise", "पैसा": "paisa", "पैसों": "paison", "कीमत": "keemat", "फ्री": "free", "मुफ्त": "muft",
    "मुफ़्त": "muft", "सस्ता": "sasta", "महंगा": "mehenga", "बिजनेस": "business", "मार्केट": "market",
    "दुकान": "dukaan", "गाड़ी": "gaadi", "गाड़ियाँ": "gaadiyan", "बाइक": "bike", "सड़क": "sadak",
    "शहर": "shehar", "गाँव": "gaon", "गांव": "gaon", "देश": "desh", "दुनिया": "duniya", "लाइफ": "life",
    "जिंदगी": "zindagi", "ज़िंदगी": "zindagi", "मन": "mann", "बातचीत": "baatcheet", "बहस": "behas",
    "मज़ा": "maza", "मजा": "maza", "मज़े": "maze", "मजे": "maze", "खुशी": "khushi", "दुख": "dukh",
    "प्यार": "pyaar", "नफरत": "nafrat", "उम्मीद": "ummeed", "भरोसा": "bharosa", "टेंशन": "tension",
    "प्रॉब्लम": "problem", "समस्या": "samasya", "सवाल": "sawaal", "जवाब": "jawaab", "जवाबों": "jawaabon",
    "बात": "baat", "कहानी": "kahani", "कहानियाँ": "kahaniyan", "सच्चाई": "sachchai", "झूठ": "jhooth",
    # Hindi grammar-ish words that show up everywhere
    "वाला": "wala", "वाली": "wali", "वाले": "wale", "वालों": "walon", "साथ": "saath", "साथ में": "saath mein",
    "बिना": "bina", "बगैर": "bagair", "लिए": "liye", "लिये": "liye", "तरफ": "taraf", "तरफ़": "taraf",
    "तरफ से": "taraf se", "जरिए": "zariye", "ज़रिए": "zariye", "द्वारा": "dwara", "अंदर": "andar",
    "बाहर": "bahar", "ऊपर": "upar", "नीचे": "neeche", "आगे": "aage", "पीछे": "peeche", "बीच": "beech",
    "बीच में": "beech mein", "पास": "paas", "दूर": "door", "सामने": "saamne", "पीछे की तरफ": "peeche ki taraf",
    "ज्यादातर": "zyadatar", "जरूरी": "zaroori", "ज़रूरी": "zaroori", "मुमकिन": "mumkin", "आसान": "asaan",
    "मुश्किल": "mushkil", "खास": "khaas", "ख़ास": "khaas", "आम": "aam", "पक्का": "pakka", "असली": "asli",
    "फर्क": "farq", "फ़र्क": "farq", "ध्यान": "dhyaan", "कोशिश": "koshish", "मेहनत": "mehnat", "मज़ेदार": "mazedaar",
    "मजेदार": "mazedaar", "इंट्रेस्टिंग": "interesting", "इंटरेस्टिंग": "interesting",
    # numbers
    "एक": "ek", "दो": "do", "तीन": "teen", "चार": "chaar", "पाँच": "paanch", "पांच": "paanch",
    "छह": "chhah", "छः": "chhah", "सात": "saat", "आठ": "aath", "नौ": "nau", "दस": "das",
    "बीस": "bees", "तीस": "tees", "चालीस": "chalees", "पचास": "pachaas", "सौ": "sau", "हज़ार": "hazaar",
    "हजार": "hazaar", "लाख": "lakh", "करोड़": "crore", "करोड": "crore", "पहले": "pehle", "दूसरा": "doosra",
    "दूसरी": "doosri", "दूसरे": "doosre", "तीसरा": "teesra", "तीसरी": "teesri", "तीसरे": "teesre",
    # Hindi words Whisper often writes for English tech vocabulary
    "कंप्यूटर": "computer", "फोन": "phone", "मोबाइल": "mobile", "लैपटॉप": "laptop", "टैबलेट": "tablet",
}
# clean a couple of accidental homoglyph/duplicate spellings above
_DEV_WORDS_RAW["हफ्ते"] = "hafte"

# English loanwords Whisper writes phonetically in Devanagari -> proper English.
_LOANWORDS_RAW: Dict[str, str] = {
    # content / social
    "वीडियो": "video", "विडियो": "video", "वीडियोस": "videos", "विडीओ": "video", "वीडियोज": "videos",
    "ऑडियो": "audio", "ऑडिओ": "audio", "म्यूजिक": "music", "म्युजिक": "music", "गाना": "gaana",
    "कंटेंट": "content", "कन्टेंट": "content", "कंटेन्ट": "content", "क्रिएटर": "creator",
    "क्रिएटर्स": "creators", "क्रियेटर": "creator", "चैनल": "channel", "चैनल्स": "channels",
    "सब्सक्राइब": "subscribe", "सब्सक्राइबर": "subscriber", "सब्सक्राइबर्स": "subscribers",
    "कमेंट": "comment", "कमेंट्स": "comments", "कमेन्ट": "comment", "लाइक": "like", "लाइक्स": "likes",
    "शेयर": "share", "फॉलो": "follow", "फालो": "follow", "फॉलोअर्स": "followers", "इंस्टाग्राम": "Instagram",
    "इंस्टाग्राम": "Instagram", "इंस्टग्राम": "Instagram", "यूट्यूब": "YouTube", "यूट्यूब": "YouTube",
    "यूट्यूबर": "YouTuber", "रिल्स": "reels", "रील्स": "reels", "रील": "reel", "शॉर्ट्स": "shorts",
    "शॉर्ट": "short", "शोर्ट्स": "shorts", "स्टोरी": "story", "स्टोरीज": "stories", "स्टोरीज़": "stories",
    "पोस्ट": "post", "पोस्ट्स": "posts", "पोस्टिंग": "posting", "अपलोड": "upload", "अपलोडिंग": "uploading",
    "डाउनलोड": "download", "डाउनलोडिंग": "downloading", "स्ट्रीम": "stream", "स्ट्रीमिंग": "streaming",
    "लाइव": "live", "लाइव्स": "lives", "ट्रेंड": "trend", "ट्रेंडिंग": "trending", "वायरल": "viral",
    "ऑडियंस": "audience", "ऑडिएंस": "audience", "फैन्स": "fans", "फैंस": "fans", "फैन": "fan",
    "कम्युनिटी": "community", "कम्युनिटी": "community", "ब्रांड": "brand", "ब्रांडिंग": "branding",
    "मार्केटिंग": "marketing", "मोनेटाइजेशन": "monetization", "मॉनिटाइजेशन": "monetization",
    "स्पॉन्सर": "sponsor", "स्पॉन्सरशिप": "sponsorship", "स्पॉन्सर्ड": "sponsored", "ऐड": "add",
    "ऐड्स": "ads", "व्यूज": "views", "व्यू": "views", "रिव्यू": "review", "रिव्यूज": "reviews",
    "कंपटीशन": "competition", "इम्प्रेशन": "impressions", "इम्प्रेशंस": "impressions",
    # editing / production
    "एडिट": "edit", "एडिटिंग": "editing", "एडिटर": "editor", "एडिटर्स": "editors", "एडिटिंग": "editing",
    "एडिटिंग": "editing", "कट": "cut", "कटिंग": "cutting", "कट्स": "cuts", "ट्रिम": "trim",
    "क्लिप": "clip", "क्लिप्स": "clips", "क्लिपिंग": "clipping", "शॉट": "shot", "शॉट्स": "shots",
    "सीन": "scene", "सीन्स": "scenes", "फुटेज": "footage", "रिकॉर्डिंग": "recording", "रिकॉर्ड": "record",
    "कैमरा": "camera", "कैमराज": "cameras", "कैमरे": "camera", "लेंस": "lens", "लाइट": "light",
    "लाइटिंग": "lighting", "लाइट्स": "lights", "साउंड": "sound", "साउंड्स": "sounds", "वॉइस": "voice",
    "वॉइसओवर": "voiceover", "वॉयसओवर": "voiceover", "वॉयस": "voice", "म्यूजिक": "music",
    "बैकग्राउंड": "background", "बैकग्राउंड्स": "backgrounds", "बैकग्राउण्ड": "background",
    "ट्रांज़िशन": "transition", "ट्रांजिशन": "transition", "ट्रांज़िशन्स": "transitions",
    "इफेक्ट": "effect", "इफेक्ट्स": "effects", "इफ़ेक्ट": "effect", "एनिमेशन": "animation",
    "एनिमेटेड": "animated", "कीफ्रेम": "keyframe", "कीफ्रेम्स": "keyframes", "टाइमलाइन": "timeline",
    "टाइमलाइन्स": "timelines", "ट्रैक": "track", "ट्रैक्स": "tracks", "ट्रैकिंग": "tracking",
    "लेयर": "layer", "लेयर्स": "layers", "मास्क": "mask", "मास्किंग": "masking", "रोटो": "roto",
    "रोटोस्कोप": "rotoscope", "रेंडर": "render", "रेंडरिंग": "rendering", "रेंडरिंग": "rendering",
    "एक्सपोर्ट": "export", "एक्सपोर्टिंग": "exporting", "इम्पोर्ट": "import", "प्रीव्यू": "preview",
    "प्रीव्यूज": "previews", "प्रीव्यू": "preview", "टेम्पलेट": "template", "टेम्पलेट्स": "templates",
    "प्रीसेट": "preset", "प्रीसेट्स": "presets", "फिल्टर": "filter", "फिल्टर्स": "filters",
    "टेक्स्ट": "text", "टाइटल": "title", "टाइटल्स": "titles", "कैप्शन": "caption", "कैप्शन्स": "captions",
    "सब्टाइटल": "subtitle", "सबटाइटल": "subtitle", "सब्टाइटल्स": "subtitles", "फॉन्ट": "font",
    "फॉन्ट्स": "fonts", "कलर": "color", "कलर्स": "colors", "कलरिंग": "coloring", "कलरफुल": "colorful",
    "लुक": "look", "लुक्स": "looks", "फ्रेम": "frame", "फ्रेम्स": "frames", "रेट": "rate",
    "फ्रेमरेट": "framerate", "रिज़ॉल्यूशन": "resolution", "रिजॉल्यूशन": "resolution", "क्वालिटी": "quality",
    "क्वालिटी": "quality", "फॉर्मेट": "format", "फॉर्मेट्स": "formats", "कोडेक": "codec",
    "एस्पेक्ट": "aspect", "रेसियो": "ratio", "रेटियो": "ratio", "स्केल": "scale", "साइज़": "size",
    "साइज": "size", "चैप्टर": "chapter", "चैप्टर्स": "chapters", "बीट": "beat", "बीट्स": "beats",
    "स्पीड": "speed", "रैंप": "ramp", "रैम्प": "ramp", "स्लोमो": "slowmo", "स्लो मो": "slow mo",
    # tech / software
    "कंप्यूटर": "computer", "कम्प्यूटर": "computer", "लैपटॉप": "laptop", "लैपटॉप्स": "laptops",
    "फोन": "phone", "फ़ोन": "phone", "फोन्स": "phones", "मोबाइल": "mobile", "आईफोन": "iPhone",
    "एंड्रॉइड": "Android", "एंड्राइड": "Android", "विंडोज": "Windows", "विंडोज़": "Windows",
    "मैक": "Mac", "इंटरनेट": "internet", "इन्टरनेट": "internet", "इंटरनेट": "internet",
    "वाईफाई": "Wi-Fi", "वाई-फाई": "Wi-Fi", "ब्राउज़र": "browser", "ब्राउजर": "browser",
    "वेबसाइट": "website", "वेबसाइट्स": "websites", "लिंक": "link", "लिंक्स": "links",
    "ईमेल": "email", "जीमेल": "Gmail", "गूगल": "Google", "गूगल": "Google", "गूगल ड्राइव": "Google Drive",
    "ऐप": "app", "ऐप्स": "apps", "एप्लीकेशन": "application", "एप्लिकेशन": "application",
    "सॉफ्टवेयर": "software", "सॉफ़्टवेयर": "software", "हार्डवेयर": "hardware", "फाइल": "file",
    "फ़ाइल": "file", "फाइल्स": "files", "फाइलों": "files", "फोल्डर": "folder", "फ़ोल्डर": "folder",
    "डेस्कटॉप": "desktop", "स्क्रीन": "screen", "स्क्रीनशॉट": "screenshot", "स्क्रीनशॉट्स": "screenshots",
    "बटन": "button", "बटन्स": "buttons", "ऑप्शन": "option", "ऑप्शन्स": "options", "ऑप्शंस": "options",
    "सेटिंग": "setting", "सेटिंग्स": "settings", "सेटिंग": "setting", "मेनू": "menu",
    "प्रोजेक्ट": "project", "प्रोजेक्ट्स": "projects", "प्रोजैक्ट": "project", "फीचर": "feature",
    "फीचर्स": "features", "अपडेट": "update", "अपडेट्स": "updates", "वर्जन": "version",
    "डिजाइन": "design", "डिज़ाइन": "design", "थीम": "theme", "लॉगिन": "login", "अकाउंट": "account",
    "पासवर्ड": "password", "डेटा": "data", "बैकअप": "backup", "स्टोरेज": "storage", "ड्राइव": "drive",
    "ड्राइवर": "driver", "ड्राइवर्स": "drivers", "प्रोसेस": "process", "सिस्टम": "system",
    "सर्वर": "server", "नेटवर्क": "network", "कनेक्शन": "connection", "प्रॉब्लम": "problem",
    "प्रॉब्लम्स": "problems", "एरर": "error", "एरर्स": "errors", "बग": "bug", "बग्स": "bugs",
    "फिक्स": "fix", "टेस्ट": "test", "टेस्टिंग": "testing", "कोड": "code", "कोडिंग": "coding",
    "प्रोग्राम": "program", "प्रोग्रामिंग": "programming", "फंक्शन": "function", "फ़ंक्शन": "function",
    "डेटाबेस": "database", "एआई": "AI", "आर्टिफिशियल": "artificial", "इंटेलिजेंस": "intelligence",
    "चैटजीपीटी": "ChatGPT", "जीपीटी": "GPT", "मॉडल": "model", "मॉडल्स": "models", "प्रॉम्प्ट": "prompt",
    # general English words commonly mixed into Hindi
    "ईज़ी": "easy", "ईजी": "easy", "इजी": "easy", "ईजी": "easy", "इज़ी": "easy", "आसानी": "easily",
    "बेसिकली": "basically", "बेसिक्ली": "basically", "बेसिक": "basic", "बेसिक्स": "basics",
    "कस्टमाइज़ेशन": "customization", "कस्टमाइजेशन": "customization", "कस्टमाइजेशन": "customization",
    "कस्टमाइज़": "customize", "कस्टमाइज": "customize", "कस्टम": "custom", "कस्टमर": "customer",
    "कस्टमर्स": "customers", "ऑटोमैटिक": "automatic", "ऑटोमैटिकली": "automatically", "ऑटो": "auto",
    "मैनुअल": "manual", "मैनुअली": "manually", "फाइनल": "final", "फाइनली": "finally",
    "ओरिजिनल": "original", "ओरिजनल": "original", "ओरिजिनली": "originally", "डिफरेंट": "different",
    "डिफरेन्ट": "different", "डिफरेंस": "difference", "इम्पॉर्टेंट": "important", "इम्पोर्टेंट": "important",
    "इम्पॉर्टेंट": "important", "इम्पॉर्टेंटली": "importantly", "सिंपल": "simple", "सिम्पल": "simple",
    "सिंपली": "simply", "सिम्पली": "simply", "कंप्लीट": "complete", "कम्प्लीट": "complete",
    "कंप्लीटली": "completely", "परफेक्ट": "perfect", "पर्फेक्ट": "perfect", "परफेक्टली": "perfectly",
    "डायरेक्ट": "direct", "डायरेक्टली": "directly", "डायरेक्शन": "direction", "एग्जैक्ट": "exact",
    "एक्जैक्ट": "exact", "एक्सेक्ट": "exact", "बेसिकली": "basically", "एक्चुअली": "actually",
    "एक्चुअली": "actually", "एक्चुअल": "actual", "ऑब्वियसली": "obviously", "ऑब्वियस": "obvious",
    "प्रॉबबली": "probably", "प्रोबेबली": "probably", "डेफिनेटली": "definitely", "डेफिनिटली": "definitely",
    "अब्सोल्यूटली": "absolutely", "अब्सोल्युटली": "absolutely", "बिल्कुल": "bilkul",
    "सीरियसली": "seriously", "सीरियस": "serious", "रियली": "really", "रीयली": "really",
    "ऑलरेडी": "already", "ऑलमोस्ट": "almost", "एनफ": "enough", "प्लीज़": "please", "प्लीज": "please",
    "थैंक्स": "thanks", "थैंक्यू": "thank you", "थैंक": "thank", "सॉरी": "sorry", "सारी": "sorry",
    "वेलकम": "welcome", "कांग्रेट्स": "congrats", "कंग्रेट्स": "congrats", "कंज्यूमर": "consumer",
    "कंज्यूमर्स": "consumers", "प्रोडक्ट": "product", "प्रोडक्ट्स": "products", "प्रोडक्शन": "production",
    "सर्विस": "service", "सर्विसेज": "services", "बिजनेस": "business", "कंपनी": "company",
    "कंपनी": "company", "कम्पनी": "company", "टीम": "team", "मीटिंग": "meeting", "मीटिंग्स": "meetings",
    "प्रोजेक्ट": "project", "डेडलाइन": "deadline", "प्लान": "plan", "प्लानिंग": "planning",
    "आइडिया": "idea", "आइडियाज": "ideas", "आईडिया": "idea", "आइडिया": "idea", "ऑप्शन": "option",
    "सॉल्यूशन": "solution", "सोल्यूशन": "solution", "सिस्टम": "system", "प्रोसेस": "process",
    "रिजल्ट": "result", "रिजल्ट्स": "results", "रिज़ल्ट": "result", "डिटेल": "detail",
    "डिटेल्स": "details", "डिटेल्ड": "detailed", "एग्जांपल": "example", "एक्जांपल": "example",
    "उदाहरण": "udaaharan", "एक्सपीरियंस": "experience", "एक्सपीरिएंस": "experience",
    "इंटरेस्टिंग": "interesting", "इंट्रेस्टिंग": "interesting", "बोरिंग": "boring", "फनी": "funny",
    "क्रेजी": "crazy", "क्रेज़ी": "crazy", "अमेजिंग": "amazing", "अमेज़िंग": "amazing",
    "ऐमेजिंग": "amazing", "इंक्रेडिबल": "incredible", "इन्क्रेडिबल": "incredible",
    "फेमस": "famous", "फेमस": "famous", "पॉपुलर": "popular", "पापुलर": "popular",
    "फ्री": "free", "चीप": "cheap", "एक्सपेंसिव": "expensive", "हेल्दी": "healthy",
    "फिट": "fit", "फिटनेस": "fitness", "हेल्थ": "health", "डॉक्टर": "doctor", "मेडिकल": "medical",
    "ट्रेवल": "travel", "ट्रिप": "trip", "ट्रिप्स": "trips", "वेकेशन": "vacation", "होटल": "hotel",
    "फ्लाइट": "flight", "बजट": "budget", "प्राइस": "price", "प्राइज़": "prize", "ऑफर": "offer",
    "ऑफर्स": "offers", "डिस्काउंट": "discount", "सेल": "sale", "फ्री": "free", "ट्रायल": "trial",
    "सब्सक्रिप्शन": "subscription", "पेमेंट": "payment", "यूपीआई": "UPI", "कार्ड": "card",
    "बैंक": "bank", "बैलेंस": "balance", "कैश": "cash", "टैक्स": "tax", "सैलरी": "salary",
    "जॉब": "job", "इंटरव्यू": "interview", "करियर": "career", "ऑफिस": "office", "कॉलेज": "college",
    "स्कूल": "school", "स्टूडेंट": "student", "स्टूडेंट्स": "students", "टीचर": "teacher",
    "कोर्स": "course", "कोर्सेज": "courses", "क्लास": "class", "क्लासेज": "classes", "एग्जाम": "exam",
    "गेम": "game", "गेम्स": "games", "गेमिंग": "gaming", "प्लेयर": "player", "प्लेयर्स": "players",
    "टीम": "team", "मैच": "match", "स्कोर": "score", "विन": "win", "लूज़": "lose",
    "पार्ट": "part", "पार्ट्स": "parts", "पीस": "piece", "पॉइंट": "point", "पॉइंट्स": "points",
    "फर्स्ट": "first", "सेकंड": "second", "थर्ड": "third", "लास्ट": "last", "नेक्स्ट": "next",
    "टॉप": "top", "बॉटम": "bottom", "लेफ्ट": "left", "राइट": "right", "फ्रंट": "front", "बैक": "back",
    "साइड": "side", "साइड्स": "sides", "साइज": "size", "साइजेस": "sizes", "टाइप": "type",
    "टाइप्स": "types", "काइंड": "kind", "सॉर्ट": "sort", "टर्म": "term", "टर्म्स": "terms",
    "ला": "law", "रूल": "rule", "रूल्स": "rules", "ट्रिक": "trick", "ट्रिक्स": "tricks",
    "टिप": "tip", "टिप्स": "tips", "स्टेप": "step", "स्टेप्स": "steps", "वे": "way", "वेज": "ways",
    "टाइम": "time", "टाइम्स": "times", "डे": "day", "डेज": "days", "वीक": "week", "वीक्स": "weeks",
    "मंथ": "month", "ईयर": "year", "ईयर्स": "years", "आवर": "hour", "आवर्स": "hours",
    "मिनट": "minute", "मिनट्स": "minutes", "सेकंड": "second", "सेकंड्स": "seconds",
    "डेली": "daily", "वीकली": "weekly", "मंथली": "monthly", "ईयरली": "yearly", "रिकॉर्ड": "record",
    "हिस्ट्री": "history", "फ्यूचर": "future", "प्रेजेंट": "present", "पास्ट": "past",
    "स्टार्ट": "start", "स्टार्टेड": "started", "स्टार्टिंग": "starting", "एंड": "end", "एंडेड": "ended",
    "फिनिश": "finish", "फिनिश्ड": "finished", "कंटिन्यू": "continue", "स्टॉप": "stop", "स्टॉप्ड": "stopped",
    "स्टे": "stay", "कम": "come", "गो": "go", "गोइंग": "going", "कमिंग": "coming", "डू": "do",
    "डन": "done", "मेक": "make", "मेकिंग": "making", "टेक": "take", "गिव": "give", "गेट": "get",
    "गॉट": "got", "नो": "no", "यस": "yes", "ओके": "okay", "ओके": "okay", "हैलो": "hello",
    "हाय": "hi", "बाय": "bye", "गुड": "good", "बेहतरीन": "behtareen", "बेस्ट": "best", "वर्स्ट": "worst",
    "बेटर": "better", "नाइस": "nice", "ग्रेट": "great", "कूल": "cool", "बैड": "bad", "रॉंग": "wrong",
    "राइट": "right", "ट्रू": "true", "फॉल्स": "false", "रियल": "real", "फेक": "fake", "सीक्रेट": "secret",
    "फेमस": "famous", "पॉपुलर": "popular", "कॉमन": "common", "रेयर": "rare", "ओनली": "only",
    "ऑल": "all", "सम": "some", "मेनी": "many", "मोस्ट": "most", "लेस": "less", "मोर": "more",
    "इज़": "is", "आर": "are", "वाज़": "was", "वेयर": "were", "हैव": "have", "हैज़": "has",
    "विल": "will", "वुड": "would", "कैन": "can", "कुड": "could", "शुड": "should", "मस्ट": "must",
    "माय": "my", "योर": "your", "अवर": "our", "देयर": "their", "दिस": "this", "दैट": "that",
    "दीज़": "these", "दोज़": "those", "हियर": "here", "देयर": "there", "व्हेन": "when", "ह्वेर": "where",
    "ह्वाट": "what", "ह्वाई": "why", "हाउ": "how", "हू": "who", "विच": "which", "बिकॉज़": "because",
    "बट": "but", "एंड": "and", "ऑर": "or", "सो": "so", "इफ": "if", "थेन": "then", "थैट": "that",
    "अबाउट": "about", "अफ्टर": "after", "बिफोर": "before", "अगेन": "again", "ओवर": "over",
    "अंडर": "under", "इनटू": "into", "फ्रॉम": "from", "विद": "with", "विदाउट": "without",
    "बिटवीन": "between", "थ्रू": "through", "थ्रु": "through", "ईच": "each", "एवरी": "every",
    "बोथ": "both", "बिकॉज़": "because", "अदर": "other", "अदर्स": "others", "न्यू": "new", "ओल्ड": "old",
    "बिग": "big", "स्मॉल": "small", "लॉन्ग": "long", "शॉर्ट": "short", "हाई": "high", "लो": "low",
    "फास्ट": "fast", "स्लो": "slow", "ईज़ी": "easy", "हार्ड": "hard", "सेम": "same", "डिफरेंट": "different",
    "फ्री": "free", "फुल": "full", "खाली": "khaali", "ओपन": "open", "क्लोज़": "close", "क्लोज": "close",
    "प्ले": "play", "पॉज़": "pause", "सेव": "save", "सेव्ड": "saved", "डिलीट": "delete", "डिलीटेड": "deleted",
    "कॉपी": "copy", "पेस्ट": "paste", "कट": "cut", "अनडू": "undo", "रीडू": "redo", "सर्च": "search",
    "फाइंड": "find", "हिडन": "hidden", "शो": "show", "हाइड": "hide", "स्किप": "skip", "नेक्स्ट": "next",
    "प्रीवियस": "previous", "फॉरवर्ड": "forward", "रीवाइंड": "rewind", "लूप": "loop",
    "सिंक": "sync", "सिंकिंग": "syncing", "लिंक्ड": "linked", "कनेक्ट": "connect", "कनेक्टेड": "connected",
    "डिस्कनेक्ट": "disconnect", "इनेबल": "enable", "डिसेबल": "disable", "सिलेक्ट": "select",
    "सेलेक्ट": "select", "चुन": "select", "अनलॉक": "unlock", "लॉक": "lock", "क्लियर": "clear",
    "रीसेट": "reset", "रिसेट": "reset", "रिफ्रेश": "refresh", "रिफ्रेश": "refresh", "ड्रैग": "drag",
    "ड्रॉप": "drop", "क्लिक": "click", "टैप": "tap", "स्क्रॉल": "scroll", "जूम": "zoom",
    "टच": "touch", "स्वाइप": "swipe", "टाइप": "type", "टाइपिंग": "typing", "राइट": "write",
    "राइटिंग": "writing", "स्पीक": "speak", "स्पीकिंग": "speaking", "टॉक": "talk", "टॉकिंग": "talking",
    "लिसन": "listen", "लिसनिंग": "listening", "वॉच": "watch", "वॉचिंग": "watching",
    "लुक": "look", "लुकिंग": "looking", "थिंक": "think", "थिंकिंग": "thinking", "नो": "know",
    "नोइंग": "knowing", "अंडरस्टैंड": "understand", "अंडरस्टैंडिंग": "understanding",
    "रीमेम्बर": "remember", "फॉरगेट": "forget", "लेट": "late", "अर्ली": "early", "सून": "soon",
    "नाउ": "now", "टुमॉरो": "tomorrow", "यस्टरडे": "yesterday", "टुडे": "today", "टुनाइट": "tonight",
}


def _norm_map(raw: Dict[str, str]) -> Dict[str, str]:
    out: Dict[str, str] = {}
    for k, v in raw.items():
        out[_nfc(k)] = v
    return out


WORDS: Dict[str, str] = _norm_map(_DEV_WORDS_RAW)
LOANWORDS: Dict[str, str] = _norm_map(_LOANWORDS_RAW)


# --------------------------------------------------------------------------
# Transliteration fallback
# --------------------------------------------------------------------------

def _translit(text: str, cons: Dict, vowels: Dict, matras: Dict, signs: Dict,
              digits: Dict, virama: str = _VIRAMA, drop_final_schwa: bool = False) -> str:
    """Character-level transliteration with optional word-final schwa deletion."""
    out = []
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        two = text[i:i + 2]
        if two in cons:
            out.append(cons[two])
            i += 2
            continue
        if ch in cons:
            out.append(cons[ch])
            i += 1
            # consume matras / virama after the consonant
            if i < n and text[i] in matras:
                out.append(matras[text[i]])
                i += 1
            elif i < n and text[i] == virama:
                i += 1
            elif drop_final_schwa and i >= n:
                pass  # final consonant has no inherent "a" in natural romanization
            else:
                out.append("a")
            continue
        if ch in vowels:
            out.append(vowels[ch])
            i += 1
            continue
        if ch in matras:  # stray matra (rare)
            out.append(matras[ch])
            i += 1
            continue
        if ch in signs:
            out.append(signs[ch])
            i += 1
            continue
        if ch in digits:
            out.append(digits[ch])
            i += 1
            continue
        out.append(ch)
        i += 1
    return "".join(out)


def _capitalize_like(word: str, source: str) -> str:
    """Keep sentence-initial capitals reasonable: only capitalise if source was."""

    return word


def romanize_devanagari(text: str) -> str:
    """Romanize Devanagari text using the word/loanword map + fallback."""
    s = _nfc(text)
    if not s:
        return s

    def repl(m: re.Match) -> str:
        word = m.group(0)
        mapped: Optional[str] = WORDS.get(word)
        if mapped is None:
            mapped = LOANWORDS.get(word)
        if mapped is None:
            # try stripping a trailing visarga / anusvara variant (e.g. दोस्तों -> दोस्तों)
            alt = word.replace("\u0902", "\u0901")
            mapped = WORDS.get(alt) or LOANWORDS.get(alt)
        if mapped is None:
            # try the stem without common plural / case endings
            for suffix, subst in (("ों", "on"), ("ें", "ein"), ("े", "e"), ("ी", "i"), ("ा", "a")):
                if len(word) > len(suffix) + 1 and word.endswith(suffix):
                    stem = word[:-len(suffix)]
                    hit = WORDS.get(stem) or LOANWORDS.get(stem)
                    if hit:
                        mapped = hit + subst
                        break
        if mapped is None:
            mapped = _translit(word, _DEV_CONS, _DEV_VOWELS, _DEV_MATRAS, _DEV_SIGNS,
                               _DEV_DIGITS, virama=_VIRAMA, drop_final_schwa=True)
        return mapped

    cleaned = _DEV_RUN.sub(repl, s)
    return re.sub(r"\s+", " ", cleaned).strip()


def romanize_gurmukhi(text: str) -> str:
    """Gurmukhi -> Latin (character-level; Punjabi has no word map yet)."""
    s = _nfc(text)
    if not s:
        return s

    def repl(m: re.Match) -> str:
        return _translit(m.group(0), _GUR_CONS, _GUR_VOWELS, _GUR_MATRAS, _GUR_SIGNS,
                         {}, virama=_GUR_VIRAMA, drop_final_schwa=True)

    return re.sub(r"\s+", " ", _GUR_RUN.sub(repl, s)).strip()


def transliterate(text: str, script: str = "devanagari") -> str:
    """Backward-compatible transliteration entry point (maps + fallback)."""
    if script == "gurmukhi":
        return romanize_gurmukhi(text)
    return romanize_devanagari(text)


def ensure_latin(text: str, mode: str) -> str:
    """For hinglish/punjabi modes, romanize any Indic script to Latin."""
    if mode == "hinglish" and _INDIC_RE.search(text or ""):
        return romanize_devanagari(text)
    if mode == "punjabi" and re.search(r"[\u0A00-\u0A7F]", text or ""):
        return romanize_gurmukhi(text)
    return text


def romanize(text: str, mode: str = "hinglish") -> str:
    """Public alias: romanize text for a caption mode (hinglish / punjabi)."""
    if mode == "hinglish":
        return romanize_devanagari(text)
    if mode == "punjabi":
        return romanize_gurmukhi(text)
    return text


def map_stats() -> Dict[str, int]:
    """Small stats dict for CLI status / tests."""
    overlap = len(set(WORDS) & set(LOANWORDS))
    return {"words": len(WORDS), "loanwords": len(LOANWORDS), "overlap": overlap}
