"""Chat message sending, persistence, membership, and pagination tests."""

from __future__ import annotations

from fastapi.testclient import TestClient

from tests.utils import create_room, join_room, send_message


def _post_message(client: TestClient, account: dict, room_id: int, content: object):
    return client.post(
        f"/api/v1/rooms/{room_id}/messages",
        json={"content": content},
        headers=account["headers"],
    )


def _history(client: TestClient, account: dict, room_id: int, **params):
    return client.get(
        f"/api/v1/rooms/{room_id}/messages", params=params, headers=account["headers"]
    )


def test_message_endpoints_require_auth(client: TestClient) -> None:
    assert client.get("/api/v1/rooms/1/messages").status_code == 401
    assert client.post("/api/v1/rooms/1/messages", json={"content": "hi"}).status_code == 401


def test_members_can_send_and_read_messages(
    client: TestClient, alice: dict, bob: dict, user_factory
) -> None:
    charlie = user_factory("charlie")
    room = create_room(client, alice, name="Chatter")
    room_id = room["id"]
    join_room(client, bob, room_id)

    assert _history(client, alice, room_id).json() == {
        "items": [],
        "has_more": False,
        "next_before_id": None,
    }

    sent = _post_message(client, alice, room_id, "  Hello   room!  ")
    assert sent.status_code == 201, sent.text
    message = sent.json()
    assert message["content"] == "Hello   room!"
    assert message["room_id"] == room_id
    assert message["author"] == {
        "id": alice["user"]["id"],
        "username": "alice",
        "created_at": alice["user"]["created_at"],
    }
    assert "email" not in message["author"]
    assert message["created_at"]

    reply = send_message(client, bob, room_id, "Hi Alice")
    assert reply["author"]["username"] == "bob"

    history = _history(client, bob, room_id)
    assert history.status_code == 200
    data = history.json()
    assert data["has_more"] is False
    assert data["next_before_id"] is None
    assert [item["content"] for item in data["items"]] == ["Hello   room!", "Hi Alice"]
    assert [item["author"]["username"] for item in data["items"]] == ["alice", "bob"]
    assert [item["id"] for item in data["items"]] == sorted(item["id"] for item in data["items"])

    # Owners are members and can read history too.
    owner_history = _history(client, alice, room_id).json()
    assert len(owner_history["items"]) == 2

    # Non-members are forbidden from reading and sending, but the room exists.
    for response in (
        _history(client, charlie, room_id),
        _post_message(client, charlie, room_id, "Sneaking in"),
    ):
        assert response.status_code == 403
        assert response.json()["error"]["code"] == "not_a_member"

    # Leaving removes access again.
    assert client.post(f"/api/v1/rooms/{room_id}/leave", headers=bob["headers"]).status_code == 204
    after_leave = _history(client, bob, room_id)
    assert after_leave.status_code == 403
    assert after_leave.json()["error"]["code"] == "not_a_member"
    blocked_send = _post_message(client, bob, room_id, "Still here?")
    assert blocked_send.status_code == 403

    # Rejoining restores access and previous messages are still stored.
    join_room(client, bob, room_id)
    rejoined = _history(client, bob, room_id).json()
    assert [item["content"] for item in rejoined["items"]] == ["Hello   room!", "Hi Alice"]


def test_unknown_room_returns_not_found(
    client: TestClient, alice: dict
) -> None:
    reading = _history(client, alice, 99999)
    assert reading.status_code == 404
    assert reading.json()["error"]["code"] == "room_not_found"

    sending = _post_message(client, alice, 99999, "Hello?")
    assert sending.status_code == 404
    assert sending.json()["error"]["code"] == "room_not_found"


