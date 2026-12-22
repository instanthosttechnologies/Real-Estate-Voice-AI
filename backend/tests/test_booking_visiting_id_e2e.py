import sys
import uuid
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.api.v1.appointments import dispatch_appointment_reminders, list_appointment_reminders, list_appointments
from app.api.v1.customer import list_customer_appointments
from app.core.config import settings
from app.db.base import Base
from app.models.appointment import Appointment, AppointmentReminder
from app.models.company import Company
from app.models.customer import Customer
from app.schemas.agent_tools import (
    BookSiteVisitToolInput,
    CancelSiteVisitToolInput,
    CheckVisitSlotsToolInput,
    RescheduleSiteVisitToolInput,
)
from app.services.agent.tools import (
    tool_book_site_visit,
    tool_cancel_site_visit,
    tool_check_visit_slots,
    tool_reschedule_site_visit,
)
from app.services.real_estate.appointment_booking_service import (
    dispatch_due_reminders,
    parse_visit_slot_start,
)
from app.services.real_estate.demo_dataset import DemoDatasetService


@pytest.fixture()
def booking_db(monkeypatch):
    monkeypatch.setattr(settings, "DRY_RUN_TEST_MODE", False)
    monkeypatch.setattr(settings, "DEMO_DATASET_MODE", True)
    svc = DemoDatasetService(str(BACKEND_ROOT.parent / "BrainMagic_RealEstate_Updated.xlsx"))
    svc.load_dataset()
    DemoDatasetService._instance = svc

    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    db = Session()
    try:
        cust1 = Customer(
            id=uuid.uuid4(),
            full_name="Shyam Sundar",
            email="shyam@example.com",
            phone="+919876543210",
            is_verified=True,
        )
        cust2 = Customer(
            id=uuid.uuid4(),
            full_name="Other Customer",
            email="other@example.com",
            phone="+919999999999",
            is_verified=True,
        )
        db.add_all([cust1, cust2])
        db.commit()
        yield db, cust1, cust2
    finally:
        db.close()


