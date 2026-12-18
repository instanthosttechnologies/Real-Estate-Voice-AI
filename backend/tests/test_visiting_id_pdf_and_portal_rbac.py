import uuid
from datetime import date, timedelta, datetime, timezone
from unittest.mock import patch

import pymupdf
from fastapi.testclient import TestClient

from app.core.security import create_access_token, encrypt_transcript
from app.db.session import SessionLocal
from app.main import app
from app.models.appointment import Appointment
from app.models.audit_log import AuditLog
from app.models.conversation import Conversation
from app.models.customer import Customer
from app.models.user import User
from app.services.booking_otp import build_site_visit_pdf_bytes, send_booking_confirmation
from app.services.voice.orchestrator import VoiceSessionOrchestrator


def test_site_visit_pdf_generation_and_email_attachment_idempotency():
    booking = {
        "saved": True,
        "booking_confirmed": True,
        "visiting_id": "BM-VISIT-9001",
        "property_name": "Pearl Villa Enclave",
        "property_address": "OMR, Chennai",
        "city": "Chennai",
        "customer_name": "Aarav Kumar",
        "visit_date": "2026-12-20",
        "visit_time": "11:00 AM - 12:00 PM",
        "assigned_agent": "Priya Nair",
        "booking_status": "confirmed",
    }
    pdf_bytes = build_site_visit_pdf_bytes(booking)
    assert pdf_bytes.startswith(b"%PDF-")

    doc = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    text = "\n".join(page.get_text() for page in doc)
    doc.close()
    assert "BM-VISIT-9001" in text
    assert "Pearl Villa Enclave" in text
    assert "2026-12-20" in text
    assert "11:00 AM - 12:00 PM" in text
    assert "Priya Nair" in text
    assert "otp" not in text.lower()

    sent_calls = []
    with (
        patch("app.services.booking_otp._secret", return_value=b"k" * 32),
        patch("app.services.booking_otp._send_branded_email", side_effect=lambda *a, **kw: sent_calls.append((a, kw))),
    ):
        first = send_booking_confirmation("aarav@example.com", booking)
    assert first is True
    assert len(sent_calls) == 1
    attachments = sent_calls[0][1]["attachments"]
    assert len(attachments) == 1
    assert attachments[0][0] == "Visitor_Pass_BM-VISIT-9001.pdf"
    assert attachments[0][1].startswith(b"%PDF-")


def test_orchestrator_renewal_preamble_retains_confirmed_visiting_id():
    from unittest.mock import MagicMock

    driver = MagicMock()
    driver.model_id = "amazon.nova-2-5-sonic"
    driver.provider_name = "amazon_nova_sonic"
    orch = VoiceSessionOrchestrator(
        session_id="visiting-id-ctx-1",
        driver=driver,
        db=None,
        customer_id=None,
        user_role="customer",
        is_verified=True,
    )
    orch._confirmed_bookings.append({
        "visiting_id": "BM-VISIT-7777",
        "property_name": "Olive Villas",
        "visit_date": "2026-12-22",
        "visit_time": "10:00 AM - 11:00 AM",
        "assigned_agent": "Rohan Verma",
    })
    preamble = orch._build_renewal_preamble()
    assert "BM-VISIT-7777" in preamble
    assert "Olive Villas" in preamble
    assert "Rohan Verma" in preamble


