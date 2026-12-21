import asyncio
import json
import uuid
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.models.appointment import Appointment, AppointmentReminder
from app.schemas.agent_tools import AgentToolResponse
from app.services.voice.base import (
    ToolUseRequestPayload,
    TranscriptDeltaPayload,
    VoiceEventType,
    VoiceServerEvent,
)
from app.services.voice.orchestrator import VoiceSessionOrchestrator
from app.services.voice.booking_confirmation import BookingConfirmationGate


class _MutationDriver:
    provider_name = "mock"
    model_id = "test"

    def __init__(self, events):
        self.events = events
        self.results = []

    async def receive_events(self, _session_id):
        for event in self.events:
            yield event

    async def send_tool_result(self, **kwargs):
        self.results.append(kwargs)

    async def end_session(self, _session_id):
        return None


@pytest.mark.parametrize(
    ("action", "reply"),
    [
        ("reschedule", "Yes, but change it to 5 PM."),
        ("reschedule", "Is it rescheduled?"),
        ("cancel", "No, cancel it."),
        ("cancel", "Wait a minute."),
    ],
)
def test_mutation_gate_rejects_negative_ambiguous_or_changed_reply(action, reply):
    gate = BookingConfirmationGate()
    proposal = {
        "action": action,
        "property_name": "Southpoint Court",
        "visit_date": "2026-12-10" if action == "reschedule" else "2026-12-08",
        "visit_time": "04:00 PM - 05:00 PM" if action == "reschedule" else "03:00 PM - 04:00 PM",
        "confirmation_question": (
            "Shall I confirm your appointment?" if action == "reschedule"
            else "Shall I cancel this appointment?"
        ),
    }
    if action == "reschedule":
        proposal["original_appointment"] = {
            "property_name": "Southpoint Court",
            "visit_date": "2026-12-08",
            "visit_time": "03:00 PM - 04:00 PM",
        }
    gate.prepare(proposal, "proposal-turn")
    readback = (
        "Your current visit to Southpoint Court is December 8 at 3 PM. "
        "I propose moving it to Southpoint Court on December 10 at 4 PM. "
        "Shall I confirm your appointment?" if action == "reschedule" else
        "Your visit to Southpoint Court on December 8 at 3 PM. Shall I cancel this appointment?"
    )
    gate.observe_assistant(readback, "proposal-turn")
    assert gate.observe_customer(reply, "customer-turn") is False
    assert gate.consume("customer-turn") is None


