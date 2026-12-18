"""Opt-in durable customer-owned catalogue filters, never a transcript or booking state."""
from sqlalchemy import ForeignKey, Integer, BigInteger, Text
from sqlalchemy.orm import Mapped, mapped_column
from app.db.base import Base
from app.db.types import GUID
import uuid

class CompanySearchMemory(Base):
    __tablename__='company_search_memories'
    company_id: Mapped[uuid.UUID]=mapped_column(GUID(),ForeignKey('companies.id',ondelete='CASCADE'),primary_key=True)
    user_id: Mapped[uuid.UUID]=mapped_column(GUID(),ForeignKey('users.id',ondelete='CASCADE'),primary_key=True)
    customer_id: Mapped[uuid.UUID]=mapped_column(GUID(),ForeignKey('customers.id',ondelete='CASCADE'),primary_key=True)
    dataset_id: Mapped[uuid.UUID]=mapped_column(GUID(),ForeignKey('dynamic_datasets.id',ondelete='CASCADE'),nullable=False)
    dataset_version: Mapped[int]=mapped_column(Integer,nullable=False)
    expires_at: Mapped[int]=mapped_column(BigInteger,nullable=False,index=True)
    ciphertext: Mapped[str]=mapped_column(Text,nullable=False)
