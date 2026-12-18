"""
Secure OTP delivery service for Real Estate Agentic Voice AI.

Supported channels:
    1. Email through SMTP (TLS)
    2. SMS through Twilio Messaging API

Important:
    - Never return OTP values through production or standard public APIs.
    - Mock OTPs are retrievable only through the gated Development test inbox.
    - Never log OTP values or provider credentials.
    - Missing provider configuration causes delivery to fail.
    - OTP generation, expiry, hashing, rate limiting, and
      verification are handled separately.
"""

import base64
import hashlib
import json
import os
import re
import smtplib
import ssl
from email.message import EmailMessage
from datetime import UTC, datetime, timedelta
from pathlib import Path
from threading import Lock
from typing import Literal
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from dotenv import dotenv_values

from app.core.config import settings

OTPChannel = Literal["email", "sms"]

# Load the backend .env file safely.
# Existing process environment values take priority.
BACKEND_DIR = Path(__file__).resolve().parents[2]
_MOCK_OTP_INBOX_LOCK = Lock()
_MOCK_OTP_TTL = timedelta(minutes=10)

_OTP_ENVIRONMENT_KEYS = (
    "ENVIRONMENT",
    "OTP_HMAC_SECRET",
    "OTP_SMTP_HOST",
    "OTP_SMTP_PORT",
    "OTP_SMTP_USER",
    "OTP_SMTP_PASSWORD",
    "OTP_SMTP_FROM_EMAIL",
    "TWILIO_ACCOUNT_SID",
    "TWILIO_AUTH_TOKEN",
    "TWILIO_FROM_NUMBER",
    "MOCK_OTP_DELIVERY",
    "MOCK_OTP_FILE",
)


def load_otp_environment() -> None:
    """Load only OTP-related values, never unrelated credentials or profiles."""
    values = dotenv_values(BACKEND_DIR / ".env")
    for name in _OTP_ENVIRONMENT_KEYS:
        if name not in os.environ and values.get(name) is not None:
            os.environ[name] = values[name]


load_otp_environment()


class OTPDeliveryError(Exception):
    """Raised when an OTP cannot be delivered safely."""


def _mock_otp_inbox_path() -> Path:
    configured_path = os.getenv("MOCK_OTP_FILE", "").strip()
    if configured_path:
        return Path(configured_path)
    return BACKEND_DIR / "storage" / "development_otp_inbox.json"


def _mock_otp_destination_key(destination: str) -> str:
    return hashlib.sha256(destination.strip().casefold().encode("utf-8")).hexdigest()


def _write_mock_otp(destination: str, otp: str) -> None:
    path = _mock_otp_inbox_path()
    now = datetime.now(UTC)
    with _MOCK_OTP_INBOX_LOCK:
        try:
            entries = json.loads(path.read_text(encoding="utf-8")).get("entries", {})
        except FileNotFoundError:
            entries = {}
        except (OSError, json.JSONDecodeError, AttributeError, TypeError) as exc:
            raise OTPDeliveryError(
                "Development OTP test inbox cannot be read."
            ) from exc

        if not isinstance(entries, dict):
            raise OTPDeliveryError("Development OTP test inbox has an invalid format.")

        fresh_entries = {}
        for key, entry in entries.items():
            try:
                created_at = datetime.fromisoformat(entry["created_at"])
            except (AttributeError, KeyError, TypeError, ValueError):
                continue
            if now - _MOCK_OTP_TTL <= created_at.astimezone(UTC) <= now:
                fresh_entries[key] = entry
        entries = fresh_entries
        entries[_mock_otp_destination_key(destination)] = {
            "otp": otp,
            "created_at": now.isoformat(),
        }

        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(
                json.dumps({"entries": entries}),
                encoding="utf-8",
            )
        except OSError as exc:
            raise OTPDeliveryError(
                "Development OTP test inbox is not writable."
            ) from exc


def read_development_otp(destination: str) -> str:
    """Read an unexpired mocked OTP for a verified Development session."""
    path = _mock_otp_inbox_path()
    try:
        with _MOCK_OTP_INBOX_LOCK:
            entries = json.loads(path.read_text(encoding="utf-8")).get("entries", {})
        entry = entries.get(_mock_otp_destination_key(destination))
        created_at = datetime.fromisoformat(entry["created_at"]) if entry else None
        otp = entry.get("otp", "") if entry else ""
    except (OSError, json.JSONDecodeError, AttributeError, KeyError, TypeError, ValueError):
        raise OTPDeliveryError("No current OTP is available in the Development test inbox.")

    now = datetime.now(UTC)
    if (
        created_at is None
        or not (now - _MOCK_OTP_TTL <= created_at.astimezone(UTC) <= now)
        or not re.fullmatch(r"[0-9]{6}", otp)
    ):
        raise OTPDeliveryError("No current OTP is available in the Development test inbox.")
    return otp


