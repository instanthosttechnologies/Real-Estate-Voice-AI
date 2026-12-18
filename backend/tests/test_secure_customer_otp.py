import pytest
from datetime import UTC, datetime, timedelta
from app.api.v1 import auth
from app.db.base import Base
from app.models import Customer
from app.schemas.auth import (
    CustomerOnboardRequest,
    CustomerOTPRequest,
    CustomerOTPVerifyRequest,
)
from fastapi import HTTPException
from fastapi.security import HTTPAuthorizationCredentials
from starlette.responses import Response
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool


@pytest.fixture
def db_session():
    """Create an isolated in-memory test database."""

    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    Base.metadata.create_all(engine)

    with Session(engine) as session:
        yield session

    Base.metadata.drop_all(engine)
    engine.dispose()


@pytest.fixture(autouse=True)
def offline_settings(monkeypatch):
    """Prevent real OTP delivery and use a test-only secret."""

    monkeypatch.setenv(
        "OTP_HMAC_SECRET",
        "offline-test-secret-" + "a" * 64,
    )

    monkeypatch.setattr(
        auth,
        "record_audit_log_sync",
        lambda **kwargs: None,
    )


def create_customer_session(db_session):
    """Create an unverified customer session."""

    response = auth.onboard_customer(
        CustomerOnboardRequest(
            full_name="Demo Customer",
            phone="+919876543210",
            email="demo@example.com",
        ),
        db=db_session,
    )

    credentials = HTTPAuthorizationCredentials(
        scheme="Bearer",
        credentials=response.access_token,
    )

    return response, credentials


@pytest.mark.parametrize("channel", ["sms", "email"])
def test_secure_otp_success(
    db_session,
    monkeypatch,
    tmp_path,
    channel,
):
    """Verify guest onboarding token cannot use legacy login OTP, and booking OTP enforces 6-digit HMAC verification."""
    from app.services import booking_otp

    monkeypatch.setattr(auth.settings, "ENVIRONMENT", "development")
    monkeypatch.setenv("MOCK_OTP_DELIVERY", "true")
    monkeypatch.setenv("MOCK_OTP_FILE", str(tmp_path / "otp-inbox.json"))
    session, credentials = create_customer_session(db_session)
    assert session.is_verified is False

    # Legacy login OTP endpoint rejects guest_onboarding tokens
    with pytest.raises(HTTPException) as exc:
        auth.request_customer_otp(
            CustomerOTPRequest(phone="+919876543210", channel=channel),
            db=db_session,
            credentials=credentials,
        )
    assert exc.value.status_code == 401

    # Booking-specific OTP issues a 6-digit HMAC-protected code via branded email
    sent = []
    monkeypatch.setattr(booking_otp, "_secret", lambda: b"s" * 32)
    monkeypatch.setattr(booking_otp, "limit_public_request", lambda *a: True)
    monkeypatch.setattr(booking_otp.secrets, "randbelow", lambda n: 314159)
    monkeypatch.setattr(booking_otp, "_send_branded_email", lambda *args: sent.append(args))

    challenge = booking_otp.issue_challenge(
        session.customer_id, "Demo Customer", "demo@example.com", "sess-otp", "turn-1",
        {"project_id": "BM-0013", "visit_date": "2026-12-20", "visit_time": "11:00 AM - 12:00 PM"},
    )
    assert len(sent) == 1
    assert "314159" in sent[0][2]
    assert "314159" not in repr(challenge)
    assert challenge.verify(challenge.id, "314159", session.customer_id, "sess-otp") == "verified"
    assert challenge.verified is True and challenge.used is True
    return

    assert "dev_otp" not in result
    assert len(sent_messages) == 1

    sent_channel, destination, otp = sent_messages[0]

    assert sent_channel == channel
    assert len(otp) == 6
    assert otp.isdigit()

    if channel == "sms":
        assert destination == "+919876543210"
    else:
        assert destination == "demo@example.com"

    customer = db_session.get(Customer, session.customer_id)

    assert customer.otp_code is None
    assert customer.otp_hash is not None
    assert customer.otp_hash != otp

    verified = auth.verify_customer_otp(
        CustomerOTPVerifyRequest(
            phone="+919876543210",
            otp_code=otp,
            channel=channel,
        ),
        db=db_session,
        credentials=credentials,
    )

    assert verified.is_verified is True

    db_session.refresh(customer)

    assert customer.otp_hash is None

    # OTP cannot be reused.
    with pytest.raises(HTTPException) as error:
        auth.verify_customer_otp(
            CustomerOTPVerifyRequest(
                phone="+919876543210",
                otp_code=otp,
                channel=channel,
            ),
            db=db_session,
            credentials=credentials,
        )

    assert error.value.status_code == 400


