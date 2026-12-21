import re
import uuid
from datetime import datetime
from decimal import Decimal
from typing import Literal, Optional

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)

# ============================================================
# COMMON PHONE NORMALIZATION
# ============================================================


def normalize_customer_phone(value: str) -> str:
    """
    Normalize customer phone numbers.

    Example:
        +91-98765-43210 -> +919876543210

    This preserves the existing application's
    phone normalization behavior.
    """

    raw = value.strip()
    # Collapse accidental repeated calling code prefixes like "+91+91 9876543210"
    raw = re.sub(r"^(\+\d{1,4})\s*\1(?=\s*\d)", r"\1", raw)
    if raw.startswith("00"):
        raw = "+" + raw[2:]
    clean = re.sub(r"[^\d+]", "", raw)
    if clean.count("+") > 1 or ("+" in clean and not clean.startswith("+")):
        clean = ("+" if clean.startswith("+") else "") + clean.replace("+", "")
    digits = re.sub(r"\D", "", clean)

    if len(digits) < 7:
        raise ValueError("Phone number must contain at least 7 digits.")
    if len(digits) > 15:
        raise ValueError("Phone number must not exceed 15 digits.")

    return clean


# ============================================================
# CUSTOMER ONBOARDING
# ============================================================


class CustomerOnboardRequest(BaseModel):
    onboarding_mode: Literal["new", "existing"] = Field(
        default="new",
        description="Onboarding option: 'new' (name+phone+email) or 'existing' (email-only)",
    )

    full_name: Optional[str] = Field(
        default=None,
        max_length=255,
        description="Customer's full name (required for new customer onboarding)",
    )

    phone: Optional[str] = Field(
        default=None,
        max_length=50,
        description="Customer's contact phone number (required for new customer onboarding)",
    )

    email: str = Field(
        ...,
        min_length=5,
        max_length=255,
        description="Customer's email address",
    )

    submission_id: Optional[str] = Field(
        default=None,
        max_length=128,
        description="Optional client submission identifier to guard against accidental double-clicks",
    )

    @field_validator("full_name")
    @classmethod
    def validate_full_name(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        clean = value.strip()
        if not clean:
            return None
        if len(clean) < 2:
            raise ValueError("Full name must be at least 2 characters.")
        return clean

    @field_validator("email")
    @classmethod
    def validate_email_format(cls, value: str) -> str:
        clean = value.strip().lower()

        if not re.fullmatch(
            r"[^@\s]+@[^@\s]+\.[^@\s]+",
            clean,
        ):
            raise ValueError("Invalid email address format.")

        return clean

    @field_validator("phone")
    @classmethod
    def validate_phone_number(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        clean = value.strip()
        if not clean:
            return None
        return normalize_customer_phone(clean)

    @model_validator(mode="after")
    def validate_mode_requirements(self) -> "CustomerOnboardRequest":
        if self.onboarding_mode == "new":
            if not self.full_name or len(self.full_name.strip()) < 2:
                raise ValueError("Full name must be at least 2 characters.")
            if not self.phone or len(re.sub(r"\D", "", self.phone)) < 7:
                raise ValueError("Phone number must contain at least 7 digits.")
        return self


# ============================================================
# CUSTOMER SESSION RESPONSE
# ============================================================


class CustomerSessionResponse(BaseModel):
    access_token: str

    token_type: str = "bearer"

    expires_in: int = 900

    customer_id: uuid.UUID

    full_name: str

    phone: str

    email: str | None = None

    role: str = "customer"

    is_verified: bool = False

    is_returning_customer: bool = False


class CustomerRegistrationOtpRequest(BaseModel):
    """New Customer (3 mandatory fields) or Existing Customer (email-only) OTP request."""

    mode: Literal["new", "existing"] = Field(default="new")
    full_name: Optional[str] = Field(default=None, max_length=255)
    phone: Optional[str] = Field(default=None, max_length=50)
    email: str = Field(..., min_length=5, max_length=255)

    @field_validator("full_name")
    @classmethod
    def validate_full_name(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        clean = value.strip()
        if not clean:
            return None
        if len(clean) < 2:
            raise ValueError("Full name must be at least 2 characters.")
        return clean

    @field_validator("phone")
    @classmethod
    def validate_phone(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        clean = value.strip()
        if not clean:
            return None
        return normalize_customer_phone(clean)

    @field_validator("email")
    @classmethod
    def validate_email(cls, value: str) -> str:
        clean = value.strip().lower()
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", clean):
            raise ValueError("Invalid email address format.")
        return clean

    @model_validator(mode="after")
    def validate_mode_fields(self) -> "CustomerRegistrationOtpRequest":
        if self.mode == "new":
            if not self.full_name or len(self.full_name.strip()) < 2:
                raise ValueError("Full name must be at least 2 characters.")
            if not self.phone or len(re.sub(r"\D", "", self.phone)) < 7:
                raise ValueError("Phone number must contain at least 7 digits.")
        return self


class CustomerRegistrationOtpResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int = 900
    customer_id: uuid.UUID
    email: str
    is_verified: bool = False
    is_returning_customer: bool = False
    otp_expires_at: datetime
    ttl_seconds: int = 240
    delivery_mode: str
    message: str


class CustomerRegistrationResendResponse(BaseModel):
    otp_expires_at: datetime
    ttl_seconds: int = 240
    delivery_mode: str
    message: str


class CustomerRegistrationVerifyRequest(BaseModel):
    otp_code: str = Field(..., min_length=6, max_length=6)

    @field_validator("otp_code")
    @classmethod
    def validate_otp(cls, value: str) -> str:
        clean = value.strip()
        if not re.fullmatch(r"\d{6}", clean):
            raise ValueError("OTP code must be a six-digit number.")
        return clean


# ============================================================
# OTP DELIVERY CHANNEL
# ============================================================

OTPChannel = Literal["email", "sms"]


# ============================================================
# CUSTOMER OTP REQUEST
# ============================================================


class CustomerOTPRequest(BaseModel):
    """
    Request an OTP using the customer's registered
    Email or SMS destination.

    The actual destination must be read from the
    customer record in the database.

    Default channel is SMS to preserve compatibility
    with existing tests and API callers.
    """

    phone: str = Field(
        ...,
        min_length=7,
        max_length=50,
    )

    channel: OTPChannel = Field(
        default="sms",
        description="OTP delivery channel: email or sms",
    )

    @field_validator("phone")
    @classmethod
    def validate_phone(cls, value: str) -> str:
        return normalize_customer_phone(value)


# ============================================================
# CUSTOMER OTP VERIFICATION
# ============================================================


class CustomerOTPVerifyRequest(BaseModel):
    """
    Verify the OTP for the selected delivery channel.

    The backend must verify the code against the
    active challenge and its recorded channel.

    Default SMS preserves existing test compatibility.
    """

    phone: str = Field(
        ...,
        min_length=7,
        max_length=50,
    )

    otp_code: str = Field(
        ...,
        min_length=4,
        max_length=10,
    )

    channel: OTPChannel = Field(
        default="sms",
        description="Channel used when requesting the OTP",
    )

    @field_validator("phone")
    @classmethod
    def validate_phone(cls, value: str) -> str:
        return normalize_customer_phone(value)

    @field_validator("otp_code")
    @classmethod
    def validate_otp(cls, value: str) -> str:
        clean = value.strip()

        if not clean:
            raise ValueError("OTP code cannot be empty.")

        return clean


# ============================================================
# CUSTOMER PROFILE RESPONSE
# ============================================================


class CustomerProfileResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID

    user_id: uuid.UUID | None = None

    full_name: str

    email: str | None = None

    phone: str

    is_verified: bool = False

    created_at: datetime


# ============================================================
# CUSTOMER LEAD RESPONSE
# ============================================================


class CustomerLeadResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID

    customer_id: uuid.UUID

    project_id: uuid.UUID | None = None

    preferred_config: str | None = None

    budget_min: Decimal | None = None

    budget_max: Decimal | None = None

    preferred_location: str | None = None

    lead_priority: str

    qualification_status: str

    source: str = "voice_ai"

    notes: str | None = None

    created_at: datetime


# ============================================================
# CUSTOMER REQUIREMENT UPDATE
# ============================================================


class CustomerRequirementUpdateRequest(BaseModel):
    preferred_city: str | None = None

    preferred_location: str | None = None

    preferred_configuration: str | None = None

    budget_min: Decimal | None = Field(
        None,
        ge=0,
    )

    budget_max: Decimal | None = Field(
        None,
        ge=0,
    )

    currency: str | None = "INR"

    purchase_timeline: str | None = None

    required_amenities: list[str] | None = None


# ============================================================
# CUSTOMER SITE VISIT RESPONSE
# ============================================================


class CustomerSiteVisitResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID

    project_id: uuid.UUID

    unit_id: uuid.UUID | None = None

    scheduled_start: datetime

    scheduled_end: datetime

    status: str

    notes: str | None = None

    created_at: datetime
