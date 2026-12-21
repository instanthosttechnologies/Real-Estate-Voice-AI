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
        self.tool_results.append(
            {"tool_use_id": tool_use_id, "result": result, "is_error": is_error}
        )

    async def disconnect(self, session_id):
        return None

    async def interrupt(self, session_id):
        return None

    async def receive_events(self, session_id):
        for evt in self._events:
            await asyncio.sleep(0)
            yield evt


def _ev(event_type, **kwargs):
    return VoiceServerEvent(session_id="test_step3b", event_type=event_type, **kwargs)


def _run_orchestrator_events(events):
    sid = f"test_step3b_{uuid.uuid4().hex[:8]}"
    driver = _FakeDriver(events)
    orch = VoiceSessionOrchestrator(
        session_id=sid,
        driver=driver,
        db=None,
        user_id=uuid.uuid4(),
        user_role="customer",
    )
    sent_texts = []

    async def _send_text(msg: str):
        sent_texts.append(json.loads(msg))

    async def _send_bytes(b: bytes):
        return None

    async def _run():
        orch.is_active = True
        orch.customer_name = "Shyam"
        await orch.run_pipeline(_send_text, _send_bytes)

    asyncio.run(_run())
    return orch, driver, sent_texts


def test_step3b_southpoint_court_five_images_across_fragmented_utterance():
    """Fragmented 'front elevation exterior and interior pictures' + 'of south point court' must yield 5 images."""
    events = [
        _ev(
            VoiceEventType.TRANSCRIPT_DELTA,
            transcript_payload=TranscriptDeltaPayload(
                role="user",
                delta="show me the front elevation exterior and interior pictures",
                is_final=True,
                turn_id="u1",
            ),
        ),
        _ev(
            VoiceEventType.TRANSCRIPT_DELTA,
            transcript_payload=TranscriptDeltaPayload(
                role="user",
                delta="of south point court",
                is_final=True,
                turn_id="u2",
            ),
        ),
        _ev(
            VoiceEventType.TOOL_USE_REQUEST,
            tool_request_payload=ToolUseRequestPayload(
                tool_use_id="tool-img-1",
                tool_name="show_property_images",
                arguments={
                    "image_filter": "EXTERIOR_AND_INTERIOR",
                    "project_name": "Southpoint Court",
                    "project_id": "BM-0013",
                },
            ),
        ),
    ]
    _, driver, sent = _run_orchestrator_events(events)
    img_completes = [
        m for m in sent if m.get("type") == "tool_call_complete" and m.get("tool_name") == "show_property_images"
    ]
    assert len(img_completes) == 1
    data = img_completes[0]["data"]
    assert data["project_id"] == "BM-0013"
    assert data["total_images"] == 5
    labels = [img["label"] for img in data["images"]]
    assert "Front Elevation" in labels
    assert any("Exterior" in l for l in labels)
    assert any("Interior" in l for l in labels)
    assert not any("Amenity" in str(img.get("category", "")).title() for img in data["images"])
    assert driver.tool_results[0]["result"]["data"]["total_images"] == 5


def test_step3b_willow_integrated_park_unavailable_interior():
    """Willow Integrated Park exterior+interior request returns available exterior and discloses unavailable interior."""
    events = [
        _ev(
            VoiceEventType.TRANSCRIPT_DELTA,
            transcript_payload=TranscriptDeltaPayload(
                role="user",
                delta="show me exteriors and interior pictures of willow integrated park",
                is_final=True,
                turn_id="u1",
            ),
        ),
        _ev(
            VoiceEventType.TOOL_USE_REQUEST,
            tool_request_payload=ToolUseRequestPayload(
                tool_use_id="tool-img-willow",
                tool_name="show_property_images",
                arguments={
                    "image_filter": "EXTERIOR_AND_INTERIOR",
                    "project_name": "Willow Integrated Park",
                    "project_id": "BM-0155",
                },
            ),
        ),
    ]
    _, _, sent = _run_orchestrator_events(events)
    img_completes = [
        m for m in sent if m.get("type") == "tool_call_complete" and m.get("tool_name") == "show_property_images"
    ]
    assert len(img_completes) == 1
    data = img_completes[0]["data"]
    assert data["project_id"] == "BM-0155"
    assert data["has_images"] is True
    assert all(img["category"] == "exterior" for img in data["images"])


