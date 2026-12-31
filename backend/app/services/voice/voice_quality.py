"""
Voice Quality, Conservative Single-Speaker Focus, and Intelligent Noise Warning Manager.

Important architectural boundary:
- Uses browser/DSP signal telemetry (RMS noise floor, SNR, speech energy) and
  deterministic transcript/intent heuristics.
- Does NOT perform biometric voice authentication or permanent voiceprints.
- Never allows ambiguous, noisy, or simultaneous speech to trigger booking,
  cancellation, rescheduling, profile mutations, or OTP verification.
"""

from __future__ import annotations

from dataclasses import dataclass
import re
import time
from typing import Optional


NOISE_OR_MULTI_VOICE_WARNING = (
    "I can hear background noise or multiple voices around you. "
    "Please move to a quieter place or speak closer to your microphone so I can assist you clearly."
)

UNCLEAR_SPEECH_WARNING = (
    "I'm sorry, I couldn't hear you clearly. Could you please repeat that?"
)

_NOISE_MARKERS_RE = re.compile(
    r"^(?:\[?(?:inaudible|noise|unintelligible|crosstalk|overlapping|silence|static|music|cough|laughter)\]?|\.{2,}|[-_?!.,\s]+)$",
    re.IGNORECASE,
)

_FILLER_ONLY_RE = re.compile(
    r"^(?:uh+|um+|hmm+|hm+|ah+|eh+|oh+|mm+|er+|huh+|mmm+)(?:\s+(?:uh+|um+|hmm+|hm+|ah+|eh+|oh+|mm+|er+|huh+))*$",
    re.IGNORECASE,
)

_BACKGROUND_CHATTER_RE = re.compile(
    r"^(?:pass\s+(?:me\s+)?the\s+\w+|hey\s+(?:bro|man|dude|guys)|hold\s+on\s+(?:(?:a|one)\s+)?(?:sec|second|minute)(?:\s+please)?|"
    r"one\s+second\s+please|excuse\s+me|tell\s+(?:him|her|them)\b.*|call\s+(?:me|him|her)\s+later|"
    r"what\s+time\s+is\s+it|turn\s+(?:off|down)\s+the\s+(?:fan|tv|ac)|did\s+you\s+eat)\b[.!?]*$",
    re.IGNORECASE,
)

_REAL_ESTATE_OR_DIALOG_INTENT_RE = re.compile(
    r"\b(?:property|properties|villa|villas|apartment|apartments|flat|flats|plot|plots|bhk|"
    r"budget|price|cost|lakh|lakhs|crore|crores|chennai|bangalore|bengaluru|hyderabad|mumbai|pune|"
    r"visit|book|booking|appointment|schedule|reschedule|cancel|confirm|yes|no|sure|okay|ok|"
    r"amenities|pool|gym|parking|location|area|sqft|square|image|images|photo|photos|picture|pictures|"
    r"pdf|visiting\s+id|advisor|hello|hi|help|show|find|search|compare|select|details|floor)\b",
    re.IGNORECASE,
)

_SIMULTANEOUS_CONFLICT_RE = re.compile(
    r"(?:\[(?:crosstalk|overlapping)\]|"
    r"\b(?:yes(?!,?\s+but\b)|confirm|book\s+it)\b.*\b(?:no|don't\s+book|stop|wait\s+no)\b|"
    r"\b(?:confirm|book\s+it)\b.*\bcancel\b|"
    r"\b(?:no|don't\s+book)\b.*\b(?:yes|confirm|book\s+it)\b)",
    re.IGNORECASE,
)


@dataclass
class UtteranceQualityDecision:
    """Result of evaluating a finalized user utterance."""

    action: str  # "accept" | "ignore_background" | "warn_unclear" | "warn_multi_voice"
    ui_state: str  # "voice_clear" | "background_noise" | "multiple_voices" | "speak_clearly"
    warning_message: Optional[str] = None
    reason: str = ""