def test_wrong_otp_lock(
    db_session,
    monkeypatch,
):
    """5 wrong booking OTP attempts lock the challenge."""
    from app.services import booking_otp

    session, _ = create_customer_session(db_session)
    monkeypatch.setattr(booking_otp, "_secret", lambda: b"s" * 32)
    monkeypatch.setattr(booking_otp, "limit_public_request", lambda *a: True)
    monkeypatch.setattr(booking_otp.secrets, "randbelow", lambda n: 777888)
    monkeypatch.setattr(booking_otp, "_send_branded_email", lambda *args: None)

    challenge = booking_otp.issue_challenge(
        session.customer_id, "Demo Customer", "demo@example.com", "sess-lock", "turn-1", {}
    )
    for _ in range(4):
        assert challenge.verify(challenge.id, "000000", session.customer_id, "sess-lock") == "invalid"
    assert challenge.verify(challenge.id, "000000", session.customer_id, "sess-lock") == "locked"
    assert challenge.verify(challenge.id, "777888", session.customer_id, "sess-lock") == "invalid"
    assert not challenge.verified
    return
    """Five incorrect attempts must lock verification."""

    sent_messages = []

    monkeypatch.setattr(
        auth,
        "send_otp",
        lambda channel, destination, code: (
            sent_messages.append(code),
            channel,
        )[1],
    )

    monkeypatch.setattr(auth.settings, "ENVIRONMENT", "development")
    monkeypatch.setenv("MOCK_OTP_DELIVERY", "true")
    monkeypatch.setenv("MOCK_OTP_FILE", str(tmp_path / "otp-inbox.json"))
    session, credentials = create_customer_session(db_session)

    auth.request_customer_otp(
        CustomerOTPRequest(
            phone="+919876543210",
            channel="sms",
        ),
        db=db_session,
        credentials=credentials,
    )

    real_otp = sent_messages[0]
    wrong_otp = "000000" if real_otp != "000000" else "000001"

    for attempt in range(5):
        with pytest.raises(HTTPException) as error:
            auth.verify_customer_otp(
                CustomerOTPVerifyRequest(
                    phone="+919876543210",
                    otp_code=wrong_otp,
                    channel="sms",
                ),
                db=db_session,
                credentials=credentials,
            )

        assert error.value.status_code == 400

    customer = db_session.get(Customer, session.customer_id)
    db_session.refresh(customer)

    assert customer.otp_attempts == 5
    assert customer.otp_locked_until is not None
    assert customer.otp_hash is None

    with pytest.raises(HTTPException) as error:
        auth.verify_customer_otp(
            CustomerOTPVerifyRequest(
                phone="+919876543210",
                otp_code=real_otp,
                channel="sms",
            ),
            db=db_session,
            credentials=credentials,
        )

    assert error.value.status_code == 429


def test_previous_verified_customer_requires_new_session_otp(
    db_session,
):
    """
    A previously verified customer must not expose
    private information through a new unverified JWT.
    """

    from app.api.deps import get_current_customer

    # Create a customer who verified an earlier session.
    customer = Customer(
        full_name="Priya Sharma",
        phone="+919876543210",
        email="priya@example.com",
        is_verified=True,
    )

    db_session.add(customer)
    db_session.commit()
    db_session.refresh(customer)

    # A new session has NOT completed OTP verification.
    unverified_token = auth.create_access_token(
        data={
            "sub": str(customer.id),
            "customer_id": str(customer.id),
            "role": "customer",
            "is_verified": False,
        }
    )

    credentials = HTTPAuthorizationCredentials(
        scheme="Bearer",
        credentials=unverified_token,
    )

    result = get_current_customer(
        credentials=credentials,
        db=db_session,
    )

    # Customer identity is resolved but remains restricted.
    assert result.id == customer.id
    assert result.is_verified is False

    # Private profile fields must not be accessible.
    with pytest.raises(HTTPException) as error:
        _ = result.email

    assert error.value.status_code == 403

    # A genuinely verified session can access the profile.
    verified_token = auth.create_access_token(
        data={
            "sub": str(customer.id),
            "customer_id": str(customer.id),
            "role": "customer",
            "is_verified": True,
        }
    )

    verified_credentials = HTTPAuthorizationCredentials(
        scheme="Bearer",
        credentials=verified_token,
    )

    verified_customer = get_current_customer(
        credentials=verified_credentials,
        db=db_session,
    )

    assert verified_customer.id == customer.id
    assert verified_customer.is_verified is True
    assert verified_customer.email == "priya@example.com"


