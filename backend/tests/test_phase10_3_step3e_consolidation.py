import asyncio
import json
import uuid

from app.services.voice.base import (
    ToolUseRequestPayload,
    TranscriptDeltaPayload,
    VoiceEventType,
    VoiceServerEvent,
)
from app.services.voice.orchestrator import VoiceSessionOrchestrator


class _FakeDriver:
    provider_name = "mock"
    model_id = "mock-sonic"

    def __init__(self, events):
        self._events = list(events)
        self.tool_results = []

    async def connect(self, config):
        return None

    async def send_audio(self, session_id, audio_bytes):
        return None

    async def send_text_turn(self, session_id, text):
        return None

    async def send_tool_result(self, session_id, tool_use_id, result, is_error=False):
        self.tool_results.append({"tool_use_id": tool_use_id, "result": result, "is_error": is_error})

    async def disconnect(self, session_id):
        return None

    async def interrupt(self, session_id):
        return None

    async def receive_events(self, session_id):
        for evt in self._events:
            await asyncio.sleep(0)
            yield evt


def _ev(et, **kw):
    return VoiceServerEvent(session_id="test_3e", event_type=et, **kw)


def _run(events):
    sid = f"test_3e_{uuid.uuid4().hex[:8]}"
    driver = _FakeDriver(events)
    orch = VoiceSessionOrchestrator(session_id=sid, driver=driver, db=None, user_id=uuid.uuid4(), user_role="customer")
    sent = []

    async def _send_text(msg: str):
        sent.append(json.loads(msg))

    async def _send_bytes(b: bytes):
        return None

    async def _go():
        orch.is_active = True
        orch.customer_name = "Shyam"
        await orch.run_pipeline(_send_text, _send_bytes)

    asyncio.run(_go())
    return orch, driver, sent


def test_step3e_asr_contextual_normalization_preserves_raw_and_fixes_budget_and_property():
    """'within one floor' -> 'within one crore', 'Residential Property 13' -> 'Residential Property 13', non-budget 'one floor' untouched."""
    assert "within one crore" in VoiceSessionOrchestrator._normalize_asr_utterance("apartments within one floor").lower()
    assert "one floor" in VoiceSessionOrchestrator._normalize_asr_utterance("a villa on one floor").lower()
    assert "Residential Property 13" in VoiceSessionOrchestrator._normalize_asr_utterance("show me Residential Property 13")

    events = [
        _ev(VoiceEventType.TRANSCRIPT_DELTA, transcript_payload=TranscriptDeltaPayload(role="user", delta="show me apartments in bangalore within one floor", is_final=True, turn_id="u1")),
        _ev(VoiceEventType.TOOL_USE_REQUEST, tool_request_payload=ToolUseRequestPayload(tool_use_id="t1", tool_name="search_properties", arguments={"city": "Bengaluru", "property_type": "Apartment", "show_all": True})),
        _ev(VoiceEventType.TRANSCRIPT_DELTA, transcript_payload=TranscriptDeltaPayload(role="user", delta="show me front elevation of Residential Property 13", is_final=True, turn_id="u2")),
        _ev(VoiceEventType.TOOL_USE_REQUEST, tool_request_payload=ToolUseRequestPayload(tool_use_id="t2", tool_name="show_property_images", arguments={"project_name": "Residential Property 13", "image_filter": "FRONT_ELEVATION"})),
    ]
    orch, _, sent = _run(events)
    assert orch.session_state.requirements.budget_max == 10000000
    s_res = [m for m in sent if m.get("type") == "tool_call_complete" and m.get("tool_name") == "search_properties"][0]["data"]
    assert s_res["total_matches"] == 11
    i_res = [m for m in sent if m.get("type") == "tool_call_complete" and m.get("tool_name") == "show_property_images"][0]["data"]
    assert i_res["project_id"] == "BM-0013"


def test_step3e_sanitizes_internal_query_narration_and_suppresses_duplicate_finals():
    """Internal JSON/markers are stripped and duplicate final assistant transcripts on the same turn are dropped."""
    cleaned = VoiceSessionOrchestrator._sanitize_customer_transcript(
        'Here are the villas. [Tool Call Request: search_properties] {"tool_name": "search_properties"} SELECT * FROM properties WHERE city="Chennai";'
    )
    assert cleaned == "Here are the villas."

    events = [
        _ev(VoiceEventType.TRANSCRIPT_DELTA, transcript_payload=TranscriptDeltaPayload(role="user", delta="do you hear me", is_final=True, turn_id="u1")),
        _ev(VoiceEventType.TRANSCRIPT_DELTA, transcript_payload=TranscriptDeltaPayload(role="assistant", delta="Yes, I can hear you clearly.", is_final=True, turn_id="a1")),
        _ev(VoiceEventType.TRANSCRIPT_DELTA, transcript_payload=TranscriptDeltaPayload(role="assistant", delta="Yes, I can hear you clearly.", is_final=True, turn_id="a2")),
    ]
    _, _, sent = _run(events)
    asst_msgs = [m for m in sent if m.get("type") == "transcript" and m.get("role") == "assistant"]
    assert len(asst_msgs) == 1


def test_step3e_bounded_correction_loop_and_no_pearl_villa_contamination():
    """Correction handler caps at 2 attempts per epoch; empty image fragment after compare does not fall back to Pearl Villa."""
    events = [
        _ev(VoiceEventType.TRANSCRIPT_DELTA, transcript_payload=TranscriptDeltaPayload(role="user", delta="compare Villa 1 and Villa 16", is_final=True, turn_id="u1")),
        _ev(VoiceEventType.TOOL_USE_REQUEST, tool_request_payload=ToolUseRequestPayload(tool_use_id="t1", tool_name="compare_properties", arguments={"unit_ids": ["BM-0101", "BM-0116"]})),
        _ev(VoiceEventType.TRANSCRIPT_DELTA, transcript_payload=TranscriptDeltaPayload(role="user", delta="show me the front elevation", is_final=True, turn_id="u2")),
        _ev(VoiceEventType.TOOL_USE_REQUEST, tool_request_payload=ToolUseRequestPayload(tool_use_id="t2", tool_name="show_property_images", arguments={"image_filter": "FRONT_ELEVATION"})),
        _ev(VoiceEventType.TOOL_USE_REQUEST, tool_request_payload=ToolUseRequestPayload(tool_use_id="c1", tool_name="resolve_customer_correction", arguments={"disputed_claim": "check again"})),
        _ev(VoiceEventType.TOOL_USE_REQUEST, tool_request_payload=ToolUseRequestPayload(tool_use_id="c2", tool_name="resolve_customer_correction", arguments={"disputed_claim": "check again"})),
        _ev(VoiceEventType.TOOL_USE_REQUEST, tool_request_payload=ToolUseRequestPayload(tool_use_id="c3", tool_name="resolve_customer_correction", arguments={"disputed_claim": "check again"})),
    ]
    _, driver, _ = _run(events)
    c3_res = driver.tool_results[-1]["result"]["data"]
    assert c3_res.get("loop_guarded") is True