def _required_env(name: str) -> str:
    """
    Read a mandatory environment variable without exposing
    its value in an error message.
    """
    value = os.getenv(name, "").strip()

    if not value:
        raise OTPDeliveryError(f"OTP delivery is not configured: {name} is missing.")

    return value


def _validate_otp(otp: str) -> None:
    """
    Accept only a six-digit verification code.
    """
    if not isinstance(otp, str):
        raise ValueError("OTP must be a string.")

    if not re.fullmatch(r"[0-9]{6}", otp):
        raise ValueError("OTP must contain exactly six digits.")


def _validate_email(email: str) -> str:
    """
    Basic email format and header-injection validation.

    The onboarding schema should perform full email
    validation before this service is called.
    """
    if not isinstance(email, str):
        raise OTPDeliveryError("Invalid email destination.")

    email = email.strip()

    if (
        "\r" in email
        or "\n" in email
        or len(email) > 254
        or not re.fullmatch(r"[^@\s<>]+@[^@\s<>]+\.[^@\s<>]+", email)
    ):
        raise OTPDeliveryError("Invalid email destination.")

    return email


def _validate_phone(phone: str) -> str:
    """
    Require E.164 international phone format.

    Example:
        +919876543210
    """
    if not isinstance(phone, str):
        raise OTPDeliveryError("Invalid SMS destination.")

    phone = phone.strip()

    if not re.fullmatch(r"\+[1-9][0-9]{7,14}", phone):
        raise OTPDeliveryError("SMS phone number must use E.164 format.")

    return phone


# ============================================================
# EMAIL OTP DELIVERY
# ============================================================


def send_email_otp(
    email: str,
    otp: str,
) -> None:
    """
    Deliver OTP to the customer's email address.

    Supported secure SMTP configurations:
        Port 465: SSL/TLS
        Port 587: STARTTLS

    Credentials must be provided through environment
    variables and must not be hardcoded.
    """

    destination = _validate_email(email)
    _validate_otp(otp)

    from app.services.branded_email import otp_email_html
    _send_branded_email(destination, "Your Brainmagic AI verification code",
        f"Your verification code is {otp}. Valid for 10 minutes. Do not share this code.",
        otp_email_html(otp, minutes=10))


def _send_branded_email(
    destination: str,
    subject: str,
    plain: str,
    html: str,
    attachments: list[tuple[str, bytes, str, str]] | None = None,
) -> None:
    load_otp_environment()
    destination = _validate_email(destination)
    smtp_host = _required_env("OTP_SMTP_HOST")
    smtp_user = _required_env("OTP_SMTP_USER")
    smtp_password = _required_env("OTP_SMTP_PASSWORD")
    from_email = _validate_email(_required_env("OTP_SMTP_FROM_EMAIL"))
    try:
        smtp_port = int(os.getenv("OTP_SMTP_PORT", "587"))
    except ValueError as exc:
        raise OTPDeliveryError("Invalid SMTP port configuration.") from exc
    if smtp_port not in (465, 587):
        raise OTPDeliveryError("Use SMTP port 465 or 587 with TLS.")
    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = from_email
    message["To"] = destination
    message.set_content(plain)
    message.add_alternative(html, subtype="html")
    from app.services.branded_email import ASSETS
    html_part = message.get_payload()[-1]
    html_part.add_related((ASSETS / "brainmagic-logo.png").read_bytes(), maintype="image", subtype="png", cid="<brainmagic-logo>", disposition="inline")
    html_part.add_related((ASSETS / "property-banner.jpg").read_bytes(), maintype="image", subtype="jpeg", cid="<brainmagic-property-banner>", disposition="inline")
    for fname, data, maintype, subtype in attachments or []:
        message.add_attachment(data, maintype=maintype, subtype=subtype, filename=fname)
    context = ssl.create_default_context()

    try:
        if smtp_port == 465:
            with smtplib.SMTP_SSL(
                smtp_host,
                smtp_port,
                timeout=15,
                context=context,
            ) as server:
                server.login(
                    smtp_user,
                    smtp_password,
                )

                server.send_message(message)

        else:
            with smtplib.SMTP(
                smtp_host,
                smtp_port,
                timeout=15,
            ) as server:
                server.ehlo()
                server.starttls(context=context)
                server.ehlo()

                server.login(
                    smtp_user,
                    smtp_password,
                )

                server.send_message(message)

    except (
        smtplib.SMTPException,
        OSError,
        ssl.SSLError,
    ) as exc:
        raise OTPDeliveryError("Email delivery failed.") from exc


