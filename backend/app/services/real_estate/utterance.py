import re
import unicodedata
from typing import Optional


def repair_mojibake(text: str) -> str:
    """Recover UTF-8 text that was decoded as Latin-1/Windows-1252."""
    value = text or ""
    for encoding in ("latin-1", "cp1252"):
        try:
            repaired = value.encode(encoding).decode("utf-8")
            if repaired:
                return repaired
        except (UnicodeEncodeError, UnicodeDecodeError):
            continue
    return value


def normalize_property_terms(text: str) -> str:
    """Normalize common Hindi/Hinglish category and city terms for shared parsing."""
    value = unicodedata.normalize("NFKC", repair_mojibake(text or "")).lower()
    replacements = {
        "कमर्शियल": "commercial", "वाणिज्यिक": "commercial",
        "आवासीय": "residential", "घर": "residential", "मकान": "residential",
        "औद्योगिक": "industrial", "इंडस्ट्रियल": "industrial",
        "चेन्नै": "chennai", "चेन्नई": "chennai", "चन्नई": "chennai", "चिन्नई": "chennai",
        "बैंगलोर": "bangalore", "बेंगलुरु": "bangalore", "बंगलौर": "bangalore", "बंगलुरु": "bangalore",
        "हैदराबाद": "hyderabad", "कोयंबटूर": "coimbatore", "कोइम्बटोर": "coimbatore",
        "मुंबई": "mumbai", "पुणे": "pune", "पूने": "pune",
        "नई दिल्ली": "new delhi", "न्यू डेली": "new delhi", "दिल्ली": "delhi",
        "नोएडा": "noida", "कोलकाता": "kolkata", "जयपुर": "jaipur",
        "गुरुग्राम": "gurugram", "गुड़गांव": "gurugram", "गुडगाँव": "gurugram",
        "रिटेल स्पेस": "retail space", "रिटेल": "retail",
        "बिजनेस सेंटर": "business centre", "ऑफिस": "office",
        "हटा दो": "remove", "हटाइए": "remove", "बदल दो": "change",
        "के साथ": "with", "तक": "under",
        "मुझे": "", "मुझ": "", "चाहिए": "", "दिखाइए": "show", "दिखाइये": "show", "दिखाओ": "show",
        "प्रॉपर्टी": "property", "प्रॉपर्टीज़": "properties", "फ्लैट": "apartment", "अपार्टमेंट": "apartment",
        "विला": "villa", "प्लॉट": "plot", "बेडरूम": "bedroom", "बीएच के": "bhk", "बीएचके": "bhk", "ऑप्शन": "option",
        "स्वीमिंग पूल": "swimming pool", "स्विमिंग पूल": "swimming pool", "वाला": "with", "वाली": "with",
        "जिम": "gym", "पार्किंग": "parking", "क्लबहाउस": "clubhouse", "गार्डन": "garden", "सिक्योरिटी": "security",
        "तस्वीरें": "photos", "तस्वीर": "photo", "फोटो": "photo", "फ़ोटो": "photo", "चित्र": "image",
        "कीमत": "price", "दाम": "price", "लागत": "price", "छूट": "discount", "ऑफर": "offer",
        "विशेषताएं": "features", "विशेषताएँ": "features", "सुविधाएं": "amenities", "सुविधाएँ": "amenities",
        "विजिट": "visit", "बुक": "book", "अपॉइंटमेंट": "appointment", "रविवार": "visit",
        "देखने": "visit", "आना": "visit", "करना": "do",
        "पहली": "first", "पहला": "first", "पहले": "first",
        "दूसरी": "second", "दूसरा": "second", "दूसरे": "second",
        "तीसरी": "third", "तीसरा": "third", "तीसरे": "third",
        "पचास": "50", "अस्सी": "80", "असी": "80", "साठ": "60", "सत्तर": "70", "नब्बे": "90",
        "बीस": "20", "तीस": "30", "चालीस": "40", "सौ": "100",
        "डेढ़": "1.5", "ढाई": "2.5",
        "सेमी फर्निश्ड": "semi-furnished", "अर्ध फर्निश्ड": "semi-furnished",
        "अनफर्निश्ड": "unfurnished", "पूरी तरह फर्निश्ड": "fully furnished",
        "फुली फर्निश्ड": "fully furnished", "फर्निश्ड": "furnished",
        "एक": "one", "दो": "two", "तीन": "three", "चार": "four", "पांच": "five", "पाँच": "five",
        "करोड़": "crore", "करोड": "crore", "लाख": "lakh", "रुपये": "rupees", "रुपए": "rupees", "रुपया": "rupees",
        "के अंदर": "under", "के बीच": "between", "से": "to",
        "सभी": "all", "सारी": "all", "सब": "all",
        "सिर्फ": "only", "केवल": "only", "नहीं": "no", "में": "in",
    }
    normalized = _replace_terms(value, replacements)
    # Word-boundary Devanagari replacements (never corrupt substrings like "बढ़ाकर दो")
    normalized = re.sub(r"(?<!\S)कर\s+दो(?!\S)", "make", normalized)
    # Also normalize common Romanized Hindi / Hinglish phrasing into canonical English tokens
    hinglish_patterns = [
        (r"\bmujhe\b", ""),
        (r"\bchahiye\b", ""),
        (r"\bdikhaiye\b|\bdikhao\b", "show"),
        (r"\bmein\b|\bme\b", "in"),
        (r"\bwala\b|\bwali\b", "with"),
        (r"\bke\s+andar\b", "under"),
        (r"\bke\s+beech\b", "between"),
        (r"\bsirf\b", "only"),
        (r"\bflat\b", "apartment"),
        (r"\blac\b|\blacs\b|\blakhs\b", "lakh"),
        (r"\bcrores\b", "crore"),
    ]
    for pat, repl in hinglish_patterns:
        normalized = re.sub(pat, repl, normalized)
    return re.sub(r"\s{2,}", " ", normalized).strip()


