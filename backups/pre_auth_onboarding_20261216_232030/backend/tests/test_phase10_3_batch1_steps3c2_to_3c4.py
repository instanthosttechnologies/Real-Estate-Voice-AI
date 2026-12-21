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


def _ev(event_type, **kwargs):
    return VoiceServerEvent(session_id="test_b1", event_type=event_type, **kwargs)


def _run_events(events):
    sid = f"test_b1_{uuid.uuid4().hex[:8]}"
    driver = _FakeDriver(events)
    orch = VoiceSessionOrchestrator(
        session_id=sid,
        driver=driver,
        db=None,
        user_id=uuid.uuid4(),
        user_role="customer",
    )
    sent = []

    async def _send_text(msg: str):
        sent.append(json.loads(msg))

    async def _send_bytes(b: bytes):
        return None

    async def _run():
        orch.is_active = True
        orch.customer_name = "Shyam"
        await orch.run_pipeline(_send_text, _send_bytes)

    asyncio.run(_run())
    return orch, driver, sent


def test_step3c2_fragmented_initial_memory_and_all_recall_scopes():
    """Fragmented Turn 1 ('2 or 3 BHK...1 crore' + 'preferably a nearby school') must preserve all 5 attributes and support restore_original."""
    events = [
        _ev(VoiceEventType.TRANSCRIPT_DELTA, transcript_payload=TranscriptDeltaPayload(role="user", delta="show me all two or three bhk apartments in bangalore within one crore", is_final=True, turn_id="u1")),
        _ev(VoiceEventType.TRANSCRIPT_DELTA, transcript_payload=TranscriptDeltaPayload(role="user", delta="preferably a nearby school", is_final=True, turn_id="u2")),
        _ev(VoiceEventType.TOOL_USE_REQUEST, tool_request_payload=ToolUseRequestPayload(tool_use_id="t1", tool_name="search_properties", arguments={"city": "Bengaluru", "property_type": "Apartment", "allowed_bhks": [2, 3], "max_budget": 10000000, "show_all": True})),
        _ev(VoiceEventType.TRANSCRIPT_DELTA, transcript_payload=TranscriptDeltaPayload(role="user", delta="show me all villas in chennai without any budget restrictions", is_final=True, turn_id="u3")),
        _ev(VoiceEventType.TOOL_USE_REQUEST, tool_request_payload=ToolUseRequestPayload(tool_use_id="t2", tool_name="search_properties", arguments={"city": "Chennai", "property_type": "Villa", "show_all": True})),
        _ev(VoiceEventType.TRANSCRIPT_DELTA, transcript_payload=TranscriptDeltaPayload(role="user", delta="what was my original preference", is_final=True, turn_id="u4")),
        _ev(VoiceEventType.TOOL_USE_REQUEST, tool_request_payload=ToolUseRequestPayload(tool_use_id="t3", tool_name="get_session_preferences", arguments={"scope": "original"})),
        _ev(VoiceEventType.TRANSCRIPT_DELTA, transcript_payload=TranscriptDeltaPayload(role="user", delta="what restrictions did i remove", is_final=True, turn_id="u5")),
        _ev(VoiceEventType.TOOL_USE_REQUEST, tool_request_payload=ToolUseRequestPayload(tool_use_id="t4", tool_name="get_session_preferences", arguments={"scope": "removed"})),
        _ev(VoiceEventType.TRANSCRIPT_DELTA, transcript_payload=TranscriptDeltaPayload(role="user", delta="return to my original requirements", is_final=True, turn_id="u6")),
        _ev(VoiceEventType.TOOL_USE_REQUEST, tool_request_payload=ToolUseRequestPayload(tool_use_id="t5", tool_name="get_session_preferences", arguments={"scope": "restore_original"})),
    ]
    orch, driver, _ = _run_events(events)
    orig_res = driver.tool_results[2]["result"]["data"]
    assert "Bengaluru" in orig_res["original_summary"]
    assert "2 or 3 BHK" in orig_res["original_summary"]
    assert "School" in orig_res["original_summary"]
    # Recall must NOT restore old filters into active requirements
    rem_res = driver.tool_results[3]["result"]["data"]
    assert "budget_max" in rem_res["removed_requirements"]
    # Explicit restore_original DOES restore Bengaluru + Apartment + School
    assert orch.session_state.requirements.preferred_city == "Bengaluru"
    assert orch.session_state.requirements.property_type == "Apartment"
    assert "School" in (orch.session_state.requirements.desired_nearby_facilities or [])