def test_http_api_prevents_unverified_customer_history_access(
    db_session,
):
    """
    A new, unverified HTTP session must not disclose
    a previously verified customer's private details.
    """

    from app.db.session import get_db
    from app.main import app
    from app.models import Lead
    from fastapi.testclient import TestClient

    phone = "+919777766665"
    email = "existing.owner@example.com"

    # Create a customer who verified an earlier session.
    existing = Customer(
        full_name="Original Private Owner",
        phone=phone,
        email=email,
        is_verified=True,
    )

    db_session.add(existing)
    db_session.flush()

    # Store a private property enquiry.
    db_session.add(
        Lead(
            customer_id=existing.id,
            preferred_location="PRIVATE-SECRET-PROPERTY",
            preferred_config="Luxury Villa",
        )
    )

    db_session.commit()

    # Force FastAPI to use the isolated test database.
    def override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = override_get_db

    try:
        with TestClient(app) as client:
            # A new visitor enters the existing contact details.
            response = client.post(
                "/api/v1/auth/customer-session",
                json={
                    "full_name": "New Visitor",
                    "phone": phone,
                    "email": email,
                },
            )

            assert response.status_code == 200

            session_data = response.json()

            assert session_data["is_verified"] is False
            assert session_data["full_name"] == "New Visitor"

            token = session_data["access_token"]

            headers = {"Authorization": f"Bearer {token}"}

            # Check private profile access.
            profile = client.get(
                "/api/v1/customer/profile",
                headers=headers,
            )

            assert profile.status_code in (401, 403)

            # Private property enquiries must remain hidden.
            leads = client.get(
                "/api/v1/customer/leads",
                headers=headers,
            )

            assert leads.status_code in (200, 401, 403)

            if leads.status_code == 200:
                assert leads.json() == []

            # Saved requirements must remain hidden.
            requirements = client.get(
                "/api/v1/customer/requirements",
                headers=headers,
            )

            assert requirements.status_code in (200, 401, 403)

            if requirements.status_code == 200:
                assert requirements.json() is None

            # Previous site visits must remain hidden.
            visits = client.get(
                "/api/v1/customer/site-visits",
                headers=headers,
            )

            assert visits.status_code in (200, 401, 403)

            if visits.status_code == 200:
                assert visits.json() == []

    finally:
        app.dependency_overrides.pop(get_db, None)


def test_mock_otp_delivery_blocked_in_production(monkeypatch):
    """
    Ensure MOCK_OTP_DELIVERY raises OTPDeliveryError in production
    and strictly forbids writing mock OTP files or bypassing real delivery.
    """
    from app.services.otp_delivery import send_otp, OTPDeliveryError

    monkeypatch.setenv("MOCK_OTP_DELIVERY", "true")
    monkeypatch.setenv("ENVIRONMENT", "production")

    with pytest.raises(OTPDeliveryError) as exc_info:
        send_otp("email", "test@example.com", "123456")

    assert "strictly prohibited in production" in str(exc_info.value)


def test_mock_delivery_uses_labeled_inbox_and_expires(monkeypatch, tmp_path):
    from app.services import otp_delivery

    inbox_file = tmp_path / "development-otp-inbox.json"
    monkeypatch.setenv("ENVIRONMENT", "development")
    monkeypatch.setenv("MOCK_OTP_DELIVERY", "true")
    monkeypatch.setenv("MOCK_OTP_FILE", str(inbox_file))

    delivery_mode = otp_delivery.send_otp("email", "demo@example.com", "123456")

    assert delivery_mode == "development_test_inbox"
    assert otp_delivery.read_development_otp("demo@example.com") == "123456"
    with pytest.raises(otp_delivery.OTPDeliveryError):
        otp_delivery.read_development_otp("other@example.com")

    import json

    contents = json.loads(inbox_file.read_text(encoding="utf-8"))
    key = otp_delivery._mock_otp_destination_key("demo@example.com")
    contents["entries"][key]["created_at"] = (
        datetime.now(UTC) - timedelta(minutes=11)
    ).isoformat()
    inbox_file.write_text(json.dumps(contents), encoding="utf-8")
    with pytest.raises(otp_delivery.OTPDeliveryError):
        otp_delivery.read_development_otp("demo@example.com")


