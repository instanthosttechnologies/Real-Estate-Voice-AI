"""Tenant-owned visit requests and independent staff-confirmed reservations."""
import uuid
from datetime import date, datetime, time, timezone
from sqlalchemy import CheckConstraint, Date, DateTime, ForeignKey, Index, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.db.base import Base, utc_now
from app.db.types import GUID


class CompanyVisitRequest(Base):
    __tablename__ = 'company_visit_requests'
    __table_args__ = (
        UniqueConstraint('company_id', 'requester_user_id', 'client_request_id', name='uq_company_visit_idempotency'),
        CheckConstraint("status IN ('requested', 'cancelled')", name='ck_company_visit_status'),
        Index('ix_company_visit_scope', 'company_id', 'created_at'),
    )
    id: Mapped[uuid.UUID] = mapped_column(GUID(), primary_key=True, default=uuid.uuid4)
    company_id: Mapped[uuid.UUID] = mapped_column(GUID(), ForeignKey('companies.id', ondelete='RESTRICT'), nullable=False)
    requester_user_id: Mapped[uuid.UUID] = mapped_column(GUID(), ForeignKey('users.id', ondelete='RESTRICT'), nullable=False)
    customer_id: Mapped[uuid.UUID] = mapped_column(GUID(), ForeignKey('customers.id', ondelete='RESTRICT'), nullable=False)
    client_request_id: Mapped[uuid.UUID] = mapped_column(GUID(), nullable=False)
    # Provenance snapshots; do not prevent legitimate archival of catalogue data.
    dataset_id: Mapped[uuid.UUID] = mapped_column(GUID(), nullable=False)
    record_id: Mapped[uuid.UUID] = mapped_column(GUID(), nullable=False)
    property_identifier: Mapped[str] = mapped_column(String(255), nullable=False)
    preferred_date: Mapped[date] = mapped_column(Date, nullable=False)
    status: Mapped[str] = mapped_column(String(20), default='requested', nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    reservation: Mapped["CompanyVisitReservation | None"] = relationship(uselist=False, lazy='selectin', primaryjoin='CompanyVisitRequest.id == CompanyVisitReservation.request_id')

    @property
    def booking_confirmed(self):
        return self.status == 'requested' and self.reservation is not None and self.reservation.company_id == self.company_id and self.reservation.active_minute is not None

    @property
    def scheduled_start(self):
        if not self.booking_confirmed:
            return None
        slot = self.reservation
        return datetime.combine(slot.slot_date, time(slot.slot_minute // 60, slot.slot_minute % 60), timezone.utc)

    @property
    def reservation_revision(self):
        return self.reservation.revision if self.booking_confirmed else None

    @property
    def display_status(self):
        return 'confirmed' if self.booking_confirmed else self.status


class CompanyVisitReservation(Base):
    """One 30-minute slot per company; cancelled reservations retain their history."""
    __tablename__ = 'company_visit_reservations'
    __table_args__ = (
        UniqueConstraint('company_id', 'slot_date', 'active_minute', name='uq_company_visit_active_slot'),
        CheckConstraint('slot_minute >= 0 AND slot_minute < 1440 AND slot_minute % 30 = 0', name='ck_company_visit_slot_minute'),
        CheckConstraint('(active_minute IS NOT NULL AND active_minute = slot_minute AND released_at IS NULL) OR (active_minute IS NULL AND released_at IS NOT NULL)', name='ck_company_visit_slot_release'),
    )
    request_id: Mapped[uuid.UUID] = mapped_column(GUID(), ForeignKey('company_visit_requests.id', ondelete='RESTRICT'), primary_key=True)
    company_id: Mapped[uuid.UUID] = mapped_column(GUID(), ForeignKey('companies.id', ondelete='RESTRICT'), nullable=False)
    confirmed_by: Mapped[uuid.UUID] = mapped_column(GUID(), ForeignKey('users.id', ondelete='RESTRICT'), nullable=False)
    slot_date: Mapped[date] = mapped_column(Date, nullable=False)
    slot_minute: Mapped[int] = mapped_column(Integer, nullable=False)
    active_minute: Mapped[int | None] = mapped_column(Integer, nullable=True)
    confirmed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    released_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revision: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
