"""Application configuration loaded from environment variables."""

from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

DEV_SECRET_KEY = "linktalk-development-secret-key-change-before-deploying-0001"
MIN_SECRET_LENGTH = 32


class Settings(BaseSettings):
    """Runtime settings for LinkTalk.

    Every field can be overridden with a ``LINKTALK_``-prefixed environment
    variable or an entry in a local ``.env`` file.
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        env_prefix="LINKTALK_",
        case_sensitive=False,
        extra="ignore",
    )

    app_name: str = "LinkTalk"
    version: str = "1.0.0"
    environment: Literal["development", "test", "production"] = "development"
    debug: bool = False

    database_url: str = "sqlite+aiosqlite:///./linktalk.db"
    secret_key: str = Field(default=DEV_SECRET_KEY, min_length=MIN_SECRET_LENGTH)
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = Field(default=60 * 24, ge=1, le=60 * 24 * 30)

    public_base_url: str | None = None
    cors_origins: str = "*"

    short_code_length: int = Field(default=7, ge=4, le=16)

    @field_validator("public_base_url", mode="before")
    @classmethod
    def _empty_base_url_is_none(cls, value: object) -> object:
        if isinstance(value, str):
            value = value.strip()
            if not value:
                return None
            if not value.startswith(("http://", "https://")):
                raise ValueError("public_base_url must start with http:// or https://")
            return value.rstrip("/")
        return value

    @model_validator(mode="after")
    def _reject_insecure_production_secret(self) -> Settings:
        if self.environment == "production" and self.secret_key == DEV_SECRET_KEY:
            raise ValueError(
                "LINKTALK_SECRET_KEY must be changed from the development default in production"
            )
        return self

    @property
    def cors_origin_list(self) -> list[str]:
        """Return configured origins as a list (``["*"]`` allows every origin)."""
        raw = self.cors_origins.strip()
        if raw == "*" or not raw:
            return ["*"]
        return [origin.strip().rstrip("/") for origin in raw.split(",") if origin.strip()]

    @property
    def is_production(self) -> bool:
        return self.environment == "production"


@lru_cache
def get_settings() -> Settings:
    """Return a process-wide cached ``Settings`` instance."""
    return Settings()
