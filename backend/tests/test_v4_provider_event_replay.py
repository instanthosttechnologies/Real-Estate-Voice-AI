"""Permanent offline provider-event replay & runtime defect regression tests.

Covers both critical V4 defects using sanitized captured Nova 2.5 Sonic event sequences:
  1. Speculative text -> audio -> userSpeechStart -> delayed FINAL text attribution.
  2. Exact GB_HI_01, GB_HI_02, GB_HI_04, and GB_EN_10 requirements & dataset results.
"""
from __future__ import annotations

import asyncio
import json
import sys
from decimal import Decimal
from pathlib import Path
from typing import Any, List

import pytest

ROOT = Path(__file__).resolve().parents[2]
for p in (str(ROOT), str(ROOT / "backend")):
    if p not in sys.path:
        sys.path.insert(0, p)

from app.services.real_estate.demo_dataset import DemoDatasetService
from app.services.real_estate.requirements import extract_requirements_from_text
from app.services.voice.base import VoiceEventType
from app.services.voice.bedrock_streaming import BedrockNovaSonicParser
from tools.v4_regression.ws_event_sync import drain_until_assistant_final


class _ReplayWS:
    def __init__(self, events: List[tuple[float, Any]]):
        self._events = list(events)
        self._idx = 0

    async def recv(self) -> Any:
        if self._idx >= len(self._events):
            await asyncio.sleep(5.0)
            raise asyncio.TimeoutError()
        delay, payload = self._events[self._idx]
        self._idx += 1
        if delay:
            await asyncio.sleep(delay)
        return payload if isinstance(payload, bytes) else json.dumps(payload)


def test_nova_parser_drops_speculative_and_emits_late_final_after_user_speech_start():
    roles: dict[str, str] = {}
    buffers: dict[str, str] = {}
    sid = "replay_sess_01"

    # Exact captured sequence from Nova 2.5 Sonic uvicorn_consolidated.log
    seq = [
        {"contentStart": {"role": "ASSISTANT", "type": "TEXT", "additionalModelFields": json.dumps({"generationStage": "SPECULATIVE"})}},
        {"textOutput": {"role": "ASSISTANT", "content": "स्वागत है!"}},
        {"contentEnd": {"type": "TEXT", "stopReason": "PARTIAL_TURN"}},
        {"contentStart": {"role": "ASSISTANT", "type": "AUDIO"}},
        {"contentEnd": {"type": "AUDIO", "stopReason": "END_TURN"}},
        {"userSpeechStart": {}},
        {"contentStart": {"role": "ASSISTANT", "type": "TEXT"}},
        {"textOutput": {"role": "ASSISTANT", "content": json.dumps({"interrupted": True})}},
        {"contentEnd": {"type": "TEXT", "stopReason": "INTERRUPTED"}},
        {"contentStart": {"role": "ASSISTANT", "type": "TEXT", "additionalModelFields": json.dumps({"generationStage": "FINAL"})}},
        {"textOutput": {"role": "ASSISTANT", "content": "स्वागत है! यहाँ आने के लिए धन्यवाद। मैं आपकी प्रॉपर्टी असिस्टेंट हूँ।"}},
        {"contentEnd": {"type": "TEXT", "stopReason": "PARTIAL_TURN"}},
    ]

    parsed = [BedrockNovaSonicParser.parse_event({"event": ev}, sid, roles, buffers) for ev in seq]
    non_null = [e for e in parsed if e is not None]

    # Speculative text MUST NOT be emitted as transcript
    assistant_partials = [
        e.transcript_payload.delta
        for e in non_null
        if e.event_type == VoiceEventType.TRANSCRIPT_DELTA
        and e.transcript_payload
        and e.transcript_payload.role == "assistant"
        and not e.transcript_payload.is_final
    ]
    assert "स्वागत है!" not in assistant_partials

    # Final text emitted cleanly once
    finals = [
        e.transcript_payload.delta
        for e in non_null
        if e.event_type == VoiceEventType.TRANSCRIPT_DELTA
        and e.transcript_payload
        and e.transcript_payload.role == "assistant"
        and e.transcript_payload.is_final
    ]
    assert finals == ["स्वागत है! यहाँ आने के लिए धन्यवाद। मैं आपकी प्रॉपर्टी असिस्टेंट हूँ।"]


