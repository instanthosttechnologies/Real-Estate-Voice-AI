from __future__ import annotations

import calendar
from datetime import date, datetime, timedelta, timezone
import re
from typing import Any, Optional


INDIA_TIMEZONE = timezone(timedelta(hours=5, minutes=30))

_MONTHS = {
    "january": 1, "jan": 1, "जनवरी": 1, "janwari": 1, "janvari": 1,
    "february": 2, "feb": 2, "फ़रवरी": 2, "फरवरी": 2, "farwari": 2, "farvari": 2,
    "march": 3, "mar": 3, "मार्च": 3,
    "april": 4, "apr": 4, "अप्रैल": 4, "aprail": 4,
    "may": 5, "मई": 5, "mai": 5,
    "june": 6, "jun": 6, "जून": 6,
    "july": 7, "jul": 7, "जुलाई": 7,
    "august": 8, "aug": 8, "अगस्त": 8, "agast": 8,
    "september": 9, "sep": 9, "sept": 9, "सितंबर": 9, "सितम्बर": 9, "sitambar": 9,
    "october": 10, "oct": 10, "अक्टूबर": 10, "aktubar": 10,
    "november": 11, "nov": 11, "नवंबर": 11, "नवम्बर": 11, "navambar": 11,
    "december": 12, "dec": 12, "दिसंबर": 12, "दिसम्बर": 12, "disambar": 12,
}

_WEEKDAYS = {
    "monday": 0, "mon": 0, "सोमवार": 0, "somwar": 0, "somvar": 0,
    "tuesday": 1, "tue": 1, "tues": 1, "मंगलवार": 1, "mangalwar": 1, "mangalvar": 1,
    "wednesday": 2, "wed": 2, "बुधवार": 2, "budhwar": 2, "budhvar": 2,
    "thursday": 3, "thu": 3, "thur": 3, "thurs": 3, "गुरुवार": 3, "वीरवार": 3, "guruwar": 3, "guruvar": 3, "brihaspatiwar": 3,
    "friday": 4, "fri": 4, "शुक्रवार": 4, "shukrawar": 4, "shukravar": 4,
    "saturday": 5, "sat": 5, "शनिवार": 5, "shaniwar": 5, "shanivar": 5,
    "sunday": 6, "sun": 6, "रविवार": 6, "इतवार": 6, "raviwar": 6, "ravivar": 6, "itwar": 6,
}

_DEVANAGARI_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")

_HINDI_DAY_WORDS = {
    "एक": 1, "दो": 2, "तीन": 3, "चार": 4, "पांच": 5, "पाँच": 5,
    "छह": 6, "छः": 6, "सात": 7, "आठ": 8, "नौ": 9, "दस": 10,
    "ग्यारह": 11, "बारह": 12, "तेरह": 13, "चौदह": 14, "पंद्रह": 15, "पन्द्रह": 15,
    "सोलह": 16, "सत्रह": 17, "अठारह": 18, "उन्नीस": 19, "बीस": 20,
    "इक्कीस": 21, "बाईस": 22, "तेईस": 23, "चौबीस": 24, "पच्चीस": 25,
    "छब्बीस": 26, "सत्ताईस": 27, "अट्ठाईस": 28, "उनतीस": 29, "तीस": 30, "इकतीस": 31,
}

_TIME_PERIODS_HI = {
    "सुबह": "morning", "subah": "morning", "savere": "morning", "सवेरे": "morning",
    "दोपहर": "afternoon", "dopahar": "afternoon", "dopaher": "afternoon",
    "शाम": "evening", "shaam": "evening", "sham": "evening", "सायं": "evening",
    "रात": "night", "raat": "night", "ratri": "night", "रात्रि": "night",
}

_SPOKEN_NUMBERS = {
    "first": 1, "one": 1, "1st": 1,
    "second": 2, "two": 2, "2nd": 2,
    "third": 3, "three": 3, "3rd": 3,
    "fourth": 4, "four": 4, "4th": 4,
    "fifth": 5, "five": 5, "5th": 5,
    "sixth": 6, "six": 6, "6th": 6,
    "seventh": 7, "seven": 7, "7th": 7,
    "eighth": 8, "eight": 8, "8th": 8,
    "ninth": 9, "nine": 9, "9th": 9,
    "tenth": 10, "ten": 10, "10th": 10,
    "eleventh": 11, "eleven": 11, "11th": 11,
    "twelfth": 12, "twelve": 12, "12th": 12,
    "thirteenth": 13, "thirteen": 13, "13th": 13,
    "fourteenth": 14, "fourteen": 14, "14th": 14,
    "fifteenth": 15, "fifteen": 15, "15th": 15,
    "sixteenth": 16, "sixteen": 16, "16th": 16,
    "seventeenth": 17, "seventeen": 17, "17th": 17,
    "eighteenth": 18, "eighteen": 18, "18th": 18,
    "nineteenth": 19, "nineteen": 19, "19th": 19,
    "twentieth": 20, "twenty": 20, "20th": 20,
    "twenty first": 21, "twenty one": 21, "21st": 21,
    "twenty second": 22, "twenty two": 22, "22nd": 22,
    "twenty third": 23, "twenty three": 23, "23rd": 23,
    "twenty fourth": 24, "twenty four": 24, "24th": 24,
    "twenty fifth": 25, "twenty five": 25, "25th": 25,
    "twenty sixth": 26, "twenty six": 26, "26th": 26,
    "twenty seventh": 27, "twenty seven": 27, "27th": 27,
    "twenty eighth": 28, "twenty eight": 28, "28th": 28,
    "twenty ninth": 29, "twenty nine": 29, "29th": 29,
    "thirtieth": 30, "thirty": 30, "30th": 30,
    "thirty first": 31, "thirty one": 31, "31st": 31,
}


