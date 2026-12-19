"""URL shortener tests: creation, ownership, redirects, and analytics."""

from __future__ import annotations

import re
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from tests.utils import create_link

ALNUM_CODE = re.compile(r"^[A-Za-z0-9]{7}$")


def _iso(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def _force_expired(db_path: Path, code: str) -> None:
    past = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(hours=1)
    with sqlite3.connect(db_path) as connection:
        connection.execute(
            "UPDATE links SET expires_at = ? WHERE code = ?",
            (past.strftime("%Y-%m-%d %H:%M:%S.%f"), code),
        )


def test_link_endpoints_require_auth(client: TestClient) -> None:
    assert client.post("/api/v1/links", json={"original_url": "https://example.com"}).status_code == 401
    assert client.get("/api/v1/links").status_code == 401
    assert client.get("/api/v1/links/abc").status_code == 401
    assert client.patch("/api/v1/links/abc", json={"title": "x"}).status_code == 401
    assert client.delete("/api/v1/links/abc").status_code == 401
    assert client.get("/api/v1/links/abc/stats").status_code == 401


def test_create_random_link(client: TestClient, alice: dict) -> None:
    response = client.post(
        "/api/v1/links",
        json={
            "original_url": "  https://example.com/articles/fastapi?ref=linktalk  ",
            "title": "  FastAPI guide  ",
        },
        headers=alice["headers"],
    )
    assert response.status_code == 201, response.text
    data = response.json()
    assert ALNUM_CODE.match(data["code"])
    assert data["short_url"] == f"http://testserver/{data['code']}"
    assert data["original_url"] == "https://example.com/articles/fastapi?ref=linktalk"
    assert data["title"] == "FastAPI guide"
    assert data["click_count"] == 0
    assert data["is_active"] is True
    assert data["expired"] is False
    assert data["expires_at"] is None
    created = _iso(data["created_at"])
    updated = _iso(data["updated_at"])
    assert created.tzinfo is not None
    assert updated.tzinfo is not None
    assert "id" in data and "code" in data


def test_custom_alias_is_trimmed_and_preserved(client: TestClient, alice: dict) -> None:
    link = create_link(client, alice, custom_alias="  Launch_2026  ", title="   ")
    assert link["code"] == "Launch_2026"
    assert link["short_url"] == "http://testserver/Launch_2026"
    assert link["title"] is None

    redirect = client.get("/Launch_2026", follow_redirects=False)
    assert redirect.status_code == 302
    assert redirect.headers["location"] == "https://example.com/landing"


def test_blank_alias_generates_random_code(client: TestClient, alice: dict) -> None:
    link = create_link(client, alice, custom_alias="   ")
    assert ALNUM_CODE.match(link["code"])


@pytest.mark.parametrize(
    "alias",
    ["ab", "a" * 33, "bad alias", "bad.alias", "emoji😀", "slash/path", "dollar$"],
)
def test_custom_alias_validation(client: TestClient, alice: dict, alias: str) -> None:
    response = client.post(
        "/api/v1/links",
        json={"original_url": "https://example.com", "custom_alias": alias},
        headers=alice["headers"],
    )
    assert response.status_code == 422, response.text
    assert response.json()["error"]["code"] == "validation_error"


@pytest.mark.parametrize("alias", ["api", "docs", "health", "API", "Static", "openapi"])
def test_reserved_aliases_are_rejected(client: TestClient, alice: dict, alias: str) -> None:
    response = client.post(
        "/api/v1/links",
        json={"original_url": "https://example.com", "custom_alias": alias},
        headers=alice["headers"],
    )
    assert response.status_code == 422, response.text
    body = response.json()
    assert body["error"]["code"] == "reserved_alias"
    assert alias in body["error"]["message"]


def test_duplicate_alias_is_a_conflict(client: TestClient, alice: dict, bob: dict) -> None:
    create_link(client, alice, custom_alias="shared-alias")
    same_user = client.post(
        "/api/v1/links",
        json={"original_url": "https://example.org", "custom_alias": "shared-alias"},
        headers=alice["headers"],
    )
    assert same_user.status_code == 409
    assert same_user.json()["error"]["code"] == "alias_taken"

    other_user = client.post(
        "/api/v1/links",
        json={"original_url": "https://example.org", "custom_alias": "shared-alias"},
        headers=bob["headers"],
    )
    assert other_user.status_code == 409
    assert other_user.json()["error"]["code"] == "alias_taken"


@pytest.mark.parametrize(
    "url",
    [
        "",
        "not a url",
        "ftp://example.com/file",
        "javascript:alert(1)",
        "file:///etc/passwd",
        "https://user:pass@example.com/secret",
        "https://example.com/" + "a" * 2048,
    ],
)
def test_url_validation(client: TestClient, alice: dict, url: str) -> None:
    response = client.post(
        "/api/v1/links", json={"original_url": url}, headers=alice["headers"]
    )
    assert response.status_code == 422, response.text
    assert response.json()["error"]["code"] == "validation_error"


def test_title_and_expiry_validation(client: TestClient, alice: dict) -> None:
    too_long_title = client.post(
        "/api/v1/links",
        json={"original_url": "https://example.com", "title": "x" * 121},
        headers=alice["headers"],
    )
    assert too_long_title.status_code == 422

    past = (datetime.now(timezone.utc) - timedelta(minutes=5)).isoformat()
    expired = client.post(
        "/api/v1/links",
        json={"original_url": "https://example.com", "expires_at": past},
        headers=alice["headers"],
    )
    assert expired.status_code == 422
    assert "future" in expired.json()["error"]["details"][0]["message"].lower()

    future = (datetime.now(timezone.utc) + timedelta(days=2)).replace(microsecond=0)
    link = create_link(
        client, alice, expires_at=future.isoformat(), title="Timed link"
    )
    assert link["expired"] is False
    assert _iso(link["expires_at"]) == future

    # Naive datetimes are treated as UTC.
    naive = (datetime.now(timezone.utc) + timedelta(days=3)).replace(
        tzinfo=None, microsecond=0
    )
    naive_link = create_link(client, alice, expires_at=naive.isoformat())
    assert _iso(naive_link["expires_at"]).tzinfo is not None
    assert abs((_iso(naive_link["expires_at"]) - naive.replace(tzinfo=timezone.utc)).total_seconds()) < 1


def test_list_links_pagination_and_ownership(
    client: TestClient, alice: dict, bob: dict
) -> None:
    first = create_link(client, alice, url="https://example.com/1", title="One")
    second = create_link(client, alice, url="https://example.com/2", title="Two")
    third = create_link(client, alice, url="https://example.com/3", title="Three")
    bob_first = create_link(client, bob, url="https://example.com/b1", title="Bob one")
    create_link(client, bob, url="https://example.com/b2", title="Bob two")

    page_one = client.get("/api/v1/links?page=1&page_size=2", headers=alice["headers"])
    assert page_one.status_code == 200
    data = page_one.json()
    assert data["total"] == 3
    assert data["page"] == 1
    assert data["page_size"] == 2
    assert data["pages"] == 2
    assert [item["code"] for item in data["items"]] == [third["code"], second["code"]]

    page_two = client.get("/api/v1/links?page=2&page_size=2", headers=alice["headers"]).json()
    assert [item["code"] for item in page_two["items"]] == [first["code"]]
    assert page_two["total"] == 3

    page_three = client.get("/api/v1/links?page=3&page_size=2", headers=alice["headers"]).json()
    assert page_three["items"] == []

    bob_list = client.get("/api/v1/links?page_size=100", headers=bob["headers"]).json()
    assert bob_list["total"] == 2
    bob_codes = {item["code"] for item in bob_list["items"]}
    assert bob_first["code"] in bob_codes
    assert not bob_codes & {first["code"], second["code"], third["code"]}

    for query in ("page=0", "page_size=0", "page_size=101", "page=abc"):
        bad = client.get(f"/api/v1/links?{query}", headers=alice["headers"])
        assert bad.status_code == 422


def test_get_single_link_respects_ownership(
    client: TestClient, alice: dict, bob: dict
) -> None:
    link = create_link(client, alice, url="https://example.com/owned")
    own = client.get(f"/api/v1/links/{link['code']}", headers=alice["headers"])
    assert own.status_code == 200
    assert own.json() == link

    other = client.get(f"/api/v1/links/{link['code']}", headers=bob["headers"])
    assert other.status_code == 404
    assert other.json()["error"]["code"] == "link_not_found"

    missing = client.get("/api/v1/links/doesnotexist", headers=alice["headers"])
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "link_not_found"


def test_update_link_fields_and_validation(
    client: TestClient, alice: dict, bob: dict
) -> None:
    link = create_link(client, alice, url="https://example.com/old", title="Old")
    code = link["code"]
    future = (datetime.now(timezone.utc) + timedelta(days=5)).replace(microsecond=0)

    patched = client.patch(
        f"/api/v1/links/{code}",
        json={
            "original_url": "https://example.org/new-path",
            "title": "  Updated  ",
            "is_active": False,
            "code": "hijacked",
        },
        headers=alice["headers"],
    )
    assert patched.status_code == 200, patched.text
    updated = patched.json()
    assert updated["code"] == code
    assert updated["original_url"] == "https://example.org/new-path"
    assert updated["title"] == "Updated"
    assert updated["is_active"] is False
    assert _iso(updated["updated_at"]) >= _iso(link["updated_at"])

    cleared = client.patch(
        f"/api/v1/links/{code}",
        json={"title": None, "expires_at": future.isoformat(), "is_active": True},
        headers=alice["headers"],
    )
    assert cleared.status_code == 200, cleared.text
    assert cleared.json()["title"] is None
    assert _iso(cleared.json()["expires_at"]) == future
    assert cleared.json()["is_active"] is True

    no_expiry = client.patch(
        f"/api/v1/links/{code}", json={"expires_at": None}, headers=alice["headers"]
    )
    assert no_expiry.status_code == 200
    assert no_expiry.json()["expires_at"] is None

    empty_patch = client.patch(
        f"/api/v1/links/{code}", json={}, headers=alice["headers"]
    )
    assert empty_patch.status_code == 200
    assert empty_patch.json()["original_url"] == "https://example.org/new-path"

    for payload in (
        {"original_url": None},
        {"is_active": None},
        {"original_url": "ftp://example.com"},
        {"original_url": "https://user:pw@example.com"},
        {"expires_at": "2001-01-01T00:00:00Z"},
        {"title": "x" * 121},
    ):
        bad = client.patch(f"/api/v1/links/{code}", json=payload, headers=alice["headers"])
        assert bad.status_code == 422, payload

    other = client.patch(
        f"/api/v1/links/{code}", json={"title": "Mine now"}, headers=bob["headers"]
    )
    assert other.status_code == 404

    missing = client.patch(
        "/api/v1/links/missing", json={"title": "Nope"}, headers=alice["headers"]
    )
    assert missing.status_code == 404


def test_delete_link(client: TestClient, alice: dict, bob: dict) -> None:
    link = create_link(client, alice, url="https://example.com/delete-me")
    code = link["code"]
    assert client.get(f"/{code}", follow_redirects=False).status_code == 302

    forbidden = client.delete(f"/api/v1/links/{code}", headers=bob["headers"])
    assert forbidden.status_code == 404

    deleted = client.delete(f"/api/v1/links/{code}", headers=alice["headers"])
    assert deleted.status_code == 204
    assert deleted.content == b""

    assert client.get(f"/api/v1/links/{code}", headers=alice["headers"]).status_code == 404
    assert client.get(f"/api/v1/links/{code}/stats", headers=alice["headers"]).status_code == 404
    assert client.get(f"/{code}", follow_redirects=False).status_code == 404
    assert client.delete(f"/api/v1/links/{code}", headers=alice["headers"]).status_code == 404
    listing = client.get("/api/v1/links", headers=alice["headers"]).json()
    assert listing["total"] == 0


def test_redirect_tracking_and_stats(client: TestClient, alice: dict, bob: dict) -> None:
    link = create_link(
        client, alice, url="https://example.com/landing?utm=1", title="Landing"
    )
    code = link["code"]

    initial = client.get(f"/api/v1/links/{code}/stats", headers=alice["headers"])
    assert initial.status_code == 200
    stats = initial.json()
    assert stats["click_count"] == 0
    assert stats["last_clicked_at"] is None
    assert stats["recent_clicks"] == []
    assert stats["short_url"] == link["short_url"]

    first = client.get(
        f"/{code}",
        follow_redirects=False,
        headers={
            "Referer": "https://news.example.com/article",
            "User-Agent": "LinkTalkTest/1.0",
        },
    )
    assert first.status_code == 302
    assert first.headers["location"] == "https://example.com/landing?utm=1"
    assert first.headers["cache-control"] == "no-store"
    assert first.headers["referrer-policy"] == "no-referrer"

    second = client.get(f"/{code}", follow_redirects=False)
    assert second.status_code == 302

    stats = client.get(f"/api/v1/links/{code}/stats", headers=alice["headers"]).json()
    assert stats["click_count"] == 2
    assert len(stats["recent_clicks"]) == 2
    newest, oldest = stats["recent_clicks"]
    assert newest["referrer"] is None
    assert "testclient" in (newest["user_agent"] or "").lower()
    assert oldest["referrer"] == "https://news.example.com/article"
    assert oldest["user_agent"] == "LinkTalkTest/1.0"
    assert stats["last_clicked_at"] == newest["clicked_at"]
    assert _iso(newest["clicked_at"]) >= _iso(oldest["clicked_at"])

    listing = client.get("/api/v1/links", headers=alice["headers"]).json()
    assert listing["items"][0]["click_count"] == 2

    other = client.get(f"/api/v1/links/{code}/stats", headers=bob["headers"])
    assert other.status_code == 404
    assert client.get("/api/v1/links/nope/stats", headers=alice["headers"]).status_code == 404


def test_click_metadata_is_truncated(client: TestClient, alice: dict) -> None:
    link = create_link(client, alice)
    response = client.get(
        f"/{link['code']}",
        follow_redirects=False,
        headers={"Referer": "r" * 1200, "User-Agent": "u" * 600},
    )
    assert response.status_code == 302
    stats = client.get(
        f"/api/v1/links/{link['code']}/stats", headers=alice["headers"]
    ).json()
    click = stats["recent_clicks"][0]
    assert len(click["referrer"]) == 1024
    assert len(click["user_agent"]) == 512


def test_recent_clicks_are_capped_at_twenty(client: TestClient, alice: dict) -> None:
    link = create_link(client, alice)
    for _ in range(22):
        assert client.get(f"/{link['code']}", follow_redirects=False).status_code == 302
    stats = client.get(
        f"/api/v1/links/{link['code']}/stats", headers=alice["headers"]
    ).json()
    assert stats["click_count"] == 22
    assert len(stats["recent_clicks"]) == 20
    assert stats["last_clicked_at"] == stats["recent_clicks"][0]["clicked_at"]
    times = [_iso(click["clicked_at"]) for click in stats["recent_clicks"]]
    assert times == sorted(times, reverse=True)


def test_inactive_link_returns_gone(client: TestClient, alice: dict) -> None:
    link = create_link(client, alice)
    code = link["code"]
    paused = client.patch(
        f"/api/v1/links/{code}", json={"is_active": False}, headers=alice["headers"]
    )
    assert paused.status_code == 200
    assert paused.json()["is_active"] is False

    gone = client.get(f"/{code}", follow_redirects=False)
    assert gone.status_code == 410
    assert gone.json()["error"]["code"] == "link_inactive"

    stats = client.get(f"/api/v1/links/{code}/stats", headers=alice["headers"]).json()
    assert stats["click_count"] == 0
    assert stats["is_active"] is False

    resumed = client.patch(
        f"/api/v1/links/{code}", json={"is_active": True}, headers=alice["headers"]
    )
    assert resumed.status_code == 200
    assert client.get(f"/{code}", follow_redirects=False).status_code == 302


def test_expired_link_returns_gone(
    client: TestClient, alice: dict, db_path: Path
) -> None:
    future = (datetime.now(timezone.utc) + timedelta(days=1)).replace(microsecond=0)
    link = create_link(client, alice, expires_at=future.isoformat())
    code = link["code"]
    _force_expired(db_path, code)

    gone = client.get(f"/{code}", follow_redirects=False)
    assert gone.status_code == 410
    assert gone.json()["error"]["code"] == "link_expired"

    stats = client.get(f"/api/v1/links/{code}/stats", headers=alice["headers"]).json()
    assert stats["expired"] is True
    assert stats["click_count"] == 0

    # Editing other fields still works while expired; extending the expiry revives it.
    retitled = client.patch(
        f"/api/v1/links/{code}", json={"title": "Revived soon"}, headers=alice["headers"]
    )
    assert retitled.status_code == 200
    assert retitled.json()["expired"] is True

    later = (datetime.now(timezone.utc) + timedelta(days=10)).replace(microsecond=0)
    extended = client.patch(
        f"/api/v1/links/{code}", json={"expires_at": later.isoformat()}, headers=alice["headers"]
    )
    assert extended.status_code == 200
    assert extended.json()["expired"] is False
    assert client.get(f"/{code}", follow_redirects=False).status_code == 302


def test_public_base_url_overrides_request_host(settings) -> None:
    from app.main import create_app

    custom_settings = settings.model_copy(update={"public_base_url": "https://sho.rt"})
    with TestClient(create_app(custom_settings)) as custom_client:
        response = custom_client.post(
            "/api/v1/auth/register",
            json={
                "username": "shorty",
                "email": "shorty@example.com",
                "password": "correct-horse-9",
            },
        )
        assert response.status_code == 201
        headers = {"Authorization": f"Bearer {response.json()['access_token']}"}
        created = custom_client.post(
            "/api/v1/links",
            json={"original_url": "https://example.com/a", "custom_alias": "sho-rt"},
            headers=headers,
        )
        assert created.status_code == 201
        assert created.json()["short_url"] == "https://sho.rt/sho-rt"
        listing = custom_client.get("/api/v1/links", headers=headers).json()
        assert listing["items"][0]["short_url"] == "https://sho.rt/sho-rt"