@pytest.mark.asyncio
async def test_ws_sync_isolates_late_opening_final_from_turn_1():
    ws = _ReplayWS([
        (0.01, {"type": "transcript", "role": "assistant", "text": "स्वागत है! मैं आपकी प्रॉपर्टी असिस्टेंट हूँ।", "is_final": True, "turn_id": "s1:opening"}),
        (0.02, {"type": "transcript", "role": "user", "text": "बेंगलुरु में फ्लैट दिखाइए।", "is_final": True, "turn_id": "s1:turn:1"}),
        (0.02, {"type": "tool_call_start", "tool_name": "search_properties", "turn_id": "s1:turn:1"}),
        (0.04, {"type": "tool_call_complete", "tool_name": "search_properties", "turn_id": "s1:turn:1"}),
        (0.02, b"\x01\x00" * 200),
        (0.02, {"type": "transcript", "role": "assistant", "text": "बेंगलुरु में 2 विकल्प मिले।", "is_final": True, "turn_id": "s1:turn:1"}),
    ])
    res = await drain_until_assistant_final(
        ws,
        first_event_timeout=1.0,
        trailing_audio_timeout=0.2,
        fallback_idle_timeout=0.4,
        max_total=2.0,
        ignore_turn_ids={"s1:opening"},
    )
    assert res["turn_id"] == "s1:turn:1"
    assert res["ai"] == "बेंगलुरु में 2 विकल्प मिले।"
    assert "s1:opening" in res["late_transcripts_by_turn"]
    assert res["assistant_final_seen"] is True


