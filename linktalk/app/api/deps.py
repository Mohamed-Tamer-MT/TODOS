"""Shared FastAPI dependencies."""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.exceptions import UnauthorizedError
from app.core.security import TokenError, decode_access_token
from app.models.user import User

# auto_error=False lets us return the same JSON error envelope for missing and
# malformed Authorization headers.
bearer_scheme = HTTPBearer(
    auto_error=False,
    scheme_name="BearerAuth",
    description="JWT access token returned by `/api/v1/auth/login` or `/register`.",
)


async def get_db(request: Request) -> AsyncIterator[AsyncSession]:
    """Yield a short-lived async session bound to the application engine."""
    async with request.app.state.session_factory() as session:
        yield session


def get_app_settings(request: Request) -> Settings:
    """Expose the settings instance that was used to build this app."""
    return request.app.state.settings


DbSession = Annotated[AsyncSession, Depends(get_db)]
AppSettings = Annotated[Settings, Depends(get_app_settings)]


async def get_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
    session: DbSession,
    settings: AppSettings,
) -> User:
    """Resolve the authenticated user from a Bearer access token."""
    if credentials is None or not credentials.credentials:
        raise UnauthorizedError("Authentication credentials were not provided.")

    try:
        user_id = decode_access_token(
            credentials.credentials,
            secret_key=settings.secret_key,
            algorithm=settings.jwt_algorithm,
        )
    except TokenError as exc:
        raise UnauthorizedError(str(exc)) from exc

    user = await session.get(User, user_id)
    if user is None:
        raise UnauthorizedError("The account for this token no longer exists.")
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]
