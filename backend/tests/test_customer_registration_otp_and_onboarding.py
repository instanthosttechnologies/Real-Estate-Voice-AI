"""Focused tests for 3-field customer registration, duplicate prevention, 4-minute email OTP, and booking OTP preservation."""
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.api.v1 import auth as auth_api
from app.core.security import decode_access_token
from app.db.base import Base
from app.models import Customer
from app.schemas.customer import (
    CustomerRegistrationOtpRequest,
    CustomerRegistrationVerifyRequest,
)
from app.services import booking_otp


class DummyRequest:
    def __init__(self, ip: str = "127.0.0.1"):
        class Client:
            host = ip

        self.client = Client()
        self.headers = {"user-agent": "pytest-reg-otp/1.0"}


@pytest.fixture
def isolated_db(monkeypatch, tmp_path):
    monkeypatch.setenv("OTP_HMAC_SECRET", "test-otp-hmac-secret-at-least-32-characters-long")
    monkeypatch.setenv("ENVIRONMENT", "development")
    monkeypatch.setenv("MOCK_OTP_DELIVERY", "false")
    monkeypatch.setattr(auth_api.settings, "OTP_REAL_EMAIL_ENABLED", True, raising=False)
    auth_api._load_otp_settings = lambda: None
    monkeypatch.setattr(booking_otp, "limit_public_request", lambda *a, **kw: True)

    sent_emails = []

    def _mock_send_otp(channel, destination, code):
        sent_emails.append({"channel": channel, "destination": destination, "code": code})
        return "email"

    monkeypatch.setattr(auth_api, "send_otp", _mock_send_otp)

    db_file = tmp_path / "reg_otp_test.sqlite3"
    engine = create_engine(
        f"sqlite:///{db_file.as_posix()}",
        connect_args={"check_same_thread": False, "timeout": 30},
    )
    Base.metadata.create_all(engine)
    yield engine, sent_emails
    Base.metadata.drop_all(engine)
    engine.dispose()


def _creds(token: str):
    from fastapi.security import HTTPAuthorizationCredentials
    return HTTPAuthorizationCredentials(scheme="Bearer", credentials=token)


def test_mandatory_registration_fields_and_normalization():
    with pytest.raises(ValueError):
        CustomerRegistrationOtpRequest(full_name="A", phone="+919876543210", email="a@example.com")
    with pytest.raises(ValueError):
        CustomerRegistrationOtpRequest(full_name="Priya Sharma", phone="1234", email="a@example.com")
    with pytest.raises(ValueError):
        CustomerRegistrationOtpRequest(full_name="Priya Sharma", phone="+919876543210", email="bad-email")

    req = CustomerRegistrationOtpRequest(
        full_name="  Priya Sharma  ",
        phone=" +91-98765-43210 ",
        email="  Priya.Sharma@Example.COM ",
    )
    assert req.full_name == "Priya Sharma"
    assert req.phone == "+919876543210"
    assert req.email == "priya.sharma@example.com"


def test_registration_4min_otp_verify_and_returning_customer(isolated_db):
    engine, sent_emails = isolated_db
    with Session(engine) as db:
        resp = auth_api.send_customer_registration_otp(
            CustomerRegistrationOtpRequest(
                full_name="Aarav Mehta",
                phone="+91-98765-43210",
                email="Aarav@Example.COM",
            ),
            db=db,
            req=DummyRequest("10.0.0.1"),
        )
        assert resp.ttl_seconds == 240
        assert resp.is_verified is False
        assert resp.is_returning_customer is False
        assert len(sent_emails) == 1
        code = sent_emails[0]["code"]
        assert len(code) == 6 and code.isdigit()
        assert code not in resp.model_dump_json()

        cust = db.get(Customer, resp.customer_id)
        delta_s = (auth_api._utc(cust.otp_expires_at) - auth_api._utc(cust.otp_last_requested_at)).total_seconds()
        assert 238 <= delta_s <= 241

        verified = auth_api.verify_customer_registration_otp(
            CustomerRegistrationVerifyRequest(otp_code=code),
            db=db,
            credentials=_creds(resp.access_token),
        )
        assert verified.is_verified is True
        assert verified.is_returning_customer is False
        claims = decode_access_token(verified.access_token)
        assert claims["is_verified"] is True

        # Replay of same OTP must fail
        with pytest.raises(HTTPException) as exc_replay:
            auth_api.verify_customer_registration_otp(
                CustomerRegistrationVerifyRequest(otp_code=code),
                db=db,
                credentials=_creds(resp.access_token),
            )
        assert exc_replay.value.status_code == 400

        # Returning customer with matching phone (+91 variant) and email case difference
        resp2 = auth_api.send_customer_registration_otp(
            CustomerRegistrationOtpRequest(
                full_name="Different Unverified Name",
                phone="9876543210",
                email="aarav@example.com",
            ),
            db=db,
            req=DummyRequest("10.0.0.2"),
        )
        assert resp2.customer_id == resp.customer_id
        assert resp2.is_returning_customer is True
        assert db.query(Customer).count() == 1
        # Must NOT overwrite existing customer's name
        assert db.get(Customer, resp.customer_id).full_name == "Aarav Mehta"

        verified2 = auth_api.verify_customer_registration_otp(
            CustomerRegistrationVerifyRequest(otp_code=sent_emails[1]["code"]),
            db=db,
            credentials=_creds(resp2.access_token),
        )
        assert verified2.is_verified is True
        assert verified2.is_returning_customer is True
        assert verified2.full_name == "Aarav Mehta"


