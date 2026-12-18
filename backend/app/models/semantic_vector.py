"""Private, version-bound dense vector storage. Never expose vector values to clients."""
import uuid
from sqlalchemy import ForeignKey, Integer, String, Index
from sqlalchemy.orm import Mapped, mapped_column
from app.db.base import Base
from app.db.types import GUID, JSONCompat

class CompanySemanticVector(Base):
    __tablename__='company_semantic_vectors'
    __table_args__=(Index('ix_company_semantic_vector_scope','company_id','dataset_id','dataset_version','model_revision'),)
    record_id: Mapped[uuid.UUID]=mapped_column(GUID(),ForeignKey('dynamic_dataset_records.id',ondelete='CASCADE'),primary_key=True)
    dataset_id: Mapped[uuid.UUID]=mapped_column(GUID(),ForeignKey('dynamic_datasets.id',ondelete='CASCADE'),nullable=False)
    company_id: Mapped[uuid.UUID]=mapped_column(GUID(),ForeignKey('companies.id',ondelete='CASCADE'),nullable=False)
    dataset_version: Mapped[int]=mapped_column(Integer,nullable=False)
    model_revision: Mapped[str]=mapped_column(String(64),nullable=False)
    source_digest: Mapped[str]=mapped_column(String(64),nullable=False)
    embedding: Mapped[list]=mapped_column(JSONCompat(),nullable=False)
