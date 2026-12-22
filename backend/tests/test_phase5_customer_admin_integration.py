import uuid
from datetime import date, datetime, timedelta, timezone

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.deps import get_db
from app.core.security import create_access_token, hash_password
from app.db.base import Base
from app.main import app
from app.models.appointment import Appointment, AppointmentReminder
from app.models.customer import Customer
from app.models.user import User
from app.services.real_estate.appointment_booking_service import (
    book_appointment,
    dispatch_due_reminders,
)


def _setup_isolated_client():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    TestingSession = sessionmaker(bind=engine, autocommit=False, autoflush=False)

    def override_get_db():
        db = TestingSession()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    return engine, TestingSession, TestClient(app)


def test_phase5_complete_customer_visitor_pass_reschedule_cancel_admin_and_reminders():
    engine, TestingSession, client = _setup_isolated_client()
    try:
        with TestingSession() as db:
            cust_a = Customer(
                full_name="Ananya Rao",
                phone="+919811112222",
                email="ananya@example.invalid",
                is_verified=True,
            )
            cust_b = Customer(
                full_name="Vikram Sen",
                phone="+919833334444",
                email="vikram@example.invalid",
                is_verified=True,
            )
            admin_user = User(
                email="admin-phase5@example.invalid",
                hashed_password=hash_password("AdminPass!123"),
                role="admin",
                is_active=True,
            )
            db.add_all([cust_a, cust_b, admin_user])
            db.commit()
            db.refresh(cust_a)
            db.refresh(cust_b)
            db.refresh(admin_user)

            visit_day = date.today() + timedelta(days=3)
            appt = book_appointment(
                db,
                customer_name=cust_a.full_name,
                contact_number=cust_a.phone,
                customer_id=cust_a.id,
                project_id="BM-0013",
                property_name="Residential Property 13",
                city="Bengaluru",
                visit_date=visit_day,
                visit_time="11:00 AM - 12:00 PM",
                booking_source="AI Voice",
                idempotency_key=f"p5-{uuid.uuid4().hex}",
            )
            appt_id = str(appt.id)
            visiting_id = appt.visiting_id
            assert visiting_id.startswith("VIS-")

            tok_a = create_access_token({"sub": str(cust_a.id), "role": "customer", "customer_id": str(cust_a.id), "is_verified": True})
            tok_b = create_access_token({"sub": str(cust_b.id), "role": "customer", "customer_id": str(cust_b.id), "is_verified": True})
            tok_admin = create_access_token({"sub": str(admin_user.id), "role": "admin", "email": admin_user.email})

        # 1. My Property Visits isolation
        r_list_a = client.get("/api/v1/customer/appointments", headers={"Authorization": f"Bearer {tok_a}"})
        assert r_list_a.status_code == 200
        assert len(r_list_a.json()) == 1
        assert r_list_a.json()[0]["visiting_id"] == visiting_id

        r_list_b = client.get("/api/v1/customer/appointments", headers={"Authorization": f"Bearer {tok_b}"})
        assert r_list_b.status_code == 200
        assert r_list_b.json() == []

        # 2. Appointment / Visitor Pass source record: owner succeeds with full fields; another customer is 403 Forbidden
        r_get_a = client.get(f"/api/v1/appointments/{appt_id}", headers={"Authorization": f"Bearer {tok_a}"})
        assert r_get_a.status_code == 200
        assert r_get_a.json()["visiting_id"] == visiting_id
        assert r_get_a.json()["property_name"] == "Residential Property 13"
        assert r_get_a.json()["booking_status"] == "confirmed"

        r_get_b = client.get(f"/api/v1/appointments/{appt_id}", headers={"Authorization": f"Bearer {tok_b}"})
        assert r_get_b.status_code == 403

        # 3. Admin Dashboard & Calendar real DB counts + unauthorized customer blocked (403)
        r_unauth = client.get("/api/v1/admin/dashboard-summary")
        assert r_unauth.status_code == 401
        r_cust_admin = client.get("/api/v1/admin/dashboard-summary", headers={"Authorization": f"Bearer {tok_a}"})
        assert r_cust_admin.status_code == 403

        r_dash = client.get("/api/v1/admin/dashboard-summary", headers={"Authorization": f"Bearer {tok_admin}"})
        assert r_dash.status_code == 200
        assert r_dash.json()["total_registered_customers"] == 2
        assert r_dash.json()["total_appointments"] == 1
        assert r_dash.json()["upcoming_appointments"] == 1

        r_cal = client.get("/api/v1/appointments", headers={"Authorization": f"Bearer {tok_admin}"})
        assert r_cal.status_code == 200
        assert r_cal.json()["total"] == 1
        assert r_cal.json()["items"][0]["visiting_id"] == visiting_id

        # 4. Rescheduling: direct customer REST mutation blocked (403); unauthorized customer blocked (403);
        # past date rejected for Admin (409); valid reschedule preserves Visiting ID & updates reminders
        r_res_cust = client.put(
            f"/api/v1/appointments/{appt_id}/reschedule",
            json={"new_visit_date": (visit_day + timedelta(days=2)).isoformat(), "new_visit_time": "03:00 PM - 04:00 PM"},
            headers={"Authorization": f"Bearer {tok_a}"},
        )
        assert r_res_cust.status_code == 403

        r_res_b = client.put(
            f"/api/v1/appointments/{appt_id}/reschedule",
            json={"new_visit_date": (visit_day + timedelta(days=1)).isoformat(), "new_visit_time": "02:00 PM - 03:00 PM"},
            headers={"Authorization": f"Bearer {tok_b}"},
        )
        assert r_res_b.status_code == 403

        r_res_past = client.put(
            f"/api/v1/appointments/{appt_id}/reschedule",
            json={"new_visit_date": (date.today() - timedelta(days=1)).isoformat(), "new_visit_time": "02:00 PM - 03:00 PM"},
            headers={"Authorization": f"Bearer {tok_admin}"},
        )
        assert r_res_past.status_code == 409

        new_day = visit_day + timedelta(days=2)
        r_res_ok = client.put(
            f"/api/v1/appointments/{appt_id}/reschedule",
            json={"new_visit_date": new_day.isoformat(), "new_visit_time": "03:00 PM - 04:00 PM", "reschedule_reason": "Schedule shift"},
            headers={"Authorization": f"Bearer {tok_admin}"},
        )
        assert r_res_ok.status_code == 200
        assert r_res_ok.json()["visiting_id"] == visiting_id
        assert r_res_ok.json()["booking_status"] == "rescheduled"
        assert r_res_ok.json()["visit_time"] == "03:00 PM - 04:00 PM"

        # 5. Reminder scheduler: 24h & 1h due dispatch without duplicate delivery
        with TestingSession() as db:
            rems = db.scalars(select(AppointmentReminder).where(AppointmentReminder.appointment_id == uuid.UUID(appt_id))).all()
            scheduled = [r for r in rems if r.delivery_status == "scheduled"]
            assert len(scheduled) == 2
            future_now = max(r.scheduled_for for r in scheduled).replace(tzinfo=timezone.utc) + timedelta(minutes=1)
            d1 = dispatch_due_reminders(db, now_utc=future_now)
            assert d1["delivered_count"] == 2
            d2 = dispatch_due_reminders(db, now_utc=future_now)
            assert d2["delivered_count"] == 0

        # 6. Cancellation: direct customer REST cancellation blocked (403); authorized Admin sets cancelled & preserves history row
        r_can_cust = client.delete(f"/api/v1/appointments/{appt_id}", headers={"Authorization": f"Bearer {tok_a}"})
        assert r_can_cust.status_code == 403

        r_can_b = client.delete(f"/api/v1/appointments/{appt_id}", headers={"Authorization": f"Bearer {tok_b}"})
        assert r_can_b.status_code == 403

        r_can_admin = client.delete(f"/api/v1/appointments/{appt_id}?reason=Plans+changed", headers={"Authorization": f"Bearer {tok_admin}"})
        assert r_can_admin.status_code == 200
        assert r_can_admin.json()["booking_status"] == "cancelled"

        r_cal_after = client.get("/api/v1/appointments", headers={"Authorization": f"Bearer {tok_admin}"})
        assert r_cal_after.status_code == 200
        assert r_cal_after.json()["cancelled_count"] == 1
    finally:
        app.dependency_overrides.clear()
        Base.metadata.drop_all(engine)
        engine.dispose()
