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
    return VoiceServerEvent(session_id="test_3c1", event_type=event_type, **kwargs)


def _run_events(events):
    sid = f"test_3c1_{uuid.uuid4().hex[:8]}"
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


def test_step3c1_live_session_1797233119616_comparison_and_combined_images():
    """Reproduces Dec 14 live session customer_session_1797233119616 Defects A, B, and C."""
    events = [
        # Defect A: Compare second and third Chennai villas
        _ev(VoiceEventType.TRANSCRIPT_DELTA, transcript_payload=TranscriptDeltaPayload(role="user", delta="compare the second and third villas", is_final=True, turn_id="u1")),
        _ev(VoiceEventType.TOOL_USE_REQUEST, tool_request_payload=ToolUseRequestPayload(tool_use_id="t-cmp", tool_name="compare_properties", arguments={"unit_ids": ["BM-0106", "BM-0111"]})),
        # Defect B: Fragmented combined image request ending in 'and' + 'interiors picture of south point court'
        _ev(VoiceEventType.TRANSCRIPT_DELTA, transcript_payload=TranscriptDeltaPayload(role="user", delta="show me the front elevation of exteriors and", is_final=True, turn_id="u2")),
        _ev(VoiceEventType.TRANSCRIPT_DELTA, transcript_payload=TranscriptDeltaPayload(role="user", delta="interiors picture of south point court", is_final=True, turn_id="u3")),
        _ev(VoiceEventType.TOOL_USE_REQUEST, tool_request_payload=ToolUseRequestPayload(tool_use_id="t-img", tool_name="show_property_images", arguments={"image_filter": "INTERIOR", "project_name": "Southpoint Court", "project_id": "BM-0013"})),
        # Defect C: Missing-image follow-up rechecks authoritative inventory for Southpoint Court
        _ev(VoiceEventType.TRANSCRIPT_DELTA, transcript_payload=TranscriptDeltaPayload(role="user", delta="front elevation exteriors are missing", is_final=True, turn_id="u4")),
        _ev(VoiceEventType.TOOL_USE_REQUEST, tool_request_payload=ToolUseRequestPayload(tool_use_id="t-fix", tool_name="show_property_images", arguments={"image_filter": "INTERIOR"})),
    ]
    orch, driver, sent = _run_events(events)

    # Defect A check: both Parkside Garden Villas and Cedarbrook Villa Estates in voice_summary
    cmp_res = driver.tool_results[0]["result"]["data"]
    assert cmp_res["comparison_count"] == 2
    assert "Parkside Garden Villas" in cmp_res["voice_summary"]
    assert "Cedarbrook Villa Estates" in cmp_res["voice_summary"]

    # Defect B check: 5 Southpoint Court images (front_elevation + exterior + interior)
    img_res = [m for m in sent if m.get("type") == "tool_call_complete" and m.get("tool_name") == "show_property_images"][0]["data"]
    assert img_res["project_id"] == "BM-0013"
    assert img_res["total_images"] == 5
    assert {img["category"] for img in img_res["images"]} == {"front_elevation", "exterior", "interior"}

    # Defect C check: follow-up resolves BM-0013 and returns front_elevation + exterior
    fix_res = [m for m in sent if m.get("type") == "tool_call_complete" and m.get("tool_name") == "show_property_images"][1]["data"]
    assert fix_res["project_id"] == "BM-0013"
    assert {"front_elevation", "exterior"}.issubset({img["category"] for img in fix_res["images"]})
    assert orch.session_state.last_image_context["project_id"] == "BM-0013"


def test_step3c1_willow_integrated_park_unavailable_interior_preserved():
    """Willow Integrated Park (BM-0155) continues to return exterior images and note unavailable interior images."""
    events = [
        _ev(VoiceEventType.TRANSCRIPT_DELTA, transcript_payload=TranscriptDeltaPayload(role="user", delta="show me exterior and interior picture of willow integrated park in pune", is_final=True, turn_id="u1")),
        _ev(VoiceEventType.TOOL_USE_REQUEST, tool_request_payload=ToolUseRequestPayload(tool_use_id="t-willow", tool_name="show_property_images", arguments={"image_filter": "EXTERIOR_AND_INTERIOR", "project_name": "Willow Integrated Park"})),
    ]
    _, driver, sent = _run_events(events)
    img_res = [m for m in sent if m.get("type") == "tool_call_complete" and m.get("tool_name") == "show_property_images"][0]["data"]
    assert img_res["project_id"] == "BM-0155"
    assert {img["category"] for img in img_res["images"]} == {"exterior"}
    assert "unavailable" in driver.tool_results[0]["result"]["data"]["voice_summary"].lower()
