"""Small helpers shared by LinkTalk test modules."""

from __future__ import annotations

from typing import Any

from fastapi.testclient import TestClient


def create_link(
    client: TestClient,
    account: dict,
    *,
    url: str = "https://example.com/landing",
    **extra: Any,
) -> dict:
    payload = {"original_url": url, **extra}
    response = client.post("/api/v1/links", json=payload, headers=account["headers"])
    assert response.status_code == 201, response.text
    return response.json()


def create_room(
    client: TestClient, account: dict, name: str = "Design crew", description: str | None = None
) -> dict:
    payload: dict[str, Any] = {"name": name}
    if description is not None:
        payload["description"] = description
    response = client.post("/api/v1/rooms", json=payload, headers=account["headers"])
    assert response.status_code == 201, response.text
    return response.json()


def join_room(client: TestClient, account: dict, room_id: int) -> dict:
    response = client.post(f"/api/v1/rooms/{room_id}/join", headers=account["headers"])
    assert response.status_code == 200, response.text
    return response.json()


def send_message(client: TestClient, account: dict, room_id: int, content: str) -> dict:
    response = client.post(
        f"/api/v1/rooms/{room_id}/messages",
        json={"content": content},
        headers=account["headers"],
    )
    assert response.status_code == 201, response.text
    return response.json()


def ws_url(room_id: int, token: str | None = None) -> str:
    base = f"/api/v1/ws/rooms/{room_id}"
    return f"{base}?token={token}" if token else base


def recv_until(ws, event_type: str, *, limit: int = 20) -> dict:
    """Read events until ``event_type`` arrives, returning that event."""
    seen: list[str] = []
    for _ in range(limit):
        event = ws.receive_json()
        seen.append(str(event.get("type")))
        if event.get("type") == event_type:
            return event
    raise AssertionError(f"Did not receive {event_type!r}; saw {seen}")


def online_ids(event: dict) -> set[int]:
    return {user["id"] for user in event["data"]["online_users"]}
