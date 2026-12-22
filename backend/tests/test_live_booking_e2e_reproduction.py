import asyncio
import json
import uuid
from datetime import date, timedelta

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.db.base import Base
from app.models.appointment import Appointment, AppointmentReminder
from app.models.customer import Customer
from app.services.voice.base import (
    AudioOutputPayload,
    ToolUseRequestPayload,
    TranscriptDeltaPayload,
    VoiceEventType,
    VoiceServerEvent,
)
from app.services.voice.bedrock_streaming import BedrockNovaSonicParser
from app.services.voice.orchestrator import VoiceSessionOrchestrator


from app.services import booking_otp as _booking_otp_svc


@pytest.fixture(autouse=True)
def _mock_booking_otp_delivery(monkeypatch):
    monkeypatch.setattr(_booking_otp_svc, "_secret", lambda: b"z" * 32)
    monkeypatch.setattr(_booking_otp_svc, "limit_public_request", lambda *a: True)
    monkeypatch.setattr(_booking_otp_svc.secrets, "randbelow", lambda n: 482951)
    monkeypatch.setattr(_booking_otp_svc, "_send_branded_email", lambda *args: None)


def _complete_booking_otp(orch: VoiceSessionOrchestrator, sent: list, code: str = "482951") -> None:
    assert orch._booking_otp is not None
    orch.is_active = True
    asyncio.run(orch.confirm_booking_otp(orch._booking_otp.id, code, lambda m: asyncio.sleep(0, result=sent.append(json.loads(m)))))


class _StreamDriver:
    provider_name = "nova_sonic"
    model_id = "amazon.nova-2-sonic-v1:0"

    def __init__(self, events):
        self.events = list(events)
        self.tool_results = []

    async def receive_events(self, _session_id):
        for event in self.events:
            yield event

    async def send_tool_result(self, **kwargs):
        self.tool_results.append(kwargs)

    async def end_session(self, _session_id):
        return None


def _make_isolated_db():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    return engine


def _create_customer(db: Session, suffix: str = "1") -> Customer:
    cust = Customer(
        full_name="Shyam Test",
        phone=f"+9199887766{suffix.zfill(2)[-2:]}",
        email=f"cust-{uuid.uuid4().hex[:8]}@example.invalid",
        is_verified=True,
    )
    db.add(cust)
    db.commit()
    db.refresh(cust)
    return cust


