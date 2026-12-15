import sys
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.core.config import Settings, validate_production_security
from app.core.security import create_access_token
from app.db.base import Base
from app.db.session import get_db
from app.main import app
from app.models.appointment import Appointment, AppointmentReminder
from app.models.audit_log import AuditLog
from app.models.customer import Customer
from app.models.user import User
from app.services.real_estate import appointment_booking_service as svc_mod
from app.services.real_estate.demo_dataset import DemoDatasetService


@pytest.fixture()
def p0_client(monkeypatch):
    ds = DemoDatasetService(str(BACKEND_ROOT.parent / "BrainMagic_RealEstate_Updated.xlsx"))
    ds.load_dataset()
    DemoDatasetService._instance = ds

    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

    def _override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _override_get_db

    db = TestingSessionLocal()
    admin_user = User(
        id=uuid.uuid4(),
        email="admin-p0@example.com",
        hashed_password="x",
        role="admin",
        is_active=True,
    )
    cust_a = Customer(
        id=uuid.uuid4(),
        full_name="Customer A",
        email="custa@example.com",
        phone="+919800000001",
        is_verified=True,
    )
    cust_b = Customer(
        id=uuid.uuid4(),
        full_name="Customer B",
        email="custb@example.com",
        phone="+919800000002",
        is_verified=True,
    )
    db.add_all([admin_user, cust_a, cust_b])
    db.commit()

    admin_tok = create_access_token(data={"sub": str(admin_user.id), "role": "admin"})
    cust_a_tok = create_access_token(
        data={
            "sub": str(cust_a.id),
            "role": "customer",
            "customer_id": str(cust_a.id),
            "is_verified": True,
        }
    )
    cust_b_tok = create_access_token(
        data={
            "sub": str(cust_b.id),
            "role": "customer",
            "customer_id": str(cust_b.id),
            "is_verified": True,
        }
    )
    db.close()

    try:
        with TestClient(app) as client:
            yield client, TestingSessionLocal, admin_tok, cust_a_tok, cust_b_tok
    finally:
        app.dependency_overrides.clear()


