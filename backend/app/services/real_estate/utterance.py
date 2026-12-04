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
        "चेन्नै": "chennai", "चेन्नई": "chennai",
        "मुझे": "", "मुझ": "", "चाहिए": "", "दिखाइए": "show", "दिखाइये": "show", "दिखाओ": "show",
        "प्रॉपर्टी": "property", "प्रॉपर्टीज़": "properties", "फ्लैट": "apartment", "अपार्टमेंट": "apartment",
        "विला": "villa", "बेडरूम": "bedroom",
        "तस्वीरें": "photos", "तस्वीर": "photo", "फोटो": "photo", "फ़ोटो": "photo", "चित्र": "image",
        "कीमत": "price", "दाम": "price", "लागत": "price", "छूट": "discount", "ऑफर": "offer",
        "विशेषताएं": "features", "विशेषताएँ": "features", "सुविधाएं": "amenities", "सुविधाएँ": "amenities",
        "विजिट": "visit", "बुक": "book", "अपॉइंटमेंट": "appointment", "रविवार": "visit",
        "देखने": "visit", "आना": "visit", "करना": "do",
        "पहली": "first", "पहला": "first", "पहले": "first",
        "दूसरी": "second", "दूसरा": "second", "दूसरे": "second",
        "तीसरी": "third", "तीसरा": "third", "तीसरे": "third",
        "एक": "one", "दो": "two", "तीन": "three", "चार": "four", "पांच": "five", "पाँच": "five",
        "करोड़": "crore", "करोड": "crore", "रुपये": "rupees", "रुपए": "rupees", "रुपया": "rupees",
        "सभी": "all", "सारी": "all", "सब": "all",
    }
    return _replace_terms(value, replacements)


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
