"""Payload-free daily counts; no customer or conversation identifiers."""
import uuid
from sqlalchemy import ForeignKey, Integer, BigInteger, String
from sqlalchemy.orm import Mapped, mapped_column
from app.db.base import Base
from app.db.types import GUID

class CompanyAIMetric(Base):
    __tablename__='company_ai_daily_metrics'
    company_id: Mapped[uuid.UUID]=mapped_column(GUID(),ForeignKey('companies.id',ondelete='CASCADE'),primary_key=True)
    utc_day: Mapped[int]=mapped_column(Integer,primary_key=True,index=True)
    channel: Mapped[str]=mapped_column(String(8),primary_key=True)
    outcome: Mapped[str]=mapped_column(String(16),primary_key=True)
    count: Mapped[int]=mapped_column(BigInteger,nullable=False)
    total_ms: Mapped[int]=mapped_column(BigInteger,nullable=False)
    max_ms: Mapped[int]=mapped_column(BigInteger,nullable=False)