def test_step3c2_self_correction_rechecks_authoritative_dataset():
    """resolve_customer_correction rechecks missed comparison properties and unrestricted villa searches."""
    events = [
        _ev(VoiceEventType.TRANSCRIPT_DELTA, transcript_payload=TranscriptDeltaPayload(role="user", delta="show me all villas in chennai without budget restrictions", is_final=True, turn_id="u1")),
        _ev(VoiceEventType.TOOL_USE_REQUEST, tool_request_payload=ToolUseRequestPayload(tool_use_id="t1", tool_name="search_properties", arguments={"city": "Chennai", "property_type": "Villa", "show_all": True})),
        _ev(VoiceEventType.TRANSCRIPT_DELTA, transcript_payload=TranscriptDeltaPayload(role="user", delta="compare the second and third villas", is_final=True, turn_id="u2")),
        _ev(VoiceEventType.TOOL_USE_REQUEST, tool_request_payload=ToolUseRequestPayload(tool_use_id="t2", tool_name="compare_properties", arguments={"unit_ids": ["BM-0106", "BM-0111"]})),
        _ev(VoiceEventType.TRANSCRIPT_DELTA, transcript_payload=TranscriptDeltaPayload(role="user", delta="you missed the third property", is_final=True, turn_id="u3")),
        _ev(VoiceEventType.TOOL_USE_REQUEST, tool_request_payload=ToolUseRequestPayload(tool_use_id="t3", tool_name="resolve_customer_correction", arguments={"disputed_claim": "you missed the third property", "correction_area": "comparison"})),
    ]
    orch, driver, _ = _run_events(events)
    corr = driver.tool_results[2]["result"]["data"]
    assert "Parkside Garden Villas" in corr["voice_summary"]
    assert "Cedarbrook Villa Estates" in corr["voice_summary"]
    assert len(orch.session_state.customer_corrections) == 1


def test_step3c3_and_3c4_unified_response_and_factual_grounding():
    """search_properties emits authoritative unique_project_ids/result_id and failed lookup stays grounded."""
    events = [
        _ev(VoiceEventType.TRANSCRIPT_DELTA, transcript_payload=TranscriptDeltaPayload(role="user", delta="show me apartments in bangalore costing no more than one crore", is_final=True, turn_id="u1")),
        _ev(VoiceEventType.TOOL_USE_REQUEST, tool_request_payload=ToolUseRequestPayload(tool_use_id="t1", tool_name="search_properties", arguments={"city": "Bengaluru", "property_type": "Apartment", "max_budget": 10000000, "show_all": True})),
        _ev(VoiceEventType.TRANSCRIPT_DELTA, transcript_payload=TranscriptDeltaPayload(role="user", delta="tell me about NonExistentProject999", is_final=True, turn_id="u2")),
        _ev(VoiceEventType.TOOL_USE_REQUEST, tool_request_payload=ToolUseRequestPayload(tool_use_id="t2", tool_name="get_property_details", arguments={"unit_id": "NonExistentProject999", "project_name": "NonExistentProject999"})),
    ]
    orch, driver, sent = _run_events(events)
    search_msg = [m for m in sent if m.get("type") == "tool_call_complete" and m.get("tool_name") == "search_properties"][0]
    pids = search_msg["data"]["unique_project_ids"]
    assert len(pids) == 11
    assert len(set(pids)) == 11
    assert orch.session_state.last_authoritative_response["authoritative_count"] == 11
    fail_msg = [m for m in sent if m.get("type") == "tool_call_complete" and m.get("tool_name") == "get_property_details"][0]
    assert fail_msg["success"] is False