def test_appointment_api_authentication_and_rbac_and_idor(p0_client):
    client, _, admin_tok, cust_a_tok, cust_b_tok = p0_client
    visit_day = (datetime.now(timezone.utc) + timedelta(days=4)).date().isoformat()
    fake_id = str(uuid.uuid4())

    # 1. Unauthenticated requests -> 401
    assert client.get("/api/v1/appointments").status_code == 401
    assert client.get("/api/v1/appointments/reminders").status_code == 401
    assert client.post("/api/v1/appointments/reminders/dispatch").status_code == 401
    assert client.get(f"/api/v1/appointments/slots?project_identifier=BM-0003&target_date={visit_day}").status_code == 401
    assert client.post("/api/v1/appointments", json={}).status_code == 401
    assert client.get(f"/api/v1/appointments/{fake_id}").status_code == 401
    assert client.put(f"/api/v1/appointments/{fake_id}/reschedule", json={"new_visit_date": visit_day, "new_visit_time": "10:00 AM"}).status_code == 401
    assert client.delete(f"/api/v1/appointments/{fake_id}").status_code == 401
    assert client.patch(f"/api/v1/appointments/{fake_id}/status", json={"booking_status": "completed"}).status_code == 401

    # 2. Direct customer POST /api/v1/appointments without booking OTP is prohibited -> 403;
    # Admin/authorized booking succeeds -> 201
    from app.core.security import decode_access_token
    cust_a_id = decode_access_token(cust_a_tok)["sub"]
    booking_payload = {
        "customer_id": cust_a_id,
        "customer_name": "Customer A",
        "contact_number": "9000000001",
        "project_id": "BM-0003",
        "property_name": "Palm Residency",
        "visit_date": visit_day,
        "visit_time": "10:00 AM - 11:00 AM",
        "idempotency_key": "idem-cust-a-1",
    }
    res_cust_direct = client.post(
        "/api/v1/appointments",
        headers={"Authorization": f"Bearer {cust_a_tok}"},
        json=booking_payload,
    )
    assert res_cust_direct.status_code == 403

    res_create = client.post(
        "/api/v1/appointments",
        headers={"Authorization": f"Bearer {admin_tok}"},
        json=booking_payload,
    )
    assert res_create.status_code == 201
    appt_id = res_create.json()["id"]
    visiting_id = res_create.json()["visiting_id"]

    # 3. Customer cannot access Admin-only routes -> 403
    assert client.get("/api/v1/appointments", headers={"Authorization": f"Bearer {cust_a_tok}"}).status_code == 403
    assert client.get("/api/v1/appointments/reminders", headers={"Authorization": f"Bearer {cust_a_tok}"}).status_code == 403
    assert client.post("/api/v1/appointments/reminders/dispatch", headers={"Authorization": f"Bearer {cust_a_tok}"}).status_code == 403
    assert client.patch(f"/api/v1/appointments/{appt_id}/status", headers={"Authorization": f"Bearer {cust_a_tok}"}, json={"booking_status": "completed"}).status_code == 403

    # 4. IDOR: Customer B cannot read, reschedule, or cancel Customer A's appointment -> 403
    assert client.get(f"/api/v1/appointments/{appt_id}", headers={"Authorization": f"Bearer {cust_b_tok}"}).status_code == 403
    assert client.put(
        f"/api/v1/appointments/{appt_id}/reschedule",
        headers={"Authorization": f"Bearer {cust_b_tok}"},
        json={"new_visit_date": visit_day, "new_visit_time": "02:00 PM - 03:00 PM"},
    ).status_code == 403
    assert client.delete(f"/api/v1/appointments/{appt_id}", headers={"Authorization": f"Bearer {cust_b_tok}"}).status_code == 403

    # 5. Admin can list, view reminders, and dispatch -> 200
    admin_list = client.get("/api/v1/appointments", headers={"Authorization": f"Bearer {admin_tok}"})
    assert admin_list.status_code == 200
    assert admin_list.json()["items"][0]["visiting_id"] == visiting_id
    assert client.get("/api/v1/appointments/reminders", headers={"Authorization": f"Bearer {admin_tok}"}).status_code == 200
    assert client.post("/api/v1/appointments/reminders/dispatch", headers={"Authorization": f"Bearer {admin_tok}"}).status_code == 200


def test_concurrent_booking_separate_sessions_and_idempotency(tmp_path):
    ds = DemoDatasetService(str(BACKEND_ROOT.parent / "BrainMagic_RealEstate_Updated.xlsx"))
    ds.load_dataset()
    DemoDatasetService._instance = ds

    db_file = tmp_path / "concurrent_booking.sqlite"
    engine = create_engine(f"sqlite:///{db_file}", connect_args={"check_same_thread": False, "timeout": 15})
    Base.metadata.create_all(engine)
    SessionMaker = sessionmaker(bind=engine)

    # Pre-initialize partial unique indexes before concurrent threads
    with SessionMaker() as init_db:
        svc_mod.ensure_appointment_schema(init_db)

    visit_day = (datetime.now(timezone.utc) + timedelta(days=5)).date()

    def _book_slot(idx: int):
        with SessionMaker() as db:
            return svc_mod.book_appointment(
                db,
                customer_name=f"Concurrent User {idx}",
                property_name="Palm Residency",
                project_id="BM-0003",
                visit_date=visit_day,
                visit_time="11:30 AM - 12:30 PM",
            )

    successes = []
    conflicts = []
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(_book_slot, i) for i in (1, 2)]
        for fut in futures:
            try:
                successes.append(fut.result())
            except ValueError as exc:
                conflicts.append(str(exc))

    assert len(successes) == 1
    assert len(conflicts) == 1

    # Idempotent retry with same idempotency_key returns existing booking without error or duplicate
    with SessionMaker() as db:
        first = svc_mod.book_appointment(
            db,
            customer_name="Retry User",
            property_name="Brookfield Point",
            project_id="BM-0006",
            visit_date=visit_day,
            visit_time="02:00 PM - 03:00 PM",
            idempotency_key="retry-key-xyz",
        )
        second = svc_mod.book_appointment(
            db,
            customer_name="Retry User",
            property_name="Brookfield Point",
            project_id="BM-0006",
            visit_date=visit_day,
            visit_time="02:00 PM - 03:00 PM",
            idempotency_key="retry-key-xyz",
        )
        assert first.id == second.id
        assert first.visiting_id == second.visiting_id


