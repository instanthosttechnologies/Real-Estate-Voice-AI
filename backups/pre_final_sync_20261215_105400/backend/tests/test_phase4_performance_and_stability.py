import asyncio
import json

from app.schemas.agent_tools import AgentToolResponse
from app.services.voice.base import (
    AudioOutputPayload,
    ToolUseRequestPayload,
    TranscriptDeltaPayload,
    VoiceEventType,
    VoiceServerEvent,
)
from app.services.voice.mock_driver import MockVoiceDriver
from app.services.voice.orchestrator import VoiceSessionOrchestrator


class _PerfDriver:
    provider_name = "mock"
    model_id = "test"

    def __init__(self, events):
        self.events = list(events)
        self.tool_results = []

    async def receive_events(self, _session_id):
        for evt in self.events:
            yield evt

    async def send_tool_result(self, **kwargs):
        self.tool_results.append(kwargs)

    async def end_session(self, _session_id):
        return None


def test_same_turn_readonly_dedup_vs_next_turn_fresh_execution_and_metrics(monkeypatch):
    dispatch_calls = []

    def fake_dispatch(db=None, tool_name="", raw_arguments=None):
        dispatch_calls.append((tool_name, dict(raw_arguments or {})))
        return AgentToolResponse(
            tool_name=tool_name,
            success=True,
            data={
                "project_id": "BM-0013",
                "project_name": "Southpoint Court",
                "reference_count": 2,
                "unique_url_count": 1,
                "images": [
                    {"label": "Exterior View 1", "category": "exterior", "url": "https://example.invalid/1.jpg", "description": "Long desc", "disclaimer": "Ref"},
                    {"label": "Exterior View 2", "category": "exterior", "url": "https://example.invalid/1.jpg", "description": "Long desc", "disclaimer": "Ref"},
                ],
                "all_matches": [{"project_id": "BM-0013", "raw_attributes": {"Big": "payload"}}],
            },
        )

    monkeypatch.setattr("app.services.voice.orchestrator.dispatch_agent_tool", fake_dispatch)

    events = [
        # Turn 1: finalized user request -> 2 identical read-only show_property_images calls in same turn
        VoiceServerEvent(
            event_type=VoiceEventType.TRANSCRIPT_DELTA,
            session_id="perf-1",
            transcript_payload=TranscriptDeltaPayload(role="user", delta="Show exteriors of Southpoint Court.", is_final=True, turn_id="u1"),
        ),
        VoiceServerEvent(
            event_type=VoiceEventType.TOOL_USE_REQUEST,
            session_id="perf-1",
            tool_request_payload=ToolUseRequestPayload(tool_name="show_property_images", tool_use_id="t1", arguments={"project_id": "BM-0013", "image_filter": "exterior"}),
        ),
        VoiceServerEvent(
            event_type=VoiceEventType.TOOL_USE_REQUEST,
            session_id="perf-1",
            tool_request_payload=ToolUseRequestPayload(tool_name="show_property_images", tool_use_id="t2", arguments={"project_id": "BM-0013", "image_filter": "exterior"}),
        ),
        VoiceServerEvent(
            event_type=VoiceEventType.AUDIO_OUTPUT,
            session_id="perf-1",
            audio_payload=AudioOutputPayload(audio_bytes=b"\x00\x01", sample_rate=24000, channels=1, format="pcm_s16le"),
        ),
        VoiceServerEvent(
            event_type=VoiceEventType.TRANSCRIPT_DELTA,
            session_id="perf-1",
            transcript_payload=TranscriptDeltaPayload(role="assistant", delta="Here are the exterior views.", is_final=True, turn_id="a1"),
        ),
        # Turn 2: legitimate repeated request on a NEW turn -> cache cleared, executes fresh!
        VoiceServerEvent(
            event_type=VoiceEventType.TRANSCRIPT_DELTA,
            session_id="perf-1",
            transcript_payload=TranscriptDeltaPayload(role="user", delta="Show exteriors again.", is_final=True, turn_id="u2"),
        ),
        VoiceServerEvent(
            event_type=VoiceEventType.TOOL_USE_REQUEST,
            session_id="perf-1",
            tool_request_payload=ToolUseRequestPayload(tool_name="show_property_images", tool_use_id="t3", arguments={"project_id": "BM-0013", "image_filter": "exterior"}),
        ),
    ]

    driver = _PerfDriver(events)
    orch = VoiceSessionOrchestrator(session_id="perf-1", driver=driver, db=None, user_role="customer", english_only=True)
    orch.is_active = True
    orch._record_audit_log = lambda **_kw: None

    async def no_close():
        orch.is_active = False
        orch._is_closed = True

    orch.close = no_close
    sent = []
    asyncio.run(orch.run_pipeline(lambda m: asyncio.sleep(0, result=sent.append(json.loads(m))), lambda _b: asyncio.sleep(0)))

    # Executed once in Turn 1 (2nd call was cache hit), then executed fresh in Turn 2
    assert len(dispatch_calls) == 2
    assert orch.performance_metrics["tool_calls"] == 3
    assert orch.performance_metrics["tool_cache_hits"] == 1
    assert len(orch.performance_metrics["tool_latencies_ms"]) == 3
    assert len(orch.performance_metrics["first_assistant_text_ms"]) == 1
    assert len(orch.performance_metrics["first_assistant_audio_ms"]) == 1
    assert len(orch.performance_metrics["assistant_complete_ms"]) == 1

    # Frontend receives FULL image URLs; model receives trimmed metadata only
    ws_tools = [e for e in sent if e.get("type") == "tool_call_complete"]
    assert ws_tools[0]["data"]["images"][0]["url"] == "https://example.invalid/1.jpg"
    model_images = driver.tool_results[0]["result"]["data"]["images"]
    assert "url" not in model_images[0]
    assert "all_matches" not in driver.tool_results[0]["result"]["data"]


def test_interruption_clears_pending_nonfinal_user_buffer_and_records_metric():
    events = [
        VoiceServerEvent(
            event_type=VoiceEventType.TRANSCRIPT_DELTA,
            session_id="int-1",
            transcript_payload=TranscriptDeltaPayload(role="user", delta="Yes", is_final=False, turn_id="u1"),
        ),
        VoiceServerEvent(
            event_type=VoiceEventType.INTERRUPTED,
            session_id="int-1",
            data={"reason": "barge_in"},
        ),
    ]
    orch = VoiceSessionOrchestrator(session_id="int-1", driver=_PerfDriver(events), db=None, user_role="customer", english_only=True)
    orch.is_active = True
    orch._record_audit_log = lambda **_kw: None

    async def no_close():
        orch.is_active = False
        orch._is_closed = True

    orch.close = no_close
    sent = []
    asyncio.run(orch.run_pipeline(lambda m: asyncio.sleep(0, result=sent.append(json.loads(m))), lambda _b: asyncio.sleep(0)))
    assert orch._pending_user_transcript == ""
    assert orch.performance_metrics["interruptions"] == 1
    assert any(e.get("type") == "interrupted" for e in sent)


def test_natural_english_preamble_and_session_isolation():
    orch_a = VoiceSessionOrchestrator(session_id="iso-a", driver=MockVoiceDriver(), db=None, user_role="customer", english_only=True)
    orch_b = VoiceSessionOrchestrator(session_id="iso-b", driver=MockVoiceDriver(), db=None, user_role="customer", english_only=True)
    preamble = orch_a._build_system_preamble()
    assert "Avoid mechanical filler phrases" in preamble
    orch_a.session_state.requirements.preferred_city = "Bengaluru"
    assert orch_b.session_state.requirements.preferred_city is None