def test_gb_hi_01_02_04_and_gb_en_10_requirements_and_dataset_grounding():
    # GB_HI_01: Hindi half-unit range "अस्सी लाख से डेढ़ करोड़ के बीच"
    r1 = extract_requirements_from_text("बेंगलुरु में अस्सी लाख से डेढ़ करोड़ के बीच फ्लैट दिखाइए।")
    assert r1.preferred_city == "Bangalore"
    assert r1.preferred_location is None
    assert r1.property_type == "apartment"
    assert r1.budget_min == Decimal("8000000")
    assert r1.budget_max == Decimal("15000000")

    # GB_HI_02: Switching to Mumbai single max cap clears stale higher min_budget (80L > 60L)
    r2 = extract_requirements_from_text("मुंबई में साठ लाख के अंदर कोई घर है क्या?", existing_requirements=r1)
    assert r2.preferred_city == "Mumbai"
    assert r2.preferred_location is None
    assert r2.budget_max == Decimal("6000000")
    assert r2.budget_min is None

    # GB_HI_04: Coimbatore <= 50L apartment preserves no stale min_budget
    r4 = extract_requirements_from_text("कोयंबटूर में पचास लाख के अंदर फ्लैट दिखाइए।", existing_requirements=r2)
    assert r4.preferred_city == "Coimbatore"
    assert r4.preferred_location is None
    assert r4.property_type == "apartment"
    assert r4.budget_max == Decimal("5000000")
    assert r4.budget_min is None

    # GB_EN_10: Dropping swimming pool removes requirement without excluding pool properties
    r10 = extract_requirements_from_text("Drop the swimming pool requirement and show Chennai apartments.")
    assert r10.preferred_city == "Chennai"
    assert r10.property_type == "apartment"
    assert "Swimming Pool" not in r10.desired_amenities
    assert "Swimming Pool" not in r10.excluded_amenities

    # Ground against actual Master Excel DemoDatasetService
    svc = DemoDatasetService()
    res1 = svc.search_properties(city="Bengaluru", property_type="apartment", min_budget=8_000_000, max_budget=15_000_000, limit=20)
    res2 = svc.search_properties(city="Mumbai", max_budget=6_000_000, limit=20)
    res4 = svc.search_properties(city="Coimbatore", property_type="apartment", max_budget=5_000_000, limit=20)
    res10 = svc.search_properties(city="Chennai", property_type="apartment", limit=20)

    assert len(res1) >= 2
    assert len(res2) == 5
    assert len(res4) == 5
    assert len(res10) >= 13

    # Exact captured GB_HI_01 orig_args from live [SearchArgsDiag] with property_type="flat"
    res_hi01_orig = svc.search_properties(
        city="Bengaluru",
        property_category="residential",
        property_type="flat",
        min_budget=8_000_000,
        max_budget=15_000_000,
        limit=20,
    )
    assert len(res_hi01_orig) == 3  # BM-0045, BM-0100 (Apartments) + BM-0125 (Mixed)
    res_hi01_flat_hi = svc.search_properties(
        city="Bengaluru",
        property_category="residential",
        property_type="फ्लैट",
        min_budget=8_000_000,
        max_budget=15_000_000,
        limit=20,
    )
    assert [p["project_id"] for p in res_hi01_flat_hi] == [p["project_id"] for p in res_hi01_orig]

    # Exact captured GB_HI_02 & GB_HI_04 orig_args from live [SearchArgsDiag]
    res_hi02_orig = svc.search_properties(
        city="Mumbai",
        property_category="residential",
        property_type="house",
        max_budget=6_000_000,
        limit=20,
    )
    assert len(res_hi02_orig) == 5

    res_hi04_orig = svc.search_properties(
        city="Coimbatore",
        property_category="residential",
        property_type="flat",
        max_budget=5_000_000,
        limit=20,
    )
    assert len(res_hi04_orig) == 5

    # Exact GC_EN_08 clause-boundary test: exclude swimming pool, keep garden desired
    r_gc08 = extract_requirements_from_text(
        "Exclude swimming pool and show apartments with a garden in Pune."
    )
    assert "Swimming Pool" in r_gc08.excluded_amenities
    assert "Garden" in r_gc08.desired_amenities
    assert "Garden" not in r_gc08.excluded_amenities
    assert "Landscaped Garden" not in r_gc08.excluded_amenities

    # Furnishing extraction EN / HI / HL + replacement + explicit clear
    rf_en = extract_requirements_from_text("Show me furnished apartments in Chennai.")
    assert rf_en.furnishing == "Fully furnished"
    rf_hi = extract_requirements_from_text("चेन्नई में फर्निश्ड फ्लैट दिखाइए।")
    assert rf_hi.furnishing == "Fully furnished"
    rf_semi = extract_requirements_from_text("हैदराबाद में सेमी फर्निश्ड अपार्टमेंट दिखाइए।")
    assert rf_semi.furnishing == "Semi-furnished"
    rf_unf = extract_requirements_from_text("Show me unfurnished apartments in Pune.", existing_requirements=rf_semi)
    assert rf_unf.furnishing == "Unfurnished"
    rf_clr = extract_requirements_from_text("No preference for furnishing.", existing_requirements=rf_unf)
    assert rf_clr.furnishing is None
    assert "furnishing" in rf_clr.no_preference_fields

    # Dataset grounding for furnishing
    res_chn_f = svc.search_properties(city="Chennai", property_type="apartment", furnishing="Fully furnished", limit=20)
    res_hyd_s = svc.search_properties(city="Hyderabad", property_type="apartment", furnishing="Semi-furnished", limit=20)
    assert len(res_chn_f) == 4
    assert len(res_hyd_s) == 6

    # GD_EN_12 budget replacement: previous max=1Cr, new search "above 1 crore" -> min=1Cr, max=None
    rp1 = extract_requirements_from_text("Show me apartments in Pune under 1 crore.")
    assert rp1.budget_max == Decimal("10000000")
    rp2 = extract_requirements_from_text("Show me apartments in Bengaluru above 1 crore.", existing_requirements=rp1)
    assert rp2.preferred_city == "Bengaluru"
    assert rp2.budget_min == Decimal("10000000")
    assert rp2.budget_max is None
    res_blr_min = svc.search_properties(city="Bengaluru", property_type="apartment", min_budget=10_000_000, limit=20)
    assert len(res_blr_min) == 5
