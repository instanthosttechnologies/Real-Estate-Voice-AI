"""Permanent offline deterministic regression tests for tools/v4_regression/ws_event_sync.py."""
from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path
from typing import Any, List

import pytest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.v4_regression.ws_event_sync import drain_until_assistant_final


class _FakeWS:
    """Deterministic async WebSocket replay supporting delayed events."""

    def __init__(self, events: List[tuple[float, Any]]):
        self._events = list(events)
        self._idx = 0

    async def recv(self) -> Any:
        if self._idx >= len(self._events):
            await asyncio.sleep(10.0)
            raise asyncio.TimeoutError()
        delay, payload = self._events[self._idx]
        self._idx += 1
        if delay > 0:
            await asyncio.sleep(delay)
        return payload if isinstance(payload, bytes) else json.dumps(payload)


@pytest.mark.asyncio
async def test_multiple_final_assistant_transcript_events_preserved():
    ws = _FakeWS([
        (0.01, {"type": "transcript", "role": "user", "text": "Show me 2 BHK in Chennai.", "is_final": True, "turn_id": "t1"}),
        (0.01, {"type": "transcript", "role": "assistant", "text": "Let me check that for you.", "is_final": True, "turn_id": "t1"}),
        (0.05, {"type": "tool_call_start", "tool_name": "search_properties", "turn_id": "t1"}),
        (0.05, {"type": "tool_call_complete", "tool_name": "search_properties", "turn_id": "t1"}),
        (0.05, {"type": "transcript", "role": "assistant", "text": "I found 10 matching apartments in Chennai.", "is_final": True, "turn_id": "t1"}),
    ])
    res = await drain_until_assistant_final(ws, first_event_timeout=1.0, trailing_audio_timeout=0.25, fallback_idle_timeout=0.4, max_total=3.0)
    assert res["assistant_final_seen"] is True
    assert res["turn_id"] == "t1"
    assert "Let me check that for you." in res["ai"]
    assert "I found 10 matching apartments in Chennai." in res["ai"]
    assert [t["tool_name"] for t in res["tools"]] == ["search_properties"]


@pytest.mark.asyncio
async def test_delayed_assistant_audio_captured_after_final_transcript():
    pcm = b"\x01\x00" * 400
    ws = _FakeWS([
        (0.01, {"type": "transcript", "role": "assistant", "text": "नमस्ते, मैं आपकी मदद कर सकती हूँ।", "is_final": True, "turn_id": "t2"}),
        (0.12, pcm),
        (0.12, pcm),
    ])
    res = await drain_until_assistant_final(ws, first_event_timeout=1.0, trailing_audio_timeout=0.35, fallback_idle_timeout=0.5, max_total=3.0)
    assert res["assistant_final_seen"] is True
    assert res["audio"] == pcm + pcm
    assert res["turn_id"] == "t2"


@pytest.mark.asyncio
async def test_delayed_tool_call_completion_blocks_premature_exit():
    ws = _FakeWS([
        (0.01, {"type": "transcript", "role": "assistant", "text": "Checking.", "is_final": True, "turn_id": "t3"}),
        (0.02, {"type": "tool_call_start", "tool_name": "search_properties", "turn_id": "t3"}),
        (0.25, {"type": "tool_call_complete", "tool_name": "search_properties", "turn_id": "t3"}),
        (0.05, {"type": "transcript", "role": "assistant", "text": "Found 2 villas in New Delhi.", "is_final": True, "turn_id": "t3"}),
    ])
    res = await drain_until_assistant_final(ws, first_event_timeout=1.0, trailing_audio_timeout=0.15, fallback_idle_timeout=0.6, max_total=3.0)
    assert res["assistant_final_seen"] is True
    assert "Found 2 villas in New Delhi." in res["ai"]
    assert res["tools"] == [{"tool_name": "search_properties", "turn_id": "t3"}]


@pytest.mark.asyncio
async def test_partial_then_final_does_not_duplicate_and_preserves_turn_id():
    ws = _FakeWS([
        (0.01, {"type": "transcript_delta", "role": "assistant", "delta": "I found", "is_final": False, "turn_id": "t4"}),
        (0.01, {"type": "transcript_delta", "role": "assistant", "delta": "9 options", "is_final": False, "turn_id": "t4"}),
        (0.02, {"type": "transcript", "role": "assistant", "text": "I found 9 options in Chennai.", "is_final": True, "turn_id": "t4"}),
    ])
    res = await drain_until_assistant_final(ws, first_event_timeout=1.0, trailing_audio_timeout=0.15, fallback_idle_timeout=0.4, max_total=2.0)
    assert res["ai"] == "I found 9 options in Chennai."
    assert res["turn_id"] == "t4"


@pytest.mark.asyncio
async def test_goodbye_response_captured_before_session_ended():
    ws = _FakeWS([
        (0.01, {"type": "transcript", "role": "assistant", "text": "Thank you for your time, goodbye!", "is_final": True, "turn_id": "t_bye"}),
        (0.05, b"\x02\x00" * 100),
        (0.05, {"type": "session_ended", "reason": "client_stop"}),
    ])
    res = await drain_until_assistant_final(ws, first_event_timeout=1.0, trailing_audio_timeout=0.3, fallback_idle_timeout=0.5, max_total=2.0)
    assert res["assistant_final_seen"] is True
    assert "goodbye" in res["ai"].lower()
    assert len(res["audio"]) == 200
    assert any(e["type"] == "session_ended" for e in res["errors"])


@pytest.mark.asyncio
async def test_timeout_with_no_events_returns_cleanly():
    ws = _FakeWS([])
    res = await drain_until_assistant_final(ws, first_event_timeout=0.15, trailing_audio_timeout=0.1, fallback_idle_timeout=0.1, max_total=0.4)
    assert res["assistant_final_seen"] is False
    assert res["ai"] == ""
    assert res["errors"] == []


@pytest.mark.asyncio
async def test_assistant_tool_then_partial_resets_final_flag():
    ws = _FakeWS([
        (0.01, {"type": "transcript", "role": "assistant", "text": "One moment.", "is_final": True, "turn_id": "t5"}),
        (0.01, {"type": "tool_call_start", "tool_name": "get_property_price", "turn_id": "t5"}),
        (0.02, {"type": "tool_call_complete", "tool_name": "get_property_price", "turn_id": "t5"}),
        (0.02, {"type": "transcript_delta", "role": "assistant", "delta": "Price is ₹1.12 crore.", "is_final": False, "turn_id": "t5"}),
        (0.05, {"type": "transcript", "role": "assistant", "text": "Price is ₹1.12 crore.", "is_final": True, "turn_id": "t5"}),
    ])
    res = await drain_until_assistant_final(ws, first_event_timeout=1.0, trailing_audio_timeout=0.15, fallback_idle_timeout=0.4, max_total=2.0)
    assert res["assistant_final_seen"] is True
    assert "₹1.12 crore" in res["ai"]
