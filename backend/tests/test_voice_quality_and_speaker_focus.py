"""
Focused regression tests for Smart Noise Reduction, Conservative Single-Speaker Focus,
Intelligent Noise Warnings, Context Retention, and Booking/OTP Security.
"""

from __future__ import annotations

import json
from typing import Any, Dict, List

import pytest

from app.services.voice.base import (
    AudioFormat,
    AudioOutputPayload,
    TranscriptDeltaPayload,
    VoiceDriver,
    VoiceEventType,
    VoiceServerEvent,
)
from app.services.voice.orchestrator import VoiceSessionOrchestrator
from app.services.voice.voice_quality import (
    NOISE_OR_MULTI_VOICE_WARNING,
    UNCLEAR_SPEECH_WARNING,
    VoiceQualityManager,
)


def test_clean_and_moderate_noise_customer_speech_accepted():
    mgr = VoiceQualityManager(warning_cooldown_seconds=25.0, persistent_noise_seconds=4.0)
    # Moderate background noise reported first
    assert mgr.update_audio_quality("background_noise", noise_floor_rms=0.028, speech_rms=0.03, snr_db=6.0, now=10.0) is None
    # Clear customer speech arrives -> accepted and resets to voice_clear
    dec = mgr.evaluate_user_utterance("Show me 3 BHK villas in Chennai under 2 crores", now=12.0)
    assert dec.action == "accept"
    assert dec.ui_state == "voice_clear"
    assert dec.warning_message is None
    assert mgr.current_state == "voice_clear"


def test_persistent_background_noise_warning_and_cooldown():
    mgr = VoiceQualityManager(warning_cooldown_seconds=25.0, persistent_noise_seconds=4.0)
    assert mgr.update_audio_quality("background_noise", noise_floor_rms=0.04, snr_db=2.0, now=100.0) is None
    assert mgr.update_audio_quality("background_noise", noise_floor_rms=0.04, snr_db=2.0, now=102.0) is None
    w1 = mgr.update_audio_quality("background_noise", noise_floor_rms=0.04, snr_db=2.0, now=104.5)
    assert w1 == NOISE_OR_MULTI_VOICE_WARNING
    # Within cooldown -> no warning loop
    w2 = mgr.update_audio_quality("background_noise", noise_floor_rms=0.04, snr_db=2.0, now=115.0)
    assert w2 is None
    # After cooldown expires -> warning can fire again
    w3 = mgr.update_audio_quality("background_noise", noise_floor_rms=0.04, snr_db=2.0, now=131.0)
    assert w3 == NOISE_OR_MULTI_VOICE_WARNING


def test_unrelated_background_conversation_ignored_without_warning_loop():
    mgr = VoiceQualityManager()
    dec = mgr.evaluate_user_utterance("pass me the water", now=10.0)
    assert dec.action == "ignore_background"
    assert dec.warning_message is None

    dec2 = mgr.evaluate_user_utterance("hold on one second please", now=12.0)
    assert dec2.action == "ignore_background"
    assert dec2.warning_message is None


def test_simultaneous_conflicting_speech_rejected_and_warned():
    mgr = VoiceQualityManager(warning_cooldown_seconds=20.0)
    dec = mgr.evaluate_user_utterance("yes confirm book it no cancel don't book", now=50.0)
    assert dec.action == "warn_multi_voice"
    assert dec.ui_state == "multiple_voices"
    assert dec.warning_message == NOISE_OR_MULTI_VOICE_WARNING

    # Cooldown prevents immediate repeat
    dec2 = mgr.evaluate_user_utterance("[crosstalk] yes book no wait", now=55.0)
    assert dec2.action == "warn_multi_voice"
    assert dec2.warning_message is None


def test_recovery_after_unclear_speech_preserves_flow():
    mgr = VoiceQualityManager(unclear_warning_cooldown_seconds=15.0)
    d1 = mgr.evaluate_user_utterance("[inaudible]", now=10.0)
    assert d1.action == "warn_unclear"
    assert d1.ui_state == "speak_clearly"
    assert d1.warning_message == UNCLEAR_SPEECH_WARNING

    d2 = mgr.evaluate_user_utterance("uh hmm", now=12.0)
    assert d2.action == "warn_unclear"
    assert d2.warning_message is None  # cooldown active

    # Customer speaks clearly -> resumes immediately
    d3 = mgr.evaluate_user_utterance("Show me Olive Villas in Chennai", now=14.0)
    assert d3.action == "accept"
    assert d3.ui_state == "voice_clear"
    assert mgr.consecutive_unclear_count == 0


class _ScriptedVoiceDriver(VoiceDriver):
    provider_name = "mock"

    def __init__(self, events: List[VoiceServerEvent]):
        self._events = events
        self.sent_audio: List[bytes] = []
        self.interrupt_count = 0

    @property
    def model_id(self) -> str:
        return "amazon.nova-2-5-sonic"

    async def start_session(self, session_id: str, system_prompt: str, tools_spec: List[Dict[str, Any]], audio_format: AudioFormat, language: str = "en-US", voice_id: str = "matthew", **kwargs) -> None:
        return None

    async def send_audio_chunk(self, session_id: str, audio_bytes: bytes) -> None:
        self.sent_audio.append(audio_bytes)

    async def send_text_input(self, session_id: str, text: str, role: str = "user") -> None:
        return None

    async def send_tool_result(self, session_id: str, tool_use_id: str, result: Any, is_error: bool = False) -> None:
        return None

    async def interrupt(self, session_id: str) -> None:
        self.interrupt_count += 1

    async def end_session(self, session_id: str) -> None:
        return None

    async def receive_events(self, session_id: str):
        for evt in self._events:
            yield evt


