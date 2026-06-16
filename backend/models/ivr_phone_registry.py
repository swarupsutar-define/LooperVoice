from datetime import datetime

from sqlalchemy import DateTime, Index, Integer, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.mutable import MutableDict
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.sql import func

from database import Base


class IvrPhoneRegistry(Base):
    __tablename__ = "ivr_phone_registry"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    phone_number: Mapped[str] = mapped_column(String(32), nullable=False)
    registered_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.now()
    )
    info: Mapped[dict] = mapped_column(
        MutableDict.as_mutable(JSONB), nullable=False, default=dict
    )

    __table_args__ = (
        Index("ix_ivr_phone_registry_phone", "phone_number"),
    )

    # Properties so Pydantic from_attributes=True can serialize the flat RegistryItem schema
    @property
    def friendly_number(self) -> str | None:
        return (self.info or {}).get("friendly_number")

    @property
    def twilio_sid(self) -> str | None:
        return (self.info or {}).get("twilio_sid")

    @property
    def club_name(self) -> str:
        return (self.info or {}).get("club_name", "")

    @property
    def env_name(self) -> str:
        return (self.info or {}).get("env_name", "")

    @property
    def dc_base_url(self) -> str:
        return (self.info or {}).get("dc_base_url", "")

    @property
    def club_id(self) -> int:
        return (self.info or {}).get("club_id", 0)

    @property
    def course_id(self) -> int | None:
        return (self.info or {}).get("course_id")

    @property
    def status(self) -> str:
        return (self.info or {}).get("status", "active")

    @property
    def notes(self) -> str | None:
        return (self.info or {}).get("notes")