def test_step3b_chennai_villas_strips_hallucinated_covered_parking_and_preserves_historical_memory():
    """Unrestricted Chennai villa search strips hallucinated Covered Parking -> 4 villas, and get_session_preferences recalls Turn 1."""
    events = [
        _ev(
            VoiceEventType.TRANSCRIPT_DELTA,
            transcript_payload=TranscriptDeltaPayload(
                role="user",
                delta="show me all two or three bhk apartments in bangalore within one crore preferably nearby school",
                is_final=True,
                turn_id="u1",
            ),
        ),
        _ev(
            VoiceEventType.TRANSCRIPT_DELTA,
            transcript_payload=TranscriptDeltaPayload(
                role="user",
                delta="i want two bhk fully furnished apartments",
                is_final=True,
                turn_id="u2",
            ),
        ),
        _ev(
            VoiceEventType.TRANSCRIPT_DELTA,
            transcript_payload=TranscriptDeltaPayload(
                role="user",
                delta="what was my original property preference",
                is_final=True,
                turn_id="u3",
            ),
        ),
        _ev(
            VoiceEventType.TOOL_USE_REQUEST,
            tool_request_payload=ToolUseRequestPayload(
                tool_use_id="tool-mem-1",
                tool_name="get_session_preferences",
                arguments={"scope": "original"},
            ),
        ),
        _ev(
            VoiceEventType.TRANSCRIPT_DELTA,
            transcript_payload=TranscriptDeltaPayload(
                role="user",
                delta="show me all villas in chennai without any budget restrictions",
                is_final=True,
                turn_id="u4",
            ),
        ),
        _ev(
            VoiceEventType.TOOL_USE_REQUEST,
            tool_request_payload=ToolUseRequestPayload(
                tool_use_id="tool-search-chennai",
                tool_name="search_properties",
                arguments={
                    "show_all": True,
                    "city": "Chennai",
                    "property_category": "residential",
                    "property_type": "Villa",
                    "max_budget": 10000000.0,
                    "required_amenities": ["Covered Parking"],
                },
            ),
        ),
    ]
    _, _, sent = _run_orchestrator_events(events)
    mem = [m for m in sent if m.get("type") == "tool_call_complete" and m.get("tool_name") == "get_session_preferences"]
    assert len(mem) == 1
    orig_summary = mem[0]["data"]["original_summary"]
    assert "Bengaluru" in orig_summary
    assert "2 or 3 BHK" in orig_summary
    assert "School" in orig_summary
    assert "Fully furnished" not in orig_summary

    searches = [m for m in sent if m.get("type") == "tool_call_complete" and m.get("tool_name") == "search_properties"]
    assert len(searches) == 1
    ids = {p["project_id"] for p in searches[0]["data"]["exact_matches"]}
    assert ids == {"BM-0101", "BM-0106", "BM-0111", "BM-0116"}


def test_step3b_turn_ownership_and_recommendation_fallback():
    """Turn ownership attaches turn_id/turn_epoch, drops cancelled assistant turns, and resolves recommendation fallback."""
    events = [
        _ev(
            VoiceEventType.TRANSCRIPT_DELTA,
            transcript_payload=TranscriptDeltaPayload(role="user", delta="show southpoint court images", is_final=True, turn_id="u1"),
        ),
        _ev(VoiceEventType.INTERRUPTED),
        _ev(
            VoiceEventType.TRANSCRIPT_DELTA,
            transcript_payload=TranscriptDeltaPayload(role="assistant", delta="Cancelled speech", is_final=True, turn_id="test_step3b:turn:1"),
        ),
        _ev(
            VoiceEventType.TRANSCRIPT_DELTA,
            transcript_payload=TranscriptDeltaPayload(role="user", delta="show me all villas in chennai without any budget restrictions", is_final=True, turn_id="u2"),
        ),
        _ev(
            VoiceEventType.TOOL_USE_REQUEST,
            tool_request_payload=ToolUseRequestPayload(
                tool_use_id="tool-new-search",
                tool_name="search_properties",
                arguments={"show_all": True, "city": "Chennai", "property_type": "Villa"},
            ),
        ),
        _ev(
            VoiceEventType.TRANSCRIPT_DELTA,
            transcript_payload=TranscriptDeltaPayload(role="user", delta="which of these villas would you recommend for a family and why", is_final=True, turn_id="u3"),
        ),
        _ev(
            VoiceEventType.TOOL_USE_REQUEST,
            tool_request_payload=ToolUseRequestPayload(
                tool_use_id="tool-rec-1",
                tool_name="get_property_details",
                arguments={
                    "unit_id": "which of these villas would you recommend for a family and why",
                    "project_name": "which of these villas would you recommend for a family and why",
                },
            ),
        ),
    ]
    orch, _, sent = _run_orchestrator_events(events)
    assert any(m.get("type") == "interrupted" for m in sent)
    searches = [m for m in sent if m.get("type") == "tool_call_complete" and m.get("tool_name") == "search_properties"]
    assert len(searches) == 1
    assert isinstance(searches[0]["turn_epoch"], int)
    details = [m for m in sent if m.get("type") == "tool_call_complete" and m.get("tool_name") == "get_property_details"]
    assert len(details) == 1
    assert details[0]["success"] is True
    assert details[0]["turn_id"] == orch._active_turn_id
