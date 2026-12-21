"""Step 3H.1 regression tests for unrestricted Chennai villa switch after Bangalore apartment search."""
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
        self._events = events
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

    async def end_session(self, session_id):
        return None

    async def interrupt(self, session_id):
        return None

    async def receive_events(self, session_id):
        for evt in self._events:
            await asyncio.sleep(0)
            yield evt


def _run_events(events):
    sid = f"s3h1_{uuid.uuid4().hex[:8]}"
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

    async def _go():
        orch.is_active = True
        orch.customer_name = "Tester"
        await orch.run_pipeline(_send_text, _send_bytes)

    asyncio.run(_go())
    return sent


def test_unrestricted_chennai_villas_after_bangalore_apartment_search():
    """Switching from Bangalore 2/3 BHK apartment <=1Cr near School to Chennai villas without budget restriction must return all 4 Chennai villas."""
    for variant in (
        "Show me all villas in Chennai without any budget restriction.",
        "now show me villas in chennai i don't have any budget restrictions",
        "I have no budget limit. Show me villas in Chennai.",
    ):
        events = [
            VoiceServerEvent(
                session_id="s3h1",
                event_type=VoiceEventType.TRANSCRIPT_DELTA,
                transcript_payload=TranscriptDeltaPayload(
                    role="user",
                    delta="I am looking for a two or three BHK apartment in Bangalore within one crore preferably near a school",
                    is_final=True,
                ),
            ),
            VoiceServerEvent(
                session_id="s3h1",
                event_type=VoiceEventType.TOOL_USE_REQUEST,
                tool_request_payload=ToolUseRequestPayload(
                    tool_name="search_properties",
                    tool_use_id="t1",
                    arguments={
                        "city": "Bangalore",
                        "property_category": "residential",
                        "property_type": "apartment",
                        "allowed_bhks": [2, 3],
                        "max_budget": 10000000,
                        "nearby_facilities": ["School"],
                    },
                ),
            ),
            VoiceServerEvent(
                session_id="s3h1",
                event_type=VoiceEventType.TRANSCRIPT_DELTA,
                transcript_payload=TranscriptDeltaPayload(
                    role="user",
                    delta=variant,
                    is_final=True,
                ),
            ),
            VoiceServerEvent(
                session_id="s3h1",
                event_type=VoiceEventType.TOOL_USE_REQUEST,
                tool_request_payload=ToolUseRequestPayload(
                    tool_name="search_properties",
                    tool_use_id="t2",
                    arguments={
                        "city": "Chennai",
                        "property_category": "residential",
                        "property_type": "villa",
                        "max_budget": 10000000.0,
                        "allowed_bhks": [2, 3],
                        "nearby_facilities": ["School"],
                    },
                ),
            ),
        ]
        sent = _run_events(events)
        completes = [m for m in sent if m.get("type") == "tool_call_complete" and m.get("tool_name") == "search_properties"]
        assert len(completes) >= 2
        assert completes[0]["data"]["total_exact_matches"] == 6
        all_items = completes[-1]["data"].get("all_matches") or completes[-1]["data"].get("exact_matches") or completes[-1]["data"].get("properties") or []
        pids = {p["project_id"] for p in all_items}
        assert pids == {"BM-0101", "BM-0106", "BM-0111", "BM-0116"}, f"Failed for {variant!r}: got {pids}"


def test_explicit_bhk_villa_still_preserved():
    """Explicitly asking for 3 BHK villas in Bangalore must still preserve allowed_bhks=[3]."""
    events = [
        VoiceServerEvent(
            session_id="s3h1",
            event_type=VoiceEventType.TRANSCRIPT_DELTA,
            transcript_payload=TranscriptDeltaPayload(
                role="user",
                delta="Show me 3 BHK villas in Bangalore.",
                is_final=True,
            ),
        ),
        VoiceServerEvent(
            session_id="s3h1",
            event_type=VoiceEventType.TOOL_USE_REQUEST,
            tool_request_payload=ToolUseRequestPayload(
                tool_name="search_properties",
                tool_use_id="t1",
                arguments={
                    "city": "Bangalore",
                    "property_category": "residential",
                    "property_type": "villa",
                    "configuration_type": "3 BHK",
                    "allowed_bhks": [3],
                },
            ),
        ),
    ]
    sent = _run_events(events)
    completes = [m for m in sent if m.get("type") == "tool_call_complete" and m.get("tool_name") == "search_properties"]
    assert len(completes) >= 1
    assert completes[-1]["success"] is True
    assert completes[-1]["data"].get("original_requirements", {}).get("allowed_bhks") == [3] or "3 BHK" in str(completes[-1]["data"].get("original_requirements", {}))