def _replace_terms(value: str, replacements: dict[str, str]) -> str:
    for source, target in replacements.items():
        value = value.replace(source, target)
    return value.translate(str.maketrans("०१२३४५६७८९", "0123456789"))


def extract_property_ordinal(text: str) -> Optional[int]:
    """Return a 1-based recommendation ordinal from English, Hindi, or Hinglish."""
    value = unicodedata.normalize("NFKC", repair_mojibake(text or "")).lower()
    ordinal_terms = {
        1: ("first", "1st", "पहली", "पहला", "पहले", "प्रथम", "pehli", "pahli", "pehla", "pahla"),
        2: ("second", "2nd", "दूसरी", "दूसरा", "दूसरे", "dusri", "doosri", "dusra", "doosra"),
        3: ("third", "3rd", "तीसरी", "तीसरा", "तीसरे", "teesri", "teesra"),
        4: ("fourth", "4th", "चौथी", "चौथा", "चौथे", "chauthi", "chautha"),
        5: ("fifth", "5th", "पांचवीं", "पांचवां", "पाँचवीं", "पाँचवां", "panchvi", "paanchvi"),
    }
    for ordinal, terms in ordinal_terms.items():
        for term in terms:
            if "\u0900" <= term[0] <= "\u097f":
                if term in value:
                    return ordinal
            elif re.search(rf"(?<![a-z0-9]){re.escape(term)}(?![a-z0-9])", value):
                return ordinal
    number_match = re.search(r"\b(?:property|option|प्रॉपर्टी)\s*([123])\b", value)
    return int(number_match.group(1)) if number_match else None


def is_show_all_request(text: str) -> bool:
    value = normalize_property_terms(text)
    if any(phrase in value for phrase in ("all properties", "all listings", "list all", "show all", "list everything")):
        return True
    return bool(re.search(r"\ball\s+(?:[\w\u0900-\u097f]+\s+){0,3}(?:properties|listings|property)", value))


def detect_explicit_language_switch(text: str) -> Optional[str]:
    """Recognize explicit language commands while ignoring quoted examples."""
    value = unicodedata.normalize("NFKC", repair_mojibake(text or "")).lower()
    value = re.sub(r'["“”‘’\'][^"“”‘’\']*["“”‘’\']', " ", value)
    hindi = (
        re.search(r"\b(?:ab\s+)?hindi\s+(?:mein|me)\s+(?:baat|samjha|bol|bat|explain|continue)", value)
        or re.search(r"\b(?:speak|talk|respond|continue)\s+(?:in\s+)?hindi\b", value)
        or re.search(r"हिंदी\s+में\s*(?:बात|समझा|बोल|बत|जवाब|जारी)", value)
        or "अब हिंदी में" in value
    )
    if hindi:
        return "hi-IN"
    english = (
        re.search(r"\b(?:ab\s+)?english\s+(?:mein|me)\s+(?:baat|samjha|bol|bat|explain|continue)", value)
        or re.search(r"\b(?:speak|talk|respond|continue)\s+(?:in\s+)?english\b", value)
        or re.search(r"अंग्रेज़ी\s+में|इंग्लिश\s+में", value)
    )
    return "en-US" if english else None
