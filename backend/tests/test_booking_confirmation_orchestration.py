import asyncio
import json
import uuid
from types import SimpleNamespace

from app.schemas.agent_tools import AgentToolResponse
from app.services.voice.base import (
    ToolUseRequestPayload,
    TranscriptDeltaPayload,
    VoiceEventType,
    VoiceServerEvent,
)
from app.services.voice.orchestrator import VoiceSessionOrchestrator


class _TranscriptDriver:
    provider_name = "mock"
    model_id = "test"

    def __init__(self, events):
        self.events = events
        self.tool_results = []

    async def receive_events(self, _session_id):
        for event in self.events:
            yield event

    async def send_tool_result(self, **kwargs):
        self.tool_results.append(kwargs)

    async def end_session(self, _session_id):
        return None


def test_final_approval_executes_once_without_waiting_for_model_tool_request(monkeypatch):
    customer_id = uuid.uuid4()
    visit_id = uuid.uuid4()
    driver = _TranscriptDriver([])
    orchestrator = VoiceSessionOrchestrator(
        session_id="test-booking-session",
        driver=driver,
        db=object(),
        customer_id=customer_id,
        user_role="customer",
        user_id=customer_id,
        is_verified=True,
    )
    orchestrator.is_active = True
    orchestrator._active_turn_id = "test-booking-session:turn:1"
    orchestrator._pending_user_turn_id = "test-booking-session:turn:2"
    orchestrator.booking_confirmation.prepare(
        {
            "project_id": "BM-0013",
            "property_name": "Southpoint Court",
            "visit_date": "2026-12-08",
            "visit_time": "03:00 PM - 04:00 PM",
        },
        "test-booking-session:turn:1",
    )
    orchestrator.booking_confirmation.observe_assistant(
        "Your requested visit is to Southpoint Court on December 8 at 3 PM. "
        "Shall I confirm your appointment?",
        "test-booking-session:turn:1",
    )
    monkeypatch.setattr(
        orchestrator,
        "_verified_booking_customer",
        lambda: SimpleNamespace(
            id=customer_id,
            full_name="Test Customer",
            phone="9000000000",
            email="test-customer@example.invalid",
        ),
    )
    monkeypatch.setattr(orchestrator, "_validate_booking_proposal", lambda _args: None)
    monkeypatch.setattr(orchestrator, "_record_audit_log", lambda **_kwargs: None)
    async def no_close():
        orchestrator.is_active = False
        orchestrator._is_closed = True

    monkeypatch.setattr(orchestrator, "close", no_close)
    monkeypatch.setattr("app.services.voice.orchestrator.settings.DRY_RUN_TEST_MODE", False)
    dispatch_calls = []

    def dispatch(**kwargs):
        dispatch_calls.append(kwargs)
        return AgentToolResponse(
            tool_name="book_site_visit",
            success=True,
            data={
                "saved": True,
                "booking_confirmed": True,
                "visit_id": str(visit_id),
                "visiting_id": "VIS-TEST-ONCE",
                "project_id": "BM-0013",
                "property_name": "Southpoint Court",
                "visit_date": "2026-12-08",
                "visit_time": "03:00 PM - 04:00 PM",
            },
        )

    monkeypatch.setattr("app.services.voice.orchestrator.dispatch_agent_tool", dispatch)
    approval = VoiceServerEvent(
        event_type=VoiceEventType.TRANSCRIPT_DELTA,
        session_id=orchestrator.session_id,
        transcript_payload=TranscriptDeltaPayload(
            role="user",
            delta="Yeah, confirm, book this.",
            is_final=True,
            turn_id="provider-turn-2",
        ),
    )
    model_retry = VoiceServerEvent(
        event_type=VoiceEventType.TOOL_USE_REQUEST,
        session_id=orchestrator.session_id,
        tool_request_payload=ToolUseRequestPayload(
            tool_name="book_site_visit",
            tool_use_id="model-retry-1",
            arguments={
                "project_id": "BM-0013",
                "property_name": "Southpoint Court",
                "visit_date": "2026-12-08",
                "visit_time": "03:00 PM - 04:00 PM",
            },
        ),
    )
    driver.events = [approval, approval, model_retry]
    sent = []

    async def send_text(message):
        sent.append(json.loads(message))

    async def send_bytes(_data):
        raise AssertionError("No audio expected in transcript-only acceptance test")

    asyncio.run(orchestrator.run_pipeline(send_text, send_bytes))

    assert len(dispatch_calls) == 1
    assert dispatch_calls[0]["tool_name"] == "book_site_visit"
    assert dispatch_calls[0]["raw_arguments"]["customer_id"] == str(customer_id)
    assert dispatch_calls[0]["raw_arguments"]["idempotency_key"]
    completion_events = [event for event in sent if event.get("type") == "tool_call_complete"]
    assert len(completion_events) == 2
    assert all(
        (event.get("data") or {}).get("visiting_id") == "VIS-TEST-ONCE"
        for event in completion_events
    ), [sorted((event.get("data") or {}).keys()) for event in completion_events]
    assert len(driver.tool_results) == 1
    assert driver.tool_results[0]["result"]["data"]["visiting_id"] == "VIS-TEST-ONCE"
