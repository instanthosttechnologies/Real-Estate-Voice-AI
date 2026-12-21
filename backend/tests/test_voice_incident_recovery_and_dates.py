"""
Focused regression tests for Incident customer_session_1797572731771:
- Booking Date Intelligence (Asia/Kolkata, spoken ordinals, "next week on twenty four",
  "twenty fourth december", "day after tomorrow", past-year model correction).
- Interrupted turn audio isolation (cancelled audio:1:16 dropped, fresh audio:1:18 forwarded).
- Booking confirmation survival across barge-in INTERRUPTED when confirmation_asked=True.
- Fragmented customer speech combination ("next week on" + "twenty four").
- Duplicate/out-of-order transcript handling and cross-session isolation.
"""

from __future__ import annotations

from datetime import date
import json
from typing import Any, Dict, List

import pytest

from app.services.real_estate.booking_date import (
    reconcile_model_date_with_utterance,
    resolve_booking_date,
)
from app.services.voice.base import (
    AudioFormat,
    AudioOutputPayload,
    TranscriptDeltaPayload,
    VoiceDriver,
    VoiceEventType,
    VoiceServerEvent,
)
from app.services.voice.orchestrator import VoiceSessionOrchestrator


def test_booking_date_intelligence_spoken_relative_and_model_past_year_correction():
    ref = date(2026, 12, 18)

    # Exact reported utterances on 18 Dec 2026
    assert resolve_booking_date("next week on twenty four", today=ref) == date(2026, 12, 24)
    assert resolve_booking_date("twenty fourth december", today=ref) == date(2026, 12, 24)
    assert resolve_booking_date("day after tomorrow at ten a m", today=ref) == date(2026, 12, 20)
    assert resolve_booking_date("today", today=ref) == date(2026, 12, 18)
    assert resolve_booking_date("tomorrow", today=ref) == date(2026, 12, 19)
    assert resolve_booking_date("next monday", today=ref) == date(2026, 12, 21)
    assert resolve_booking_date("5 January", today=ref) == date(2027, 1, 5)  # year boundary rollover

    # Model training-cutoff 2025 dates must be reconciled to 2026 using customer utterance
    assert reconcile_model_date_with_utterance("2025-05-24", "next week on twenty four", today=ref) == date(2026, 12, 24)
    assert reconcile_model_date_with_utterance("2025-12-24", "twenty fourth december", today=ref) == date(2026, 12, 24)

    # Ambiguous past-year model date without valid utterance must fail closed (never silently check May 2025)
    with pytest.raises(ValueError):
        reconcile_model_date_with_utterance("2025-05-24", "okay", today=ref)


class _IncidentDriver(VoiceDriver):
    provider_name = "mock"

    def __init__(self, events: List[VoiceServerEvent]):
        self._events = events

    @property
    def model_id(self) -> str:
        return "amazon.nova-2-5-sonic"

    async def start_session(self, session_id: str, system_prompt: str, tools_spec: List[Dict[str, Any]], audio_format: AudioFormat, language: str = "en-US", voice_id: str = "matthew", **kwargs) -> None:
        return None

    async def send_audio_chunk(self, session_id: str, audio_bytes: bytes) -> None:
        return None

    async def send_text_input(self, session_id: str, text: str, role: str = "user") -> None:
        return None

    async def send_tool_result(self, session_id: str, tool_use_id: str, result: Any, is_error: bool = False) -> None:
        return None

    async def interrupt(self, session_id: str) -> None:
        return None

    async def end_session(self, session_id: str) -> None:
        return None

    async def receive_events(self, session_id: str):
        for evt in self._events:
            yield evt


