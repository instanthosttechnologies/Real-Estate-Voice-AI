import asyncio
import json
import uuid
from unittest.mock import AsyncMock

from app.services.real_estate.demo_dataset import DemoDatasetService
from app.services.voice.base import (
    AudioOutputPayload,
    ToolUseRequestPayload,
    TranscriptDeltaPayload,
    VoiceEventType,
    VoiceServerEvent,
)
from app.services.voice.nova_sonic_driver import AmazonNovaSonicDriver
from app.services.voice.orchestrator import VoiceSessionOrchestrator


class _FakeDriver:
    provider_name = "mock"
    model_id = "mock-sonic"

    def __init__(self, events, reconnect_events=None):
        self._events = list(events)
        self._reconnect_events = list(reconnect_events or [])
        self._connect_count = 0
        self.tool_results = []

    async def connect(self, config):
        self._connect_count += 1
        return None

    async def start_session(self, session_id, system_instruction="", tools=None, **kwargs):
        self._connect_count += 1
        return None

    async def renew_stream(self, session_id, updated_preamble=""):
        self._connect_count += 1
        self._events.extend(self._reconnect_events)
        return True

    async def end_session(self, session_id):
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
        while self._events:
            evt = self._events.pop(0)
            await asyncio.sleep(0)
            yield evt


def _ev(et, **kw):
    return VoiceServerEvent(session_id="test_3e1", event_type=et, **kw)


def _run(events, reconnect_events=None, pre_setup=None):
    driver = _FakeDriver(events, reconnect_events=reconnect_events)
    orch = VoiceSessionOrchestrator(
        session_id=f"test_3e1_{uuid.uuid4().hex[:8]}",
        driver=driver,
        db=None,
        user_id=uuid.uuid4(),
        user_role="customer",
    )
    orch.is_active = True
    orch.customer_name = "PreFlight Tester"
    if pre_setup:
        pre_setup(orch)
    sent_text = []
    sent_bytes = []

    async def _send_text(payload):
        sent_text.append(json.loads(payload))

    async def _send_bytes(data):
        sent_bytes.append(data)

    async def _exec():
        await orch.run_pipeline(_send_text, _send_bytes)

    asyncio.run(_exec())
    return orch, driver, sent_text, sent_bytes


def test_1_stream_error_recovery_after_interruption():
    events = [
        _ev(VoiceEventType.INTERRUPTED),
        _ev(VoiceEventType.ERROR, data={"message": "modelStreamErrorException - Invalid event bytes"}),
    ]
    reconnect_events = [
        _ev(
            VoiceEventType.TRANSCRIPT_DELTA,
            transcript_payload=TranscriptDeltaPayload(role="user", delta="Hello again", is_final=True, turn_id="u_rec"),
        ),
        _ev(
            VoiceEventType.TRANSCRIPT_DELTA,
            transcript_payload=TranscriptDeltaPayload(role="assistant", delta="Recovered cleanly.", is_final=True, turn_id="t_rec"),
        ),
    ]
    orch, driver, sent_text, _ = _run(events, reconnect_events=reconnect_events)
    assert driver._connect_count == 1
    assert any("Recovered cleanly." in json.dumps(m) for m in sent_text), sent_text


def test_2_lifecycle_phase_drops_audio_and_tool_writes():
    driver = AmazonNovaSonicDriver()
    fake_conn = AsyncMock()
    for phase in ("error", "closed", "renewing"):
        driver._active_sessions["s_guard"] = {
            "connection": fake_conn,
            "prompt_name": "p1",
            "audio_content_name": "a1",
            "audio_content_started": True,
            "lifecycle_phase": phase,
            "sample_rate": 16000,
        }
        asyncio.run(driver.send_audio_chunk("s_guard", b"\x00\x01" * 160))
        asyncio.run(driver.send_tool_result("s_guard", "tu_1", {"ok": True}))
    assert fake_conn.send_event.call_count == 0


def test_3_cancelled_turn_audio_is_dropped():
    events = [
        _ev(VoiceEventType.INTERRUPTED),
        _ev(VoiceEventType.AUDIO_OUTPUT, audio_payload=AudioOutputPayload(audio_bytes=b"\x01\x02" * 64)),
    ]
    _, _, _, sent_bytes = _run(events)
    assert sent_bytes == []


def test_4_duplicate_final_transcript_is_ignored():
    events = [
        _ev(
            VoiceEventType.TRANSCRIPT_DELTA,
            transcript_payload=TranscriptDeltaPayload(role="assistant", delta="Hello customer.", is_final=True, turn_id="t_dup"),
        ),
        _ev(
            VoiceEventType.TRANSCRIPT_DELTA,
            transcript_payload=TranscriptDeltaPayload(role="assistant", delta="Hello customer.", is_final=True, turn_id="t_dup"),
        ),
    ]
    _, _, sent_text, _ = _run(events)
    finals = [m for m in sent_text if m.get("type") == "transcript" and m.get("role") == "assistant" and m.get("is_final")]
    assert len(finals) == 1