def test_message_content_validation(client: TestClient, alice: dict) -> None:
    room = create_room(client, alice, name="Validation room")
    room_id = room["id"]

    for payload, expected in (
        ({"content": ""}, 422),
        ({"content": "    \n\t  "}, 422),
        ({"content": "a" * 2001}, 422),
        ({"content": "bad\x00byte"}, 422),
        ({"content": 123}, 422),
        ({}, 422),
    ):
        response = client.post(
            f"/api/v1/rooms/{room_id}/messages", json=payload, headers=alice["headers"]
        )
        assert response.status_code == expected, payload

    multiline = "first line\nsecond line"
    ok_multiline = _post_message(client, alice, room_id, multiline)
    assert ok_multiline.status_code == 201
    assert ok_multiline.json()["content"] == multiline

    exact = "x" * 2000
    ok_exact = _post_message(client, alice, room_id, f"  {exact}  ")
    assert ok_exact.status_code == 201
    assert ok_exact.json()["content"] == exact

    # Nothing invalid was persisted.
    items = _history(client, alice, room_id).json()["items"]
    assert [item["content"] for item in items] == [multiline, exact]


def test_message_history_pagination(client: TestClient, alice: dict, bob: dict) -> None:
    room = create_room(client, alice, name="Long history")
    room_id = room["id"]
    join_room(client, bob, room_id)

    for index in range(1, 56):
        send_message(client, alice, room_id, f"message-{index:03d}")

    default_page = _history(client, bob, room_id)
    assert default_page.status_code == 200
    data = default_page.json()
    assert len(data["items"]) == 50
    assert data["has_more"] is True
    assert [item["content"] for item in data["items"]] == [
        f"message-{index:03d}" for index in range(6, 56)
    ]
    assert data["next_before_id"] == data["items"][0]["id"]

    older = _history(client, bob, room_id, before_id=data["next_before_id"])
    assert older.status_code == 200
    older_data = older.json()
    assert older_data["has_more"] is False
    assert older_data["next_before_id"] is None
    assert [item["content"] for item in older_data["items"]] == [
        f"message-{index:03d}" for index in range(1, 6)
    ]
    combined_ids = [item["id"] for item in older_data["items"]] + [
        item["id"] for item in data["items"]
    ]
    assert combined_ids == sorted(combined_ids)
    assert len(set(combined_ids)) == 55

    # Walking backwards in pages of ten.
    collected: list[str] = []
    before_id = None
    pages = 0
    while True:
        params = {"limit": 10}
        if before_id is not None:
            params["before_id"] = before_id
        page = _history(client, bob, room_id, **params).json()
        pages += 1
        assert len(page["items"]) <= 10
        assert [item["content"] for item in page["items"]] == sorted(
            item["content"] for item in page["items"]
        )
        collected = [item["content"] for item in page["items"]] + collected
        if not page["has_more"]:
            assert page["next_before_id"] is None
            break
        assert page["next_before_id"] == page["items"][0]["id"]
        before_id = page["next_before_id"]
    assert pages == 6
    assert collected == [f"message-{index:03d}" for index in range(1, 56)]

    # before_id beyond the oldest id yields an empty page.
    ancient = _history(client, bob, room_id, before_id=1).json()
    assert ancient["items"] == []
    assert ancient["has_more"] is False
    assert ancient["next_before_id"] is None

    for params in ({"limit": 0}, {"limit": 101}, {"before_id": 0}, {"limit": "abc"}):
        bad = _history(client, bob, room_id, **params)
        assert bad.status_code == 422, params


def test_messages_are_isolated_per_room(
    client: TestClient, alice: dict, bob: dict
) -> None:
    first = create_room(client, alice, name="Room one")
    second = create_room(client, alice, name="Room two")
    join_room(client, bob, first["id"])
    # Bob is deliberately not a member of the second room.

    send_message(client, alice, first["id"], "Only in room one")
    send_message(client, alice, second["id"], "Only in room two")

    assert [item["content"] for item in _history(client, alice, first["id"]).json()["items"]] == [
        "Only in room one"
    ]
    assert [item["content"] for item in _history(client, alice, second["id"]).json()["items"]] == [
        "Only in room two"
    ]
    assert [item["content"] for item in _history(client, bob, first["id"]).json()["items"]] == [
        "Only in room one"
    ]
    denied = _history(client, bob, second["id"])
    assert denied.status_code == 403
    assert denied.json()["error"]["code"] == "not_a_member"