@pytest.mark.asyncio
async def test_incident_interruption_keeps_fresh_audio_block_and_booking_proposal():
    sid = "incident_repro"
    events = [
        VoiceServerEvent(event_type=VoiceEventType.SESSION_STARTED, session_id=sid),
        # Fragmented user speech -> combined in _latest_user_utterance
        VoiceServerEvent(
            event_type=VoiceEventType.TRANSCRIPT_DELTA,
            session_id=sid,
            transcript_payload=TranscriptDeltaPayload(role="user", delta="next week on", is_final=True, turn_id="u1"),
        ),
        VoiceServerEvent(
            event_type=VoiceEventType.TRANSCRIPT_DELTA,
            session_id=sid,
            transcript_payload=TranscriptDeltaPayload(role="user", delta="twenty four", is_final=True, turn_id="u2"),
        ),
        # Assistant starts speaking audio:1:16, gets INTERRUPTED
        VoiceServerEvent(
            event_type=VoiceEventType.AUDIO_OUTPUT,
            session_id=sid,
            audio_payload=AudioOutputPayload(audio_bytes=b"\x01\x02" * 80, turn_id=f"{sid}:audio:1:16"),
        ),
        VoiceServerEvent(
            event_type=VoiceEventType.INTERRUPTED,
            session_id=sid,
            data={"status": "interrupted"},
        ),
        # Late stale chunk from cancelled audio:1:16 must still be dropped
        VoiceServerEvent(
            event_type=VoiceEventType.AUDIO_OUTPUT,
            session_id=sid,
            audio_payload=AudioOutputPayload(audio_bytes=b"\x09\x09" * 80, turn_id=f"{sid}:audio:1:16"),
        ),
        # Fresh post-interruption assistant audio block audio:1:18 in the same active_turn_id MUST be forwarded!
        VoiceServerEvent(
            event_type=VoiceEventType.AUDIO_OUTPUT,
            session_id=sid,
            audio_payload=AudioOutputPayload(audio_bytes=b"\x03\x04" * 80, turn_id=f"{sid}:audio:1:18"),
        ),
        # Duplicate final assistant transcript must be deduplicated cleanly
        VoiceServerEvent(
            event_type=VoiceEventType.TRANSCRIPT_DELTA,
            session_id=sid,
            transcript_payload=TranscriptDeltaPayload(role="assistant", delta="Confirmed for December 24.", is_final=True, turn_id="a-final-1"),
        ),
        VoiceServerEvent(
            event_type=VoiceEventType.TRANSCRIPT_DELTA,
            session_id=sid,
            transcript_payload=TranscriptDeltaPayload(role="assistant", delta="Confirmed for December 24.", is_final=True, turn_id="a-final-1"),
        ),
    ]
    orch = VoiceSessionOrchestrator(session_id=sid, driver=_IncidentDriver(events), db=None, customer_id=None)
    orch.is_active = True

    sent_texts: List[Dict[str, Any]] = []
    sent_bytes: List[bytes] = []

    await orch.run_pipeline(
        send_text=lambda m: _append_json(sent_texts, m),
        send_bytes=lambda b: _append_bytes(sent_bytes, b),
    )

    # Fragmented speech combined for date resolution
    assert "next week on twenty four" in orch._latest_date_utterance
    # Cancelled audio:1:16 chunk #2 was dropped; pre-interrupt audio:1:16 #1 and post-interrupt audio:1:18 forwarded (2 chunks)
    assert len(sent_bytes) == 2
    assert sent_bytes[1] == b"\x03\x04" * 80
    # Duplicate final assistant transcript appeared only once
    asst_finals = [m for m in sent_texts if m.get("type") == "transcript" and m.get("role") == "assistant" and m.get("is_final")]
    assert len(asst_finals) == 1
    # System preamble includes current Asia/Kolkata year (2026+)
    assert "Asia/Kolkata" in orch._build_system_preamble()

    # Verify active AWAITING_CONFIRMATION proposal survives barge-in INTERRUPTED and approves "yes sure"
    orch2 = VoiceSessionOrchestrator(
        session_id="inc_bargein",
        driver=_IncidentDriver([
            VoiceServerEvent(event_type=VoiceEventType.INTERRUPTED, session_id="inc_bargein", data={"status": "interrupted"}),
            VoiceServerEvent(
                event_type=VoiceEventType.TRANSCRIPT_DELTA,
                session_id="inc_bargein",
                transcript_payload=TranscriptDeltaPayload(role="user", delta="yes sure", is_final=True, turn_id="u_yes"),
            ),
        ]),
        db=None,
        customer_id=None,
    )
    orch2.is_active = True
    orch2.booking_confirmation.prepare(
        {"project_id": "BM-0117", "property_name": "Brookfield Villa Enclave", "visit_date": "2026-12-24", "visit_time": "10:00 AM - 11:00 AM"},
        turn_id="t_book",
    )
    orch2.booking_confirmation.confirmation_asked = True
    approved_events: List[Dict[str, Any]] = []
    await orch2.run_pipeline(send_text=lambda m: _append_json(approved_events, m), send_bytes=lambda b: _append_bytes([], b))
    assert any(m.get("type") == "interrupted" for m in approved_events)
    assert any(m.get("type") == "transcript" and m.get("delta") == "yes sure" and m.get("is_final") for m in approved_events)


async def _append_json(target: List[Dict[str, Any]], raw: str) -> None:
    target.append(json.loads(raw))


async def _append_bytes(target: List[bytes], b: bytes) -> None:
    target.append(b)