@pytest.mark.asyncio
async def test_orchestrator_filters_ambiguous_speech_protects_booking_and_preserves_audio():
    events = [
        VoiceServerEvent(event_type=VoiceEventType.SESSION_STARTED, session_id="vq_test_1"),
        # Clear turn 1 sets Chennai preference
        VoiceServerEvent(
            event_type=VoiceEventType.TRANSCRIPT_DELTA,
            session_id="vq_test_1",
            transcript_payload=TranscriptDeltaPayload(role="user", delta="Show me villas in Chennai", is_final=True, turn_id="t1"),
        ),
        # Unrelated background chatter must NOT enter transcript or clear preferences
        VoiceServerEvent(
            event_type=VoiceEventType.TRANSCRIPT_DELTA,
            session_id="vq_test_1",
            transcript_payload=TranscriptDeltaPayload(role="user", delta="pass me the water", is_final=True, turn_id="t2"),
        ),
        # Simultaneous conflicting speech must clear any pending booking confirmation and warn
        VoiceServerEvent(
            event_type=VoiceEventType.TRANSCRIPT_DELTA,
            session_id="vq_test_1",
            transcript_payload=TranscriptDeltaPayload(role="user", delta="yes book it no cancel don't book", is_final=True, turn_id="t3"),
        ),
        # Valid assistant audio in turn 4 must NOT be cancelled by noise/warning
        VoiceServerEvent(
            event_type=VoiceEventType.AUDIO_OUTPUT,
            session_id="vq_test_1",
            audio_payload=AudioOutputPayload(audio_bytes=b"\x01\x02" * 160, turn_id="t4"),
        ),
    ]
    driver = _ScriptedVoiceDriver(events)
    orch = VoiceSessionOrchestrator(session_id="vq_test_1", driver=driver, db=None, customer_id=None)
    orch.is_active = True

    sent_texts: List[Dict[str, Any]] = []
    sent_bytes: List[bytes] = []

    async def _send_text(msg: str) -> None:
        sent_texts.append(json.loads(msg))

    async def _send_bytes(b: bytes) -> None:
        sent_bytes.append(b)

    await orch.run_pipeline(send_text=_send_text, send_bytes=_send_bytes)

    # Clear turn 1 entered transcript & set preference
    assert any("Show me villas in Chennai" in t for t in orch.transcript_entries)
    assert orch.session_state.requirements.preferred_city == "Chennai"
    # Background chatter was excluded from transcript
    assert not any("pass me the water" in t for t in orch.transcript_entries)
    # Simultaneous conflicting speech emitted multi-voice warning & did not corrupt preferences
    assert any(m.get("type") == "voice_quality_warning" and m.get("state") == "multiple_voices" for m in sent_texts)
    # Assistant audio in t4 was forwarded cleanly (not cancelled)
    assert len(sent_bytes) == 1 and len(sent_bytes[0]) == 320

    # Verify simultaneous conflicting speech also clears an active AWAITING_CONFIRMATION proposal
    driver2 = _ScriptedVoiceDriver([
        VoiceServerEvent(
            event_type=VoiceEventType.TRANSCRIPT_DELTA,
            session_id="vq_test_2",
            transcript_payload=TranscriptDeltaPayload(role="user", delta="yes book it no cancel don't book", is_final=True, turn_id="t5"),
        ),
    ])
    orch2 = VoiceSessionOrchestrator(session_id="vq_test_2", driver=driver2, db=None, customer_id=None)
    orch2.is_active = True
    orch2.booking_confirmation.state = "AWAITING_CONFIRMATION"
    orch2.booking_confirmation.proposal_id = "prop_123"
    await orch2.run_pipeline(send_text=_send_text, send_bytes=_send_bytes)
    assert orch2.booking_confirmation.state != "AWAITING_CONFIRMATION"


@pytest.mark.asyncio
async def test_orchestrator_booking_otp_pauses_audio_and_skips_noise_warnings():
    driver = _ScriptedVoiceDriver([])
    orch = VoiceSessionOrchestrator(session_id="vq_otp_pause", driver=driver, db=None, customer_id=None)
    orch.is_active = True
    orch._booking_otp_issuing = True

    # Incoming audio during booking OTP is replaced with silence frames
    await orch.handle_incoming_audio(b"\x12\x34" * 100)
    assert len(driver.sent_audio) == 1
    assert driver.sent_audio[0] == bytes(200)

    # Noise warnings do not fire while booking OTP modal is active
    sent_texts: List[str] = []

    async def _send_text(msg: str) -> None:
        sent_texts.append(msg)

    orch.voice_quality._noise_started_at = 0.0
    await orch.handle_audio_quality({"state": "background_noise", "noise_floor_rms": 0.05}, send_text=_send_text)
    assert sent_texts == []