# ============================================================
# SMS OTP DELIVERY
# ============================================================


def send_sms_otp(
    phone: str,
    otp: str,
) -> None:
    """
    Deliver OTP using Twilio Programmable Messaging.

    Required environment variables:
        TWILIO_ACCOUNT_SID
        TWILIO_AUTH_TOKEN
        TWILIO_FROM_NUMBER

    Uses the official Twilio Messages REST endpoint.
    """

    destination = _validate_phone(phone)
    _validate_otp(otp)

    account_sid = _required_env("TWILIO_ACCOUNT_SID")

    auth_token = _required_env("TWILIO_AUTH_TOKEN")

    from_number = _required_env("TWILIO_FROM_NUMBER")

    if not re.fullmatch(
        r"AC[0-9a-fA-F]{32}",
        account_sid,
    ):
        raise OTPDeliveryError("Invalid Twilio Account SID configuration.")

    sms_body = (
        "Your Real Estate AI verification code is "
        f"{otp}. Valid for 10 minutes. "
        "Do not share this code."
    )

    api_url = f"https://api.twilio.com/2010-04-01/Accounts/{account_sid}/Messages.json"

    request_data = urlencode(
        {
            "To": destination,
            "From": from_number,
            "Body": sms_body,
        }
    ).encode("utf-8")

    credentials = (f"{account_sid}:{auth_token}").encode()

    encoded_credentials = base64.b64encode(credentials).decode("ascii")

    request = Request(
        url=api_url,
        data=request_data,
        headers={
            "Authorization": (f"Basic {encoded_credentials}"),
            "Content-Type": ("application/x-www-form-urlencoded"),
            "Accept": "application/json",
        },
        method="POST",
    )

    try:
        with urlopen(
            request,
            timeout=15,
            context=ssl.create_default_context(),
        ) as response:
            status_code = response.status

            if status_code not in (200, 201):
                raise OTPDeliveryError("SMS provider rejected the request.")

    except (HTTPError, URLError, OSError) as exc:
        raise OTPDeliveryError("SMS OTP delivery failed.") from exc


# ============================================================
# UNIFIED OTP DELIVERY
# ============================================================


def send_otp(
    channel: OTPChannel,
    destination: str,
    otp: str,
) -> Literal["development_test_inbox", "email", "sms"]:
    """
    Send an OTP using the chosen delivery channel.

    Example:

        send_otp(
            channel="email",
            destination="customer@example.com",
            otp="123456",
        )

        send_otp(
            channel="sms",
            destination="+919876543210",
            otp="123456",
        )

    Returns:
        The delivery mode after successful mock or provider acceptance.

    Raises:
        OTPDeliveryError on delivery failure.

    This function must never return the OTP value.
    """

    if os.getenv("MOCK_OTP_DELIVERY", "").lower() in ("true", "1", "yes"):
        current_env = os.getenv("ENVIRONMENT", "").strip().lower()
        if current_env == "production":
            raise OTPDeliveryError(
                "Security violation: Mock OTP delivery is strictly prohibited in production environment."
            )
        _validate_otp(otp)
        _write_mock_otp(destination, otp)
        return "development_test_inbox"

    if channel == "email":
        environment = os.getenv("ENVIRONMENT", "development").strip().lower()
        if (
            environment in ("dev", "development", "local")
            and not settings.OTP_REAL_EMAIL_ENABLED
        ):
            raise OTPDeliveryError(
                "Real OTP email delivery is disabled in Development. "
                "Use the Development test inbox or explicitly enable OTP_REAL_EMAIL_ENABLED."
            )
        send_email_otp(
            email=destination,
            otp=otp,
        )
        return "email"

    elif channel == "sms":
        send_sms_otp(
            phone=destination,
            otp=otp,
        )
        return "sms"

    else:
        raise OTPDeliveryError("Unsupported OTP delivery channel.")
