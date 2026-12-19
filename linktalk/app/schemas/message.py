"""Chat message schemas."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.user import UserPublic

MESSAGE_MAX_LENGTH = 2000


class MessageCreate(BaseModel):
    content: str = Field(min_length=1, max_length=MESSAGE_MAX_LENGTH)

    @field_validator("content", mode="before")
    @classmethod
    def _normalize_content(cls, value: object) -> object:
        if isinstance(value, str):
            if "\x00" in value:
                raise ValueError("Message contains unsupported characters.")
            value = value.strip()
        return value


class MessageRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    room_id: int
    content: str
    created_at: datetime
    author: UserPublic


class MessagePage(BaseModel):
    items: list[MessageRead]
    has_more: bool
    next_before_id: int | None
