import uuid
from types import SimpleNamespace

from app.services.voice.orchestrator import VoiceSessionOrchestrator

from test_phase2f_booking_integration import (
    booking_db,
    future_date,
    make_booking,
    count_bookings,
)


def validate(db, customer_id, project_id="BM-0013", slot="3 PM"):
    context = SimpleNamespace(
        db=db,
        customer_id=customer_id,
        company_id=None,  # Explicit platform test context.
    )

    arguments = {
        "project_id": project_id,
        "property_name": "Southpoint Court",
        "visit_date": future_date().isoformat(),
        "visit_time": slot,
    }

    response = VoiceSessionOrchestrator._validate_booking_proposal(
        context,
        arguments,
    )

    return response, arguments


def test_available_proposal_does_not_create_booking(booking_db):
    response, arguments = validate(
        booking_db,
        uuid.uuid4(),
    )

    assert response is None
    assert arguments["visit_time"] == "03:00 PM - 04:00 PM"
    assert count_bookings(booking_db) == 0


def test_duplicate_rejected_before_confirmation(booking_db):
    customer = uuid.uuid4()

    existing = make_booking(
        booking_db,
        customer,
        "BM-0013",
    )

    response, _ = validate(
        booking_db,
        customer,
    )

    assert response.success is False
    assert response.data["status"] == "duplicate_appointment"
    assert response.data["saved"] is False
    assert response.data["visiting_id"] == existing.visiting_id
    assert count_bookings(booking_db) == 1


def test_existing_visit_requires_reschedule(booking_db):
    customer = uuid.uuid4()

    make_booking(
        booking_db,
        customer,
        "BM-0013",
    )

    response, _ = validate(
        booking_db,
        customer,
        slot="4 PM",
    )

    assert response.data["status"] == "reschedule_required"
    assert response.data["saved"] is False
    assert count_bookings(booking_db) == 1


def test_occupied_slot_rejected_before_confirmation(booking_db):
    make_booking(
        booking_db,
        uuid.uuid4(),
        "BM-0013",
    )

    response, _ = validate(
        booking_db,
        uuid.uuid4(),
        slot="3:30 PM",
    )

    assert response.data["status"] == "requested_slot_unavailable"
    assert response.data["booking_confirmed"] is False
    assert count_bookings(booking_db) == 1


def test_different_property_same_time_allowed(booking_db):
    customer = uuid.uuid4()

    make_booking(
        booking_db,
        customer,
        "BM-0013",
    )

    response, _ = validate(
        booking_db,
        customer,
        project_id="BM-0015",
    )

    assert response is None
    assert count_bookings(booking_db) == 1


def test_invalid_time_rejected(booking_db):
    response, _ = validate(
        booking_db,
        uuid.uuid4(),
        slot="7 PM",
    )

    assert response.data["status"] == "invalid_appointment_time"
    assert count_bookings(booking_db) == 0


def test_unknown_property_rejected(booking_db):
    response, _ = validate(
        booking_db,
        uuid.uuid4(),
        project_id="UNKNOWN-PROPERTY",
    )

    assert response.data["status"] == "property_not_available"
    assert count_bookings(booking_db) == 0
