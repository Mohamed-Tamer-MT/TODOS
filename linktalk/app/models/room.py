"""Chat room and membership models."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import ForeignKey, Index, String, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, UTCDateTime, utcnow
from app.models.user import User

ROLE_OWNER = "owner"
ROLE_MEMBER = "member"


class Room(Base):
    __tablename__ = "rooms"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(60), nullable=False)
    description: Mapped[str | None] = mapped_column(String(280), nullable=True)
    owner_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime, default=utcnow, onupdate=utcnow, nullable=False
    )

    # Case-insensitive uniqueness enforced by the database as well as the service.
    __table_args__ = (Index("uq_rooms_name_lower", func.lower(name), unique=True),)

    owner: Mapped[User] = relationship("User", lazy="joined")
    members: Mapped[list[RoomMember]] = relationship(
        "RoomMember",
        back_populates="room",
        lazy="selectin",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class RoomMember(Base):
    __tablename__ = "room_members"

    room_id: Mapped[int] = mapped_column(
        ForeignKey("rooms.id", ondelete="CASCADE"), primary_key=True
    )
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True, index=True
    )
    role: Mapped[str] = mapped_column(String(20), default=ROLE_MEMBER, nullable=False)
    joined_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, nullable=False)

    room: Mapped[Room] = relationship("Room", back_populates="members")
    user: Mapped[User] = relationship("User", lazy="joined")
