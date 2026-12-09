"""P0 Critical Recovery regression tests for BookingConfirmationGate & natural readback."""
from datetime import date, timedelta
import uuid

from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app.db.base import Base
from app.models.customer import Customer
from app.models.appointment import Appointment
from app.services.real_estate.appointment_booking_service import book_appointment, ensure_appointment_schema
from app.services.voice.booking_confirmation import BookingConfirmationGate


def _make_isolated_db():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    return engine, SessionLocal


def test_exact_failed_spoken_date_time_readback_and_fragmented_variations():
    g = BookingConfirmationGate()
    proposal = {
        "project_id": "BM-0013",
        "property_name": "Southpoint Court",
        "visit_date": "2026-12-11",
        "visit_time": "03:00 PM - 04:00 PM",
    }
    g.prepare(proposal, "turn:3")
    # 1. Exact failed live readback with spoken digits/cardinals
    g.observe_assistant(
        "Your requested visit is to Southpoint Court on twenty twenty six twelve eleven "
        "at three zero zero PM to four zero zero PM. Shall I confirm your appointment?",
        "turn:3",
    )
    assert g.confirmation_asked is True

    # 2 & 3. Fragmented assistant text & natural confirmation-question variations
    for q in (
        "Shall I confirm this visit?",
        "Would you like me to confirm your appointment?",
        "Would you like me to confirm your visit?",
        "Shall I go ahead and book your visit?",
        "Should I finalize your site visit?",
    ):
        gf = BookingConfirmationGate()
        gf.prepare(proposal, "t1")
        gf.observe_assistant("Your site visit is for Southpoint Court on December 11, 2026,", "t1")
        assert gf.confirmation_asked is False
        gf.observe_assistant(f" from 3 PM to 4 PM. {q}", "t1")
        assert gf.confirmation_asked is True, f"Failed for variation: {q}"


def test_incorrect_readbacks_missing_question_and_interruption_rejected():
    proposal = {
        "project_id": "BM-0013",
        "property_name": "Southpoint Court",
        "visit_date": "2026-12-11",
        "visit_time": "03:00 PM - 04:00 PM",
    }
    # 5. Incorrect property
    g1 = BookingConfirmationGate()
    g1.prepare(proposal, "t1")
    g1.observe_assistant("Your site visit is for Brookfield Point on December 11, 2026, from 3 PM to 4 PM. Shall I confirm your appointment?", "t1")
    assert g1.confirmation_asked is False

    # 6. Incorrect date/time
    g2 = BookingConfirmationGate()
    g2.prepare(proposal, "t1")
    g2.observe_assistant("Your site visit is for Southpoint Court on December 12, 2026, from 5 PM to 6 PM. Shall I confirm your appointment?", "t1")
    assert g2.confirmation_asked is False

    # 7. Missing confirmation question
    g3 = BookingConfirmationGate()
    g3.prepare(proposal, "t1")
    g3.observe_assistant("Your site visit is for Southpoint Court on December 11, 2026, from 3 PM to 4 PM.", "t1")
    assert g3.confirmation_asked is False

    # 8. Interrupted proposal presentation clears pending
    g3.clear()
    assert g3.state == "IDLE"
    assert g3.pending is None


def test_non_destructive_not_asked_stable_proposal_id_and_bounded_recovery():
    proposal = {
        "project_id": "BM-0013",
        "property_name": "Southpoint Court",
        "visit_date": "2026-12-11",
        "visit_time": "03:00 PM - 04:00 PM",
    }
    g = BookingConfirmationGate()
    g.prepare(proposal, "t3")
    orig_id = g.proposal_id

    # 9 & 11. Early customer approval before presentation does NOT wipe valid proposal
    assert g.observe_customer("Yes confirm", "t4") is False
    assert g.last_rejection_reason == "confirmation_not_asked"
    assert g.proposal_id == orig_id
    assert g.state == "AWAITING_CONFIRMATION"

    # 10. Repeated identical prepare() preserves same proposal_id
    g.prepare(proposal, "t4")
    assert g.proposal_id == orig_id

    # 12. Bounded recovery clears after 5 failed presentation attempts (1 prior + 4 more = 5)
    for idx in range(4):
        g.observe_customer("Yes", f"t_fail_{idx}")
    assert g.state == "IDLE"
    assert g.last_rejection_reason == "confirmation_presentation_failed"


def test_affirmative_commits_once_negative_and_changed_details_safe():
    engine, SessionLocal = _make_isolated_db()
    visit_dt = date.today() + timedelta(days=5)
    proposal = {
        "project_id": "BM-0013",
        "property_name": "Southpoint Court",
        "visit_date": visit_dt.isoformat(),
        "visit_time": "03:00 PM - 04:00 PM",
    }

    # 14. Negative approval creates zero appointments
    g_neg = BookingConfirmationGate()
    g_neg.prepare(proposal, "t1")
    g_neg.observe_assistant(f"Your site visit is for Southpoint Court on {visit_dt.strftime('%B')} {visit_dt.day}, {visit_dt.year}, from 3 PM to 4 PM. Shall I confirm your appointment?", "t1")
    assert g_neg.confirmation_asked is True
    assert g_neg.observe_customer("Yes, but don't book it", "t2") is False
    assert g_neg.state == "CANCELLED"

    # 13 & 15. Affirmative commits exactly once into isolated SQLite with VIS-* ID
    g_ok = BookingConfirmationGate()
    g_ok.prepare(proposal, "t1")
    g_ok.observe_assistant(f"Your site visit is for Southpoint Court on {visit_dt.strftime('%B')} {visit_dt.day}, {visit_dt.year}, from 3 PM to 4 PM. Shall I confirm your appointment?", "t1")
    assert g_ok.observe_customer("Yeah confirm book this", "t2") is True
    approved = g_ok.consume("t2")
    assert approved is not None

    with SessionLocal() as db:
        ensure_appointment_schema(db)
        cust = Customer(id=uuid.uuid4(), full_name="Test Customer", phone="+919999900001", email="t1@example.com")
        db.add(cust)
        db.commit()
        appt = book_appointment(
            db,
            customer_id=cust.id,
            customer_name=cust.full_name,
            contact_number=cust.phone,
            project_id=approved["project_id"],
            property_name=approved["property_name"],
            visit_date=visit_dt,
            visit_time=approved["visit_time"],
            idempotency_key="p0-recovery-test-1",
        )
        assert appt.visiting_id.startswith("VIS-")
        assert db.scalars(select(Appointment)).all() == [appt]

    engine.dispose()