def test_complete_booking_visiting_id_dashboards_reminders_reschedule_cancel(booking_db):
    db, cust1, cust2 = booking_db
    visit_day = (datetime.now(timezone.utc) + timedelta(days=3)).date()

    # 1. Check real available slots
    slots_resp = tool_check_visit_slots(
        db,
        CheckVisitSlotsToolInput(project_id="BM-0003", visit_date=visit_day.isoformat()),
    )
    assert slots_resp.success is True
    assert slots_resp.data["availability_verified"] is True
    assert "10:00 AM - 11:00 AM" in slots_resp.data["available_slots"]

    # 2. Voice booking creates persistent Appointment + unique Visiting ID + 24h/1h reminders
    book_resp = tool_book_site_visit(
        db,
        BookSiteVisitToolInput(
            customer_id=str(cust1.id),
            customer_name=cust1.full_name,
            contact_number=cust1.phone,
            project_id="BM-0003",
            property_name="Residential Property 3",
            visit_date=visit_day.isoformat(),
            visit_time="10:00 AM",
        ),
    )
    assert book_resp.success is True
    assert book_resp.data["saved"] is True
    assert book_resp.data["booking_confirmed"] is True
    visiting_id = book_resp.data["visiting_id"]
    assert visiting_id.startswith("VIS-")
    assert visiting_id in book_resp.data["voice_grounding"]

    # 3. Duplicate booking is prevented
    dup_resp = tool_book_site_visit(
        db,
        BookSiteVisitToolInput(
            customer_id=str(cust1.id),
            customer_name=cust1.full_name,
            contact_number=cust1.phone,
            project_id="BM-0003",
            property_name="Residential Property 3",
            visit_date=visit_day.isoformat(),
            visit_time="10:00 AM",
        ),
    )
    assert dup_resp.success is False
    assert dup_resp.data["saved"] is False

    # 4. Customer Dashboard sees only own visit with same Visiting ID
    my_visits = list_customer_appointments(current_customer=cust1, db=db)
    assert len(my_visits) == 1
    assert my_visits[0].visiting_id == visiting_id
    assert my_visits[0].property_name == "Residential Property 3"
    assert list_customer_appointments(current_customer=cust2, db=db) == []

    # 5. Admin Dashboard sees exact same record & address
    admin_list = list_appointments(
        status_filter=None, date_from=None, date_to=None, city=None, search=None, limit=50, offset=0, current_admin=None, db=db
    )
    assert admin_list.total == 1
    assert admin_list.items[0].visiting_id == visiting_id
    assert admin_list.items[0].customer_name == "Shyam Sundar"
    assert admin_list.items[0].property_address is not None

    # 6. Admin Reminders (24h and 1h) with exact notification text
    rems = list_appointment_reminders(delivery_status=None, current_admin=None, db=db)
    assert len(rems) == 2
    assert {r.reminder_type for r in rems} == {"24h", "1h"}
    assert all(r.delivery_status == "scheduled" for r in rems)
    expected_msg = (
        f"Upcoming Property Visit: Shyam Sundar is scheduled to visit Residential Property 3 "
        f"on {visit_day.isoformat()} at 10:00 AM - 11:00 AM. Visiting ID: {visiting_id}."
    )
    assert all(r.message == expected_msg for r in rems)

    # 7. Controlled reminder trigger: 23h before -> only 24h reminder delivered; 30m before -> 1h delivered
    visit_utc = parse_visit_slot_start(visit_day, "10:00 AM - 11:00 AM", "Asia/Kolkata")
    res_24 = dispatch_due_reminders(db, now_utc=visit_utc - timedelta(hours=23))
    assert res_24["delivered_count"] == 1
    assert res_24["delivered_messages"] == [expected_msg]
    res_1 = dispatch_due_reminders(db, now_utc=visit_utc - timedelta(minutes=30))
    assert res_1["delivered_count"] == 1

    # 8. Ownership check blocks cust2 from rescheduling/cancelling cust1's visit
    bad_resch = tool_reschedule_site_visit(
        db,
        RescheduleSiteVisitToolInput(
            visiting_id=visiting_id,
            customer_id=str(cust2.id),
            new_visit_date=(visit_day + timedelta(days=1)).isoformat(),
            new_visit_time="02:00 PM",
        ),
    )
    assert bad_resch.success is False

    # 9. Valid rescheduling preserves Visiting ID, updates both dashboards, and resets future reminders
    new_day = visit_day + timedelta(days=1)
    resch_resp = tool_reschedule_site_visit(
        db,
        RescheduleSiteVisitToolInput(
            visiting_id=visiting_id,
            customer_id=str(cust1.id),
            new_visit_date=new_day.isoformat(),
            new_visit_time="02:00 PM",
            reschedule_reason="Prefer afternoon",
        ),
    )
    assert resch_resp.success is True
    assert resch_resp.data["visiting_id"] == visiting_id
    assert resch_resp.data["status"] == "rescheduled"
    assert list_customer_appointments(current_customer=cust1, db=db)[0].visit_date == new_day
    assert list_appointments(
        status_filter=None, date_from=None, date_to=None, city=None, search=None, limit=50, offset=0, current_admin=None, db=db
    ).items[0].visit_date == new_day
    rems_after_resch = list_appointment_reminders(delivery_status=None, current_admin=None, db=db)
    assert all(r.delivery_status == "scheduled" for r in rems_after_resch)
    assert all(new_day.isoformat() in r.message for r in rems_after_resch)

    # 10. Cancellation updates both dashboards and cancels future reminders
    canc_resp = tool_cancel_site_visit(
        db,
        CancelSiteVisitToolInput(
            visiting_id=visiting_id,
            customer_id=str(cust1.id),
            cancellation_reason="Travel plans changed",
        ),
    )
    assert canc_resp.success is True
    assert canc_resp.data["status"] == "cancelled"
    assert list_customer_appointments(current_customer=cust1, db=db)[0].booking_status == "cancelled"
    assert list_appointments(
        status_filter=None, date_from=None, date_to=None, city=None, search=None, limit=50, offset=0, current_admin=None, db=db
    ).items[0].booking_status == "cancelled"
    rems_after_cancel = list_appointment_reminders(delivery_status=None, current_admin=None, db=db)
    assert all(r.delivery_status == "cancelled" for r in rems_after_cancel)
