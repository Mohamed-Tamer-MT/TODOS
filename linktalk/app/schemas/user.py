"""User response schemas."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict


class UserPublic(BaseModel):
    """Public profile safe to expose next to messages and room ownership."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    username: str
    created_at: datetime


class UserRead(UserPublic):
    """Private profile returned only to the authenticated account owner."""

    email: str