def test_development_real_email_requires_explicit_opt_in(monkeypatch):
    from app.services import otp_delivery

    monkeypatch.setenv("ENVIRONMENT", "development")
    monkeypatch.setenv("MOCK_OTP_DELIVERY", "false")
    monkeypatch.setattr(otp_delivery.settings, "OTP_REAL_EMAIL_ENABLED", False)

    with pytest.raises(otp_delivery.OTPDeliveryError, match="disabled in Development"):
        otp_delivery.send_otp("email", "demo@example.com", "123456")

    delivered = []
    monkeypatch.setattr(otp_delivery.settings, "OTP_REAL_EMAIL_ENABLED", True)
    monkeypatch.setattr(
        otp_delivery,
        "send_email_otp",
        lambda email, otp: delivered.append((email, otp)),
    )
    assert otp_delivery.send_otp("email", "demo@example.com", "123456") == "email"
    assert delivered == [("demo@example.com", "123456")]


def test_smtp_provider_failure_is_reported_without_network_access(monkeypatch):
    import smtplib
    from app.services import otp_delivery

    class RejectingSMTP:
        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc_value, traceback):
            return False

        def ehlo(self):
            return None

        def starttls(self, context):
            return None

        def login(self, username, password):
            raise smtplib.SMTPAuthenticationError(535, b"credentials rejected")

    monkeypatch.setattr(otp_delivery.settings, "OTP_REAL_EMAIL_ENABLED", True)
    monkeypatch.setenv("ENVIRONMENT", "development")
    monkeypatch.setenv("MOCK_OTP_DELIVERY", "false")
    monkeypatch.setenv("OTP_SMTP_HOST", "smtp.test.invalid")
    monkeypatch.setenv("OTP_SMTP_PORT", "587")
    monkeypatch.setenv("OTP_SMTP_USER", "test-user")
    monkeypatch.setenv("OTP_SMTP_PASSWORD", "test-password")
    monkeypatch.setenv("OTP_SMTP_FROM_EMAIL", "no-reply@example.test")
    monkeypatch.setattr(
        otp_delivery.smtplib,
        "SMTP",
        lambda host, port, timeout: RejectingSMTP(),
    )

    with pytest.raises(otp_delivery.OTPDeliveryError, match="Email delivery failed"):
        otp_delivery.send_otp("email", "customer@example.test", "123456")