def test_reminder_delivery_channel_failure_and_no_duplicate_delivery(monkeypatch):
    ds = DemoDatasetService(str(BACKEND_ROOT.parent / "BrainMagic_RealEstate_Updated.xlsx"))
    ds.load_dataset()
    DemoDatasetService._instance = ds

    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    SessionMaker = sessionmaker(bind=engine)

    visit_day = (datetime.now(timezone.utc) + timedelta(days=2)).date()
    with SessionMaker() as db:
        appt = svc_mod.book_appointment(
            db,
            customer_name="Reminder Test",
            property_name="Palm Residency",
            project_id="BM-0003",
            visit_date=visit_day,
            visit_time="10:00 AM - 11:00 AM",
        )
        visit_utc = svc_mod.parse_visit_slot_start(visit_day, "10:00 AM - 11:00 AM", "Asia/Kolkata")

        # 1. Channel failure does NOT mark reminder as delivered
        monkeypatch.setattr(svc_mod, "deliver_admin_reminder_notification", lambda d, r, a: (False, "SMTP unreachable"))
        fail_res = svc_mod.dispatch_due_reminders(db, now_utc=visit_utc - timedelta(hours=23))
        assert fail_res["failed_count"] == 1
        assert fail_res["delivered_count"] == 0
        rem_24 = db.scalars(select(AppointmentReminder).where(AppointmentReminder.appointment_id == appt.id, AppointmentReminder.reminder_type == "24h")).first()
        assert rem_24.delivery_status == "failed"
        assert "SMTP unreachable" in rem_24.failure_reason

        # 2. Restore channel and dispatch 1h reminder -> delivered once, zero duplicates on second run
        monkeypatch.undo()
        ok_res = svc_mod.dispatch_due_reminders(db, now_utc=visit_utc - timedelta(minutes=30))
        assert ok_res["delivered_count"] == 1
        dup_res = svc_mod.dispatch_due_reminders(db, now_utc=visit_utc - timedelta(minutes=15))
        assert dup_res["delivered_count"] == 0
        logs = db.scalars(select(AuditLog).where(AuditLog.action == "ADMIN_REMINDER_DELIVERED")).all()
        assert len(logs) == 1


def test_production_security_validation():
    bad_secret = Settings(
        ENVIRONMENT="production",
        SECRET_KEY="dev-insecure-secret-key-replace-in-production-32chars",
        DEVELOPMENT_ONLY_AUTO_LOGIN=False,
        LOCAL_VOICE_TEST_MODE=False,
        DRY_RUN_TEST_MODE=False,
        ALLOWED_CORS_ORIGINS="https://app.example.com",
    )
    with pytest.raises(RuntimeError, match="SECRET_KEY"):
        validate_production_security(bad_secret)

    bad_cors = Settings(
        ENVIRONMENT="production",
        SECRET_KEY="A" * 40,
        DEVELOPMENT_ONLY_AUTO_LOGIN=False,
        LOCAL_VOICE_TEST_MODE=False,
        DRY_RUN_TEST_MODE=False,
        ALLOWED_CORS_ORIGINS="http://localhost:3001",
    )
    with pytest.raises(RuntimeError, match="ALLOWED_CORS_ORIGINS"):
        validate_production_security(bad_cors)

    good_prod = Settings(
        ENVIRONMENT="production",
        SECRET_KEY="S" * 48,
        DEVELOPMENT_ONLY_AUTO_LOGIN=False,
        LOCAL_VOICE_TEST_MODE=False,
        DRY_RUN_TEST_MODE=False,
        ALLOWED_CORS_ORIGINS="https://voice.brainmagic.in",
    )
    validate_production_security(good_prod)
