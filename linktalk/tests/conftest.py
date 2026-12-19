"""Shared pytest fixtures: an isolated app + temp SQLite database per test."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app

TEST_SECRET_KEY = "linktalk-test-secret-key-0123456789abcdef0123456789"


@pytest.fixture
def db_path(tmp_path: Path) -> Path:
    return tmp_path / "linktalk-test.db"


@pytest.fixture
def settings(db_path: Path) -> Settings:
    return Settings(
        _env_file=None,
        environment="test",
        debug=False,
        secret_key=TEST_SECRET_KEY,
        database_url=f"sqlite+aiosqlite:///{db_path}",
        public_base_url=None,
        cors_origins="*",
        access_token_expire_minutes=60,
        short_code_length=7,
    )


@pytest.fixture
def app(settings: Settings):
    return create_app(settings)


@pytest.fixture
def client(app):
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def user_factory(client: TestClient):
    def create(
        username: str = "alice",
        *,
        email: str | None = None,
        password: str = "correct-horse-9",
    ) -> dict:
        email = email or f"{username}@example.com"
        response = client.post(
            "/api/v1/auth/register",
            json={"username": username, "email": email, "password": password},
        )
        assert response.status_code == 201, response.text
        data = response.json()
        headers = {"Authorization": f"Bearer {data['access_token']}"}
        return {
            "token": data["access_token"],
            "user": data["user"],
            "headers": headers,
            "password": password,
        }

    return create


@pytest.fixture
def alice(user_factory) -> dict:
    return user_factory("alice")


@pytest.fixture
def bob(user_factory) -> dict:
    return user_factory("bob")
