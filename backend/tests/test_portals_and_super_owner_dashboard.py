"""
Comprehensive tests for Separate Customer/Admin/Super Owner Portals,
Super Owner 2FA Email OTP, Role-Bound Forgot Password, and Complete Super Owner Dashboard APIs.
"""

from __future__ import annotations

from datetime import date, datetime, timezone
import uuid

from fastapi.testclient import TestClient

import app.main  # noqa: F401
from app.core.security import create_access_token, encrypt_transcript, hash_password, verify_password
from app.db.session import SessionLocal
from app.models.appointment import Appointment
from app.models.conversation import Conversation
from app.models.customer import Customer
from app.models.refresh_token import RefreshToken
from app.models.user import User


def test_role_isolated_logins_and_super_owner_2fa(monkeypatch):
    db = SessionLocal()
    suffix = uuid.uuid4().hex[:8]
    admin_email = f"adm_{suffix}@example.com"
    owner_email = f"owner_{suffix}@example.com"
    pw = "StrongPass!123"

    admin_u = User(email=admin_email, hashed_password=hash_password(pw), role="admin", is_active=True)
    owner_u = User(email=owner_email, hashed_password=hash_password(pw), role="super_owner", is_active=True)
    db.add_all([admin_u, owner_u])
    db.commit()
    db.refresh(admin_u)
    db.refresh(owner_u)

    sent_otps: list[tuple[str, str]] = []
    monkeypatch.setattr("app.api.v1.auth.send_otp", lambda channel, destination, otp: sent_otps.append((destination, otp)))

    client = TestClient(app.main.app)

    # Admin login rejects Super Owner
    r_bad_adm = client.post("/api/v1/auth/login", json={"email": owner_email, "password": pw, "is_admin_login": True, "expected_role": "admin"})
    assert r_bad_adm.status_code == 403

    # Admin login succeeds for Admin
    r_adm = client.post("/api/v1/auth/login", json={"email": admin_email, "password": pw, "is_admin_login": True, "expected_role": "admin"})
    assert r_adm.status_code == 200
    assert r_adm.json()["role"] == "admin"
    assert r_adm.json()["access_token"]

    # Super Owner login rejects Admin
    r_bad_own = client.post("/api/v1/auth/login", json={"email": admin_email, "password": pw, "is_admin_login": True, "expected_role": "super_owner"})
    assert r_bad_own.status_code == 403

    # Super Owner login requires 6-digit email OTP before issuing tokens
    r_own = client.post("/api/v1/auth/login", json={"email": owner_email, "password": pw, "is_admin_login": True, "expected_role": "super_owner"})
    assert r_own.status_code == 200
    body = r_own.json()
    assert body["otp_required"] is True
    assert body["access_token"] == ""
    assert body["challenge_id"]
    assert len(sent_otps) == 1 and sent_otps[0][0] == owner_email

    # Wrong OTP rejected
    r_wrong = client.post("/api/v1/auth/super-owner-otp-verify", json={"challenge_id": body["challenge_id"], "otp_code": "000000"})
    assert r_wrong.status_code == 400

    # Valid OTP issues full super_owner session
    r_ok = client.post("/api/v1/auth/super-owner-otp-verify", json={"challenge_id": body["challenge_id"], "otp_code": sent_otps[0][1]})
    assert r_ok.status_code == 200
    assert r_ok.json()["role"] == "super_owner"
    assert r_ok.json()["access_token"]


def test_role_bound_forgot_password_revokes_sessions(monkeypatch):
    db = SessionLocal()
    suffix = uuid.uuid4().hex[:8]
    owner_email = f"fp_owner_{suffix}@example.com"
    old_pw = "OldPass!123"
    new_pw = "NewPass!456"
    owner_u = User(email=owner_email, hashed_password=hash_password(old_pw), role="super_owner", is_active=True)
    db.add(owner_u)
    db.commit()
    db.refresh(owner_u)

    sent_otps: list[tuple[str, str]] = []
    monkeypatch.setattr("app.api.v1.auth.send_otp", lambda channel, destination, otp: sent_otps.append((destination, otp)))
    client = TestClient(app.main.app)

    # Requesting with wrong expected_role ("admin") returns generic 200 but sends NO OTP
    r_enum = client.post("/api/v1/auth/forgot-password/request", json={"email": owner_email, "expected_role": "admin"})
    assert r_enum.status_code == 200
    assert len(sent_otps) == 0

    # Requesting with matching expected_role ("super_owner") dispatches OTP
    r_req = client.post("/api/v1/auth/forgot-password/request", json={"email": owner_email, "expected_role": "super_owner"})
    assert r_req.status_code == 200
    assert len(sent_otps) == 1
    ch_id = r_req.json()["challenge_id"]
    otp_code = sent_otps[0][1]

    # Cross-role verify fails
    assert client.post("/api/v1/auth/forgot-password/verify", json={"challenge_id": ch_id, "otp_code": otp_code, "expected_role": "admin"}).status_code == 400

    # Correct role verify succeeds -> reset password
    r_ver = client.post("/api/v1/auth/forgot-password/verify", json={"challenge_id": ch_id, "otp_code": otp_code, "expected_role": "super_owner"})
    assert r_ver.status_code == 200
    reset_token = r_ver.json()["reset_token"]

    r_rst = client.post(
        "/api/v1/auth/forgot-password/reset",
        json={"reset_token": reset_token, "new_password": new_pw, "confirm_password": new_pw, "expected_role": "super_owner"},
    )
    assert r_rst.status_code == 200

    db.expire_all()
    updated = db.query(User).filter(User.id == owner_u.id).first()
    assert verify_password(new_pw, updated.hashed_password)
    active_rts = db.query(RefreshToken).filter(RefreshToken.user_id == owner_u.id, RefreshToken.revoked == False).count()
    assert active_rts == 0


