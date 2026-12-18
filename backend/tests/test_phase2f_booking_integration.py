import uuid
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.models.appointment import Appointment, AppointmentReminder

from app.services.real_estate.appointment_booking_service import (
    book_appointment,
    get_calendar_availability,
    reschedule_appointment_record,
    cancel_appointment_record,
    update_appointment_status_record,
)


@pytest.fixture
def booking_db(tmp_path):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'booking_test.sqlite3'}"
    )

    Appointment.__table__.create(engine)
    AppointmentReminder.__table__.create(engine)

    with Session(engine) as db:
        yield db

    engine.dispose()


def future_date():
    return (
        datetime.now(ZoneInfo("Asia/Kolkata")).date()
        + timedelta(days=10)
    )


def make_booking(db, customer_id, project_id, slot="3 PM", day=None):
    return book_appointment(
        db,
        customer_name="Integration Test Customer",
        customer_id=customer_id,
        contact_number="9000000000",
        property_name=project_id,
        project_id=project_id,
        visit_date=day or future_date(),
        visit_time=slot,
    )


def count_bookings(db):
    return len(db.scalars(select(Appointment)).all())


def test_exact_requested_time(booking_db):
    customer = uuid.uuid4()

    appointment = make_booking(
        booking_db, customer, "BM-0013"
    )

    assert appointment.visit_time == "03:00 PM - 04:00 PM"
    assert appointment.visiting_id
    assert appointment.booking_status == "confirmed"
    assert count_bookings(booking_db) == 1


def test_same_customer_same_property_duplicate(booking_db):
    customer = uuid.uuid4()

    make_booking(booking_db, customer, "BM-0013")

    with pytest.raises(ValueError, match="duplicate"):
        make_booking(booking_db, customer, "BM-0013")

    assert count_bookings(booking_db) == 1


def test_same_property_different_date_requires_reschedule(booking_db):
    customer = uuid.uuid4()

    make_booking(booking_db, customer, "BM-0013")

    with pytest.raises(ValueError, match="reschedule"):
        make_booking(
            booking_db,
            customer,
            "BM-0013",
            day=future_date() + timedelta(days=2),
        )

    assert count_bookings(booking_db) == 1


def test_same_customer_different_properties_same_time(booking_db):
    customer = uuid.uuid4()

    first = make_booking(booking_db, customer, "BM-0013")
    second = make_booking(booking_db, customer, "BM-0015")

    assert first.visiting_id != second.visiting_id
    assert first.visit_time == second.visit_time
    assert first.customer_id == second.customer_id
    assert count_bookings(booking_db) == 2


def test_different_customer_overlapping_time(booking_db):
    make_booking(booking_db, uuid.uuid4(), "BM-0013")

    with pytest.raises(ValueError, match="occupied"):
        make_booking(
            booking_db,
            uuid.uuid4(),
            "BM-0013",
            "3:30 PM",
        )

    assert count_bookings(booking_db) == 1


def test_adjacent_time_is_available(booking_db):
    make_booking(booking_db, uuid.uuid4(), "BM-0013")

    make_booking(
        booking_db,
        uuid.uuid4(),
        "BM-0013",
        "4 PM",
    )

    assert count_bookings(booking_db) == 2


def test_calendar_exact_availability(booking_db):
    make_booking(booking_db, uuid.uuid4(), "BM-0013")

    calendar = get_calendar_availability(
        booking_db,
        "BM-0013",
        future_date(),
        requested_time="3:30 PM",
    )

    assert calendar["requested_slot_available"] is False

    other_calendar = get_calendar_availability(
        booking_db,
        "BM-0015",
        future_date(),
        requested_time="3:30 PM",
    )

    assert other_calendar["requested_slot_available"] is True


