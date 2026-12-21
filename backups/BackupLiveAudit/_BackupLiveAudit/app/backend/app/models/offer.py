import uuid
from datetime import date, datetime
from typing import Optional
from sqlalchemy import Boolean, Date, DateTime, Numeric, String, Text
from sqlalchemy.orm import Mapped, mapped_column
from app.db.base import Base, TimestampMixin
from app.db.types import GUID


class PropertyOffer(Base, TimestampMixin):
    """
    Property-specific promotional offer model for Real Estate AI.
    Strictly verified, administrator-managed records.
    Never fabricated or advertised without explicit verification.
    """
    __tablename__ = "property_offers"

    id: Mapped[uuid.UUID] = mapped_column(GUID(), primary_key=True, default=uuid.uuid4)
    project_id: Mapped[str] = mapped_column(String(100), index=True, nullable=False)
    property_name: Mapped[str] = mapped_column(String(255), index=True, nullable=False)
    
    offer_title: Mapped[str] = mapped_column(String(255), nullable=False)
    discount_type: Mapped[str] = mapped_column(String(50), default="percentage", nullable=False)  # 'percentage', 'fixed_amount', 'complimentary_benefit', 'waiver'
    discount_value: Mapped[Optional[float]] = mapped_column(Numeric(12, 2), nullable=True)  # e.g., 3.00 for 3% or 100000 for ₹1,00,000
    price_applicability: Mapped[str] = mapped_column(String(100), default="Base Selling Price (BSP)", nullable=False)  # 'Base Selling Price', 'Agreement Value', 'Total Unit Cost'
    
    complimentary_benefit: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)  # e.g., 'Complimentary Covered Car Parking', '1 Year Waived Maintenance Charges'
    
    valid_from: Mapped[date] = mapped_column(Date(), nullable=False)
    valid_until: Mapped[date] = mapped_column(Date(), nullable=False)
    
    eligibility_conditions: Mapped[str] = mapped_column(Text(), nullable=False)  # e.g., 'Applicable on bookings made before validity date; requires 10% token payment within 15 days.'
    official_source: Mapped[str] = mapped_column(String(255), nullable=False)  # e.g., 'Developer Official Circular / Sales Letter dated 2026-11-20'
    last_verified_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    verified_by_user: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    
    is_active: Mapped[bool] = mapped_column(Boolean(), default=True, index=True, nullable=False)