def test_flexible_phone_email_combinations_and_existing_email_only_login(isolated_db):
    """All 4 phone/email combinations, repeated use, and Existing Customer email-only login must work without conflict."""
    engine, sent_emails = isolated_db
    with Session(engine) as db:
        # 1. Phone 1 + Email 1 (New Customer)
        r1 = auth_api.send_customer_registration_otp(
            CustomerRegistrationOtpRequest(mode="new", full_name="Alice One", phone="+919111111111", email="alice1@example.com"),
            db=db,
            req=DummyRequest("10.0.0.10"),
        )
        v1 = auth_api.verify_customer_registration_otp(
            CustomerRegistrationVerifyRequest(otp_code=sent_emails[-1]["code"]),
            db=db,
            credentials=_creds(r1.access_token),
        )
        assert v1.is_verified is True

        # 2. Phone 1 + Email 2 (Same phone, different email -> Allowed, creates separate email account)
        r2 = auth_api.send_customer_registration_otp(
            CustomerRegistrationOtpRequest(mode="new", full_name="Bob Two", phone="+919111111111", email="bob2@example.com"),
            db=db,
            req=DummyRequest("10.0.0.11"),
        )
        assert r2.customer_id != r1.customer_id
        v2 = auth_api.verify_customer_registration_otp(
            CustomerRegistrationVerifyRequest(otp_code=sent_emails[-1]["code"]),
            db=db,
            credentials=_creds(r2.access_token),
        )
        assert v2.is_verified is True

        # 3. Phone 2 + Email 1 (Different phone, existing email -> Allowed, reuses Email 1 without overwriting profile)
        r3 = auth_api.send_customer_registration_otp(
            CustomerRegistrationOtpRequest(mode="new", full_name="Different Name", phone="+919222222222", email="alice1@example.com"),
            db=db,
            req=DummyRequest("10.0.0.12"),
        )
        assert r3.customer_id == r1.customer_id
        assert r3.is_returning_customer is True
        v3 = auth_api.verify_customer_registration_otp(
            CustomerRegistrationVerifyRequest(otp_code=sent_emails[-1]["code"]),
            db=db,
            credentials=_creds(r3.access_token),
        )
        assert v3.full_name == "Alice One"
        assert v3.phone == "+919111111111"

        # 4. Phone 2 + Email 2 (Reuses Email 2 without overwriting)
        r4 = auth_api.send_customer_registration_otp(
            CustomerRegistrationOtpRequest(mode="new", full_name="Bob Two", phone="+919222222222", email="bob2@example.com"),
            db=db,
            req=DummyRequest("10.0.0.13"),
        )
        assert r4.customer_id == r2.customer_id
        auth_api.verify_customer_registration_otp(
            CustomerRegistrationVerifyRequest(otp_code=sent_emails[-1]["code"]),
            db=db,
            credentials=_creds(r4.access_token),
        )

        # 5. Existing Customer email-only login (no full_name or phone submitted)
        r5 = auth_api.send_customer_registration_otp(
            CustomerRegistrationOtpRequest(mode="existing", email="ALICE1@example.com"),
            db=db,
            req=DummyRequest("10.0.0.14"),
        )
        assert r5.customer_id == r1.customer_id
        assert r5.is_returning_customer is True
        v5 = auth_api.verify_customer_registration_otp(
            CustomerRegistrationVerifyRequest(otp_code=sent_emails[-1]["code"]),
            db=db,
            credentials=_creds(r5.access_token),
        )
        assert v5.full_name == "Alice One"
        assert v5.phone == "+919111111111"
        assert db.query(Customer).count() == 2

        # 6. Unknown email in Existing Customer mode returns 404
        with pytest.raises(HTTPException) as exc_nf:
            auth_api.send_customer_registration_otp(
                CustomerRegistrationOtpRequest(mode="existing", email="unknown@example.com"),
                db=db,
                req=DummyRequest("10.0.0.15"),
            )
        assert exc_nf.value.status_code == 404