def test_super_owner_dashboard_apis_and_rbac():
    db = SessionLocal()
    suffix = uuid.uuid4().hex[:6]
    admin_u = User(email=f"dash_adm_{suffix}@example.com", hashed_password=hash_password("AdminPass!1"), role="admin", is_active=True)
    owner_u = User(email=f"dash_own_{suffix}@example.com", hashed_password=hash_password("OwnerPass!1"), role="super_owner", is_active=True)
    cust = Customer(full_name="Portal Test Buyer", phone=f"+919900{suffix}", email=f"buyer_{suffix}@example.com", is_verified=True)
    db.add_all([admin_u, owner_u, cust])
    db.commit()
    db.refresh(admin_u)
    db.refresh(owner_u)
    db.refresh(cust)

    conv = Conversation(
        session_id=f"so_sess_{suffix}",
        customer_id=cust.id,
        duration_seconds=120,
        encrypted_transcript=encrypt_transcript("[Customer]: Show villas in Chennai\n[Assistant]: Here are matching villas."),
    )
    appt = Appointment(
        visiting_id=f"BM-SO-{suffix}",
        customer_id=cust.id,
        customer_name=cust.full_name,
        contact_number=cust.phone,
        project_id="BM-0101",
        property_name="Pearl Villa Enclave",
        city="Chennai",
        visit_date=date(2027, 2, 1),
        visit_time="11:00 AM - 12:00 PM",
        assigned_agent="Priya Nair",
        booking_status="confirmed",
    )
    db.add_all([conv, appt])
    db.commit()

    admin_token = create_access_token({"sub": str(admin_u.id), "role": "admin"})
    owner_token = create_access_token({"sub": str(owner_u.id), "role": "super_owner"})
    client = TestClient(app.main.app)

    # Admin strictly blocked from Super Owner endpoints
    for path in ["/api/v1/super-owner/overview", "/api/v1/super-owner/customers", "/api/v1/super-owner/users", "/api/v1/super-owner/usage"]:
        assert client.get(path, headers={"Authorization": f"Bearer {admin_token}"}).status_code == 403

    # Super Owner endpoints return real DB-backed records
    ov = client.get("/api/v1/super-owner/overview", headers={"Authorization": f"Bearer {owner_token}"})
    assert ov.status_code == 200
    assert ov.json()["total_customers"] >= 1

    custs = client.get(f"/api/v1/super-owner/customers?search=Portal%20Test", headers={"Authorization": f"Bearer {owner_token}"})
    assert custs.status_code == 200
    assert any(c["customer_id"] == str(cust.id) for c in custs.json()["items"])

    detail = client.get(f"/api/v1/super-owner/customers/{cust.id}", headers={"Authorization": f"Bearer {owner_token}"})
    assert detail.status_code == 200
    assert len(detail.json()["bookings"]) == 1

    aud = client.get(f"/api/v1/super-owner/conversations/{conv.session_id}/audio", headers={"Authorization": f"Bearer {owner_token}"})
    assert aud.status_code == 200
    assert aud.json()["audio_available"] is False
    assert aud.json()["audio_stream_url"] is None
    assert "not available" in aud.json()["message"].lower()

    usg = client.get("/api/v1/super-owner/usage", headers={"Authorization": f"Bearer {owner_token}"})
    assert usg.status_code == 200
    assert usg.json()["aws_billing_status"] == "pending_aws_permissions"


def test_super_owner_login_real_send_otp_signature(monkeypatch):
    """Ensure Super Owner login calls the real send_otp(channel, destination, otp) signature without TypeError."""
    monkeypatch.setenv("MOCK_OTP_DELIVERY", "true")
    monkeypatch.setenv("ENVIRONMENT", "development")
    db = SessionLocal()
    suffix = uuid.uuid4().hex[:8]
    owner_email = f"real_otp_{suffix}@example.com"
    pw = "StrongPass!123"
    db.add(User(email=owner_email, hashed_password=hash_password(pw), role="super_owner", is_active=True))
    db.commit()

    client = TestClient(app.main.app)
    r_own = client.post("/api/v1/auth/login", json={"email": owner_email, "password": pw, "is_admin_login": True, "expected_role": "super_owner"})
    assert r_own.status_code == 200
    assert r_own.json()["otp_required"] is True
    assert r_own.json()["challenge_id"]
