from datetime import datetime
import uuid

from sqlalchemy import DateTime, Float, ForeignKey, Index, Integer, String, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.sql import func

from database import Base


class CallLog(Base):
    __tablename__ = "call_log"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    call_sid: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    club_id: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    course_id: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    caller_number: Mapped[str] = mapped_column(String(32), nullable=False, default="")
    called_number: Mapped[str] = mapped_column(String(32), nullable=False, default="")
    call_status: Mapped[str] = mapped_column(String(32), nullable=False, default="initiated")
    started_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    duration_secs: Mapped[int | None] = mapped_column(Integer, nullable=True)
    prompt_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    completion_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    total_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    estimated_cost_usd: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    stt_audio_secs: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    stt_cost_usd: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    tts_provider: Mapped[str] = mapped_column(String(32), nullable=False, default="")
    tts_model: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    tts_characters: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    tts_cost_usd: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    stt_provider: Mapped[str] = mapped_column(String(32), nullable=False, default="")
    stt_cost_usd: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    twilio_cost_usd: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    total_cost_usd: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    recording_path: Mapped[str | None] = mapped_column(String(512), nullable=True)
    ivr_number_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("ivr_numbers.id"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.now()
    )

    ivr_number: Mapped["IvrNumber"] = relationship("IvrNumber", back_populates="call_logs")
    turns: Mapped[list["CallTranscriptTurn"]] = relationship(
        back_populates="call_log",
        cascade="all, delete-orphan",
        order_by="CallTranscriptTurn.turn_index",
    )

    __table_args__ = (
        Index("ix_call_log_call_sid", "call_sid", unique=True),
        Index("ix_call_log_course_id", "course_id"),
        Index("ix_call_log_started_at", "started_at"),
    )


class CallTranscriptTurn(Base):
    __tablename__ = "call_transcript_turn"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    call_log_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("call_log.id", ondelete="CASCADE"), nullable=False
    )
    call_sid: Mapped[str] = mapped_column(String(64), nullable=False)
    role: Mapped[str] = mapped_column(String(16), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    turn_index: Mapped[int] = mapped_column(Integer, nullable=False)
    timestamp: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    call_log: Mapped["CallLog"] = relationship(back_populates="turns")

    __table_args__ = (
        Index("ix_call_transcript_turn_call_sid", "call_sid"),
        Index(
            "ix_call_transcript_turn_call_log_id_turn_index",
            "call_log_id",
            "turn_index",
        ),
    )