def _setup_orchestrator(monkeypatch, db: Session, customer: Customer, events):
    driver = _StreamDriver(events)
    orch = VoiceSessionOrchestrator(
        session_id=f"live-repro-{uuid.uuid4().hex[:8]}",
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
    return orch, driver


def _parse_nova_chunks(session_id: str, raw_events: list[dict]):
    roles = {}
    buffers = {}
    parsed = []
    for raw in raw_events:
        evt = BedrockNovaSonicParser.parse_event(raw, session_id, roles, buffers)
        if evt is not None:
            parsed.append(evt)
    return parsed


@pytest.mark.parametrize(
    "approval_phrase",
    [
        "Yeah confirm.",
        "Yes.",
        "Sure yes.",
        "Confirm.",
        "Confirm book this.",
    ],
)
def test_live_nonfinal_approval_phrases_execute_independently(monkeypatch, approval_phrase):
    """Reproduce exact 03:21 PM IST live failure: Nova Sonic emits only is_final=False user transcripts
    and calls book_site_visit again after each approval."""
    engine = _make_isolated_db()
    try:
        with Session(engine) as db:
            customer = _create_customer(db)
            visit_day = (date.today() + timedelta(days=2)).isoformat()
            sid = "live-session-0321"

            # Raw Nova Sonic events: textOutput without contentStart -> contentEnd (END_TURN) -> is_final=True
            raw_stream = [
                {"textOutput": {"contentName": "u_req", "role": "USER", "content": "Okay all perfect could you please book "}},
                {"textOutput": {"contentName": "u_req", "role": "USER", "content": "your appointment for day after tomorrow at eleven am."}},
                {"contentEnd": {"contentName": "u_req", "stopReason": "END_TURN"}},
                {
                    "toolUse": {
                        "toolName": "book_site_visit",
                        "toolUseId": "tool-prep-1",
                        "content": {
                            "project_id": "BM-0013",
                            "property_name": "Residential Property 13",
                            "visit_date": visit_day,
                            "visit_time": "11:00 AM - 12:00 PM",
                        },
                    }
                },
                {
                    "textOutput": {
                        "contentName": "a_prop",
                        "role": "ASSISTANT",
                        "content": f"Your requested visit is to Residential Property 13 on {visit_day} at 11: 00 AM - 12: 00 PM. Shall I confirm your appointment?",
                    }
                },
                {"contentEnd": {"contentName": "a_prop", "stopReason": "END_TURN"}},
                # Customer speaks affirmative phrase as ASR delta + contentEnd END_TURN
                {"textOutput": {"contentName": "u_app", "role": "USER", "content": approval_phrase}},
                {"contentEnd": {"contentName": "u_app", "stopReason": "END_TURN"}},
                # Model immediately calls book_site_visit again
                {
                    "toolUse": {
                        "toolName": "book_site_visit",
                        "toolUseId": "tool-retry-1",
                        "content": {
                            "project_id": "BM-0013",
                            "property_name": "Residential Property 13",
                            "visit_date": visit_day,
                            "visit_time": "11:00 AM - 12:00 PM",
                        },
                    }
                },
            ]
            events = _parse_nova_chunks(sid, raw_stream)
            orch, driver = _setup_orchestrator(monkeypatch, db, customer, events)
            sent = []

            async def send_text(msg):
                sent.append(json.loads(msg))

            async def send_bytes(_data):
                return None

            asyncio.run(orch.run_pipeline(send_text, send_bytes))
            assert db.scalars(select(Appointment)).all() == []
            _complete_booking_otp(orch, sent)

            appts = db.scalars(select(Appointment)).all()
            assert len(appts) == 1
            appt = appts[0]
            assert appt.project_id == "BM-0013"
            assert appt.property_name == "Residential Property 13"
            assert appt.customer_id == customer.id
            assert appt.visit_date.isoformat() == visit_day
            assert appt.visit_time == "11:00 AM - 12:00 PM"
            assert appt.booking_status == "confirmed"
            assert appt.visiting_id.startswith("VIS-")

            reminders = db.scalars(select(AppointmentReminder)).all()
            assert len(reminders) == 2

            confirmed_ws = [
                e for e in sent
                if e.get("type") == "tool_call_complete" and (e.get("data") or {}).get("booking_confirmed") is True
            ]
            assert len(confirmed_ws) >= 1
            assert confirmed_ws[0]["data"]["visiting_id"] == appt.visiting_id

            # Must never loop back to "Please say 'Yes' or 'Confirmed' to finalize your visit."
            loop_messages = [
                tr for tr in driver.tool_results
                if "finalize your visit" in str((tr.get("result") or {}).get("data", {}).get("message", "")).lower()
            ]
            assert loop_messages == []
    finally:
        Base.metadata.drop_all(engine)
        engine.dispose()


@pytest.mark.parametrize(
    "negative_phrase",
    [
        "No.",
        "No, don't book.",
        "Do not confirm.",
        "Cancel this.",
        "Not now.",
        "I don't want to book.",
        "Yes, but don't book it yet.",
        "Don't confirm the appointment.",
        "No, make it twelve PM.",
        "Change it to Friday.",
        "Book another property.",
        "Yes, but make it tomorrow instead.",
    ],
)
def test_negative_and_correction_phrases_never_create_appointments(monkeypatch, negative_phrase):
    engine = _make_isolated_db()
    try:
        with Session(engine) as db:
            customer = _create_customer(db)
            visit_day = (date.today() + timedelta(days=2)).isoformat()
            events = [
                VoiceServerEvent(
                    event_type=VoiceEventType.TRANSCRIPT_DELTA,
                    session_id="neg-test",
                    transcript_payload=TranscriptDeltaPayload(role="user", delta="Book Residential Property 13.", is_final=True, turn_id="u1"),
                ),
                VoiceServerEvent(
                    event_type=VoiceEventType.TOOL_USE_REQUEST,
                    session_id="neg-test",
                    tool_request_payload=ToolUseRequestPayload(
                        tool_name="book_site_visit",
                        tool_use_id="prep-neg",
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
                    session_id="neg-test",
                    transcript_payload=TranscriptDeltaPayload(
                        role="assistant",
                        delta=f"Your requested visit is to Residential Property 13 on {visit_day} at 11:00 AM - 12:00 PM. Shall I confirm your appointment?",
                        is_final=True,
                        turn_id="a1",
                    ),
                ),
                VoiceServerEvent(
                    event_type=VoiceEventType.TRANSCRIPT_DELTA,
                    session_id="neg-test",
                    transcript_payload=TranscriptDeltaPayload(role="user", delta=negative_phrase, is_final=True, turn_id="u2"),
                ),
            ]
            orch, _driver = _setup_orchestrator(monkeypatch, db, customer, events)
            sent = []

            async def send_text(msg):
                sent.append(json.loads(msg))

            async def send_bytes(_data):
                return None

            asyncio.run(orch.run_pipeline(send_text, send_bytes))

            assert db.scalars(select(Appointment)).all() == []
            assert db.scalars(select(AppointmentReminder)).all() == []
            assert not any(
                e.get("type") == "tool_call_complete" and (e.get("data") or {}).get("booking_confirmed") is True
                for e in sent
            )
    finally:
        Base.metadata.drop_all(engine)
        engine.dispose()


def test_bedrock_parser_registers_text_output_without_content_start():
    roles = {}
    buffers = {}
    e1 = BedrockNovaSonicParser.parse_event(
        {"textOutput": {"contentName": "c1", "role": "USER", "content": "Yes"}},
        "s1",
        roles,
        buffers,
    )
    e2 = BedrockNovaSonicParser.parse_event(
        {"contentEnd": {"contentName": "c1", "stopReason": "END_TURN"}},
        "s1",
        roles,
        buffers,
    )
    assert e1 is not None and e1.transcript_payload.is_final is False
    assert e2 is not None and e2.transcript_payload.is_final is True
    assert e2.transcript_payload.delta == "Yes"

    # Interrupted user turn must NEVER emit is_final=True
    e3 = BedrockNovaSonicParser.parse_event(
        {"textOutput": {"contentName": "c2", "role": "USER", "content": "Yes"}},
        "s1",
        roles,
        buffers,
    )
    e4 = BedrockNovaSonicParser.parse_event(
        {"contentEnd": {"contentName": "c2", "stopReason": "INTERRUPTED"}},
        "s1",
        roles,
        buffers,
    )
    assert e3 is not None and e3.transcript_payload.is_final is False
    assert e4 is None


def test_booking_edge_cases_expired_interrupted_duplicate_and_reconciliation(monkeypatch):
    engine = _make_isolated_db()
    try:
        with Session(engine) as db:
            customer = _create_customer(db)
            visit_day = (date.today() + timedelta(days=2)).isoformat()

            # 1. No pending proposal & interrupted confirmation never book
            events_interrupted = [
                VoiceServerEvent(
                    event_type=VoiceEventType.TRANSCRIPT_DELTA,
                    session_id="edge-1",
                    transcript_payload=TranscriptDeltaPayload(role="user", delta="Yes.", is_final=True, turn_id="u0"),
                ),
                VoiceServerEvent(
                    event_type=VoiceEventType.TOOL_USE_REQUEST,
                    session_id="edge-1",
                    tool_request_payload=ToolUseRequestPayload(
                        tool_name="book_site_visit",
                        tool_use_id="p1",
                        arguments={
                            "project_id": "BM-0013",
                            "property_name": "Residential Property 13",
                            "visit_date": visit_day,
                            "visit_time": "11:00 AM - 12:00 PM",
                        },
                    ),
                ),
                # Interrupted before full date/time/question
                VoiceServerEvent(
                    event_type=VoiceEventType.TRANSCRIPT_DELTA,
                    session_id="edge-1",
                    transcript_payload=TranscriptDeltaPayload(role="assistant", delta="Your requested visit is to Southpoint", is_final=False, turn_id="a1"),
                ),
                VoiceServerEvent(
                    event_type=VoiceEventType.TRANSCRIPT_DELTA,
                    session_id="edge-1",
                    transcript_payload=TranscriptDeltaPayload(role="user", delta="Yes.", is_final=True, turn_id="u1"),
                ),
            ]
            orch, _ = _setup_orchestrator(monkeypatch, db, customer, events_interrupted)
            sent = []
            asyncio.run(orch.run_pipeline(lambda m: asyncio.sleep(0, result=sent.append(json.loads(m))), lambda _b: asyncio.sleep(0)))
            assert db.scalars(select(Appointment)).all() == []

            # 2. Expired proposal does not book
            orch2, _ = _setup_orchestrator(monkeypatch, db, customer, [])
            orch2.booking_confirmation.max_age_seconds = 180
            orch2.booking_confirmation.prepare(
                {"project_id": "BM-0013", "property_name": "Residential Property 13", "visit_date": visit_day, "visit_time": "11:00 AM - 12:00 PM"},
                "t1",
            )
            orch2.booking_confirmation.created_at -= 200.0
            orch2.booking_confirmation.confirmation_asked = True
            assert orch2.booking_confirmation.observe_customer("Yes.", "t2") is False
            assert db.scalars(select(Appointment)).all() == []

            # 2b. Reconcile appointment after post-commit exception using idempotency_key
            orch_rec, _ = _setup_orchestrator(monkeypatch, db, customer, [])
            turn_rec = "rec-turn-1"
            idem_rec = str(uuid.uuid5(uuid.NAMESPACE_URL, f"brainmagic:{orch_rec.session_id}:{turn_rec}"))
            from app.services.voice.orchestrator import dispatch_agent_tool
            saved_resp = dispatch_agent_tool(
                db=db,
                tool_name="book_site_visit",
                raw_arguments={
                    "customer_id": str(customer.id),
                    "customer_name": customer.full_name,
                    "contact_number": customer.phone,
                    "customer_email": customer.email,
                    "project_id": "BM-0013",
                    "property_name": "Residential Property 13",
                    "visit_date": visit_day,
                    "visit_time": "03:00 PM - 04:00 PM",
                    "conversation_id": orch_rec.session_id,
                    "idempotency_key": idem_rec,
                },
            )
            saved_rec = saved_resp.data
            assert saved_rec["saved"] is True
            monkeypatch.setattr("app.services.voice.orchestrator.dispatch_agent_tool", lambda **_kw: (_ for _ in ()).throw(RuntimeError("network_drop")))
            monkeypatch.setattr(orch_rec, "_validate_booking_proposal", lambda _args: None)
            sent_rec = []
            asyncio.run(
                orch_rec._execute_approved_booking(
                    turn_rec,
                    {"project_id": "BM-0013", "property_name": "Residential Property 13", "visit_date": visit_day, "visit_time": "03:00 PM - 04:00 PM"},
                    lambda m: asyncio.sleep(0, result=sent_rec.append(json.loads(m))),
                )
            )
            _complete_booking_otp(orch_rec, sent_rec)
            assert orch_rec._approved_booking_response.success is True
            assert orch_rec._approved_booking_response.data["visiting_id"] == saved_rec["visiting_id"]
            assert len(db.scalars(select(Appointment)).all()) == 1
            db.query(AppointmentReminder).delete()
            db.query(Appointment).delete()
            db.commit()
            monkeypatch.undo()
            monkeypatch.setattr(_booking_otp_svc, "_secret", lambda: b"z" * 32)
            monkeypatch.setattr(_booking_otp_svc, "limit_public_request", lambda *a: True)
            monkeypatch.setattr(_booking_otp_svc.secrets, "randbelow", lambda n: 482951)
            monkeypatch.setattr(_booking_otp_svc, "_send_branded_email", lambda *args: None)

            # 3. Repeated approval & duplicate final transcript & duplicate tool request book only ONCE
            events_idempotent = [
                VoiceServerEvent(
                    event_type=VoiceEventType.TRANSCRIPT_DELTA,
                    session_id="edge-3",
                    transcript_payload=TranscriptDeltaPayload(role="user", delta="Book Residential Property 13", is_final=True, turn_id="u1"),
                ),
                VoiceServerEvent(
                    event_type=VoiceEventType.TOOL_USE_REQUEST,
                    session_id="edge-3",
                    tool_request_payload=ToolUseRequestPayload(
                        tool_name="book_site_visit",
                        tool_use_id="p3",
                        arguments={"project_id": "BM-0013", "property_name": "Residential Property 13", "visit_date": visit_day, "visit_time": "11:00 AM - 12:00 PM"},
                    ),
                ),
                VoiceServerEvent(
                    event_type=VoiceEventType.TRANSCRIPT_DELTA,
                    session_id="edge-3",
                    transcript_payload=TranscriptDeltaPayload(
                        role="assistant",
                        delta=f"Your requested visit is to Residential Property 13 on {visit_day} at 11:00 AM - 12:00 PM. Shall I confirm your appointment?",
                        is_final=True,
                        turn_id="a3",
                    ),
                ),
                VoiceServerEvent(
                    event_type=VoiceEventType.TRANSCRIPT_DELTA,
                    session_id="edge-3",
                    transcript_payload=TranscriptDeltaPayload(role="user", delta="Yes.", is_final=True, turn_id="u2"),
                ),
                VoiceServerEvent(
                    event_type=VoiceEventType.TRANSCRIPT_DELTA,
                    session_id="edge-3",
                    transcript_payload=TranscriptDeltaPayload(role="user", delta="Yes.", is_final=True, turn_id="u2"),
                ),
                VoiceServerEvent(
                    event_type=VoiceEventType.TRANSCRIPT_DELTA,
                    session_id="edge-3",
                    transcript_payload=TranscriptDeltaPayload(role="user", delta="Confirmed.", is_final=True, turn_id="u3"),
                ),
                VoiceServerEvent(
                    event_type=VoiceEventType.TOOL_USE_REQUEST,
                    session_id="edge-3",
                    tool_request_payload=ToolUseRequestPayload(
                        tool_name="book_site_visit",
                        tool_use_id="p3",
                        arguments={"project_id": "BM-0013", "property_name": "Residential Property 13", "visit_date": visit_day, "visit_time": "11:00 AM - 12:00 PM"},
                    ),
                ),
            ]
            orch3, _ = _setup_orchestrator(monkeypatch, db, customer, events_idempotent)
            sent3 = []
            asyncio.run(orch3.run_pipeline(lambda m: asyncio.sleep(0, result=sent3.append(json.loads(m))), lambda _b: asyncio.sleep(0)))
            assert db.scalars(select(Appointment)).all() == []
            _complete_booking_otp(orch3, sent3)
            assert len(db.scalars(select(Appointment)).all()) == 1

            # 4. Concurrent booking / slot unavailable after confirmation
            other_customer = _create_customer(db, suffix="99")
            orch_slot, _ = _setup_orchestrator(
                monkeypatch,
                db,
                other_customer,
                [
                    VoiceServerEvent(
                        event_type=VoiceEventType.TRANSCRIPT_DELTA,
                        session_id="edge-4",
                        transcript_payload=TranscriptDeltaPayload(role="user", delta="Yes.", is_final=True, turn_id="u_slot"),
                    ),
                    VoiceServerEvent(
                        event_type=VoiceEventType.TOOL_USE_REQUEST,
                        session_id="edge-4",
                        tool_request_payload=ToolUseRequestPayload(
                            tool_name="book_site_visit",
                            tool_use_id="p_slot",
                            arguments={"project_id": "BM-0013", "property_name": "Residential Property 13", "visit_date": visit_day, "visit_time": "11:00 AM - 12:00 PM"},
                        ),
                    ),
                ],
            )
            orch_slot.booking_confirmation.prepare(
                {"project_id": "BM-0013", "property_name": "Residential Property 13", "visit_date": visit_day, "visit_time": "11:00 AM - 12:00 PM"},
                "t_slot",
            )
            orch_slot.booking_confirmation.confirmation_asked = True
            sent_slot = []
            asyncio.run(orch_slot.run_pipeline(lambda m: asyncio.sleep(0, result=sent_slot.append(json.loads(m))), lambda _b: asyncio.sleep(0)))
            assert orch_slot._approved_booking_response.success is False
            assert len(db.scalars(select(Appointment)).all()) == 1

            # 5. Database transaction failure sets FAILED state and does not commit
            orch_dbfail, _ = _setup_orchestrator(monkeypatch, db, other_customer, [])
            monkeypatch.setattr("app.services.voice.orchestrator.dispatch_agent_tool", lambda **_kw: (_ for _ in ()).throw(RuntimeError("db_tx_error")))
            monkeypatch.setattr(orch_dbfail, "_validate_booking_proposal", lambda _args: None)
            sent_dbfail = []
            asyncio.run(
                orch_dbfail._execute_approved_booking(
                    "tx-fail-1",
                    {"project_id": "BM-0013", "property_name": "Residential Property 13", "visit_date": visit_day, "visit_time": "04:00 PM - 05:00 PM"},
                    lambda m: asyncio.sleep(0, result=sent_dbfail.append(json.loads(m))),
                )
            )
            _complete_booking_otp(orch_dbfail, sent_dbfail)
            assert orch_dbfail.booking_confirmation.state == "FAILED"
            assert orch_dbfail._approved_booking_response.success is False
            assert len(db.scalars(select(Appointment)).all()) == 1
    finally:
        Base.metadata.drop_all(engine)
        engine.dispose()


def test_changed_time_and_changed_property_cancel_old_and_book_new(monkeypatch):
    engine = _make_isolated_db()
    try:
        with Session(engine) as db:
            customer = _create_customer(db)
            visit_day = (date.today() + timedelta(days=2)).isoformat()
            events = [
                VoiceServerEvent(
                    event_type=VoiceEventType.TRANSCRIPT_DELTA,
                    session_id="chg-1",
                    transcript_payload=TranscriptDeltaPayload(role="user", delta="Book Residential Property 13 at 11 AM.", is_final=True, turn_id="u1"),
                ),
                VoiceServerEvent(
                    event_type=VoiceEventType.TOOL_USE_REQUEST,
                    session_id="chg-1",
                    tool_request_payload=ToolUseRequestPayload(
                        tool_name="book_site_visit",
                        tool_use_id="p1",
                        arguments={"project_id": "BM-0013", "property_name": "Residential Property 13", "visit_date": visit_day, "visit_time": "11:00 AM - 12:00 PM"},
                    ),
                ),
                VoiceServerEvent(
                    event_type=VoiceEventType.TRANSCRIPT_DELTA,
                    session_id="chg-1",
                    transcript_payload=TranscriptDeltaPayload(
                        role="assistant",
                        delta=f"Your requested visit is to Residential Property 13 on {visit_day} at 11:00 AM - 12:00 PM. Shall I confirm your appointment?",
                        is_final=True,
                        turn_id="a1",
                    ),
                ),
                VoiceServerEvent(
                    event_type=VoiceEventType.TRANSCRIPT_DELTA,
                    session_id="chg-1",
                    transcript_payload=TranscriptDeltaPayload(role="user", delta="No, make it twelve PM.", is_final=True, turn_id="u2"),
                ),
                VoiceServerEvent(
                    event_type=VoiceEventType.TOOL_USE_REQUEST,
                    session_id="chg-1",
                    tool_request_payload=ToolUseRequestPayload(
                        tool_name="book_site_visit",
                        tool_use_id="p2",
                        arguments={"project_id": "BM-0013", "property_name": "Residential Property 13", "visit_date": visit_day, "visit_time": "12:00 PM - 01:00 PM"},
                    ),
                ),
                VoiceServerEvent(
                    event_type=VoiceEventType.TRANSCRIPT_DELTA,
                    session_id="chg-1",
                    transcript_payload=TranscriptDeltaPayload(
                        role="assistant",
                        delta=f"Your requested visit is to Residential Property 13 on {visit_day} at 12:00 PM - 01:00 PM. Shall I confirm your appointment?",
                        is_final=True,
                        turn_id="a2",
                    ),
                ),
                VoiceServerEvent(
                    event_type=VoiceEventType.TRANSCRIPT_DELTA,
                    session_id="chg-1",
                    transcript_payload=TranscriptDeltaPayload(role="user", delta="Yes.", is_final=True, turn_id="u3"),
                ),
            ]
            orch, _ = _setup_orchestrator(monkeypatch, db, customer, events)
            sent = []
            asyncio.run(orch.run_pipeline(lambda m: asyncio.sleep(0, result=sent.append(json.loads(m))), lambda _b: asyncio.sleep(0)))
            assert db.scalars(select(Appointment)).all() == []
            _complete_booking_otp(orch, sent)
            appts = db.scalars(select(Appointment)).all()
            assert len(appts) == 1
            assert appts[0].visit_time == "12:00 PM - 01:00 PM"
    finally:
        Base.metadata.drop_all(engine)
        engine.dispose()


@pytest.mark.parametrize(
    "chunk1,chunk2",
    [
        ("Yes", "but don't book it yet."),
        ("Confirm", "another date instead."),
    ],
)
def test_fragmented_negation_with_early_tool_and_audio_never_prematurely_commits(monkeypatch, chunk1, chunk2):
    """Ensure early tool requests and assistant audio events arriving between fragmented
    user chunks cannot prematurely commit before the full utterance is finalized."""
    engine = _make_isolated_db()
    try:
        with Session(engine) as db:
            customer = _create_customer(db)
            visit_day = (date.today() + timedelta(days=2)).isoformat()
            events = [
                VoiceServerEvent(
                    event_type=VoiceEventType.TRANSCRIPT_DELTA,
                    session_id="frag-neg",
                    transcript_payload=TranscriptDeltaPayload(role="user", delta="Book Residential Property 13 at 11 AM.", is_final=True, turn_id="u1"),
                ),
                VoiceServerEvent(
                    event_type=VoiceEventType.TOOL_USE_REQUEST,
                    session_id="frag-neg",
                    tool_request_payload=ToolUseRequestPayload(
                        tool_name="book_site_visit",
                        tool_use_id="prep-frag",
                        arguments={"project_id": "BM-0013", "property_name": "Residential Property 13", "visit_date": visit_day, "visit_time": "11:00 AM - 12:00 PM"},
                    ),
                ),
                VoiceServerEvent(
                    event_type=VoiceEventType.TRANSCRIPT_DELTA,
                    session_id="frag-neg",
                    transcript_payload=TranscriptDeltaPayload(
                        role="assistant",
                        delta=f"Your requested visit is to Residential Property 13 on {visit_day} at 11:00 AM - 12:00 PM. Shall I confirm your appointment?",
                        is_final=True,
                        turn_id="a1",
                    ),
                ),
                VoiceServerEvent(
                    event_type=VoiceEventType.TRANSCRIPT_DELTA,
                    session_id="frag-neg",
                    transcript_payload=TranscriptDeltaPayload(role="user", delta=chunk1, is_final=False, turn_id="u2"),
                ),
                VoiceServerEvent(
                    event_type=VoiceEventType.AUDIO_OUTPUT,
                    session_id="frag-neg",
                    audio_payload=AudioOutputPayload(audio_bytes=b"\x00\x00\x01\x00", sample_rate=24000, channels=1, format="pcm_s16le"),
                ),
                VoiceServerEvent(
                    event_type=VoiceEventType.TOOL_USE_REQUEST,
                    session_id="frag-neg",
                    tool_request_payload=ToolUseRequestPayload(
                        tool_name="book_site_visit",
                        tool_use_id="early-tool-1",
                        arguments={"project_id": "BM-0013", "property_name": "Residential Property 13", "visit_date": visit_day, "visit_time": "11:00 AM - 12:00 PM"},
                    ),
                ),
                VoiceServerEvent(
                    event_type=VoiceEventType.TRANSCRIPT_DELTA,
                    session_id="frag-neg",
                    transcript_payload=TranscriptDeltaPayload(role="user", delta=chunk2, is_final=True, turn_id="u2"),
                ),
            ]
            orch, _ = _setup_orchestrator(monkeypatch, db, customer, events)
            sent = []
            asyncio.run(orch.run_pipeline(lambda m: asyncio.sleep(0, result=sent.append(json.loads(m))), lambda _b: asyncio.sleep(0)))
            assert db.scalars(select(Appointment)).all() == []
            assert db.scalars(select(AppointmentReminder)).all() == []
            assert not any(
                e.get("type") == "tool_call_complete" and (e.get("data") or {}).get("booking_confirmed") is True
                for e in sent
            )
    finally:
        Base.metadata.drop_all(engine)
        engine.dispose()


def test_interrupted_positive_transcript_never_commits_and_complete_approval_books_once(monkeypatch):
    engine = _make_isolated_db()
    try:
        with Session(engine) as db:
            customer = _create_customer(db)
            visit_day = (date.today() + timedelta(days=2)).isoformat()
            sid = "frag-int"
            roles = {}
            buffers = {}
            raw_interrupted = [
                {"textOutput": {"contentName": "u1", "role": "USER", "content": "Book Residential Property 13 at 11 AM."}},
                {"contentEnd": {"contentName": "u1", "stopReason": "END_TURN"}},
                {
                    "toolUse": {
                        "toolName": "book_site_visit",
                        "toolUseId": "prep-int",
                        "content": {"project_id": "BM-0013", "property_name": "Residential Property 13", "visit_date": visit_day, "visit_time": "11:00 AM - 12:00 PM"},
                    }
                },
                {
                    "textOutput": {
                        "contentName": "a1",
                        "role": "ASSISTANT",
                        "content": f"Your requested visit is to Residential Property 13 on {visit_day} at 11:00 AM - 12:00 PM. Shall I confirm your appointment?",
                    }
                },
                {"contentEnd": {"contentName": "a1", "stopReason": "END_TURN"}},
                {"textOutput": {"contentName": "u2", "role": "USER", "content": "Yes"}},
                {"contentEnd": {"contentName": "u2", "stopReason": "INTERRUPTED"}},
                {"textOutput": {"contentName": "u2_ctrl", "role": "ASSISTANT", "content": '{"interrupted": true}'}},
            ]
            events_int = [e for e in (BedrockNovaSonicParser.parse_event(r, sid, roles, buffers) for r in raw_interrupted) if e is not None]
            orch, _ = _setup_orchestrator(monkeypatch, db, customer, events_int)
            sent = []
            asyncio.run(orch.run_pipeline(lambda m: asyncio.sleep(0, result=sent.append(json.loads(m))), lambda _b: asyncio.sleep(0)))
            assert db.scalars(select(Appointment)).all() == []
            assert db.scalars(select(AppointmentReminder)).all() == []

            events_pos = [
                VoiceServerEvent(
                    event_type=VoiceEventType.TRANSCRIPT_DELTA,
                    session_id="frag-pos",
                    transcript_payload=TranscriptDeltaPayload(role="user", delta="Book Residential Property 13.", is_final=True, turn_id="u1"),
                ),
                VoiceServerEvent(
                    event_type=VoiceEventType.TOOL_USE_REQUEST,
                    session_id="frag-pos",
                    tool_request_payload=ToolUseRequestPayload(
                        tool_name="book_site_visit",
                        tool_use_id="prep-pos",
                        arguments={"project_id": "BM-0013", "property_name": "Residential Property 13", "visit_date": visit_day, "visit_time": "11:00 AM - 12:00 PM"},
                    ),
                ),
                VoiceServerEvent(
                    event_type=VoiceEventType.TRANSCRIPT_DELTA,
                    session_id="frag-pos",
                    transcript_payload=TranscriptDeltaPayload(
                        role="assistant",
                        delta=f"Your requested visit is to Residential Property 13 on {visit_day} at 11:00 AM - 12:00 PM. Shall I confirm your appointment?",
                        is_final=True,
                        turn_id="a1",
                    ),
                ),
                VoiceServerEvent(
                    event_type=VoiceEventType.TRANSCRIPT_DELTA,
                    session_id="frag-pos",
                    transcript_payload=TranscriptDeltaPayload(role="user", delta="Yes", is_final=False, turn_id="u2"),
                ),
                VoiceServerEvent(
                    event_type=VoiceEventType.TRANSCRIPT_DELTA,
                    session_id="frag-pos",
                    transcript_payload=TranscriptDeltaPayload(role="user", delta="please book it.", is_final=True, turn_id="u2"),
                ),
            ]
            orch_pos, _ = _setup_orchestrator(monkeypatch, db, customer, events_pos)
            sent_pos = []
            asyncio.run(orch_pos.run_pipeline(lambda m: asyncio.sleep(0, result=sent_pos.append(json.loads(m))), lambda _b: asyncio.sleep(0)))
            assert db.scalars(select(Appointment)).all() == []
            _complete_booking_otp(orch_pos, sent_pos)
            appts = db.scalars(select(Appointment)).all()
            assert len(appts) == 1
            assert len(db.scalars(select(AppointmentReminder)).all()) == 2
            assert sum(
                1 for e in sent_pos
                if e.get("type") == "tool_call_complete" and (e.get("data") or {}).get("booking_confirmed") is True
            ) == 1
    finally:
        Base.metadata.drop_all(engine)
        engine.dispose()


@pytest.mark.parametrize(
    "approval_phrase",
    [
        "Yes.",
        "Sure yes.",
        "Confirm.",
        "Confirmed.",
        "Yeah confirm.",
        "Go ahead.",
        "Please book it.",
    ],
)
def test_real_captured_nova_sonic_none_content_name_replay_books_once(monkeypatch, approval_phrase):
    """Replay the exact raw AWS Nova Sonic event sequence captured in customer_session_1796734958314:
    contentName=None on all contentStart/textOutput/contentEnd events, userSpeechStart/userSpeechEnd,
    and stopReason=PARTIAL_TURN on USER TEXT contentEnd."""
    engine = _make_isolated_db()
    try:
        with Session(engine) as db:
            customer = _create_customer(db)
            visit_day = (date.today() + timedelta(days=2)).isoformat()
            sid = "captured-1796734958314"

            raw_captured_stream = [
                {"userSpeechStart": {}},
                {"userSpeechEnd": {}},
                {"contentStart": {"role": "USER", "type": "TEXT"}},
                {"textOutput": {"role": "USER", "content": f"Book Residential Property 13 for {visit_day} at 11 AM."}},
                {"contentEnd": {"type": "TEXT", "stopReason": "PARTIAL_TURN"}},
                {"contentStart": {"role": "TOOL", "type": "TOOL"}},
                {
                    "toolUse": {
                        "toolName": "book_site_visit",
                        "toolUseId": "tool-cap-1",
                        "content": {
                            "project_id": "BM-0013",
                            "property_name": "Residential Property 13",
                            "visit_date": visit_day,
                            "visit_time": "11:00 AM - 12:00 PM",
                        },
                    }
                },
                {"contentEnd": {"type": "TOOL", "stopReason": "TOOL_USE"}},
                {"contentStart": {"role": "ASSISTANT", "type": "TEXT"}},
                {
                    "textOutput": {
                        "role": "ASSISTANT",
                        "content": f"Your requested visit is to Residential Property 13 on {visit_day} at 11:00 AM - 12:00 PM. ",
                    }
                },
                {"contentEnd": {"type": "TEXT", "stopReason": "PARTIAL_TURN"}},
                {"contentStart": {"role": "ASSISTANT", "type": "TEXT"}},
                {"textOutput": {"role": "ASSISTANT", "content": "Shall I confirm your appointment?"}},
                {"contentEnd": {"type": "TEXT", "stopReason": "END_TURN"}},
                # Customer approval with contentName=None + userSpeechStart/userSpeechEnd + PARTIAL_TURN
                {"userSpeechStart": {}},
                {"userSpeechEnd": {}},
                {"contentStart": {"role": "USER", "type": "TEXT"}},
                {"textOutput": {"role": "USER", "content": approval_phrase}},
                {"contentEnd": {"type": "TEXT", "stopReason": "PARTIAL_TURN"}},
            ]
            events = _parse_nova_chunks(sid, raw_captured_stream)
            orch, _ = _setup_orchestrator(monkeypatch, db, customer, events)
            # Pre-seed search context where Residential Property 6 (BM-0006) is first, to verify BM-0013 stays bound!
            orch.session_state.set_search_context(
                criteria={"city": "Bangalore", "property_type": "residential"},
                recommended=[
                    {"project_id": "BM-0006", "project_name": "Residential Property 6"},
                    {"project_id": "BM-0013", "project_name": "Residential Property 13"},
                ],
                all_matches=[
                    {"project_id": "BM-0006", "project_name": "Residential Property 6"},
                    {"project_id": "BM-0013", "project_name": "Residential Property 13"},
                ],
                total_matches=2,
            )
            sent = []
            asyncio.run(orch.run_pipeline(lambda m: asyncio.sleep(0, result=sent.append(json.loads(m))), lambda _b: asyncio.sleep(0)))

            assert db.scalars(select(Appointment)).all() == []
            _complete_booking_otp(orch, sent)
            appts = db.scalars(select(Appointment)).all()
            assert len(appts) == 1
            assert appts[0].project_id == "BM-0013"
            assert appts[0].property_name == "Residential Property 13"
            assert appts[0].visiting_id.startswith("VIS-")
            assert len(db.scalars(select(AppointmentReminder)).all()) == 2
            assert sum(
                1 for e in sent
                if e.get("type") == "tool_call_complete" and (e.get("data") or {}).get("booking_confirmed") is True
            ) == 1
    finally:
        Base.metadata.drop_all(engine)
        engine.dispose()


def test_real_captured_multichunk_negation_and_interrupted_with_none_content_name(monkeypatch):
    engine = _make_isolated_db()
    try:
        with Session(engine) as db:
            customer = _create_customer(db)
            visit_day = (date.today() + timedelta(days=2)).isoformat()
            sid = "captured-neg-int"

            raw_stream = [
                {"userSpeechStart": {}},
                {"userSpeechEnd": {}},
                {"contentStart": {"role": "USER", "type": "TEXT"}},
                {"textOutput": {"role": "USER", "content": "Book Residential Property 13 at 11 AM."}},
                {"contentEnd": {"type": "TEXT", "stopReason": "PARTIAL_TURN"}},
                {
                    "toolUse": {
                        "toolName": "book_site_visit",
                        "toolUseId": "tool-cap-neg",
                        "content": {
                            "project_id": "",
                            "property_name": "Residential Property 13",
                            "visit_date": visit_day,
                            "visit_time": "11:00 AM - 12:00 PM",
                        },
                    }
                },
                {"contentStart": {"role": "ASSISTANT", "type": "TEXT"}},
                {
                    "textOutput": {
                        "role": "ASSISTANT",
                        "content": f"Your requested visit is to Residential Property 13 on {visit_day} at 11:00 AM - 12:00 PM. Shall I confirm your appointment?",
                    }
                },
                {"contentEnd": {"type": "TEXT", "stopReason": "END_TURN"}},
                # Multi-chunk user speech while userSpeechStart is active: chunk 1 "Yes" -> chunk 2 "but don't book it yet." -> userSpeechEnd
                {"userSpeechStart": {}},
                {"contentStart": {"role": "USER", "type": "TEXT"}},
                {"textOutput": {"role": "USER", "content": "Yes"}},
                {"contentEnd": {"type": "TEXT", "stopReason": "PARTIAL_TURN"}},
                {"contentStart": {"role": "USER", "type": "TEXT"}},
                {"textOutput": {"role": "USER", "content": "but don't book it yet."}},
                {"contentEnd": {"type": "TEXT", "stopReason": "PARTIAL_TURN"}},
                {"userSpeechEnd": {}},
            ]
            events = _parse_nova_chunks(sid, raw_stream)
            orch, _ = _setup_orchestrator(monkeypatch, db, customer, events)
            orch.session_state.set_search_context(
                criteria={"city": "Bangalore", "property_type": "residential"},
                recommended=[
                    {"project_id": "BM-0006", "project_name": "Residential Property 6"},
                    {"project_id": "BM-0013", "project_name": "Residential Property 13"},
                ],
                all_matches=[
                    {"project_id": "BM-0006", "project_name": "Residential Property 6"},
                    {"project_id": "BM-0013", "project_name": "Residential Property 13"},
                ],
                total_matches=2,
            )
            sent = []
            asyncio.run(orch.run_pipeline(lambda m: asyncio.sleep(0, result=sent.append(json.loads(m))), lambda _b: asyncio.sleep(0)))
            assert orch.booking_confirmation.state == "CANCELLED"
            assert db.scalars(select(Appointment)).all() == []
            assert db.scalars(select(AppointmentReminder)).all() == []
    finally:
        Base.metadata.drop_all(engine)
        engine.dispose()


def test_explicit_selected_southpoint_court_overrides_model_guess_brookfield_point(monkeypatch):
    engine = _make_isolated_db()
    try:
        with Session(engine) as db:
            customer = _create_customer(db)
            visit_day = (date.today() + timedelta(days=2)).isoformat()
            events = [
                VoiceServerEvent(
                    event_type=VoiceEventType.TRANSCRIPT_DELTA,
                    session_id="prop-bind",
                    transcript_payload=TranscriptDeltaPayload(role="user", delta="Book a site visit for tomorrow at 11 AM.", is_final=True, turn_id="u1"),
                ),
                # Model guesses BM-0006 (Residential Property 6) even though customer never said Residential Property 6 and explicitly selected BM-0013
                VoiceServerEvent(
                    event_type=VoiceEventType.TOOL_USE_REQUEST,
                    session_id="prop-bind",
                    tool_request_payload=ToolUseRequestPayload(
                        tool_name="book_site_visit",
                        tool_use_id="p-guess",
                        arguments={"project_id": "BM-0006", "property_name": "Residential Property 6", "visit_date": visit_day, "visit_time": "11:00 AM - 12:00 PM"},
                    ),
                ),
                VoiceServerEvent(
                    event_type=VoiceEventType.TRANSCRIPT_DELTA,
                    session_id="prop-bind",
                    transcript_payload=TranscriptDeltaPayload(
                        role="assistant",
                        delta=f"Your requested visit is to Residential Property 13 on {visit_day} at 11:00 AM - 12:00 PM. Shall I confirm your appointment?",
                        is_final=True,
                        turn_id="a1",
                    ),
                ),
                VoiceServerEvent(
                    event_type=VoiceEventType.TRANSCRIPT_DELTA,
                    session_id="prop-bind",
                    transcript_payload=TranscriptDeltaPayload(role="user", delta="Sure yes.", is_final=True, turn_id="u2"),
                ),
            ]
            orch, _ = _setup_orchestrator(monkeypatch, db, customer, events)
            orch.session_state.set_search_context(
                criteria={"city": "Bangalore", "property_type": "residential"},
                recommended=[
                    {"project_id": "BM-0006", "project_name": "Residential Property 6"},
                    {"project_id": "BM-0013", "project_name": "Residential Property 13"},
                ],
                all_matches=[
                    {"project_id": "BM-0006", "project_name": "Residential Property 6"},
                    {"project_id": "BM-0013", "project_name": "Residential Property 13"},
                ],
                total_matches=2,
            )
            orch.session_state.set_selected_property({"project_id": "BM-0013", "project_name": "Residential Property 13"}, explicit=True)
            sent = []
            asyncio.run(orch.run_pipeline(lambda m: asyncio.sleep(0, result=sent.append(json.loads(m))), lambda _b: asyncio.sleep(0)))
            assert db.scalars(select(Appointment)).all() == []
            _complete_booking_otp(orch, sent)
            appts = db.scalars(select(Appointment)).all()
            assert len(appts) == 1
            assert appts[0].project_id == "BM-0013"
            assert appts[0].property_name == "Residential Property 13"
    finally:
        Base.metadata.drop_all(engine)
        engine.dispose()