def _normalize_spoken_ordinals(text: str) -> str:
    s = str(text or "").translate(_DEVANAGARI_DIGITS)
    s = " ".join(s.strip().lower().replace("-", " ").split())
    s = re.sub(r"\bof\b", " ", s)
    s = s.replace("तारीख", " ").replace("को", " ").replace("tarikh", " ").replace("tareekh", " ")
    for phrase, num in sorted(_HINDI_DAY_WORDS.items(), key=lambda kv: -len(kv[0])):
        s = re.sub(rf"(?<!\S){re.escape(phrase)}(?!\S)", str(num), s)
    # Replace longest spoken multi-word numbers first
    for phrase, num in sorted(_SPOKEN_NUMBERS.items(), key=lambda kv: -len(kv[0])):
        s = re.sub(rf"\b{re.escape(phrase)}\b", str(num), s)
    s = re.sub(r"\b(\d{1,2})(?:st|nd|rd|th)\b", r"\1", s)
    return " ".join(s.split())


def extract_hindi_time_period(text: str) -> Optional[str]:
    """Return canonical time period ('morning', 'afternoon', 'evening', 'night') for Hindi/Hinglish text."""
    raw = str(text or "").lower()
    for token, period in _TIME_PERIODS_HI.items():
        if token in raw:
            return period
    return None


def resolve_hindi_time_slot(text: str) -> Optional[str]:
    """Resolve Hindi/Hinglish spoken time expressions (e.g. 'कल सुबह दस बजे', 'Shaam ko 5 baje')
    into canonical 12-hour format 'HH:MM AM/PM' using extract_hindi_time_period().
    Returns None when no unambiguous hour is present.
    """
    period = extract_hindi_time_period(text)
    if not period:
        return None
    norm = _normalize_spoken_ordinals(text)
    m = re.search(r"\b(\d{1,2})(?::(\d{2}))?\s*(?:बजे|baje|o'clock)?\b", norm)
    if not m:
        return None
    hour = int(m.group(1))
    minute = int(m.group(2) or "0")
    if hour < 1 or hour > 12 or minute < 0 or minute > 59:
        return None
    meridiem = "AM" if period == "morning" else "PM"
    return f"{hour:02d}:{minute:02d} {meridiem}"


def _safe_date(year: int, month: int, day: int) -> date:
    max_day = calendar.monthrange(year, month)[1]
    if day < 1 or day > max_day:
        raise ValueError(f"Invalid calendar day {day} for {year}-{month:02d}.")
    return date(year, month, day)


