"""Authentication use cases."""

from __future__ import annotations

from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from app.core.config import Settings
from app.core.exceptions import ConflictError, UnauthorizedError
from app.core.security import (
    create_access_token,
    hash_password,
    password_needs_rehash,
    verify_password,
)
from app.models.user import User
from app.schemas.auth import TokenResponse
from app.schemas.user import UserRead

# Verified when no account matches so unknown usernames take roughly as long
# as wrong passwords, avoiding username enumeration through response timing.
_DUMMY_PASSWORD_HASH = hash_password("linktalk-dummy-password-never-used")


async def register_user(
    session: AsyncSession, *, username: str, email: str, password: str
) -> User:
    """Create a new account, raising ``ConflictError`` for duplicate identities."""
    existing = await session.scalar(
        select(User).where(or_(User.username == username, User.email == email))
    )
    if existing is not None:
        if existing.username == username:
            raise ConflictError("That username is already taken.", code="username_taken")
        raise ConflictError("That email address is already registered.", code="email_taken")

    user = User(
        username=username,
        email=email,
        hashed_password=await run_in_threadpool(hash_password, password),
    )
    session.add(user)
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise ConflictError(
            "An account with that username or email already exists.", code="account_exists"
        ) from exc
    await session.refresh(user)
    return user


async def authenticate_user(
    session: AsyncSession, *, username: str, password: str
) -> User:
    """Verify credentials and return the matching user.

    ``UnauthorizedError`` is deliberately identical for unknown usernames and
    wrong passwords so the endpoint does not reveal which accounts exist.
    """
    user = await session.scalar(select(User).where(User.username == username))
    password_hash = user.hashed_password if user is not None else _DUMMY_PASSWORD_HASH
    password_ok = await run_in_threadpool(verify_password, password, password_hash)
    if user is None or not password_ok:
        raise UnauthorizedError("Invalid username or password.", code="invalid_credentials")

    if password_needs_rehash(user.hashed_password):
        user.hashed_password = await run_in_threadpool(hash_password, password)
        await session.commit()
        await session.refresh(user)
    return user


def build_token_response(user: User, settings: Settings) -> TokenResponse:
    """Issue an access token and include the account profile."""
    token = create_access_token(
        user.id,
        secret_key=settings.secret_key,
        algorithm=settings.jwt_algorithm,
        expires_minutes=settings.access_token_expire_minutes,
    )
    return TokenResponse(
        access_token=token,
        expires_in=settings.access_token_expire_minutes * 60,
        user=UserRead.model_validate(user),
    )
