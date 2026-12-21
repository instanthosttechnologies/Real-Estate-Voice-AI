from __future__ import annotations

import calendar
from datetime import date, datetime, timedelta, timezone
import re
from typing import Any, Optional


INDIA_TIMEZONE = timezone(timedelta(hours=5, minutes=30))

_MONTHS = {
    "january": 1, "jan": 1,
    "february": 2, "feb": 2,
    "march": 3, "mar": 3,
    "april": 4, "apr": 4,
    "may": 5,
    "june": 6, "jun": 6,
    "july": 7, "jul": 7,
    "august": 8, "aug": 8,
    "september": 9, "sep": 9, "sept": 9,
    "october": 10, "oct": 10,
    "november": 11, "nov": 11,
    "december": 12, "dec": 12,
}

_WEEKDAYS = {
    "monday": 0, "mon": 0,
    "tuesday": 1, "tue": 1, "tues": 1,
    "wednesday": 2, "wed": 2,
    "thursday": 3, "thu": 3, "thur": 3, "thurs": 3,
    "friday": 4, "fri": 4,
    "saturday": 5, "sat": 5,
    "sunday": 6, "sun": 6,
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
    s = " ".join(str(text or "").strip().lower().replace("-", " ").split())
    s = re.sub(r"\bof\b", " ", s)
    # Replace longest spoken multi-word numbers first
    for phrase, num in sorted(_SPOKEN_NUMBERS.items(), key=lambda kv: -len(kv[0])):
        s = re.sub(rf"\b{re.escape(phrase)}\b", str(num), s)
    s = re.sub(r"\b(\d{1,2})(?:st|nd|rd|th)\b", r"\1", s)
    return " ".join(s.split())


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

    raw = " ".join(str(value or "").strip().lower().split())
    if not raw:
        raise ValueError("A valid and unambiguous appointment date is required.")

    # Relative day phrases (even inside longer utterances like "day after tomorrow at ten a m")
    if "the day after tomorrow" in raw or "day after tomorrow" in raw:
        return base_date + timedelta(days=2)
    if re.search(r"\btomorrow\b", raw):
        return base_date + timedelta(days=1)
    if re.search(r"\btoday\b", raw):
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

    # Month + Day without year (e.g., "24 december", "december 24", "twenty fourth december")
    month_pat = "|".join(sorted(_MONTHS.keys(), key=len, reverse=True))
    m1 = re.search(rf"\b(\d{{1,2}})\s+({month_pat})\b", norm)
    m2 = re.search(rf"\b({month_pat})\s+(\d{{1,2}})\b", norm)
    if m1 or m2:
        day_num = int(m1.group(1) if m1 else m2.group(2))
        month_num = _MONTHS[m1.group(2) if m1 else m2.group(1)]
        cand = _safe_date(base_date.year, month_num, day_num)
        if cand < base_date:
            cand = _safe_date(base_date.year + 1, month_num, day_num)
        return cand

    # "next week on 24" / "next week 24" -> upcoming day of month within next week / month
    if "next week" in norm:
        day_m = re.search(r"\b(\d{1,2})\b", norm)
        if day_m:
            return _next_occurrence_of_day(base_date, int(day_m.group(1)))
        for wd_name, wd_idx in _WEEKDAYS.items():
            if re.search(rf"\b{wd_name}\b", norm):
                days_ahead = (wd_idx - base_date.weekday()) % 7
                if days_ahead <= 0:
                    days_ahead += 7
                if days_ahead < 7:
                    days_ahead += 7
                return base_date + timedelta(days=days_ahead)
        return base_date + timedelta(days=7)

    # "next <weekday>" / "this <weekday>" / standalone "<weekday>"
    for wd_name, wd_idx in _WEEKDAYS.items():
        if re.search(rf"\b{wd_name}\b", norm):
            days_ahead = (wd_idx - base_date.weekday()) % 7
            if days_ahead == 0 or re.search(rf"\bnext\s+{wd_name}\b", norm):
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