def test_email_delivery_failure_does_not_activate_customer(isolated_db, monkeypatch):
    from app.services.otp_delivery import OTPDeliveryError

    engine, _ = isolated_db

    def _fail_send(*args, **kwargs):
        raise OTPDeliveryError("SMTP unavailable")

    monkeypatch.setattr(auth_api, "send_otp", _fail_send)
    with Session(engine) as db:
        with pytest.raises(HTTPException) as exc_err:
            auth_api.send_customer_registration_otp(
                CustomerRegistrationOtpRequest(mode="new", full_name="Fail Delivery", phone="9876543211", email="fail@example.com"),
                db=db,
                req=DummyRequest("10.0.0.16"),
            )
        assert exc_err.value.status_code == 502
        assert db.query(Customer).count() == 0


def test_concurrent_duplicate_registration_creates_single_account(isolated_db):
    engine, _ = isolated_db

    def _register_once(i: int):
        with Session(engine) as db:
            return auth_api.send_customer_registration_otp(
                CustomerRegistrationOtpRequest(
                    full_name="Concurrent User",
                    phone="+91 98111 22233",
                    email="concurrent@example.com",
                ),
                db=db,
                req=DummyRequest(f"10.0.1.{i}"),
            )

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(_register_once, range(4)))

    assert len({r.customer_id for r in results}) == 1
    with Session(engine) as db:
        assert db.query(Customer).count() == 1


def test_otp_expiry_resend_restriction_invalidation_and_attempt_lock(isolated_db):
    engine, sent_emails = isolated_db
    with Session(engine) as db:
        resp = auth_api.send_customer_registration_otp(
            CustomerRegistrationOtpRequest(full_name="OTP Security", phone="9876500001", email="otpsec@example.com"),
            db=db,
            req=DummyRequest("10.0.0.5"),
        )
        first_code = sent_emails[0]["code"]

        # Resend before expiry must be blocked
        with pytest.raises(HTTPException) as exc_early:
            auth_api.resend_customer_registration_otp(db=db, credentials=_creds(resp.access_token))
        assert exc_early.value.status_code == 429

        # Expire the OTP on server
        cust = db.get(Customer, resp.customer_id)
        cust.otp_expires_at = datetime.now(UTC) - timedelta(seconds=1)
        db.commit()

        # Verification of expired OTP must fail
        with pytest.raises(HTTPException) as exc_exp:
            auth_api.verify_customer_registration_otp(
                CustomerRegistrationVerifyRequest(otp_code=first_code),
                db=db,
                credentials=_creds(resp.access_token),
            )
        assert exc_exp.value.status_code == 400

        # Resend after expiry succeeds and invalidates old OTP
        resend_resp = auth_api.resend_customer_registration_otp(db=db, credentials=_creds(resp.access_token))
        assert resend_resp.ttl_seconds == 240
        second_code = sent_emails[1]["code"]

        # Wrong attempts up to lock limit (5)
        for _ in range(5):
            with pytest.raises(HTTPException) as exc_bad:
                auth_api.verify_customer_registration_otp(
                    CustomerRegistrationVerifyRequest(otp_code="000000" if second_code != "000000" else "111111"),
                    db=db,
                    credentials=_creds(resp.access_token),
                )
            assert exc_bad.value.status_code == 400

        with pytest.raises(HTTPException) as exc_locked:
            auth_api.verify_customer_registration_otp(
                CustomerRegistrationVerifyRequest(otp_code=second_code),
                db=db,
                credentials=_creds(resp.access_token),
            )
        assert exc_locked.value.status_code == 429


def test_booking_otp_ttl_unchanged():
    assert booking_otp.TTL_SECONDS == 300