@pytest.mark.parametrize("action", ["reschedule", "cancel"])
def test_voice_mutation_executes_once_only_after_readback_and_explicit_approval(
    action, monkeypatch, tmp_path
):
    # The fixture database is isolated and discarded; no Development records are touched.
    engine = create_engine(f"sqlite:///{tmp_path / 'voice-mutation.sqlite3'}")
    Appointment.__table__.create(engine)
    AppointmentReminder.__table__.create(engine)
    db = Session(engine)
    customer_id = uuid.uuid4()
    original_date = date.today() + timedelta(days=10)
    proposed_date = original_date + timedelta(days=2)
    appointment = Appointment(
        id=uuid.uuid4(), visiting_id="VIS-KEEP-001", customer_id=customer_id,
        customer_name="Temporary Test Customer", contact_number="9000000000",
        project_id="BM-0013", property_name="Southpoint Court",
        property_address="Temporary Test Address", city="Bengaluru",
        visit_date=original_date, visit_time="03:00 PM - 04:00 PM",
        timezone="Asia/Kolkata", appointment_type="In-Person Site Visit",
        booking_status="confirmed", booking_source="test",
    )
    db.add(appointment)
    for reminder_type in ("24h", "1h"):
        db.add(AppointmentReminder(
            id=uuid.uuid4(), appointment_id=appointment.id,
            visiting_id=appointment.visiting_id, reminder_type=reminder_type,
            scheduled_for=datetime.now(timezone.utc) + timedelta(days=1),
            delivery_status="scheduled", message="Temporary appointment reminder",
        ))
    db.commit()
    driver = _MutationDriver([])
    orchestrator = VoiceSessionOrchestrator(
        session_id=f"mutation-{action}", driver=driver, db=db,
        customer_id=customer_id, user_role="customer", user_id=customer_id,
        is_verified=True,
    )
    orchestrator.is_active = True
    monkeypatch.setattr(
        orchestrator, "_verified_booking_customer",
        lambda: SimpleNamespace(id=customer_id),
    )
    monkeypatch.setattr("app.services.voice.orchestrator.settings.DRY_RUN_TEST_MODE", False)
    monkeypatch.setattr(orchestrator, "_record_audit_log", lambda **_kwargs: None)

    async def no_close():
        orchestrator.is_active = False
        orchestrator._is_closed = True

    monkeypatch.setattr(orchestrator, "close", no_close)
    calls = []
    from app.services.agent.dispatcher import dispatch_agent_tool as real_dispatch

    def dispatch(**kwargs):
        calls.append(kwargs)
        return real_dispatch(**kwargs)

    monkeypatch.setattr("app.services.voice.orchestrator.dispatch_agent_tool", dispatch)
    tool_name = "reschedule_site_visit" if action == "reschedule" else "cancel_site_visit"
    args = {"visiting_id": "VIS-KEEP-001"}
    if action == "reschedule":
        args.update({"new_visit_date": proposed_date.isoformat(), "new_visit_time": "04:00 PM"})
    request = VoiceServerEvent(
        event_type=VoiceEventType.TOOL_USE_REQUEST, session_id=orchestrator.session_id,
        tool_request_payload=ToolUseRequestPayload(tool_name, "mut-1", args),
    )
    readback = (
        f"Your current visit to Southpoint Court is on {original_date.strftime('%B %d')} at 3 PM. "
        f"I propose moving it to Southpoint Court on {proposed_date.strftime('%B %d')} at 4 PM. "
        "Your Visiting ID will remain VIS-KEEP-001. Shall I confirm your appointment?"
        if action == "reschedule" else
        f"You asked to cancel your visit to Southpoint Court on {original_date.strftime('%B %d')} at 3 PM. "
        "Visiting ID VIS-KEEP-001. Shall I cancel this appointment?"
    )
    assistant = VoiceServerEvent(
        event_type=VoiceEventType.TRANSCRIPT_DELTA, session_id=orchestrator.session_id,
        transcript_payload=TranscriptDeltaPayload("assistant", readback, True, "asst-1"),
    )
    approval_text = "Yes, confirm." if action == "reschedule" else "Yes, cancel it."
    approval = VoiceServerEvent(
        event_type=VoiceEventType.TRANSCRIPT_DELTA, session_id=orchestrator.session_id,
        transcript_payload=TranscriptDeltaPayload("user", approval_text, True, "user-1"),
    )
    duplicate_approval = approval
    retry = VoiceServerEvent(
        event_type=VoiceEventType.TOOL_USE_REQUEST, session_id=orchestrator.session_id,
        tool_request_payload=ToolUseRequestPayload(tool_name, "mut-2", args),
    )
    driver.events = [request, assistant, approval, duplicate_approval, retry]
    sent = []

    async def send_text(message):
        sent.append(json.loads(message))

    async def send_bytes(_data):
        raise AssertionError("Unexpected audio in mutation approval test")

    try:
        asyncio.run(orchestrator.run_pipeline(send_text, send_bytes))
        assert len(calls) == 1
        assert calls[0]["tool_name"] == tool_name
        assert calls[0]["raw_arguments"]["customer_id"] == str(customer_id)
        if action == "reschedule":
            assert calls[0]["raw_arguments"]["new_visit_date"] == proposed_date.isoformat()
            assert calls[0]["raw_arguments"]["new_visit_time"] == "04:00 PM - 05:00 PM"
            db.refresh(appointment)
            assert appointment.visit_date == proposed_date
            assert appointment.visit_time == "04:00 PM - 05:00 PM"
            assert appointment.visiting_id == "VIS-KEEP-001"
            reminders = db.query(AppointmentReminder).filter_by(appointment_id=appointment.id).all()
            assert len(reminders) == 2 and all(reminder.delivery_status == "scheduled" for reminder in reminders)
        else:
            db.refresh(appointment)
            assert appointment.booking_status == "cancelled"
            assert appointment.visiting_id == "VIS-KEEP-001"
            reminders = db.query(AppointmentReminder).filter_by(appointment_id=appointment.id).all()
            assert all(reminder.delivery_status == "cancelled" for reminder in reminders)
        completions = [e for e in sent if e.get("type") == "tool_call_complete" and e.get("tool_name") == tool_name]
        assert len(completions) == 3  # proposal, server execution, cached model retry
        successful = [event for event in completions if (event.get("data") or {}).get("saved") is True]
        assert len(successful) == 2
        assert all(event["data"]["visiting_id"] == "VIS-KEEP-001" for event in successful)
    finally:
        db.close()
        engine.dispose()
