"""Password hashing and JSON Web Token helpers."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

# Argon2id with the library's recommended memory-hard defaults.
_password_hasher = PasswordHasher()

JWT_ISSUER = "linktalk"
JWT_SUBJECT_TYPE = "access"


class TokenError(Exception):
    """Raised when an access token is missing, malformed, or expired."""


def hash_password(password: str) -> str:
    """Hash a plaintext password using Argon2id."""
    return _password_hasher.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    """Return ``True`` when ``password`` matches ``password_hash``."""
    try:
        return _password_hasher.verify(password_hash, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def password_needs_rehash(password_hash: str) -> bool:
    """Return ``True`` when a stored hash uses outdated Argon2 parameters."""
    try:
        return _password_hasher.check_needs_rehash(password_hash)
    except InvalidHashError:
        return False


def create_access_token(
    subject: int | str,
    *,
    secret_key: str,
    algorithm: str = "HS256",
    expires_delta: timedelta | None = None,
    expires_minutes: int = 60 * 24,
) -> str:
    """Create a signed access token whose ``sub`` claim is the user id."""
    now = datetime.now(timezone.utc)
    expiry = now + (expires_delta or timedelta(minutes=expires_minutes))
    payload = {
        "sub": str(subject),
        "type": JWT_SUBJECT_TYPE,
        "iss": JWT_ISSUER,
        "iat": now,
        "exp": expiry,
    }
    return jwt.encode(payload, secret_key, algorithm=algorithm)


def decode_access_token(token: str, *, secret_key: str, algorithm: str = "HS256") -> int:
    """Validate a token and return the user id encoded in its ``sub`` claim.

    Raises:
        TokenError: if the token is malformed, expired, or not an access token.
    """
    try:
        payload = jwt.decode(
            token,
            secret_key,
            algorithms=[algorithm],
            issuer=JWT_ISSUER,
            options={"require": ["sub", "exp", "iat", "iss", "type"]},
        )
    except jwt.ExpiredSignatureError as exc:
        raise TokenError("Access token has expired") from exc
    except jwt.InvalidTokenError as exc:
        raise TokenError("Invalid access token") from exc

    if payload.get("type") != JWT_SUBJECT_TYPE:
        raise TokenError("Invalid access token")

    try:
        user_id = int(payload["sub"])
    except (TypeError, ValueError) as exc:
        raise TokenError("Invalid access token") from exc
    if user_id <= 0:
        raise TokenError("Invalid access token")
    return user_id