def test_pending_registration_token_cannot_bypass_otp_or_open_voice_ws(isolated_db, monkeypatch):
    """Pending registration_otp tokens must be rejected by protected customer APIs, refresh, and Voice WebSocket."""
    from fastapi.testclient import TestClient
    from app.api.v1 import voice_ws
    from app.main import app
    from app.db.session import get_db

    engine, _ = isolated_db

    def _override_db():
        with Session(engine) as s:
            yield s

    app.dependency_overrides[get_db] = _override_db
    monkeypatch.setattr(voice_ws, "get_db_session", lambda: Session(engine))
    try:
        with Session(engine) as db:
            resp = auth_api.send_customer_registration_otp(
                CustomerRegistrationOtpRequest(full_name="Guard Test", phone="9876543219", email="guard@example.com"),
                db=db,
                req=DummyRequest("10.0.0.9"),
            )
        token = resp.access_token
        client = TestClient(app)

        # 1. Protected profile & requirements endpoints must reject unverified registration token
        r_prof = client.get("/api/v1/customer/profile", headers={"Authorization": f"Bearer {token}"})
        assert r_prof.status_code in (401, 403)
        r_put = client.put(
            "/api/v1/customer/requirements",
            json={"preferred_location": "OMR"},
            headers={"Authorization": f"Bearer {token}"},
        )
        assert r_put.status_code in (401, 403)

        # 2. Refresh endpoint cannot mint a verified token from registration_otp token
        r_ref = client.post("/api/v1/auth/refresh", json={"refresh_token": token})
        assert r_ref.status_code in (401, 403, 422)

        # 3. Voice WebSocket must reject pending registration_otp token with 1008
        with client.websocket_connect("/api/v1/ws/voice/reg_bypass_ws") as ws:
            ws.send_json({"type": "auth", "token": token})
            closed = ws.receive()
            assert closed.get("code") == 1008

        # 4. Legacy /auth/customer-session must ALSO be rejected by protected APIs, refresh, and Voice WebSocket
        legacy_resp = client.post(
            "/api/v1/auth/customer-session",
            json={
                "onboarding_mode": "new",
                "full_name": "Legacy Guest",
                "phone": "9876543299",
                "email": "legacy.guest@example.com",
            },
        )
        assert legacy_resp.status_code == 200
        legacy_data = legacy_resp.json()
        assert legacy_data["is_verified"] is False
        legacy_tok = legacy_data["access_token"]

        assert client.get("/api/v1/customer/profile", headers={"Authorization": f"Bearer {legacy_tok}"}).status_code in (401, 403)
        assert client.put(
            "/api/v1/customer/requirements",
            json={"preferred_location": "OMR"},
            headers={"Authorization": f"Bearer {legacy_tok}"},
        ).status_code in (401, 403)
        assert client.post("/api/v1/auth/refresh", json={"refresh_token": legacy_tok}).status_code in (401, 403, 422)
        with client.websocket_connect("/api/v1/ws/voice/legacy_bypass_ws") as ws:
            ws.send_json({"type": "auth", "token": legacy_tok})
            closed_legacy = ws.receive()
            assert closed_legacy.get("code") == 1008
    finally:
        app.dependency_overrides.pop(get_db, None)


def test_prepared_uniqueness_migration_enforces_db_uniqueness_on_isolated_db(tmp_path):
    """Verify prepare_customer_uniqueness_migration.py enforces DB-level uniqueness on an isolated synthetic DB."""
    import sqlite3
    import subprocess
    import sys

    db_file = tmp_path / "synthetic_mig.sqlite3"
    engine = create_engine(f"sqlite:///{db_file.as_posix()}")
    Base.metadata.create_all(engine)
    engine.dispose()

    from pathlib import Path
    script = str(Path(__file__).resolve().parents[1] / "scripts" / "prepare_customer_uniqueness_migration.py")
    res = subprocess.run(
        [sys.executable, script, "--db", str(db_file), "--apply"],
        capture_output=True,
        text=True,
        check=True,
    )
    assert "APPLIED unique normalized-email customer index successfully." in res.stdout

    conn = sqlite3.connect(str(db_file))
    conn.execute(
        "INSERT INTO customers (id, full_name, email, phone, is_verified, created_at, updated_at) VALUES ('11111111111111111111111111111111', 'A', 'Dup@Example.com', '+919876543210', 1, datetime('now'), datetime('now'))"
    )
    conn.commit()
    # Second independent DB connection simulates a separate backend worker
    conn2 = sqlite3.connect(str(db_file))
    # Duplicate normalized email MUST be rejected by DB constraint
    with pytest.raises(sqlite3.IntegrityError):
        conn2.execute(
            "INSERT INTO customers (id, full_name, email, phone, is_verified, created_at, updated_at) VALUES ('22222222222222222222222222222222', 'B', '  dup@example.com ', '+919000000001', 0, datetime('now'), datetime('now'))"
        )
    # Same phone with different email MUST be allowed (no global phone uniqueness)
    conn2.execute(
        "INSERT INTO customers (id, full_name, email, phone, is_verified, created_at, updated_at) VALUES ('33333333333333333333333333333333', 'C', 'other@example.com', '+919876543210', 0, datetime('now'), datetime('now'))"
    )
    conn2.commit()
    conn2.close()
    conn.close()
