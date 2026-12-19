"""Chat room request and response schemas."""

from __future__ import annotations

import re
from datetime import datetime

from pydantic import BaseModel, Field, field_validator, model_validator

from app.schemas.user import UserPublic

ROOM_NAME_MIN = 2
ROOM_NAME_MAX = 60
ROOM_DESCRIPTION_MAX = 280


def _clean_room_name(value: object) -> object:
    if isinstance(value, str):
        # Collapse runs of whitespace so "  Design   Team " and "Design Team"
        # are treated as the same room name.
        return re.sub(r"\s+", " ", value).strip()
    return value


def _clean_description(value: object) -> object:
    if isinstance(value, str):
        value = value.strip()
        return value or None
    return value


class RoomCreate(BaseModel):
    name: str = Field(min_length=ROOM_NAME_MIN, max_length=ROOM_NAME_MAX, examples=["Design crew"])
    description: str | None = Field(
        default=None, max_length=ROOM_DESCRIPTION_MAX, examples=["Share work in progress."]
    )

    @field_validator("name", mode="before")
    @classmethod
    def _normalize_name(cls, value: object) -> object:
        return _clean_room_name(value)

    @field_validator("description", mode="before")
    @classmethod
    def _normalize_description(cls, value: object) -> object:
        return _clean_description(value)


class RoomUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=ROOM_NAME_MIN, max_length=ROOM_NAME_MAX)
    description: str | None = Field(default=None, max_length=ROOM_DESCRIPTION_MAX)

    @field_validator("name", mode="before")
    @classmethod
    def _normalize_name(cls, value: object) -> object:
        return _clean_room_name(value)

    @field_validator("description", mode="before")
    @classmethod
    def _normalize_description(cls, value: object) -> object:
        return _clean_description(value)

    @model_validator(mode="after")
    def _reject_null_name(self) -> RoomUpdate:
        if "name" in self.model_fields_set and self.name is None:
            raise ValueError("name cannot be null.")
        return self


class RoomRead(BaseModel):
    id: int
    name: str
    description: str | None
    owner: UserPublic
    member_count: int
    is_member: bool
    role: str | None
    created_at: datetime
    updated_at: datetime


class RoomMemberRead(BaseModel):
    user: UserPublic
    role: str
    joined_at: datetime
