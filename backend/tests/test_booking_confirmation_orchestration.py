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
        db=SimpleNamespace(get=lambda *a, **kw: None, add=lambda *a: None, commit=lambda: None, refresh=lambda *a: None),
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
            "property_name": "Residential Property 13",
            "visit_date": "2026-12-08",
            "visit_time": "03:00 PM - 04:00 PM",
        },
        "test-booking-session:turn:1",
    )
    orchestrator.booking_confirmation.observe_assistant(
        "Your requested visit is to Residential Property 13 on December 8 at 3 PM. "
        "Shall I confirm your appointment?",
        "test-booking-session:turn:1",
    )
    from app.services import booking_otp
    sent_emails = []
    monkeypatch.setattr(booking_otp, "_secret", lambda: b"x" * 32)
    monkeypatch.setattr(booking_otp, "limit_public_request", lambda *a: True)
    monkeypatch.setattr(booking_otp.secrets, "randbelow", lambda n: 482951)
    monkeypatch.setattr(booking_otp, "_send_branded_email", lambda *args: sent_emails.append(args))
    monkeypatch.setattr(
        orchestrator,
        "_proposal_customer",
        lambda: SimpleNamespace(
            id=customer_id,
            user_id=None,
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
                "property_name": "Residential Property 13",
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
                "property_name": "Residential Property 13",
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

    # Verbal approval must issue booking OTP challenge without persisting yet
    assert len(dispatch_calls) == 0
    assert orchestrator._booking_otp is not None
    assert len(sent_emails) == 1
    assert any(e.get("type") == "booking_otp_required" for e in sent)

    # Confirm with valid 6-digit OTP -> executes dispatch once and sends confirmation email
    orchestrator.is_active = True
    asyncio.run(orchestrator.confirm_booking_otp(orchestrator._booking_otp.id, "482951", send_text))
    assert len(dispatch_calls) == 1
    assert dispatch_calls[0]["tool_name"] == "book_site_visit"
    assert dispatch_calls[0]["raw_arguments"]["customer_id"] == str(customer_id)
    assert len(sent_emails) == 2
    completion_events = [
        event for event in sent
        if event.get("type") == "tool_call_complete" and (event.get("data") or {}).get("booking_confirmed") is True
    ]
    assert len(completion_events) == 1
    assert completion_events[0]["data"]["visiting_id"] == "VIS-TEST-ONCE"
    assert len(driver.tool_results) == 1
    assert driver.tool_results[0]["result"]["data"].get("saved") is False
    assert driver.tool_results[0]["result"]["data"].get("booking_confirmed") is False


def test_live_confirmation_loop_reproduction_with_fragmented_readback_and_db_persistence(monkeypatch):
    from datetime import date, timedelta
    from sqlalchemy import create_engine, select
    from sqlalchemy.orm import Session
    from sqlalchemy.pool import StaticPool
    from app.db.base import Base
    from app.models.appointment import Appointment, AppointmentReminder
    from app.models.customer import Customer

    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)

    with Session(engine) as db:
        customer = Customer(
            full_name="Live Test Customer",
            phone="+919900011223",
            email="live-confirm@example.invalid",
            is_verified=True,
        )
        db.add(customer)
        db.commit()
        db.refresh(customer)

        visit_day = (date.today() + timedelta(days=1)).isoformat()
        driver = _TranscriptDriver([])
        orch = VoiceSessionOrchestrator(
            session_id="live-loop-repro",
            driver=driver,
            db=db,
            customer_id=customer.id,
            user_role="customer",
            user_id=customer.id,
            is_verified=True,
            english_only=True,
        )
        orch.is_active = True

        async def no_close():
            orch.is_active = False
            orch._is_closed = True

        monkeypatch.setattr(orch, "close", no_close)
        monkeypatch.setattr(orch, "_record_audit_log", lambda **_kwargs: None)
        monkeypatch.setattr("app.services.voice.orchestrator.settings.DRY_RUN_TEST_MODE", False)

        # 1. User requests booking -> model calls book_site_visit -> proposal prepared
        # 2. Assistant readback arrives fragmented across is_final=False chunks with "04: 00 PM"
        # 3. User replies "Yeah book this confirm." and repeats "Confirmed."
        # 4. Model retries book_site_visit -> must receive cached confirmed result, zero duplicates
        driver.events = [
            VoiceServerEvent(
                event_type=VoiceEventType.TRANSCRIPT_DELTA,
                session_id=orch.session_id,
                transcript_payload=TranscriptDeltaPayload(
                    role="user",
                    delta="Can you book Residential Property 13 for tomorrow at four PM?",
                    is_final=True,
                    turn_id="u1",
                ),
            ),
            VoiceServerEvent(
                event_type=VoiceEventType.TOOL_USE_REQUEST,
                session_id=orch.session_id,
                tool_request_payload=ToolUseRequestPayload(
                    tool_name="book_site_visit",
                    tool_use_id="call-prep-1",
                    arguments={
                        "project_id": "BM-0013",
                        "property_name": "Residential Property 13",
                        "visit_date": visit_day,
                        "visit_time": "04:00 PM - 05:00 PM",
                    },
                ),
            ),
            VoiceServerEvent(
                event_type=VoiceEventType.TRANSCRIPT_DELTA,
                session_id=orch.session_id,
                transcript_payload=TranscriptDeltaPayload(
                    role="assistant",
                    delta=f"Your requested visit is to Residential Property 13 on {visit_day} at 04: 00 PM - 05:00 PM.",
                    is_final=False,
                    turn_id="a1",
                ),
            ),
            VoiceServerEvent(
                event_type=VoiceEventType.TRANSCRIPT_DELTA,
                session_id=orch.session_id,
                transcript_payload=TranscriptDeltaPayload(
                    role="assistant",
                    delta="Shall I confirm your appointment?",
                    is_final=True,
                    turn_id="a1",
                ),
            ),
            VoiceServerEvent(
                event_type=VoiceEventType.TRANSCRIPT_DELTA,
                session_id=orch.session_id,
                transcript_payload=TranscriptDeltaPayload(
                    role="user",
                    delta="Yeah book this confirm.",
                    is_final=True,
                    turn_id="u2",
                ),
            ),
            VoiceServerEvent(
                event_type=VoiceEventType.TRANSCRIPT_DELTA,
                session_id=orch.session_id,
                transcript_payload=TranscriptDeltaPayload(
                    role="user",
                    delta="Confirmed.",
                    is_final=True,
                    turn_id="u3",
                ),
            ),
            VoiceServerEvent(
                event_type=VoiceEventType.TOOL_USE_REQUEST,
                session_id=orch.session_id,
                tool_request_payload=ToolUseRequestPayload(
                    tool_name="book_site_visit",
                    tool_use_id="call-retry-1",
                    arguments={
                        "project_id": "BM-0013",
                        "property_name": "Residential Property 13",
                        "visit_date": visit_day,
                        "visit_time": "04:00 PM - 05:00 PM",
                    },
                ),
            ),
        ]

        sent = []

        async def send_text(msg):
            sent.append(json.loads(msg))

        async def send_bytes(_data):
            return None

        from app.services import booking_otp
        sent_emails = []
        monkeypatch.setattr(booking_otp, "_secret", lambda: b"x" * 32)
        monkeypatch.setattr(booking_otp, "limit_public_request", lambda *a: True)
        monkeypatch.setattr(booking_otp.secrets, "randbelow", lambda n: 482951)
        monkeypatch.setattr(booking_otp, "_send_branded_email", lambda *args: sent_emails.append(args))

        asyncio.run(orch.run_pipeline(send_text, send_bytes))

        # Before OTP verification: zero appointments in DB, OTP challenge active
        assert db.scalars(select(Appointment)).all() == []
        assert orch._booking_otp is not None
        assert len(sent_emails) == 1

        # Verify OTP -> commits exactly one appointment + 2 reminders + confirmation email
        orch.is_active = True
        asyncio.run(orch.confirm_booking_otp(orch._booking_otp.id, "482951", send_text))

        appts = db.scalars(select(Appointment)).all()
        assert len(appts) == 1
        assert appts[0].property_name == "Residential Property 13"
        assert appts[0].visiting_id.startswith("VIS-")
        assert appts[0].booking_status == "confirmed"
        assert len(sent_emails) == 2

        reminders = db.scalars(select(AppointmentReminder)).all()
        assert len(reminders) == 2
        assert {r.reminder_type for r in reminders} == {"24h", "1h"}

        confirmed_events = [
            e for e in sent
            if e.get("type") == "tool_call_complete" and (e.get("data") or {}).get("booking_confirmed") is True
        ]
        assert len(confirmed_events) >= 1
        assert confirmed_events[0]["data"]["visiting_id"] == appts[0].visiting_id

    Base.metadata.drop_all(engine)
    engine.dispose()


def test_second_live_booking_conversation_perfect_then_confirmed(monkeypatch):
    from datetime import date, timedelta
    from sqlalchemy import create_engine, select
    from sqlalchemy.orm import Session
    from sqlalchemy.pool import StaticPool
    from app.db.base import Base
    from app.models.appointment import Appointment, AppointmentReminder
    from app.models.customer import Customer

    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)

    with Session(engine) as db:
        customer = Customer(
            full_name="Live Test Customer Two",
            phone="+919900099887",
            email="live-confirm-2@example.invalid",
            is_verified=True,
        )
        db.add(customer)
        db.commit()
        db.refresh(customer)

        visit_day = (date.today() + timedelta(days=2)).isoformat()
        driver = _TranscriptDriver([])
        orch = VoiceSessionOrchestrator(
            session_id="live-loop-repro-2",
            driver=driver,
            db=db,
            customer_id=customer.id,
            user_role="customer",
            user_id=customer.id,
            is_verified=True,
            english_only=True,
        )
        orch.is_active = True

        async def no_close():
            orch.is_active = False
            orch._is_closed = True

        monkeypatch.setattr(orch, "close", no_close)
        monkeypatch.setattr(orch, "_record_audit_log", lambda **_kwargs: None)
        monkeypatch.setattr("app.services.voice.orchestrator.settings.DRY_RUN_TEST_MODE", False)

        driver.events = [
            VoiceServerEvent(
                event_type=VoiceEventType.TRANSCRIPT_DELTA,
                session_id=orch.session_id,
                transcript_payload=TranscriptDeltaPayload(
                    role="user",
                    delta="Okay fine could you please provide an appointment for day after tomorrow at eleven a m.",
                    is_final=True,
                    turn_id="u1",
                ),
            ),
            VoiceServerEvent(
                event_type=VoiceEventType.TOOL_USE_REQUEST,
                session_id=orch.session_id,
                tool_request_payload=ToolUseRequestPayload(
                    tool_name="book_site_visit",
                    tool_use_id="prep-1",
                    arguments={
                        "project_id": "BM-0013",
                        "property_name": "Residential Property 13",
                        "visit_date": visit_day,
                        "visit_time": "11:00 AM - 12:00 PM",
                    },
                ),
            ),
            VoiceServerEvent(
                event_type=VoiceEventType.TRANSCRIPT_DELTA,
                session_id=orch.session_id,
                transcript_payload=TranscriptDeltaPayload(
                    role="assistant",
                    delta=f"Your requested visit is to Residential Property 13 on {visit_day} at 11: 00 AM - 12: 00 PM. Shall I confirm your appointment?",
                    is_final=True,
                    turn_id="a1",
                ),
            ),
            VoiceServerEvent(
                event_type=VoiceEventType.TRANSCRIPT_DELTA,
                session_id=orch.session_id,
                transcript_payload=TranscriptDeltaPayload(
                    role="user",
                    delta="Perfect.",
                    is_final=True,
                    turn_id="u2",
                ),
            ),
            VoiceServerEvent(
                event_type=VoiceEventType.TOOL_USE_REQUEST,
                session_id=orch.session_id,
                tool_request_payload=ToolUseRequestPayload(
                    tool_name="book_site_visit",
                    tool_use_id="prep-2",
                    arguments={
                        "project_id": "BM-0013",
                        "property_name": "Residential Property 13",
                        "visit_date": visit_day,
                        "visit_time": "11:00 AM - 12:00 PM",
                    },
                ),
            ),
            VoiceServerEvent(
                event_type=VoiceEventType.TRANSCRIPT_DELTA,
                session_id=orch.session_id,
                transcript_payload=TranscriptDeltaPayload(
                    role="user",
                    delta="Confirmed.",
                    is_final=True,
                    turn_id="u3",
                ),
            ),
            VoiceServerEvent(
                event_type=VoiceEventType.TRANSCRIPT_DELTA,
                session_id=orch.session_id,
                transcript_payload=TranscriptDeltaPayload(
                    role="user",
                    delta="Confirmed.",
                    is_final=True,
                    turn_id="u4",
                ),
            ),
        ]

        sent = []

        async def send_text(msg):
            sent.append(json.loads(msg))

        async def send_bytes(_data):
            return None

        from app.services import booking_otp
        sent_emails = []
        monkeypatch.setattr(booking_otp, "_secret", lambda: b"x" * 32)
        monkeypatch.setattr(booking_otp, "limit_public_request", lambda *a: True)
        monkeypatch.setattr(booking_otp.secrets, "randbelow", lambda n: 482951)
        monkeypatch.setattr(booking_otp, "_send_branded_email", lambda *args: sent_emails.append(args))

        asyncio.run(orch.run_pipeline(send_text, send_bytes))

        # Repeated prep-2 must ask short clarification without wiping proposal
        assert driver.tool_results[1]["result"]["data"]["message"] == "Please say 'Yes' or 'Confirmed' to finalize your visit."

        assert db.scalars(select(Appointment)).all() == []
        assert orch._booking_otp is not None
        orch.is_active = True
        asyncio.run(orch.confirm_booking_otp(orch._booking_otp.id, "482951", send_text))

        appts = db.scalars(select(Appointment)).all()
        assert len(appts) == 1
        assert appts[0].property_name == "Residential Property 13"
        assert appts[0].visiting_id.startswith("VIS-")
        assert appts[0].booking_status == "confirmed"
        assert len(sent_emails) == 2

        reminders = db.scalars(select(AppointmentReminder)).all()
        assert len(reminders) == 2

        confirmed_events = [
            e for e in sent
            if e.get("type") == "tool_call_complete" and (e.get("data") or {}).get("booking_confirmed") is True
        ]
        assert len(confirmed_events) == 1
        assert confirmed_events[0]["data"]["visiting_id"] == appts[0].visiting_id

    Base.metadata.drop_all(engine)
    engine.dispose()
