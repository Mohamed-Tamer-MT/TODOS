"""Unit tests for settings validation and security helpers."""

from __future__ import annotations

from datetime import timedelta

import jwt
import pytest
from pydantic import ValidationError

from app.core.config import DEV_SECRET_KEY, Settings
from app.core.security import (
    JWT_ISSUER,
    TokenError,
    create_access_token,
    decode_access_token,
    hash_password,
    password_needs_rehash,
    verify_password,
)

SECRET = "unit-test-secret-key-0123456789abcdef0123456789"


def test_production_rejects_default_secret() -> None:
    with pytest.raises(ValidationError) as excinfo:
        Settings(_env_file=None, environment="production", secret_key=DEV_SECRET_KEY)
    assert "LINKTALK_SECRET_KEY" in str(excinfo.value)


def test_production_accepts_custom_secret() -> None:
    settings = Settings(_env_file=None, environment="production", secret_key=SECRET)
    assert settings.is_production is True
    assert settings.app_name == "LinkTalk"


def test_public_base_url_normalization_and_validation() -> None:
    settings = Settings(
        _env_file=None,
        environment="test",
        public_base_url="https://short.example.com/",
    )
    assert settings.public_base_url == "https://short.example.com"

    empty = Settings(_env_file=None, environment="test", public_base_url="   ")
    assert empty.public_base_url is None

    with pytest.raises(ValidationError):
        Settings(_env_file=None, environment="test", public_base_url="ftp://short.example.com")


def test_cors_origin_list_parsing() -> None:
    wildcard = Settings(_env_file=None, environment="test", cors_origins="*")
    assert wildcard.cors_origin_list == ["*"]

    listed = Settings(
        _env_file=None,
        environment="test",
        cors_origins=" https://a.example.com/ , https://b.example.com ,",
    )
    assert listed.cors_origin_list == ["https://a.example.com", "https://b.example.com"]


def test_numeric_bounds_are_validated() -> None:
    with pytest.raises(ValidationError):
        Settings(_env_file=None, environment="test", short_code_length=3)
    with pytest.raises(ValidationError):
        Settings(_env_file=None, environment="test", short_code_length=17)
    with pytest.raises(ValidationError):
        Settings(_env_file=None, environment="test", access_token_expire_minutes=0)


def test_password_hashing_uses_argon2id() -> None:
    hashed = hash_password("correct-horse-9")
    assert hashed.startswith("$argon2id$")
    assert hashed != "correct-horse-9"
    assert verify_password("correct-horse-9", hashed) is True
    assert verify_password("wrong-password", hashed) is False
    assert verify_password("correct-horse-9", "not-a-hash") is False
    assert password_needs_rehash(hashed) is False
    assert password_needs_rehash("not-a-hash") is False


def test_password_hashes_are_salted() -> None:
    first = hash_password("same-password-123")
    second = hash_password("same-password-123")
    assert first != second
    assert verify_password("same-password-123", first)
    assert verify_password("same-password-123", second)


def test_access_token_round_trip() -> None:
    token = create_access_token(42, secret_key=SECRET, expires_minutes=5)
    assert decode_access_token(token, secret_key=SECRET) == 42


def test_access_token_rejects_wrong_secret_and_tampering() -> None:
    token = create_access_token(42, secret_key=SECRET, expires_minutes=5)
    with pytest.raises(TokenError, match="Invalid access token"):
        decode_access_token(token, secret_key=SECRET + "-other")
    with pytest.raises(TokenError, match="Invalid access token"):
        decode_access_token(token[:-3] + "abc", secret_key=SECRET)


def test_access_token_rejects_expired_tokens() -> None:
    token = create_access_token(
        7, secret_key=SECRET, expires_delta=timedelta(seconds=-10)
    )
    with pytest.raises(TokenError, match="expired"):
        decode_access_token(token, secret_key=SECRET)


def test_access_token_rejects_wrong_type_and_subject() -> None:
    wrong_type = jwt.encode(
        {
            "sub": "1",
            "type": "refresh",
            "iss": JWT_ISSUER,
            "iat": 1_700_000_000,
            "exp": 4_102_444_800,
        },
        SECRET,
        algorithm="HS256",
    )
    with pytest.raises(TokenError, match="Invalid access token"):
        decode_access_token(wrong_type, secret_key=SECRET)

    for subject in ("abc", "0", "-4"):
        bad_subject = jwt.encode(
            {
                "sub": subject,
                "type": "access",
                "iss": JWT_ISSUER,
                "iat": 1_700_000_000,
                "exp": 4_102_444_800,
            },
            SECRET,
            algorithm="HS256",
        )
        with pytest.raises(TokenError, match="Invalid access token"):
            decode_access_token(bad_subject, secret_key=SECRET)
