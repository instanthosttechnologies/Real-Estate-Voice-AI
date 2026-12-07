import copy
import re
from time import monotonic
from typing import Any, Optional
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo


class BookingConfirmationGate:
    """Session-scoped approval for one immutable appointment request."""

    CONFIRMATION_QUESTION = "Shall I confirm your appointment?"

    POSITIVE = {
        "yes",
        "yeah",
        "yes please",
        "okay",
        "ok",
        "confirm",
        "confirmed",
        "please confirm",
        "yes confirm",
        "yes please confirm",
        "confirm it",
        "yes confirm it",
        "okay confirm it",
        "yes book it",
        "okay book it",
        "ok book it",
        "book it",
        "please book it",
        "go ahead",
        "yes go ahead",
        "yes please book it",
        "yes that is correct",
        "yeah confirm book this",
        "yes book this",
        "yes please book this",
        "yeah book this",
        "confirm book this",
        "please book this",
        "yes book this appointment",
        "yeah confirm it",
        "yes confirm this appointment",
        "confirm this appointment",
        "yeah it is confirmed",
        "please book this appointment",
        "go ahead and confirm",
        "yes confirm my appointment",
        "yeah please confirm",
        "yes it is confirmed",
    }

    NEGATIVE_OR_CHANGE = re.compile(
        r"\b(?:no|not|never|wait|hold on|cancel|stop|change|changed|"
        r"move|reschedule|different|another|instead|think|later|maybe|"
        r"what if|but)\b"
    )

    def __init__(self):
        self.pending: Optional[dict[str, Any]] = None
        self.created_at = 0.0
        self.proposed_turn = None
        self.confirmation_asked = False
        self.approved_turn = None
        self.max_age_seconds = 180

    @staticmethod
    def normalize(text: str) -> str:
        value = str(text or "").lower().replace("\u2019", "'")

        value = re.sub(r"\bit's\b", "it is", value)
        value = re.sub(r"\bthat's\b", "that is", value)

        # Nova Sonic may transcribe AM/PM as separate letters.
        value = re.sub(
            r"\b([ap])[\s.]+m\.?\b",
            r"\1m",
            value,
        )

        # Normalize numeric clock values while retaining
        # the exact hour and minute.
        value = re.sub(
            r"\b0?([1-9]|1[0-2]):00\s*([ap]m)\b",
            r"\1 \2",
            value,
        )

        value = re.sub(
            r"\b0([1-9])(?=:\d{2}\b|\s+[ap]m\b)",
            r"\1",
            value,
        )

        value = re.sub(
            r"\b(\d+)(?:st|nd|rd|th)\b",
            r"\1",
            value,
        )

        value = re.sub(
            r"[^a-z0-9 ]+",
            " ",
            value,
        )

        return " ".join(value.split())

    @classmethod
    def _proposal_was_read_back(cls, normalized_text: str, proposal: dict[str, Any]) -> bool:
        property_name = cls.normalize(proposal.get("property_name", ""))
        if not property_name or property_name not in normalized_text:
            return False

        try:
            requested_date = datetime.strptime(
                str(proposal.get("visit_date", "")), "%Y-%m-%d"
            ).date()
        except (TypeError, ValueError):
            return False

        date_forms = {
            requested_date.isoformat(),
            requested_date.strftime("%B %d, %Y"),
            requested_date.strftime("%B %d"),
            requested_date.strftime("%b %d"),
        }
        ordinal_words = {
            1: "first", 2: "second", 3: "third", 4: "fourth", 5: "fifth",
            6: "sixth", 7: "seventh", 8: "eighth", 9: "ninth", 10: "tenth",
            11: "eleventh", 12: "twelfth", 13: "thirteenth", 14: "fourteenth",
            15: "fifteenth", 16: "sixteenth", 17: "seventeenth", 18: "eighteenth",
            19: "nineteenth", 20: "twentieth", 21: "twenty first", 22: "twenty second",
            23: "twenty third", 24: "twenty fourth", 25: "twenty fifth",
            26: "twenty sixth", 27: "twenty seventh", 28: "twenty eighth",
            29: "twenty ninth", 30: "thirtieth", 31: "thirty first",
        }
        day_word = ordinal_words.get(requested_date.day)
        if day_word:
            date_forms.add(f"{requested_date.strftime('%B')} {day_word}")
            date_forms.add(f"{requested_date.strftime('%b')} {day_word}")
        date_forms = {cls.normalize(value) for value in date_forms}
        date_forms |= {
            re.sub(r"\b0(\d)\b", r"\1", value)
            for value in date_forms
        }
        local_today = datetime.now(ZoneInfo("Asia/Kolkata")).date()
        if requested_date == local_today + timedelta(days=1):
            date_forms.add("tomorrow")
        elif requested_date == local_today:
            date_forms.add("today")
        date_was_read_back = any(value and value in normalized_text for value in date_forms)

        raw_start = str(proposal.get("visit_time", "")).split("-")[0].strip()
        try:
            start = datetime.strptime(raw_start, "%I:%M %p")
        except ValueError:
            try:
                start = datetime.strptime(raw_start, "%I %p")
            except ValueError:
                return False

        hour = start.strftime("%I").lstrip("0")
        minute = start.strftime("%M")
        meridiem = start.strftime("%p").lower()
        if minute == "00":
            time_forms = {
                f"{hour} {meridiem}",
                f"{hour}:00 {meridiem}",
            }
        else:
            time_forms = {
                f"{hour}:{minute} {meridiem}",
            }
        hour_words = {
            1: "one", 2: "two", 3: "three", 4: "four", 5: "five", 6: "six",
            7: "seven", 8: "eight", 9: "nine", 10: "ten", 11: "eleven", 12: "twelve",
        }
        spoken_hour = hour_words.get(start.hour % 12 or 12)
        if spoken_hour:
            if minute == "00":
                time_forms.add(f"{spoken_hour} {meridiem}")
            if minute != "00":
                minute_words = {15: "fifteen", 30: "thirty", 45: "forty five"}
                spoken_minute = minute_words.get(int(minute))
                if spoken_minute:
                    time_forms.add(f"{spoken_hour} {spoken_minute} {meridiem}")
        time_was_read_back = any(
            cls.normalize(value) in normalized_text
            for value in time_forms
        )
        return date_was_read_back and time_was_read_back

    def clear(self) -> None:
        self.pending = None
        self.created_at = 0.0
        self.proposed_turn = None
        self.confirmation_asked = False
        self.approved_turn = None

    def expired(self) -> bool:
        return (
            self.pending is not None
            and monotonic() - self.created_at
            > self.max_age_seconds
        )

    def prepare(self, arguments, turn_id):
        self.clear()

        self.pending = copy.deepcopy(arguments)
        self.created_at = monotonic()
        self.proposed_turn = turn_id

    def observe_assistant(self, text, turn_id):
        if self.expired():
            self.clear()

        if self.pending is None:
            return

        if turn_id != self.proposed_turn:
            return

        question = self.normalize(
            self.pending.get(
                "confirmation_question",
                self.CONFIRMATION_QUESTION,
            )
        )

        normalized = self.normalize(text)

        original_read_back = True
        original = self.pending.get("original_appointment")
        if isinstance(original, dict):
            original_read_back = self._proposal_was_read_back(
                normalized,
                original,
            )

        if (
            question in normalized
            and self._proposal_was_read_back(normalized, self.pending)
            and original_read_back
        ):
            self.confirmation_asked = True

    def observe_customer(self, text, turn_id) -> bool:
        if self.expired():
            self.clear()

        if self.pending is None:
            return False

        if not self.confirmation_asked:
            self.clear()
            return False

        if turn_id == self.proposed_turn:
            return False

        normalized = " ".join(
            self.normalize(text).split()
        )

        raw_text = str(text or "").strip().lower()
        action = self.pending.get("action")
        if action in {"reschedule", "cancel"}:
            action_word = "reschedule" if action == "reschedule" else "cancel"
            explicit_approval = bool(
                re.fullmatch(
                    rf"(?:yes|yeah|yep|okay|ok|sure)\s+(?:please\s+)?(?:confirm|approve|{action_word})(?:\s+(?:it|this|my appointment))?",
                    normalized,
                )
                or re.fullmatch(
                    rf"(?:please\s+)?(?:confirm|approve|{action_word})\s+(?:it|this|my appointment)",
                    normalized,
                )
            )
            negative_or_change = re.search(
                r"\b(?:no|not|never|wait|hold on|stop|change|changed|move|different|instead|think|later|maybe|what if|but)\b",
                normalized,
            )
            if explicit_approval and not negative_or_change and "?" not in raw_text:
                self.approved_turn = turn_id
                return True
            self.clear()
            return False

        explicit_approval = (
            normalized in self.POSITIVE
            or normalized in {"yes", "yeah", "yep", "sure", "okay", "ok", "confirm", "confirmed"}
            or bool(re.fullmatch(r"(?:yes|yeah|yep|okay|ok|sure)\s+(?:please\s+)?(?:confirm|book(?:\s+it)?)", normalized))
            or bool(re.fullmatch(r"(?:yes|yeah|yep)\s+(?:it is|it s)\s+confirmed", normalized))
            or bool(re.fullmatch(r"(?:go ahead|please|yes please)\s+(?:and\s+)?(?:confirm|book(?:\s+it|\s+this(?:\s+appointment)?)?)", normalized))
        )

        if explicit_approval and not self.NEGATIVE_OR_CHANGE.search(normalized) and "?" not in raw_text:
            self.approved_turn = turn_id
            return True

        # Any correction, rejection or unrelated response
        # invalidates the previous request.
        self.clear()
        return False

    def consume(self, turn_id):
        if self.expired():
            self.clear()

        if (
            self.pending is None
            or not self.confirmation_asked
            or self.approved_turn is None
            or self.approved_turn != turn_id
        ):
            return None

        approved = copy.deepcopy(self.pending)

        # Approval is single-use.
        self.clear()

        return approved