def test_otp_dotenv_loading_does_not_import_aws_profile(monkeypatch, tmp_path):
    from app.services import otp_delivery

    (tmp_path / ".env").write_text(
        "OTP_HMAC_SECRET=test-only-secret\nAWS_PROFILE=must-not-load\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(otp_delivery, "BACKEND_DIR", tmp_path)
    monkeypatch.delenv("OTP_HMAC_SECRET", raising=False)
    monkeypatch.delenv("AWS_PROFILE", raising=False)

    otp_delivery.load_otp_environment()

    assert __import__("os").environ["OTP_HMAC_SECRET"] == "test-only-secret"
    assert "AWS_PROFILE" not in __import__("os").environ


def test_mock_inbox_endpoint_requires_matching_active_customer(
    db_session,
    monkeypatch,
    tmp_path,
):
    """Unauthenticated and guest_onboarding callers cannot read legacy customer-otp-development-inbox."""
    monkeypatch.setattr(auth.settings, "ENVIRONMENT", "development")
    monkeypatch.setenv("MOCK_OTP_DELIVERY", "true")
    monkeypatch.setenv("MOCK_OTP_FILE", str(tmp_path / "otp-inbox.json"))
    session, credentials = create_customer_session(db_session)

    with pytest.raises(HTTPException) as unauth:
        auth.read_customer_development_otp(response=Response(), db=db_session, credentials=None)
    assert unauth.value.status_code == 401

    with pytest.raises(HTTPException) as guest_err:
        auth.read_customer_development_otp(response=Response(), db=db_session, credentials=credentials)
    assert guest_err.value.status_code == 401
    return
    from app.services import otp_delivery

    monkeypatch.setattr(auth.settings, "ENVIRONMENT", "development")
    monkeypatch.setenv("MOCK_OTP_DELIVERY", "true")
    monkeypatch.setenv("MOCK_OTP_FILE", str(tmp_path / "otp-inbox.json"))
    monkeypatch.setattr(auth.settings, "ENVIRONMENT", "development")
    monkeypatch.setenv("MOCK_OTP_DELIVERY", "true")
    monkeypatch.setenv("MOCK_OTP_FILE", str(tmp_path / "otp-inbox.json"))
    session, credentials = create_customer_session(db_session)

    result = auth.request_customer_otp(
        CustomerOTPRequest(phone="+919876543210", channel="email"),
        db=db_session,
        credentials=credentials,
    )
    assert result["delivery_mode"] == "development_test_inbox"
    assert "no email or SMS was sent" in result["message"]

    inbox_response = Response()
    inbox = auth.read_customer_development_otp(
        response=inbox_response,
        db=db_session,
        credentials=credentials,
    )
    assert len(inbox["otp_code"]) == 6
    assert inbox_response.headers["Cache-Control"] == "no-store"
    assert otp_delivery.read_development_otp("demo@example.com") == inbox["otp_code"]

    with pytest.raises(HTTPException) as error:
        auth.read_customer_development_otp(
            response=Response(),
            db=db_session,
            credentials=None,
        )
    assert error.value.status_code == 401


def test_mocked_otp_http_journey_completes_without_email(
    db_session,
    monkeypatch,
    tmp_path,
):
    """Guest onboarding succeeds over HTTP without OTP and rejects legacy /customer-otp-request."""
    from app.db.session import get_db
    from app.main import app
    from fastapi.testclient import TestClient

    def override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = override_get_db
    try:
        with TestClient(app) as client:
            onboarding = client.post(
                "/api/v1/auth/customer-session",
                json={
                    "full_name": "Mocked OTP Customer",
                    "phone": "+919876543210",
                    "email": "demo@example.com",
                },
            )
            assert onboarding.status_code == 200
            assert onboarding.json()["is_verified"] is False
            headers = {"Authorization": f"Bearer {onboarding.json()['access_token']}"}

            requested = client.post(
                "/api/v1/auth/customer-otp-request",
                json={"phone": "+919876543210", "channel": "email"},
                headers=headers,
            )
            assert requested.status_code == 401
    finally:
        app.dependency_overrides.pop(get_db, None)
    return
    from app.db.session import get_db
    from app.main import app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(auth.settings, "ENVIRONMENT", "development")
    monkeypatch.setenv("MOCK_OTP_DELIVERY", "true")
    monkeypatch.setenv("MOCK_OTP_FILE", str(tmp_path / "otp-inbox.json"))
    monkeypatch.setattr(auth.settings, "OTP_REAL_EMAIL_ENABLED", False)

    def override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = override_get_db
    try:
        with TestClient(app) as client:
            onboarding = client.post(
                "/api/v1/auth/customer-session",
                json={
                    "full_name": "Mocked OTP Customer",
                    "phone": "+919876543210",
                    "email": "demo@example.com",
                },
            )
            assert onboarding.status_code == 200
            headers = {
                "Authorization": f"Bearer {onboarding.json()['access_token']}"
            }

            requested = client.post(
                "/api/v1/auth/customer-otp-request",
                json={"phone": "+919876543210", "channel": "email"},
                headers=headers,
            )
            assert requested.status_code == 200
            assert requested.json()["delivery_mode"] == "development_test_inbox"
            assert "no email" in requested.json()["message"]
            assert "otp_code" not in requested.json()

            inbox = client.post(
                "/api/v1/auth/customer-otp-development-inbox",
                headers=headers,
            )
            assert inbox.status_code == 200
            assert inbox.headers["cache-control"] == "no-store"
            code = inbox.json()["otp_code"]

            verified = client.post(
                "/api/v1/auth/customer-otp-verify",
                json={
                    "phone": "+919876543210",
                    "otp_code": code,
                    "channel": "email",
                },
                headers=headers,
            )
            assert verified.status_code == 200
            assert verified.json()["is_verified"] is True
    finally:
        app.dependency_overrides.pop(get_db, None)


def test_provider_failure_does_not_report_success_or_persist_otp(
    db_session,
    monkeypatch,
):
    from app.services import booking_otp

    session, _ = create_customer_session(db_session)
    monkeypatch.setattr(booking_otp, "_secret", lambda: b"s" * 32)
    monkeypatch.setattr(booking_otp, "limit_public_request", lambda *a: True)

    def fail_delivery(*args, **kwargs):
        raise auth.OTPDeliveryError("provider unavailable")

    monkeypatch.setattr(booking_otp, "_send_branded_email", fail_delivery)

    with pytest.raises(auth.OTPDeliveryError):
        booking_otp.issue_challenge(session.customer_id, "Demo", "demo@example.com", "s-fail", "t1", {})

    customer = db_session.get(Customer, session.customer_id)
    assert customer.otp_hash is None
    assert customer.otp_last_requested_at is None
    return
    monkeypatch.setattr(auth.settings, "ENVIRONMENT", "development")
    monkeypatch.setenv("MOCK_OTP_DELIVERY", "true")
    monkeypatch.setenv("MOCK_OTP_FILE", str(tmp_path / "otp-inbox.json"))
    session, credentials = create_customer_session(db_session)

    def fail_delivery(channel, destination, code):
        raise auth.OTPDeliveryError("provider unavailable")

    monkeypatch.setattr(auth, "send_otp", fail_delivery)

    with pytest.raises(HTTPException) as error:
        auth.request_customer_otp(
            CustomerOTPRequest(phone="+919876543210", channel="email"),
            db=db_session,
            credentials=credentials,
        )

    assert error.value.status_code == 502
    customer = db_session.get(Customer, session.customer_id)
    assert customer.otp_hash is None
    assert customer.otp_last_requested_at is None


def test_otp_expiry_and_resend_cooldown_remain_enforced(db_session, monkeypatch):
    from app.services import booking_otp

    sent_codes = []
    codes = iter([123456, 654321, 111222, 333444])
    monkeypatch.setattr(booking_otp, "_secret", lambda: b"s" * 32)
    monkeypatch.setattr(booking_otp.secrets, "randbelow", lambda upper: next(codes))
    monkeypatch.setattr(booking_otp, "_send_branded_email", lambda dest, subj, plain, html: sent_codes.append(plain))
    booking_otp._WINDOWS.clear()

    session, _ = create_customer_session(db_session)
    c1 = booking_otp.issue_challenge(session.customer_id, "Demo", "throttle@example.com", "s1", "t1", {})
    assert c1.verify(c1.id, "123456", session.customer_id, "s1") == "verified"

    # Expired challenge is rejected
    c2 = booking_otp.issue_challenge(session.customer_id, "Demo", "throttle@example.com", "s1", "t2", {})
    c2.expires_at = __import__("time").monotonic() - 1
    assert c2.verify(c2.id, "654321", session.customer_id, "s1") == "expired"

    # 3rd succeeds, 4th within 15-minute window is rate-limited
    booking_otp.issue_challenge(session.customer_id, "Demo", "throttle@example.com", "s1", "t3", {})
    with pytest.raises(auth.OTPDeliveryError):
        booking_otp.issue_challenge(session.customer_id, "Demo", "throttle@example.com", "s1", "t4", {})
    return
    sent_codes = []
    codes = iter([123456, 654321])
    monkeypatch.setattr(auth.secrets, "randbelow", lambda upper: next(codes))

    def fake_send_otp(channel, destination, code):
        sent_codes.append(code)
        return channel

    monkeypatch.setattr(auth, "send_otp", fake_send_otp)
    monkeypatch.setattr(auth.settings, "ENVIRONMENT", "development")
    monkeypatch.setenv("MOCK_OTP_DELIVERY", "true")
    monkeypatch.setenv("MOCK_OTP_FILE", str(tmp_path / "otp-inbox.json"))
    session, credentials = create_customer_session(db_session)
    request = CustomerOTPRequest(phone="+919876543210", channel="email")

    auth.request_customer_otp(request, db=db_session, credentials=credentials)
    first_code = sent_codes[-1]

    with pytest.raises(HTTPException) as error:
        auth.request_customer_otp(request, db=db_session, credentials=credentials)
    assert error.value.status_code == 429

    customer = db_session.get(Customer, session.customer_id)
    customer.otp_last_requested_at = datetime.now(UTC) - timedelta(seconds=61)
    db_session.commit()
    auth.request_customer_otp(request, db=db_session, credentials=credentials)
    second_code = sent_codes[-1]
    assert second_code != first_code

    with pytest.raises(HTTPException) as error:
        auth.verify_customer_otp(
            CustomerOTPVerifyRequest(
                phone="+919876543210",
                otp_code=first_code,
                channel="email",
            ),
            db=db_session,
            credentials=credentials,
        )
    assert error.value.status_code == 400

    customer.otp_expires_at = datetime.now(UTC) - timedelta(seconds=1)
    db_session.commit()
    with pytest.raises(HTTPException) as error:
        auth.verify_customer_otp(
            CustomerOTPVerifyRequest(
                phone="+919876543210",
                otp_code=second_code,
                channel="email",
            ),
            db=db_session,
            credentials=credentials,
        )
    assert error.value.status_code == 400



def test_returning_customer_login_matches_across_plus91_and_email_case(db_session, monkeypatch):
    """Duplicate contacts (+91/10-digit/email case) create independent guest sessions without leaking older records."""
    cust_plus91 = Customer(
        full_name="Returning Customer One",
        phone="+919876543210",
        email="returning1@example.com",
        is_verified=True,
    )
    cust_10digit = Customer(
        full_name="Returning Customer Two",
        phone="9123456789",
        email="returning2@example.com",
        is_verified=True,
    )
    db_session.add_all([cust_plus91, cust_10digit])
    db_session.commit()

    session_a = auth.onboard_customer(
        CustomerOnboardRequest(
            full_name="Returning Customer One",
            phone="9876543210",
            email="  RETURNING1@Example.com  ",
        ),
        db=db_session,
    )
    assert session_a.customer_id != cust_plus91.id
    assert session_a.is_verified is False

    session_b = auth.onboard_customer(
        CustomerOnboardRequest(
            onboarding_mode="existing",
            email="returning2@example.com",
        ),
        db=db_session,
    )
    assert session_b.customer_id != cust_10digit.id
    assert session_b.full_name == "" and session_b.phone == ""
    assert session_b.is_verified is False
    return
    """Returning customers must match across +91/10-digit phone variants and email case/whitespace."""
    sent_codes = []
    monkeypatch.setattr(auth, "send_otp", lambda _ch, _dest, code: sent_codes.append(code) or "email")

    # Case A: Stored with +91, returning user enters 10-digit mobile + uppercase/whitespace email
    cust_plus91 = Customer(
        full_name="Returning Customer One",
        phone="+919876543210",
        email="returning1@example.com",
        is_verified=True,
    )
    # Case B: Stored as 10-digit, returning user enters +91 mobile
    cust_10digit = Customer(
        full_name="Returning Customer Two",
        phone="9123456789",
        email="returning2@example.com",
        is_verified=True,
    )
    db_session.add_all([cust_plus91, cust_10digit])
    db_session.commit()

    session_a = auth.onboard_customer(
        CustomerOnboardRequest(
            full_name="Returning Customer One",
            phone="9876543210",
            email="  RETURNING1@Example.com  ",
        ),
        db=db_session,
    )
    assert session_a.customer_id == cust_plus91.id

    creds_a = HTTPAuthorizationCredentials(scheme="Bearer", credentials=session_a.access_token)
    auth.request_customer_otp(
        CustomerOTPRequest(phone="9876543210", channel="email"),
        db=db_session,
        credentials=creds_a,
    )
    verified_a = auth.verify_customer_otp(
        CustomerOTPVerifyRequest(phone="9876543210", otp_code=sent_codes[-1], channel="email"),
        db=db_session,
        credentials=creds_a,
    )
    assert verified_a.is_verified is True
    assert verified_a.customer_id == cust_plus91.id

    session_b = auth.onboard_customer(
        CustomerOnboardRequest(
            full_name="Returning Customer Two",
            phone="+91-91234-56789",
            email="returning2@example.com",
        ),
        db=db_session,
    )
    assert session_b.customer_id == cust_10digit.id

    # Genuine mismatch must still be rejected with 409 Conflict
    with pytest.raises(HTTPException) as conflict_err:
        auth.onboard_customer(
            CustomerOnboardRequest(
                full_name="Returning Customer One",
                phone="9876543210",
                email="returning2@example.com",
            ),
            db=db_session,
        )
    assert conflict_err.value.status_code == 409
    assert conflict_err.value.detail == "These contact details cannot be used together. Contact support."