def _next_occurrence_of_day(base_date: date, day_num: int) -> date:
    for month_offset in range(0, 3):
        m = ((base_date.month - 1 + month_offset) % 12) + 1
        y = base_date.year + ((base_date.month - 1 + month_offset) // 12)
        max_day = calendar.monthrange(y, m)[1]
        if day_num <= max_day:
            cand = date(y, m, day_num)
            if cand >= base_date:
                return cand
    raise ValueError("Could not resolve upcoming day of month.")


def resolve_booking_date(value: Any, *, today: Optional[date] = None) -> date:
    """Resolve explicit, relative, and spoken booking dates anchored to India timezone."""
    base_date = today or datetime.now(INDIA_TIMEZONE).date()

    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value

    raw = " ".join(str(value or "").translate(_DEVANAGARI_DIGITS).strip().lower().split())
    if not raw:
        raise ValueError("A valid and unambiguous appointment date is required.")

    # Relative day phrases (English, Hindi Devanagari, and Hinglish)
    if (
        "the day after tomorrow" in raw
        or "day after tomorrow" in raw
        or "परसों" in raw
        or re.search(r"\b(?:parso|parson)\b", raw)
    ):
        return base_date + timedelta(days=2)
    if (
        re.search(r"\btomorrow\b", raw)
        or "कल" in raw
        or re.search(r"\bkal\b", raw)
    ):
        return base_date + timedelta(days=1)
    if (
        re.search(r"\btoday\b", raw)
        or "आज" in raw
        or re.search(r"\baaj\b", raw)
    ):
        return base_date

    # Explicit formatted dates with 4-digit year
    for fmt in (
        "%Y-%m-%d",
        "%d-%m-%Y",
        "%d/%m/%Y",
        "%Y/%m/%d",
        "%d %B %Y",
        "%d %b %Y",
        "%B %d %Y",
        "%B %d, %Y",
    ):
        try:
            return datetime.strptime(raw, fmt).date()
        except ValueError:
            pass

    norm = _normalize_spoken_ordinals(raw)

    # Try normalized "<day> <month> <year>" or "<month> <day> <year>"
    for fmt in ("%d %B %Y", "%d %b %Y", "%B %d %Y", "%b %d %Y"):
        try:
            return datetime.strptime(norm, fmt).date()
        except ValueError:
            pass

    # Month + Day without year (e.g., "24 december", "december 24", "twenty fourth december", "२४ दिसंबर")
    month_pat = "|".join(sorted(_MONTHS.keys(), key=len, reverse=True))
    m1 = re.search(rf"(?<!\S)(\d{{1,2}})\s+({month_pat})(?!\S)", norm)
    m2 = re.search(rf"(?<!\S)({month_pat})\s+(\d{{1,2}})(?!\S)", norm)
    if m1 or m2:
        day_num = int(m1.group(1) if m1 else m2.group(2))
        month_num = _MONTHS[m1.group(2) if m1 else m2.group(1)]
        cand = _safe_date(base_date.year, month_num, day_num)
        if cand < base_date:
            cand = _safe_date(base_date.year + 1, month_num, day_num)
        return cand

    # "next week on 24" / "next week 24" / "अगले हफ्ते" -> upcoming day of month within next week / month
    if "next week" in norm or "अगले हफ्ते" in norm or "agle hafte" in norm or "agle saptah" in norm:
        day_m = re.search(r"\b(\d{1,2})\b", norm)
        if day_m:
            return _next_occurrence_of_day(base_date, int(day_m.group(1)))
        for wd_name, wd_idx in _WEEKDAYS.items():
            if re.search(rf"(?<!\S){re.escape(wd_name)}(?!\S)", norm):
                days_ahead = (wd_idx - base_date.weekday()) % 7
                if days_ahead <= 0:
                    days_ahead += 7
                if days_ahead < 7:
                    days_ahead += 7
                return base_date + timedelta(days=days_ahead)
        return base_date + timedelta(days=7)

    # "next <weekday>" / "this <weekday>" / standalone "<weekday>" (English, Hindi, Hinglish)
    for wd_name, wd_idx in _WEEKDAYS.items():
        if re.search(rf"(?<!\S){re.escape(wd_name)}(?!\S)", norm):
            days_ahead = (wd_idx - base_date.weekday()) % 7
            if days_ahead == 0 or re.search(rf"(?:next|अगले|agle)\s+{re.escape(wd_name)}", norm):
                days_ahead = days_ahead + 7 if days_ahead == 0 else days_ahead
            return base_date + timedelta(days=days_ahead)

    raise ValueError("A valid and unambiguous appointment date is required.")


def reconcile_model_date_with_utterance(
    model_date_val: Any,
    user_utterance: str = "",
    *,
    today: Optional[date] = None,
) -> date:
    """
    Prevent stale model training-cutoff years (e.g. 2025-05-24 / 2025-12-24)
    from overriding the real current date and customer utterance.
    """
    base_date = today or datetime.now(INDIA_TIMEZONE).date()

    utterance_date: Optional[date] = None
    if user_utterance and user_utterance.strip():
        try:
            utterance_date = resolve_booking_date(user_utterance, today=base_date)
        except ValueError:
            utterance_date = None

    model_date: Optional[date] = None
    if model_date_val is not None and str(model_date_val).strip():
        try:
            model_date = resolve_booking_date(model_date_val, today=base_date)
        except ValueError:
            model_date = None

    if model_date is not None and model_date >= base_date:
        # If the model passed a valid future date, prefer utterance_date only if model guessed a different month/year on a past-year mismatch
        return model_date

    if utterance_date is not None and utterance_date >= base_date:
        return utterance_date

    if model_date is not None and model_date < base_date:
        # If user didn't explicitly mention a past year (like "2025"), roll forward if month/day matches or fail closed
        if str(model_date.year) not in str(user_utterance or ""):
            raise ValueError(
                f"Date {model_date.isoformat()} is in the past relative to {base_date.isoformat()}. Please clarify the upcoming date."
            )
        return model_date

    raise ValueError("A valid and unambiguous appointment date is required.")
