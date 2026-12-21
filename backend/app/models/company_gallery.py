"""Explicitly published, version-bound company catalogue images."""
import uuid
from datetime import datetime
from sqlalchemy import CheckConstraint, DateTime, ForeignKey, LargeBinary, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column
from app.db.base import Base, utc_now
from app.db.types import GUID


class CompanyGalleryImage(Base):
    __tablename__ = 'company_gallery_images'
    __table_args__ = (
        UniqueConstraint('company_id','dataset_id','record_id','sha256',name='uq_company_gallery_content'),
        CheckConstraint("category IN ('exterior','interior','floor_plan','amenity','other')",name='ck_company_gallery_category'),
    )
    id: Mapped[uuid.UUID] = mapped_column(GUID(), primary_key=True, default=uuid.uuid4)
    company_id: Mapped[uuid.UUID] = mapped_column(GUID(), ForeignKey('companies.id',ondelete='RESTRICT'),nullable=False)
    dataset_id: Mapped[uuid.UUID] = mapped_column(GUID(), ForeignKey('dynamic_datasets.id',ondelete='RESTRICT'),nullable=False)
    record_id: Mapped[uuid.UUID] = mapped_column(GUID(), ForeignKey('dynamic_dataset_records.id',ondelete='RESTRICT'),nullable=False)
    property_identifier: Mapped[str] = mapped_column(String(255),nullable=False)
    category: Mapped[str] = mapped_column(String(20),nullable=False)
    sha256: Mapped[str] = mapped_column(String(64),nullable=False)
    content: Mapped[bytes] = mapped_column(LargeBinary(),nullable=False,deferred=True)
    published_by: Mapped[uuid.UUID] = mapped_column(GUID(),ForeignKey('users.id',ondelete='RESTRICT'),nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),default=utc_now,nullable=False)
    withdrawn_at: Mapped[datetime|None] = mapped_column(DateTime(timezone=True),nullable=True)