class VoiceQualityManager:
    """Tracks live microphone quality telemetry and guards against noisy/ambiguous turns."""

    def __init__(
        self,
        warning_cooldown_seconds: float = 25.0,
        unclear_warning_cooldown_seconds: float = 15.0,
        persistent_noise_seconds: float = 4.5,
    ) -> None:
        self.warning_cooldown_seconds = max(1.0, float(warning_cooldown_seconds))
        self.unclear_warning_cooldown_seconds = max(1.0, float(unclear_warning_cooldown_seconds))
        self.persistent_noise_seconds = max(1.0, float(persistent_noise_seconds))

        self.current_state: str = "voice_clear"
        self.last_noise_floor_rms: float = 0.0
        self.last_speech_rms: float = 0.0
        self.last_snr_db: float = 20.0

        self._noise_started_at: Optional[float] = None
        self._last_noise_warning_at: float = -1e9
        self._last_unclear_warning_at: float = -1e9
        self._last_clear_utterance_at: float = 0.0
        self.consecutive_unclear_count: int = 0
        self.warnings_emitted: int = 0

    def update_audio_quality(
        self,
        state: str,
        noise_floor_rms: float = 0.0,
        speech_rms: float = 0.0,
        snr_db: float = 20.0,
        now: Optional[float] = None,
    ) -> Optional[str]:
        """Updates signal telemetry and returns a spoken warning only if persistent noise warrants it."""
        ts = time.monotonic() if now is None else float(now)
        normalized_state = str(state or "voice_clear").strip().lower()
        if normalized_state not in {"voice_clear", "background_noise", "multiple_voices", "speak_clearly"}:
            normalized_state = "voice_clear"

        self.current_state = normalized_state
        self.last_noise_floor_rms = max(0.0, float(noise_floor_rms or 0.0))
        self.last_speech_rms = max(0.0, float(speech_rms or 0.0))
        self.last_snr_db = float(snr_db if snr_db is not None else 20.0)

        if normalized_state in {"background_noise", "multiple_voices"}:
            if self._noise_started_at is None:
                self._noise_started_at = ts
            elapsed_noise = ts - self._noise_started_at
            recently_clear = (ts - self._last_clear_utterance_at) < 3.0 if self._last_clear_utterance_at > 0 else False
            if (
                elapsed_noise >= self.persistent_noise_seconds
                and not recently_clear
                and (ts - self._last_noise_warning_at) >= self.warning_cooldown_seconds
            ):
                self._last_noise_warning_at = ts
                self.warnings_emitted += 1
                return NOISE_OR_MULTI_VOICE_WARNING
        else:
            self._noise_started_at = None

        return None

    def evaluate_user_utterance(
        self,
        text: str,
        now: Optional[float] = None,
    ) -> UtteranceQualityDecision:
        """
        Conservatively classifies a finalized user transcript.
        Clear customer speech is always accepted; only genuinely unclear,
        unrelated background chatter, or simultaneous conflicting speech is gated.
        """
        ts = time.monotonic() if now is None else float(now)
        cleaned = re.sub(r"\s+", " ", str(text or "")).strip()

        # 1. Explicit simultaneous / overlapping conflicting instructions
        if _SIMULTANEOUS_CONFLICT_RE.search(cleaned):
            self.current_state = "multiple_voices"
            warning = None
            if (ts - self._last_noise_warning_at) >= self.warning_cooldown_seconds:
                self._last_noise_warning_at = ts
                self.warnings_emitted += 1
                warning = NOISE_OR_MULTI_VOICE_WARNING
            return UtteranceQualityDecision(
                action="warn_multi_voice",
                ui_state="multiple_voices",
                warning_message=warning,
                reason="overlapping_or_conflicting_speech",
            )

        # 2. Empty, noise markers, or filler-only non-speech
        # Preserve Devanagari (\u0900-\u097F) and Indic scripts so pure Hindi utterances
        # are never misclassified as empty/unclear speech.
        alpha_chars = re.sub(r"[^A-Za-z0-9\u0900-\u097F]", "", cleaned)
        if (
            not cleaned
            or len(alpha_chars) <= 1
            or _NOISE_MARKERS_RE.match(cleaned)
            or _FILLER_ONLY_RE.match(cleaned)
        ):
            self.consecutive_unclear_count += 1
            self.current_state = "speak_clearly"
            warning = None
            if (ts - self._last_unclear_warning_at) >= self.unclear_warning_cooldown_seconds:
                self._last_unclear_warning_at = ts
                self.warnings_emitted += 1
                warning = UNCLEAR_SPEECH_WARNING
            return UtteranceQualityDecision(
                action="warn_unclear",
                ui_state="speak_clearly",
                warning_message=warning,
                reason="unclear_or_non_speech_transcript",
            )

        # 3. Unrelated nearby background chatter (no real-estate/dialog intent)
        if _BACKGROUND_CHATTER_RE.match(cleaned) and not _REAL_ESTATE_OR_DIALOG_INTENT_RE.search(cleaned):
            return UtteranceQualityDecision(
                action="ignore_background",
                ui_state="background_noise" if self.current_state == "voice_clear" else self.current_state,
                warning_message=None,
                reason="unrelated_background_chatter",
            )

        # 4. Low-SNR short ambiguous fragment when noise floor is high
        if (
            self.current_state in {"background_noise", "multiple_voices"}
            and self.last_snr_db < 4.0
            and len(cleaned.split()) <= 2
            and not _REAL_ESTATE_OR_DIALOG_INTENT_RE.search(cleaned)
        ):
            self.consecutive_unclear_count += 1
            self.current_state = "speak_clearly"
            warning = None
            if (ts - self._last_unclear_warning_at) >= self.unclear_warning_cooldown_seconds:
                self._last_unclear_warning_at = ts
                self.warnings_emitted += 1
                warning = UNCLEAR_SPEECH_WARNING
            return UtteranceQualityDecision(
                action="warn_unclear",
                ui_state="speak_clearly",
                warning_message=warning,
                reason="low_snr_short_fragment",
            )

        # 5. Clear customer utterance -> accept and resume normal flow
        self.consecutive_unclear_count = 0
        self._last_clear_utterance_at = ts
        self._noise_started_at = None
        self.current_state = "voice_clear"
        return UtteranceQualityDecision(
            action="accept",
            ui_state="voice_clear",
            warning_message=None,
            reason="clear_customer_speech",
        )