def test_reschedule_preserves_visiting_id(booking_db):
    customer = uuid.uuid4()

    first = make_booking(
        booking_db, customer, "BM-0013"
    )

    visiting_id = first.visiting_id

    updated = reschedule_appointment_record(
        booking_db,
        identifier=visiting_id,
        new_visit_date=future_date(),
        new_visit_time="4 PM",
        customer_id=customer,
    )

    assert updated.visiting_id == visiting_id
    assert updated.visit_time == "04:00 PM - 05:00 PM"
    assert updated.booking_status == "rescheduled"
    assert count_bookings(booking_db) == 1


def test_cancelled_visit_allows_new_booking(booking_db):
    customer = uuid.uuid4()

    first = make_booking(
        booking_db, customer, "BM-0013"
    )

    original_id = first.visiting_id

    cancel_appointment_record(
        booking_db,
        identifier=original_id,
        customer_id=customer,
    )

    second = make_booking(
        booking_db, customer, "BM-0013"
    )

    assert second.visiting_id != original_id
    assert second.booking_status == "confirmed"
    assert count_bookings(booking_db) == 2


def test_same_idempotency_key_returns_one_persisted_appointment(booking_db):
    customer = uuid.uuid4()
    key = str(uuid.uuid4())
    first = book_appointment(
        booking_db,
        customer_name="Integration Test Customer",
        customer_id=customer,
        contact_number="9000000000",
        property_name="Southpoint Court",
        project_id="BM-0013",
        visit_date=future_date(),
        visit_time="3 PM",
        idempotency_key=key,
    )
    retry = book_appointment(
        booking_db,
        customer_name="Integration Test Customer",
        customer_id=customer,
        contact_number="9000000000",
        property_name="Southpoint Court",
        project_id="BM-0013",
        visit_date=future_date(),
        visit_time="3 PM",
        idempotency_key=key,
    )

    assert retry.id == first.id
    assert retry.visiting_id == first.visiting_id
    assert count_bookings(booking_db) == 1


def test_reminder_failure_does_not_report_committed_booking_as_failed(booking_db, monkeypatch):
    from app.services.real_estate import appointment_booking_service as service

    monkeypatch.setattr(
        service,
        "schedule_reminders_for_appointment",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(RuntimeError("reminder store unavailable")),
    )
    appointment = make_booking(booking_db, uuid.uuid4(), "BM-0013")

    assert appointment.id is not None
    assert appointment.booking_status == "confirmed"
    assert count_bookings(booking_db) == 1


def test_admin_reactivation_rejects_overlapping_property_slot(booking_db):
    existing = make_booking(booking_db, uuid.uuid4(), "BM-0013", slot="3 PM")
    inactive = make_booking(booking_db, uuid.uuid4(), "BM-0015", slot="3 PM")
    inactive.project_id = "BM-0013"
    inactive.booking_status = "cancelled"
    booking_db.commit()

    with pytest.raises(ValueError, match="overlaps"):
        update_appointment_status_record(
            booking_db,
            appointment_id=inactive.id,
            booking_status="confirmed",
        )

    assert existing.booking_status == "confirmed"
    assert inactive.booking_status == "cancelled"


def test_admin_reactivation_rejects_second_active_customer_property_visit(booking_db):
    customer = uuid.uuid4()
    existing = make_booking(booking_db, customer, "BM-0013", slot="3 PM")
    inactive = make_booking(booking_db, customer, "BM-0015", slot="3 PM")
    inactive.project_id = "BM-0013"
    inactive.booking_status = "cancelled"
    booking_db.commit()
    existing.booking_status = "completed"
    booking_db.commit()
    replacement = make_booking(
        booking_db,
        customer,
        "BM-0013",
        slot="4 PM",
        day=future_date() + timedelta(days=1),
    )

    with pytest.raises(ValueError, match="already has an active visit"):
        update_appointment_status_record(
            booking_db,
            appointment_id=inactive.id,
            booking_status="confirmed",
        )

    assert replacement.booking_status == "confirmed"
    assert inactive.booking_status == "cancelled"
