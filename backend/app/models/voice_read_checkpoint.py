"""Encrypted read-only reconnect checkpoints and shared session claims."""
from sqlalchemy import String, Text, BigInteger
from sqlalchemy.orm import Mapped, mapped_column
from app.db.base import Base

class VoiceReadCheckpoint(Base):
    __tablename__='voice_read_checkpoints'
    session_key: Mapped[str]=mapped_column(String(64),primary_key=True)
    scope_key: Mapped[str]=mapped_column(String(64),nullable=False)
    owner: Mapped[str]=mapped_column(String(32),nullable=False)
    state: Mapped[str]=mapped_column(String(8),nullable=False)
    expires_at: Mapped[int]=mapped_column(BigInteger,nullable=False,index=True)
    ciphertext: Mapped[str]=mapped_column(Text,nullable=False)
