import uuid
from datetime import date, datetime
from typing import Optional
from sqlalchemy import Date, DateTime, ForeignKey, Index, String, Text, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.db.base import Base, TimestampMixin, utc_now
from app.db.types import GUID


class Appointment(Base, TimestampMixin):
    """
    Dedicated Appointment and Site Visit booking entity for Real Estate AI.
    Stores comprehensive appointment metadata directly mapped to customer conversation,
    project, date, and time slot with strict double-booking prevention.
    """
    __tablename__ = "appointments"
    __table_args__ = (
        Index(
            "uq_active_appointment_slot",
            "project_id",
            "visit_date",
            "visit_time",
            unique=True,
            sqlite_where=text("booking_status IN ('confirmed', 'rescheduled')"),
            postgresql_where=text("booking_status IN ('confirmed', 'rescheduled')"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(GUID(), primary_key=True, default=uuid.uuid4)
    visiting_id: Mapped[Optional[str]] = mapped_column(String(40), unique=True, index=True, nullable=True)
    idempotency_key: Mapped[Optional[str]] = mapped_column(String(80), unique=True, index=True, nullable=True)
    customer_id: Mapped[Optional[uuid.UUID]] = mapped_column(GUID(), nullable=True, index=True)
    customer_name: Mapped[str] = mapped_column(String(255), nullable=False)
    contact_number: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)

    project_id: Mapped[str] = mapped_column(String(100), index=True, nullable=False)
    property_name: Mapped[str] = mapped_column(String(255), index=True, nullable=False)
    property_address: Mapped[Optional[str]] = mapped_column(Text(), nullable=True)
    city: Mapped[str] = mapped_column(String(100), index=True, nullable=False)

    visit_date: Mapped[date] = mapped_column(Date(), index=True, nullable=False)
    visit_time: Mapped[str] = mapped_column(String(50), nullable=False)  # e.g., "10:00 AM - 11:00 AM" or "Morning (10:00 AM)"
    timezone: Mapped[str] = mapped_column(String(50), default="Asia/Kolkata", nullable=False)

    appointment_type: Mapped[str] = mapped_column(
        String(50), default="In-Person Site Visit", nullable=False
    )  # 'In-Person Site Visit', 'Video Consultation'
    booking_status: Mapped[str] = mapped_column(
        String(50), default="confirmed", index=True, nullable=False
    )  # 'confirmed', 'rescheduled', 'cancelled'

    conversation_id: Mapped[Optional[str]] = mapped_column(String(100), nullable=True, index=True)
    booking_source: Mapped[str] = mapped_column(String(50), default="AI Voice", nullable=False)
    customer_notes: Mapped[Optional[str]] = mapped_column(Text(), nullable=True)
    assigned_agent: Mapped[Optional[str]] = mapped_column(String(255), default="Senior Property Advisor", nullable=True)


class AppointmentReminder(Base, TimestampMixin):
    """
    Scheduled admin reminder for an upcoming property visit (24h and 1h prior).
    Tracks delivery status ('scheduled', 'delivered', 'failed', 'cancelled') and prevents duplicates.
    """
    __tablename__ = "appointment_reminders"
    __table_args__ = (
        UniqueConstraint("appointment_id", "reminder_type", name="uq_appointment_reminder_type"),
    )

    id: Mapped[uuid.UUID] = mapped_column(GUID(), primary_key=True, default=uuid.uuid4)
    appointment_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("appointments.id", ondelete="CASCADE"), nullable=False, index=True
    )
    visiting_id: Mapped[str] = mapped_column(String(40), index=True, nullable=False)
    reminder_type: Mapped[str] = mapped_column(String(16), nullable=False)  # '24h' or '1h'
    scheduled_for: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True, nullable=False)
    delivery_status: Mapped[str] = mapped_column(
        String(32), default="scheduled", index=True, nullable=False
    )  # 'scheduled', 'delivered', 'failed', 'cancelled'
    delivered_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    failure_reason: Mapped[Optional[str]] = mapped_column(Text(), nullable=True)
    message: Mapped[str] = mapped_column(Text(), nullable=False)
