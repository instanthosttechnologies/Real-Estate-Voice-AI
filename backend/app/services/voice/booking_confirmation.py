import copy
import re
import uuid
from time import monotonic
from typing import Any, Optional
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo


class BookingConfirmationGate:
    """Session-scoped approval state machine for one immutable appointment request."""

    CONFIRMATION_QUESTION = "Shall I confirm your appointment?"
    CONFIRMATION_QUESTION_EQUIVALENTS = (
        "shall i confirm your appointment",
        "shall i confirm this visit",
        "shall i confirm your visit",
        "shall i confirm this appointment",
        "would you like me to confirm your appointment",
        "would you like me to confirm your visit",
        "shall i go ahead and book your visit",
        "should i finalize your site visit",
        "please say yes or confirmed to finalize your visit",
    )

    POSITIVE = {
        "yes",
        "yeah",
        "sure yes",
        "yes sure",
        "sure please confirm",
        "sure go ahead",
        "sure book it",
        "yes please",
        "okay",
        "ok",
        "confirm",
        "confirmed",
        "yeah confirmed",
        "yes confirmed",
        "please confirm",
        "perfect confirm it",
        "yes confirm",
        "yeah confirm",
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
        "yeah book this confirm",
        "yes book this confirm",
        "book this confirm",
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
        r"what if|but|cannot|cant|dont|wont|didnt|wouldnt|shouldnt|couldnt|isnt|arent|"
        r"nahi|nahin|na|ruko|radd|badlo|badal|alag|dusra|shayad|baad)\b"
    )

    POSITIVE_HINDI = {
        "हाँ", "हां", "जी हाँ", "जी हां", "हाँ जी", "हां जी",
        "पक्का", "बिल्कुल", "कन्फर्म", "कन्फर्म कर दीजिए", "कन्फर्म कर दो",
        "बुक कर दीजिए", "बुक कर दो", "बुक कीजिए", "ठीक है बुक कर दो",
        "हाँ बुक कर दीजिए", "हाँ बुक कर दो", "हाँ कन्फर्म कर दीजिए",
        "हाँ कन्फर्म", "जी हाँ कन्फर्म", "जी हाँ बुक कर दीजिए",
        "haan", "ha", "ji haan", "haan ji", "pakka", "bilkul",
        "haan confirm", "haan book kar do", "haan book kar dijiye",
        "confirm kar do", "confirm kar dijiye", "book kar do", "book kar dijiye",
        "theek hai book kar do", "ji haan confirm", "ji haan book kar dijiye",
    }

    NEGATIVE_HINDI_TERMS = (
        "नहीं", "नही", "ना", "मत", "रुको", "रद्द", "कैंसल",
        "बदलो", "बदल", "अलग", "दूसरा", "सोचता", "बाद में", "शायद",
        "लेकिन", "परंतु", "पर ",
    )

    def __init__(self):
        self.state: str = "IDLE"
        self.proposal_id: Optional[str] = None
        self.pending: Optional[dict[str, Any]] = None
        self.created_at = 0.0
        self.created_at_utc: Optional[datetime] = None
        self.expires_at_utc: Optional[datetime] = None
        self.proposed_turn = None
        self.confirmation_asked = False
        self.approved_turn = None
        self._assistant_buffers: dict[str, str] = {}
        self.max_age_seconds = 180
        self.last_rejection_reason: Optional[str] = None
        self.last_classification: Optional[str] = None
        self.last_normalized_text: Optional[str] = None
        self.not_asked_attempts: int = 0

    @staticmethod
    def normalize(text: str) -> str:
        value = str(text or "").lower().replace("\u2019", "'")

        value = re.sub(r"\bit's\b", "it is", value)
        value = re.sub(r"\bthat's\b", "that is", value)
        value = re.sub(r"\bdon't\b", "do not", value)
        value = re.sub(r"\bwon't\b", "will not", value)
        value = re.sub(r"\bcan't\b", "cannot", value)
        value = re.sub(r"\bdidn't\b", "did not", value)
        value = re.sub(r"\bwouldn't\b", "would not", value)
        value = re.sub(r"\bshouldn't\b", "should not", value)
        value = re.sub(r"\bcouldn't\b", "could not", value)
        value = re.sub(r"\bisn't\b", "is not", value)
        value = re.sub(r"\baren't\b", "are not", value)
        value = re.sub(r"\bhaven't\b", "have not", value)
        value = re.sub(r"\bhasn't\b", "has not", value)

        # Collapse accidental spaces around colons in clock times (e.g., "04: 00 PM" -> "04:00 PM").
        value = re.sub(r"\b(\d{1,2})\s*:\s*(\d{2})\b", r"\1:\2", value)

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
    def _normalize_spoken_datetime_words(cls, normalized_text: str) -> str:
        """Convert spoken digit/cardinal date & time tokens (e.g. 'twenty twenty six twelve eleven',
        'three zero zero pm') into canonical space-separated digits for readback matching."""
        word_map = {
            "zero": "0", "oh": "0", "one": "1", "two": "2", "three": "3", "four": "4",
            "five": "5", "six": "6", "seven": "7", "eight": "8", "nine": "9",
            "ten": "10", "eleven": "11", "twelve": "12", "thirteen": "13", "fourteen": "14",
            "fifteen": "15", "sixteen": "16", "seventeen": "17", "eighteen": "18", "nineteen": "19",
            "twenty": "20", "thirty": "30", "forty": "40", "fifty": "50",
        }
        tokens = normalized_text.split()
        out: list[str] = []
        i = 0
        while i < len(tokens):
            tok = tokens[i]
            # Handle "twenty twenty six" -> "2026" or "twenty one" -> "21"
            if tok in {"twenty", "thirty", "forty", "fifty"} and i + 1 < len(tokens) and tokens[i + 1] in {
                "one", "two", "three", "four", "five", "six", "seven", "eight", "nine"
            }:
                if tok == "twenty" and tokens[i + 1] == "twenty" and i + 2 < len(tokens):
                    # Wait: 'twenty twenty six' handled below
                    pass
                else:
                    combined_val = int(word_map[tok]) + int(word_map[tokens[i + 1]])
                    out.append(str(combined_val))
                    i += 2
                    continue
            if tok == "twenty" and i + 2 < len(tokens) and tokens[i + 1] == "twenty" and tokens[i + 2] in word_map:
                out.append("202" + word_map[tokens[i + 2]])
                i += 3
                continue
            if tok in word_map:
                out.append(word_map[tok])
            else:
                out.append(tok)
            i += 1
        result = " ".join(out)
        # Collapse "3 0 0 pm" -> "3 pm", "0 3 0 0 pm" -> "3 pm", "3 00 pm" -> "3 pm"
        result = re.sub(r"\b0?([1-9]|1[0-2])\s+0\s+0\s+([ap]m)\b", r"\1 \2", result)
        result = re.sub(r"\b0?([1-9]|1[0-2])\s+00\s+([ap]m)\b", r"\1 \2", result)
        return result

    @classmethod
    def _proposal_was_read_back(cls, normalized_text: str, proposal: dict[str, Any]) -> bool:
        spoken_norm = cls._normalize_spoken_datetime_words(normalized_text)
        property_name = cls.normalize(proposal.get("property_name", ""))
        if not property_name or (property_name not in normalized_text and property_name not in spoken_norm):
            return False

        try:
            requested_date = datetime.strptime(
                str(proposal.get("visit_date", "")), "%Y-%m-%d"
            ).date()
        except (TypeError, ValueError):
            return False

        date_forms = {
            requested_date.isoformat(),
            requested_date.strftime("%Y %m %d"),
            requested_date.strftime("%B %d, %Y"),
            requested_date.strftime("%B %d"),
            requested_date.strftime("%b %d"),
            f"{requested_date.day} {requested_date.strftime('%B')}",
            f"{requested_date.day} {requested_date.strftime('%b')}",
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
        date_was_read_back = any(
            value and (value in normalized_text or value in spoken_norm)
            for value in date_forms
        )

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
            cls.normalize(value) in normalized_text or cls.normalize(value) in spoken_norm
            for value in time_forms
        )
        return date_was_read_back and time_was_read_back

    def clear(self) -> None:
        self.state = "IDLE"
        self.proposal_id = None
        self.pending = None
        self.created_at = 0.0
        self.created_at_utc = None
        self.expires_at_utc = None
        self.proposed_turn = None
        self.confirmation_asked = False
        self.approved_turn = None
        self._assistant_buffers.clear()
        self.not_asked_attempts = 0

    def mark_checking_availability(self) -> None:
        if self.state in {"IDLE", "FAILED", "CANCELLED", "CONFIRMED"}:
            self.state = "CHECKING_AVAILABILITY"

    def mark_confirmed(self) -> None:
        self.state = "CONFIRMED"
        self.pending = None
        self.confirmation_asked = False

    def mark_failed(self) -> None:
        self.state = "FAILED"
        self.pending = None
        self.confirmation_asked = False

    def mark_cancelled(self) -> None:
        self.state = "CANCELLED"
        self.pending = None
        self.confirmation_asked = False
        self.approved_turn = None
        self._assistant_buffers.clear()
        self.not_asked_attempts = 0

    def expired(self) -> bool:
        return (
            self.pending is not None
            and monotonic() - self.created_at
            > self.max_age_seconds
        )

    def prepare(self, arguments, turn_id):
        if self.state in {"COMMITTING", "CONFIRMED"} or self.approved_turn is not None:
            return
        # Do not overwrite an identical active proposal that is already awaiting confirmation.
        if (
            self.pending is not None
            and self.state == "AWAITING_CONFIRMATION"
            and not self.expired()
            and str(self.pending.get("project_id") or "") == str(arguments.get("project_id") or "")
            and str(self.pending.get("visit_date") or "") == str(arguments.get("visit_date") or "")
            and str(self.pending.get("visit_time") or "") == str(arguments.get("visit_time") or "")
        ):
            self.proposed_turn = turn_id
            return
        self.clear()

        self.state = "AWAITING_CONFIRMATION"
        self.proposal_id = uuid.uuid4().hex[:12]
        now_utc = datetime.now(timezone.utc)
        self.created_at_utc = now_utc
        self.expires_at_utc = now_utc + timedelta(seconds=self.max_age_seconds)
        self.pending = copy.deepcopy(arguments)
        self.pending["proposal_id"] = self.proposal_id
        self.pending["created_at"] = now_utc.isoformat()
        self.pending["expires_at"] = self.expires_at_utc.isoformat()
        self.pending["execution_status"] = self.state
        if " - " in str(self.pending.get("visit_time") or ""):
            parts = [p.strip() for p in str(self.pending["visit_time"]).split("-", 1)]
            self.pending.setdefault("start_time", parts[0])
            self.pending.setdefault("end_time", parts[1])
        self.created_at = monotonic()
        self.proposed_turn = turn_id
        self.last_rejection_reason = None

    def observe_assistant(self, text, turn_id):
        if self.expired():
            self.clear()

        if self.pending is None or self.state != "AWAITING_CONFIRMATION":
            return

        if turn_id != self.proposed_turn:
            return

        chunk = str(text or "").strip()
        if not chunk:
            return

        turn_key = str(turn_id or "")
        prev = self._assistant_buffers.get(turn_key, "")
        if not prev:
            combined = chunk
        elif chunk.startswith(prev):
            combined = chunk
        elif prev.endswith(chunk) or chunk in prev:
            combined = prev
        else:
            combined = f"{prev} {chunk}"
        self._assistant_buffers[turn_key] = combined

        question = self.normalize(
            self.pending.get(
                "confirmation_question",
                self.CONFIRMATION_QUESTION,
            )
        )

        normalized = self.normalize(combined)

        original_read_back = True
        original = self.pending.get("original_appointment")
        if isinstance(original, dict):
            original_read_back = self._proposal_was_read_back(
                normalized,
                original,
            )

        question_asked = (
            question in normalized
            or any(eq in normalized for eq in self.CONFIRMATION_QUESTION_EQUIVALENTS)
        )
        if (
            question_asked
            and self._proposal_was_read_back(normalized, self.pending)
            and original_read_back
        ):
            self.confirmation_asked = True
            self.not_asked_attempts = 0

    def observe_customer(self, text, turn_id) -> bool:
        self.last_rejection_reason = None
        self.last_classification = None
        if self.expired():
            self.last_rejection_reason = "proposal_expired"
            self.clear()

        if self.pending is None:
            self.last_rejection_reason = self.last_rejection_reason or "no_pending_proposal"
            return False

        if not self.confirmation_asked:
            self.not_asked_attempts += 1
            if self.not_asked_attempts >= 5:
                self.last_rejection_reason = "confirmation_presentation_failed"
                self.clear()
            else:
                self.last_rejection_reason = "confirmation_not_asked"
            return False

        if turn_id == self.proposed_turn:
            self.last_rejection_reason = "same_turn_as_proposal"
            return False

        normalized = " ".join(
            self.normalize(text).split()
        )
        self.last_normalized_text = normalized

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

        raw_clean = " ".join(re.sub(r"[।.,!?]+", " ", str(text or "").strip().lower()).split())
        has_hindi_negative = any(term in raw_clean for term in self.NEGATIVE_HINDI_TERMS)
        hindi_explicit_approval = raw_clean in self.POSITIVE_HINDI

        explicit_approval = (
            normalized in self.POSITIVE
            or normalized in {"yes", "yeah", "yep", "sure", "okay", "ok", "confirm", "confirmed"}
            or bool(re.fullmatch(r"(?:yes|yeah|yep|okay|ok|sure)\s+(?:please\s+)?(?:confirm|book(?:\s+it)?)", normalized))
            or bool(re.fullmatch(r"(?:yes|yeah|yep)\s+(?:it is|it s)\s+confirmed", normalized))
            or bool(re.fullmatch(r"(?:go ahead|please|yes please)\s+(?:and\s+)?(?:confirm|book(?:\s+it|\s+this(?:\s+appointment)?)?)", normalized))
            or hindi_explicit_approval
        )

        if explicit_approval and not self.NEGATIVE_OR_CHANGE.search(normalized) and not has_hindi_negative and "?" not in raw_text:
            self.last_classification = "positive"
            self.last_rejection_reason = None
            self.approved_turn = turn_id
            return True

        # Non-negative soft acknowledgements (e.g. "Perfect.", "Alright.", "Sounds good.")
        # must not approve a booking, nor should they destroy an active pending proposal.
        soft_ack = normalized in {
            "perfect",
            "alright",
            "all right",
            "sounds good",
            "great",
            "fine",
            "good",
            "nice",
        }
        if soft_ack and not self.NEGATIVE_OR_CHANGE.search(normalized) and "?" not in raw_text:
            self.last_classification = "soft_ack"
            self.last_rejection_reason = "soft_acknowledgement_only"
            return False

        if self.NEGATIVE_OR_CHANGE.search(normalized) or has_hindi_negative:
            self.last_classification = "negative_or_change"
            self.last_rejection_reason = "negative_or_change"
            self.mark_cancelled()
            return False

        # Any correction, rejection or unrelated response
        # invalidates the previous request.
        self.last_classification = "other"
        self.last_rejection_reason = "not_explicit_approval"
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

        # Approval is single-use; transition to COMMITTING until persistence settles.
        self.clear()
        self.state = "COMMITTING"

        return approved
