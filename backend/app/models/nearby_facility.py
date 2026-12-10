from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import Boolean, DateTime, Float, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class PropertyNearbyFacility(Base):
    """Normalized nearby public facility reference linked to a property project."""

    __tablename__ = "property_nearby_facilities"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    project_id: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    facility_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    facility_name: Mapped[str] = mapped_column(String(255), nullable=False)
    facility_type: Mapped[str] = mapped_column(String(128), index=True, nullable=False)
    facility_address: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    facility_lat: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    facility_lon: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    property_lat: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    property_lon: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    ref_lat: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    ref_lon: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    distance_km: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    distance_method: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    source: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    source_url: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)
    verification_date: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    verification_status: Mapped[str] = mapped_column(
        String(128), nullable=False, default="Illustrative (Unverified)"
    )
    is_illustrative: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )
