"""Short link request, response, and analytics schemas."""

from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Annotated

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    HttpUrl,
    UrlConstraints,
    field_validator,
    model_validator,
)

from app.db.base import utcnow

ALIAS_PATTERN = r"^[A-Za-z0-9_-]{3,32}$"
ALIAS_RE = re.compile(ALIAS_PATTERN)

# HttpUrl already restricts schemes to http/https and requires a host. The
# explicit annotation documents the upper bound and keeps validation strict.
LongHttpUrl = Annotated[HttpUrl, UrlConstraints(max_length=2048)]


def _strip_text(value: object) -> object:
    return value.strip() if isinstance(value, str) else value


def _normalize_optional_title(value: object) -> object:
    if isinstance(value, str):
        value = value.strip()
        return value or None
    return value


def _normalize_expiry(value: object) -> object:
    if not isinstance(value, datetime):
        return value
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    value = value.astimezone(timezone.utc)
    if value <= utcnow():
        raise ValueError("expires_at must be in the future.")
    return value


class _LinkFieldsMixin:
    """Plain mixin so validators are registered on each concrete link schema."""

    @field_validator("original_url", mode="before")
    @classmethod
    def _strip_url(cls, value: object) -> object:
        return _strip_text(value)

    @field_validator("original_url")
    @classmethod
    def _reject_embedded_credentials(cls, value: HttpUrl | None) -> HttpUrl | None:
        if value is None:
            return None
        if value.username or value.password:
            raise ValueError("URL must not contain embedded credentials.")
        return value

    @field_validator("title", mode="before")
    @classmethod
    def _clean_title(cls, value: object) -> object:
        return _normalize_optional_title(value)


class LinkCreate(_LinkFieldsMixin, BaseModel):
    original_url: LongHttpUrl = Field(
        description="Destination URL. Only http:// and https:// URLs are accepted.",
        examples=["https://example.com/articles/fastapi-guide"],
    )
    title: str | None = Field(default=None, max_length=120, examples=["FastAPI guide"])
    custom_alias: str | None = Field(
        default=None,
        pattern=ALIAS_PATTERN,
        description="Optional memorable alias (3–32 letters, digits, '_' or '-').",
        examples=["fastapi-guide"],
    )
    expires_at: datetime | None = Field(
        default=None, description="Optional expiry time (ISO 8601, UTC recommended)."
    )

    @field_validator("custom_alias", mode="before")
    @classmethod
    def _empty_alias_is_none(cls, value: object) -> object:
        if isinstance(value, str):
            value = value.strip()
            return value or None
        return value

    @field_validator("expires_at", mode="after")
    @classmethod
    def _validate_expiry(cls, value: datetime | None) -> datetime | None:
        normalized = _normalize_expiry(value)
        return normalized  # type: ignore[return-value]


class LinkUpdate(_LinkFieldsMixin, BaseModel):
    original_url: LongHttpUrl | None = None
    title: str | None = Field(default=None, max_length=120)
    is_active: bool | None = None
    expires_at: datetime | None = None

    @field_validator("expires_at", mode="after")
    @classmethod
    def _validate_expiry(cls, value: datetime | None) -> datetime | None:
        if value is None:
            return None
        normalized = _normalize_expiry(value)
        return normalized  # type: ignore[return-value]

    @model_validator(mode="after")
    def _reject_nulls_for_required_fields(self) -> LinkUpdate:
        for field_name in ("original_url", "is_active"):
            if field_name in self.model_fields_set and getattr(self, field_name) is None:
                raise ValueError(f"{field_name} cannot be null.")
        return self


class LinkRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    short_url: str
    original_url: str
    title: str | None
    click_count: int
    is_active: bool
    expired: bool
    expires_at: datetime | None
    created_at: datetime
    updated_at: datetime


class ClickRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    clicked_at: datetime
    referrer: str | None
    user_agent: str | None


class LinkStats(BaseModel):
    id: int
    code: str
    short_url: str
    original_url: str
    title: str | None
    click_count: int
    is_active: bool
    expired: bool
    expires_at: datetime | None
    created_at: datetime
    last_clicked_at: datetime | None
    recent_clicks: list[ClickRead]
