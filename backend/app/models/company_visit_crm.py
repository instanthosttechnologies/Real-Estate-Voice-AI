"""Tenant-owned staff follow-up state, separate from appointment lifecycle."""
import uuid
from datetime import datetime
from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column
from app.db.base import Base, utc_now
from app.db.types import GUID


class CompanyVisitCRM(Base):
    __tablename__ = 'company_visit_crm'
    __table_args__ = (
        CheckConstraint("stage IN ('reviewed','follow_up','closed')", name='ck_company_visit_crm_stage'),
        CheckConstraint('revision >= 1', name='ck_company_visit_crm_revision'),
    )
    request_id: Mapped[uuid.UUID] = mapped_column(GUID(), ForeignKey('company_visit_requests.id', ondelete='RESTRICT'), primary_key=True)
    company_id: Mapped[uuid.UUID] = mapped_column(GUID(), ForeignKey('companies.id', ondelete='RESTRICT'), nullable=False)
    stage: Mapped[str] = mapped_column(String(20), nullable=False)
    revision: Mapped[int] = mapped_column(Integer, nullable=False)
    updated_by: Mapped[uuid.UUID] = mapped_column(GUID(), ForeignKey('users.id', ondelete='RESTRICT'), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
