import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from database import Base


class Course(Base):
    __tablename__ = "courses"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    club_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("clubs.id", ondelete="CASCADE"), nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    address: Mapped[str | None] = mapped_column(String(500))
    city: Mapped[str | None] = mapped_column(String(100))
    state: Mapped[str | None] = mapped_column(String(2))
    zip_code: Mapped[str | None] = mapped_column(String(10))
    area_code: Mapped[str | None] = mapped_column(String(3))
    timezone: Mapped[str] = mapped_column(String(50), default="America/New_York")
    ivr_enabled: Mapped[bool] = mapped_column(Boolean, default=False)

    # POS credentials — stored per course so each course hits its own POS instance
    pos_base_url: Mapped[str | None] = mapped_column(String(255))
    pos_api_key: Mapped[str | None] = mapped_column(String(255))
    pos_username: Mapped[str | None] = mapped_column(String(100))
    pos_password: Mapped[str | None] = mapped_column(String(255))
    pos_course_id: Mapped[int | None] = mapped_column(Integer)
    pos_club_id: Mapped[int | None] = mapped_column(Integer)
    pos_web_api_url: Mapped[str | None] = mapped_column(String(255))

    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now())

    club: Mapped["Club"] = relationship("Club", back_populates="courses")
