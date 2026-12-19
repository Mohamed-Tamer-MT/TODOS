"""Authentication endpoint tests."""

from __future__ import annotations

import sqlite3
from datetime import timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core.security import create_access_token


def test_register_returns_token_and_profile(client: TestClient) -> None:
    response = client.post(
        "/api/v1/auth/register",
        json={
            "username": "  Alice_01  ",
            "email": "Alice@Example.COM",
            "password": "correct-horse-9",
        },
    )
    assert response.status_code == 201, response.text
    data = response.json()
    assert data["token_type"] == "bearer"
    assert data["expires_in"] == 60 * 60
    assert data["access_token"]
    user = data["user"]
    assert set(user) == {"id", "username", "email", "created_at"}
    assert user["username"] == "alice_01"
    assert user["email"] == "alice@example.com"
    assert isinstance(user["id"], int)

    me = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {data['access_token']}"})
    assert me.status_code == 200
    assert me.json() == user
    assert "hashed_password" not in me.json()


def test_password_is_stored_as_argon2id_hash(
    client: TestClient, db_path: Path
) -> None:
    response = client.post(
        "/api/v1/auth/register",
        json={
            "username": "hash_check",
            "email": "hash_check@example.com",
            "password": "plain-password-123",
        },
    )
    assert response.status_code == 201
    with sqlite3.connect(db_path) as connection:
        stored = connection.execute(
            "SELECT hashed_password FROM users WHERE username = ?", ("hash_check",)
        ).fetchone()[0]
    assert stored.startswith("$argon2id$")
    assert "plain-password-123" not in stored


def test_duplicate_username_is_case_insensitive(client: TestClient, alice: dict) -> None:
    response = client.post(
        "/api/v1/auth/register",
        json={
            "username": " ALICE ",
            "email": "another@example.com",
            "password": "correct-horse-9",
        },
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "username_taken"


def test_duplicate_email_is_case_insensitive(client: TestClient, alice: dict) -> None:
    response = client.post(
        "/api/v1/auth/register",
        json={
            "username": "new_user",
            "email": "ALICE@example.com",
            "password": "correct-horse-9",
        },
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "email_taken"


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("username", "ab"),
        ("username", "a" * 31),
        ("username", "bad-name"),
        ("username", "bad name"),
        ("username", "éclair"),
        ("email", "not-an-email"),
        ("email", "missing@"),
        ("password", "short"),
        ("password", "        "),
        ("password", "x" * 129),
    ],
)
def test_register_validation_errors(
    client: TestClient, field: str, value: str
) -> None:
    payload = {
        "username": "valid_name",
        "email": "valid@example.com",
        "password": "correct-horse-9",
    }
    payload[field] = value
    response = client.post("/api/v1/auth/register", json=payload)
    assert response.status_code == 422, response.text
    body = response.json()
    assert body["error"]["code"] == "validation_error"
    assert isinstance(body["error"]["details"], list)


def test_login_returns_working_token(client: TestClient, alice: dict) -> None:
    response = client.post(
        "/api/v1/auth/login",
        json={"username": "  ALICE ", "password": "correct-horse-9"},
    )
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["user"]["username"] == "alice"
    assert data["user"]["email"] == "alice@example.com"
    me = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {data['access_token']}"})
    assert me.status_code == 200
    assert me.json()["id"] == data["user"]["id"]


def test_login_rejects_wrong_password_and_unknown_user_identically(
    client: TestClient, alice: dict
) -> None:
    wrong_password = client.post(
        "/api/v1/auth/login", json={"username": "alice", "password": "wrong-password"}
    )
    unknown_user = client.post(
        "/api/v1/auth/login", json={"username": "nobody", "password": "wrong-password"}
    )
    assert wrong_password.status_code == 401
    assert unknown_user.status_code == 401
    assert wrong_password.json() == unknown_user.json()
    assert wrong_password.json()["error"]["code"] == "invalid_credentials"
    assert wrong_password.json()["error"]["message"] == "Invalid username or password."


def test_login_validation_errors(client: TestClient) -> None:
    response = client.post("/api/v1/auth/login", json={"username": "", "password": ""})
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


def test_me_rejects_missing_and_malformed_tokens(client: TestClient, alice: dict) -> None:
    missing = client.get("/api/v1/auth/me")
    assert missing.status_code == 401
    assert missing.json()["error"]["code"] == "unauthorized"

    wrong_scheme = client.get(
        "/api/v1/auth/me", headers={"Authorization": f"Token {alice['token']}"}
    )
    assert wrong_scheme.status_code == 401

    garbage = client.get(
        "/api/v1/auth/me", headers={"Authorization": "Bearer not-a-jwt"}
    )
    assert garbage.status_code == 401
    assert garbage.json()["error"]["code"] == "unauthorized"

    tampered = alice["token"][:-2] + "xx"
    bad_signature = client.get(
        "/api/v1/auth/me", headers={"Authorization": f"Bearer {tampered}"}
    )
    assert bad_signature.status_code == 401


def test_me_rejects_expired_token(
    client: TestClient, alice: dict, settings
) -> None:
    expired = create_access_token(
        alice["user"]["id"],
        secret_key=settings.secret_key,
        expires_delta=timedelta(seconds=-5),
    )
    response = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {expired}"})
    assert response.status_code == 401
    body = response.json()
    assert body["error"]["code"] == "unauthorized"
    assert "expired" in body["error"]["message"].lower()


def test_me_rejects_wrong_secret_token(
    client: TestClient, alice: dict, settings
) -> None:
    forged = create_access_token(
        alice["user"]["id"],
        secret_key=settings.secret_key + "-forged",
        expires_minutes=5,
    )
    response = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {forged}"})
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "unauthorized"


def test_me_rejects_token_for_deleted_or_unknown_user(
    client: TestClient, settings
) -> None:
    ghost = create_access_token(999_999, secret_key=settings.secret_key, expires_minutes=5)
    response = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {ghost}"})
    assert response.status_code == 401
    body = response.json()
    assert body["error"]["code"] == "unauthorized"
    assert "no longer exists" in body["error"]["message"]