def test_5_stale_audio_dropped_until_new_turn():
    events = [
        _ev(VoiceEventType.AUDIO_OUTPUT, audio_payload=AudioOutputPayload(audio_bytes=b"\x01\x01" * 32, turn_id="prov_resp_1")),
        _ev(VoiceEventType.INTERRUPTED),
        _ev(VoiceEventType.AUDIO_OUTPUT, audio_payload=AudioOutputPayload(audio_bytes=b"\x03\x04" * 32, turn_id="prov_resp_1")),
        _ev(
            VoiceEventType.TRANSCRIPT_DELTA,
            transcript_payload=TranscriptDeltaPayload(role="user", delta="Show villas in Chennai", is_final=True, turn_id="u_new"),
        ),
        _ev(VoiceEventType.AUDIO_OUTPUT, audio_payload=AudioOutputPayload(audio_bytes=b"\x07\x08" * 32, turn_id="prov_resp_1")),
        _ev(VoiceEventType.AUDIO_OUTPUT, audio_payload=AudioOutputPayload(audio_bytes=b"\x05\x06" * 32, turn_id="prov_resp_2")),
    ]
    _, _, _, sent_bytes = _run(events)
    assert sent_bytes == [b"\x01\x01" * 32, b"\x05\x06" * 32]


def test_6_repeated_correction_cap_enforced():
    events = [
        _ev(
            VoiceEventType.TOOL_USE_REQUEST,
            tool_request_payload=ToolUseRequestPayload(
                tool_use_id=f"c_{i}",
                tool_name="resolve_customer_correction",
                arguments={"disputed_claim": f"claim {i}", "correction_area": "general"},
            ),
        )
        for i in range(3)
    ]
    _, driver, _, _ = _run(events)
    assert len(driver.tool_results) == 3
    assert driver.tool_results[2]["result"]["data"].get("loop_guarded") is True


def test_7_identical_tool_dedup_in_same_epoch():
    events = [
        _ev(
            VoiceEventType.TOOL_USE_REQUEST,
            tool_request_payload=ToolUseRequestPayload(
                tool_use_id="dedup_1",
                tool_name="resolve_customer_correction",
                arguments={"disputed_claim": "same claim", "correction_area": "memory"},
            ),
        ),
        _ev(
            VoiceEventType.TOOL_USE_REQUEST,
            tool_request_payload=ToolUseRequestPayload(
                tool_use_id="dedup_2",
                tool_name="resolve_customer_correction",
                arguments={"disputed_claim": "same claim", "correction_area": "memory"},
            ),
        ),
    ]
    orch, driver, _, _ = _run(events)
    assert len(driver.tool_results) == 2
    assert len(orch.session_state.customer_corrections) == 1
    assert orch._correction_attempts_in_epoch.get(orch._turn_epoch, 0) == 2


def test_8_internal_query_sanitization():
    raw = 'Hello [Tool Call Request: search_properties] {"tool_name":"search_properties"} SELECT * FROM properties WHERE city="Chennai"; Here are your villas.'
    cleaned = VoiceSessionOrchestrator._sanitize_customer_transcript(raw)
    assert "Tool Call Request" not in cleaned
    assert "tool_name" not in cleaned
    assert "SELECT" not in cleaned
    assert "Here are your villas." in cleaned


def test_9_delayed_stale_tool_ownership_suppresses_ui():
    def _prep(orch):
        orch._latest_ui_tool_epoch = 5
        orch._turn_epoch = 2

    events = [
        _ev(
            VoiceEventType.TOOL_USE_REQUEST,
            tool_request_payload=ToolUseRequestPayload(
                tool_use_id="stale_1",
                tool_name="search_properties",
                arguments={"city": "Chennai", "property_type": "Villa"},
            ),
        )
    ]
    _, driver, sent_text, _ = _run(events, pre_setup=_prep)
    assert len(driver.tool_results) == 1
    assert not any(m.get("type") == "tool_call_complete" for m in sent_text)


def test_10_catalogue_aware_asr_normalization():
    n1 = VoiceSessionOrchestrator._normalize_asr_utterance("Show me Residential Property 13")
    n2 = VoiceSessionOrchestrator._normalize_asr_utterance("Show me Villa 11 and Villa 12")
    n3 = VoiceSessionOrchestrator._normalize_asr_utterance("Show me Residential Property fifteen")
    assert "Residential Property 13" in n1
    assert "Villa 11" in n2 and "Villa 12" in n2
    assert "residential property" in n3.lower()


def test_11_legitimate_one_floor_preserved():
    text = "Show me a one floor villa in Chennai"
    norm = VoiceSessionOrchestrator._normalize_asr_utterance(text)
    assert "one floor" in norm.lower()
    assert "crore" not in norm.lower()


def test_12_legitimate_goa_preserved():
    text = "Show me villas in Goa"
    norm = VoiceSessionOrchestrator._normalize_asr_utterance(text)
    assert "goa" in norm.lower()
    assert "southpoint court" not in norm.lower()


def test_13_ambiguous_property_clarification_via_dataset():
    svc = DemoDatasetService.get_instance()
    assert len(svc.projects) == 200
    assert VoiceSessionOrchestrator._normalize_asr_utterance("Tell me about Southpoint") == "Tell me about Southpoint"


def test_14_structured_result_consistency():
    svc = DemoDatasetService.get_instance()
    matches = svc.search_properties(city="Chennai", property_type="Villa")
    summary = VoiceSessionOrchestrator._recommendation_summary(matches[:3], {"city": "Chennai", "property_type": "Villa"}, "en-IN", total_matches=len(matches))
    assert str(len(matches)) in summary


def test_15_budget_asr_one_floor_to_crore():
    norm = VoiceSessionOrchestrator._normalize_asr_utterance("Apartments in Bangalore within one floor")
    assert "within one crore" in norm.lower()