def test_admin_portal_customer_history_and_super_owner_rbac_audit():
    db = SessionLocal()
    suffix = uuid.uuid4().hex[:8]
    c1 = Customer(
        full_name="Customer One",
        phone=f"+9198000{suffix[:5]}",
        email=f"cust1_{suffix}@example.com",
        is_verified=True,
    )
    c2 = Customer(
        full_name="Customer Two",
        phone=f"+9198111{suffix[:5]}",
        email=f"cust2_{suffix}@example.com",
        is_verified=True,
    )
    admin_u = User(
        email=f"admin_{suffix}@example.com",
        hashed_password="x",
        role="admin",
        is_active=True,
    )
    owner_u = User(
        email=f"owner_{suffix}@example.com",
        hashed_password="x",
        role="super_owner",
        is_active=True,
    )
    db.add_all([c1, c2, admin_u, owner_u])
    db.commit()
    db.refresh(c1)
    db.refresh(c2)
    db.refresh(admin_u)
    db.refresh(owner_u)

    appt1 = Appointment(
        visiting_id=f"BM-ADM-{suffix}",
        customer_id=c1.id,
        customer_name=c1.full_name,
        contact_number=c1.phone,
        project_id="BM-0101",
        property_name="Pearl Villa Enclave",
        city="Chennai",
        visit_date=date(2027, 1, 1) + timedelta(days=int(suffix, 16) % 300),
        visit_time="11:00 AM - 12:00 PM",
        assigned_agent="Priya Nair",
        booking_status="confirmed",
    )
    conv1 = Conversation(
        session_id=f"sess_{suffix}",
        customer_id=c1.id,
        encrypted_transcript=encrypt_transcript("[Customer]: Where is my Visiting ID?\n[Assistant]: Your Visiting ID is BM-ADM-" + suffix),
        duration_seconds=45,
    )
    db.add_all([appt1, conv1])
    db.commit()

    c1_token = create_access_token({"sub": str(c1.id), "customer_id": str(c1.id), "role": "customer", "is_verified": True})
    c2_token = create_access_token({"sub": str(c2.id), "customer_id": str(c2.id), "role": "customer", "is_verified": True})
    admin_token = create_access_token({"sub": str(admin_u.id), "role": "admin"})
    owner_token = create_access_token({"sub": str(owner_u.id), "role": "super_owner"})

    client = TestClient(app)

    # 1. Admin Portal lists confirmed visit with Visiting ID, customer details, property, date, time, advisor, status
    adm_res = client.get("/api/v1/appointments/", headers={"Authorization": f"Bearer {admin_token}"})
    assert adm_res.status_code == 200
    adm_body = adm_res.json()
    adm_rows = adm_body if isinstance(adm_body, list) else adm_body.get("appointments", adm_body.get("items", []))
    matched = [r for r in adm_rows if isinstance(r, dict) and r.get("visiting_id") == f"BM-ADM-{suffix}"]
    assert len(matched) == 1
    assert matched[0]["property_name"] == "Pearl Villa Enclave"
    assert matched[0]["assigned_agent"] == "Priya Nair"
    assert matched[0]["booking_status"] == "confirmed"
    assert "otp" not in str(matched[0]).lower()

    # Customer cannot access Admin appointments
    assert client.get("/api/v1/appointments/", headers={"Authorization": f"Bearer {c1_token}"}).status_code == 403

    # 2. Customer booking history is strictly isolated
    c1_hist = client.get("/api/v1/customer/appointments", headers={"Authorization": f"Bearer {c1_token}"})
    assert c1_hist.status_code == 200
    assert any(r.get("visiting_id") == f"BM-ADM-{suffix}" for r in c1_hist.json())
    c2_hist = client.get("/api/v1/customer/appointments", headers={"Authorization": f"Bearer {c2_token}"})
    assert c2_hist.status_code == 200
    assert not any(r.get("visiting_id") == f"BM-ADM-{suffix}" for r in c2_hist.json())

    # 3. Admin is blocked from Super Owner / transcript & audio endpoints; Super Owner has audited access
    assert client.get(f"/api/v1/super-owner/conversations/{conv1.session_id}/transcript", headers={"Authorization": f"Bearer {admin_token}"}).status_code == 403
    assert client.get(f"/api/v1/super-owner/conversations/{conv1.session_id}/audio", headers={"Authorization": f"Bearer {admin_token}"}).status_code == 403
    so_res = client.get(f"/api/v1/super-owner/conversations/{conv1.session_id}/transcript", headers={"Authorization": f"Bearer {owner_token}"})
    assert so_res.status_code == 200
    assert f"BM-ADM-{suffix}" in so_res.json().get("decrypted_transcript", "")
    assert so_res.json().get("access_audited") is True
    so_aud = client.get(f"/api/v1/super-owner/conversations/{conv1.session_id}/audio", headers={"Authorization": f"Bearer {owner_token}"})
    assert so_aud.status_code == 200

    audit = db.query(AuditLog).filter(AuditLog.user_id == owner_u.id).all()
    assert len(audit) >= 1
    db.close()
