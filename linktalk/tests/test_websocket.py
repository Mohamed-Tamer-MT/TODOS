"""WebSocket tests: auth, presence, messaging, typing, and room events."""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.core.security import create_access_token
from tests.utils import create_room, join_room, recv_until, send_message, ws_url


def _assert_online(event: dict, expected: set[int], *, unique: bool = True) -> None:
    assert event["type"] in {"connected", "presence"}
    users = event["data"]["online_users"]
    ids = [user["id"] for user in users]
    assert set(ids) == expected, (ids, expected)
    if unique:
        assert len(ids) == len(expected)
    for user in users:
        assert set(user) == {"id", "username", "created_at"}


def _receive_initial(ws, expected_online: set[int], *, username: str | None = None) -> tuple[dict, dict]:
    """Consume the initial ``connected`` + ``presence`` burst on a new socket."""
    connected = None
    presence = None
    for _ in range(6):
        if connected is not None and presence is not None:
            break
        event = ws.receive_json()
        if event["type"] == "connected":
            assert connected is None
            connected = event
            assert event["data"]["room_id"]
            if username is not None:
                assert event["data"]["user"]["username"] == username
            _assert_online(event, expected_online)
        elif event["type"] == "presence":
            assert presence is None
            presence = event
            _assert_online(event, expected_online)
        else:
            raise AssertionError(f"Unexpected handshake event: {event}")
    assert connected is not None and presence is not None, "Handshake events were incomplete"
    return connected, presence


def _expect_ws_close(client: TestClient, url: str, expected_code: int, **kwargs) -> None:
    with pytest.raises(WebSocketDisconnect) as excinfo:
        with client.websocket_connect(url, **kwargs) as ws:
            ws.receive_json()
    assert excinfo.value.code == expected_code


def test_websocket_rejects_bad_credentials_and_access(
    client: TestClient, alice: dict, bob: dict, user_factory, settings
) -> None:
    charlie = user_factory("charlie")
    room = create_room(client, alice, name="Guarded")
    room_id = room["id"]

    # Missing, malformed, forged, expired, and orphaned tokens.
    _expect_ws_close(client, ws_url(room_id), 4401)
    _expect_ws_close(client, ws_url(room_id, "not-a-jwt"), 4401)

    expired = create_access_token(
        alice["user"]["id"],
        secret_key=settings.secret_key,
        expires_delta=timedelta(seconds=-5),
    )
    _expect_ws_close(client, ws_url(room_id, expired), 4401)

    forged = create_access_token(
        alice["user"]["id"],
        secret_key=settings.secret_key + "-wrong",
        expires_minutes=5,
    )
    _expect_ws_close(client, ws_url(room_id, forged), 4401)

    ghost = create_access_token(999_999, secret_key=settings.secret_key, expires_minutes=5)
    _expect_ws_close(client, ws_url(room_id, ghost), 4401)

    # Valid account, but not a member of the room.
    _expect_ws_close(client, ws_url(room_id, charlie["token"]), 4403)

    # Members cannot connect to a room that does not exist.
    _expect_ws_close(client, ws_url(999_999, alice["token"]), 4404)
    _expect_ws_close(client, ws_url(999_999, bob["token"]), 4404)

    # A non-member still cannot connect even after the room exists.
    join_room(client, bob, room_id)
    with client.websocket_connect(ws_url(room_id, bob["token"])) as ws:
        _receive_initial(ws, {bob["user"]["id"]}, username="bob")


def test_websocket_auth_methods_and_precedence(
    client: TestClient, alice: dict
) -> None:
    room = create_room(client, alice, name="Auth methods")
    room_id = room["id"]
    alice_id = alice["user"]["id"]

    # 1. Query parameter (CLI/debug friendly).
    with client.websocket_connect(ws_url(room_id, alice["token"])) as ws:
        _receive_initial(ws, {alice_id}, username="alice")

    # 2. Subprotocol pair ["bearer", token] (the browser frontend path).
    with client.websocket_connect(
        ws_url(room_id), subprotocols=["bearer", alice["token"]]
    ) as ws:
        _receive_initial(ws, {alice_id}, username="alice")
        assert ws.accepted_subprotocol == "bearer"

    # 3. Authorization header. It takes priority over a bad query token.
    with client.websocket_connect(
        ws_url(room_id, "bad-token"),
        headers={"Authorization": f"Bearer {alice['token']}"},
    ) as ws:
        _receive_initial(ws, {alice_id}, username="alice")

    # The subprotocol path also takes priority over the query parameter.
    with client.websocket_connect(
        ws_url(room_id, "bad-token"), subprotocols=["bearer", alice["token"]]
    ) as ws:
        _receive_initial(ws, {alice_id}, username="alice")

    # A non-bearer subprotocol pair is ignored, then the query token is used.
    with client.websocket_connect(
        ws_url(room_id, alice["token"]), subprotocols=["chat", "v1"]
    ) as ws:
        _receive_initial(ws, {alice_id}, username="alice")


def test_realtime_presence_typing_ping_and_messages(
    client: TestClient, alice: dict, bob: dict
) -> None:
    room = create_room(client, alice, name="Realtime")
    room_id = room["id"]
    join_room(client, bob, room_id)
    alice_id = alice["user"]["id"]
    bob_id = bob["user"]["id"]

    with client.websocket_connect(ws_url(room_id, alice["token"])) as ws_alice:
        connected, _ = _receive_initial(ws_alice, {alice_id}, username="alice")
        assert connected["data"]["room_id"] == room_id

        with client.websocket_connect(ws_url(room_id, bob["token"])) as ws_bob:
            _receive_initial(ws_bob, {alice_id, bob_id}, username="bob")

            presence_for_alice = recv_until(ws_alice, "presence")
            assert presence_for_alice["data"]["room_id"] == room_id
            _assert_online(presence_for_alice, {alice_id, bob_id})

            # Typing indicator reaches other members only.
            ws_bob.send_json({"type": "typing", "is_typing": True})
            typing_on = recv_until(ws_alice, "typing")
            assert typing_on["data"]["room_id"] == room_id
            assert typing_on["data"]["is_typing"] is True
            assert typing_on["data"]["user"]["id"] == bob_id
            assert typing_on["data"]["user"]["username"] == "bob"

            ws_bob.send_json({"type": "typing", "is_typing": False})
            typing_off = recv_until(ws_alice, "typing")
            assert typing_off["data"]["is_typing"] is False
            assert typing_off["data"]["user"]["id"] == bob_id

            # Ping/pong is direct and does not disturb the other member.
            ws_bob.send_json({"type": "ping"})
            pong = recv_until(ws_bob, "pong")
            timestamp = datetime.fromisoformat(pong["data"]["timestamp"])
            assert timestamp.tzinfo is not None

            # A WebSocket message is persisted and broadcast to everyone.
            ws_bob.send_json({"type": "message", "content": "  Hello from Bob  "})
            message_for_bob = recv_until(ws_bob, "message")
            message_for_alice = recv_until(ws_alice, "message")
            assert message_for_bob == message_for_alice
            payload = message_for_alice["data"]
            assert payload["room_id"] == room_id
            assert payload["content"] == "Hello from Bob"
            assert payload["author"]["id"] == bob_id
            assert payload["author"]["username"] == "bob"
            assert "email" not in payload["author"]

            # A message sent over REST fans out through the same manager.
            rest_message = send_message(client, alice, room_id, "REST broadcast")
            rest_for_alice = recv_until(ws_alice, "message")
            rest_for_bob = recv_until(ws_bob, "message")
            assert rest_for_alice == rest_for_bob
            assert rest_for_alice["data"]["id"] == rest_message["id"]
            assert rest_for_alice["data"]["content"] == "REST broadcast"
            assert rest_for_alice["data"]["author"]["id"] == alice_id

            ws_bob.send_json({"type": "message", "content": "Second live message"})
            second_bob = recv_until(ws_bob, "message")
            second_alice = recv_until(ws_alice, "message")
            assert second_bob == second_alice
            assert second_bob["data"]["content"] == "Second live message"

    history = client.get(
        f"/api/v1/rooms/{room_id}/messages", headers=bob["headers"]
    ).json()
    assert [item["content"] for item in history["items"]] == [
        "Hello from Bob",
        "REST broadcast",
        "Second live message",
    ]
    assert [item["author"]["username"] for item in history["items"]] == [
        "bob",
        "alice",
        "bob",
    ]


def test_presence_deduplicates_tabs_and_updates_on_disconnect(
    client: TestClient, alice: dict, bob: dict
) -> None:
    room = create_room(client, alice, name="Multi tab")
    room_id = room["id"]
    join_room(client, bob, room_id)
    alice_id = alice["user"]["id"]
    bob_id = bob["user"]["id"]

    with client.websocket_connect(ws_url(room_id, alice["token"])) as ws_alice_one:
        _receive_initial(ws_alice_one, {alice_id}, username="alice")

        with client.websocket_connect(ws_url(room_id, bob["token"])) as ws_bob:
            _receive_initial(ws_bob, {alice_id, bob_id}, username="bob")
            _assert_online(recv_until(ws_alice_one, "presence"), {alice_id, bob_id})

            with client.websocket_connect(ws_url(room_id, alice["token"])) as ws_alice_two:
                _receive_initial(ws_alice_two, {alice_id, bob_id}, username="alice")
                _assert_online(recv_until(ws_alice_one, "presence"), {alice_id, bob_id})
                _assert_online(recv_until(ws_bob, "presence"), {alice_id, bob_id})

                # Both of Alice's tabs receive broadcasts, and presence stays deduplicated.
                sent = send_message(client, bob, room_id, "Hello every tab")
                for socket in (ws_alice_one, ws_alice_two, ws_bob):
                    event = recv_until(socket, "message")
                    assert event["data"]["id"] == sent["id"]
                    assert event["data"]["content"] == "Hello every tab"

            # Closing Alice's second tab keeps her online through the first tab.
            _assert_online(recv_until(ws_alice_one, "presence"), {alice_id, bob_id})
            _assert_online(recv_until(ws_bob, "presence"), {alice_id, bob_id})

        # Closing Bob's only tab updates Alice's view.
        remaining = recv_until(ws_alice_one, "presence")
        _assert_online(remaining, {alice_id})


def test_websocket_error_events_keep_connection_alive(
    client: TestClient, alice: dict
) -> None:
    room = create_room(client, alice, name="Errors")
    room_id = room["id"]
    alice_id = alice["user"]["id"]

    with client.websocket_connect(ws_url(room_id, alice["token"])) as ws:
        _receive_initial(ws, {alice_id}, username="alice")

        ws.send_json({"type": "ping"})
        assert recv_until(ws, "pong")["data"]["timestamp"]

        ws.send_text("{not valid json")
        error = recv_until(ws, "error")
        assert error["data"]["code"] == "invalid_json"

        ws.send_text("[1, 2, 3]")
        error = recv_until(ws, "error")
        assert error["data"]["code"] == "invalid_event"

        ws.send_json({"type": "does_not_exist"})
        error = recv_until(ws, "error")
        assert error["data"]["code"] == "unsupported_event"
        assert "does_not_exist" in error["data"]["message"]

        ws.send_json({"type": "message", "content": "   "})
        error = recv_until(ws, "error")
        assert error["data"]["code"] == "validation_error"
        assert error["data"]["details"]
        assert error["data"]["details"][0]["field"] == "content"

        ws.send_json({"type": "message", "content": "x" * 2001})
        error = recv_until(ws, "error")
        assert error["data"]["code"] == "validation_error"

        ws.send_json({"type": "message"})
        error = recv_until(ws, "error")
        assert error["data"]["code"] == "validation_error"

        ws.send_json({"type": "typing", "is_typing": "yes"})
        error = recv_until(ws, "error")
        assert error["data"]["code"] == "validation_error"
        assert "is_typing" in error["data"]["message"]

        ws.send_bytes(b'{"type": "ping"}')
        error = recv_until(ws, "error")
        assert error["data"]["code"] == "invalid_frame"

        ws.send_text("x" * (64 * 1024 + 10))
        error = recv_until(ws, "error")
        assert error["data"]["code"] == "frame_too_large"

        # The connection survives every error above.
        ws.send_json({"type": "ping"})
        assert recv_until(ws, "pong")["data"]["timestamp"]

    history = client.get(f"/api/v1/rooms/{room_id}/messages", headers=alice["headers"])
    assert history.status_code == 200
    assert history.json()["items"] == []


def test_room_update_broadcast_and_permissions(
    client: TestClient, alice: dict, bob: dict
) -> None:
    room = create_room(client, alice, name="Before", description="Old")
    room_id = room["id"]
    join_room(client, bob, room_id)
    alice_id = alice["user"]["id"]
    bob_id = bob["user"]["id"]

    with client.websocket_connect(ws_url(room_id, alice["token"])) as ws_alice:
        _receive_initial(ws_alice, {alice_id}, username="alice")
        with client.websocket_connect(ws_url(room_id, bob["token"])) as ws_bob:
            _receive_initial(ws_bob, {alice_id, bob_id}, username="bob")
            _assert_online(recv_until(ws_alice, "presence"), {alice_id, bob_id})

            updated = client.patch(
                f"/api/v1/rooms/{room_id}",
                json={"name": "After", "description": "New details"},
                headers=alice["headers"],
            )
            assert updated.status_code == 200

            for socket in (ws_alice, ws_bob):
                event = recv_until(socket, "room_updated")
                assert event["data"]["id"] == room_id
                assert event["data"]["name"] == "After"
                assert event["data"]["description"] == "New details"
                assert event["data"]["updated_at"]

            # A non-owner update fails and produces no broadcast.
            forbidden = client.patch(
                f"/api/v1/rooms/{room_id}",
                json={"name": "Hijacked"},
                headers=bob["headers"],
            )
            assert forbidden.status_code == 403
            ws_bob.send_json({"type": "ping"})
            assert recv_until(ws_bob, "pong")["type"] == "pong"
            ws_alice.send_json({"type": "ping"})
            assert recv_until(ws_alice, "pong")["type"] == "pong"


def test_join_and_leave_events_and_member_disconnect(
    client: TestClient, alice: dict, user_factory
) -> None:
    charlie = user_factory("charlie")
    room = create_room(client, alice, name="Membership events")
    room_id = room["id"]
    alice_id = alice["user"]["id"]
    charlie_id = charlie["user"]["id"]

    with client.websocket_connect(ws_url(room_id, alice["token"])) as ws_alice:
        _receive_initial(ws_alice, {alice_id}, username="alice")

        joined = join_room(client, charlie, room_id)
        assert joined["member_count"] == 2
        join_event = recv_until(ws_alice, "member_joined")
        assert join_event["data"]["room_id"] == room_id
        assert join_event["data"]["member_count"] == 2
        assert join_event["data"]["user"]["id"] == charlie_id
        assert join_event["data"]["user"]["username"] == "charlie"

        with client.websocket_connect(ws_url(room_id, charlie["token"])) as ws_charlie:
            _receive_initial(ws_charlie, {alice_id, charlie_id}, username="charlie")
            _assert_online(recv_until(ws_alice, "presence"), {alice_id, charlie_id})

            left = client.post(
                f"/api/v1/rooms/{room_id}/leave", headers=charlie["headers"]
            )
            assert left.status_code == 204

            presence_after = recv_until(ws_alice, "presence")
            _assert_online(presence_after, {alice_id})
            assert presence_after["data"]["room_id"] == room_id

            leave_event = recv_until(ws_alice, "member_left")
            assert leave_event["data"]["room_id"] == room_id
            assert leave_event["data"]["member_count"] == 1
            assert leave_event["data"]["user"]["id"] == charlie_id

            with pytest.raises(WebSocketDisconnect) as excinfo:
                ws_charlie.receive_json()
            assert excinfo.value.code == 4003

        # Charlie lost both REST and WebSocket access.
        denied_history = client.get(
            f"/api/v1/rooms/{room_id}/messages", headers=charlie["headers"]
        )
        assert denied_history.status_code == 403
        _expect_ws_close(client, ws_url(room_id, charlie["token"]), 4403)

        members = client.get(
            f"/api/v1/rooms/{room_id}/members", headers=alice["headers"]
        ).json()
        assert [member["user"]["username"] for member in members] == ["alice"]


def test_room_deletion_notifies_members_and_closes_sockets(
    client: TestClient, alice: dict, bob: dict
) -> None:
    room = create_room(client, alice, name="Doomed")
    room_id = room["id"]
    join_room(client, bob, room_id)
    alice_id = alice["user"]["id"]
    bob_id = bob["user"]["id"]
    send_message(client, alice, room_id, "Before deletion")

    with client.websocket_connect(ws_url(room_id, alice["token"])) as ws_alice:
        _receive_initial(ws_alice, {alice_id}, username="alice")
        with client.websocket_connect(ws_url(room_id, bob["token"])) as ws_bob:
            _receive_initial(ws_bob, {alice_id, bob_id}, username="bob")
            _assert_online(recv_until(ws_alice, "presence"), {alice_id, bob_id})

            forbidden = client.delete(f"/api/v1/rooms/{room_id}", headers=bob["headers"])
            assert forbidden.status_code == 403
            ws_alice.send_json({"type": "ping"})
            assert recv_until(ws_alice, "pong")["type"] == "pong"

            deleted = client.delete(f"/api/v1/rooms/{room_id}", headers=alice["headers"])
            assert deleted.status_code == 204

            for socket in (ws_alice, ws_bob):
                event = socket.receive_json()
                assert event["type"] == "room_deleted"
                assert event["data"]["room_id"] == room_id
                with pytest.raises(WebSocketDisconnect) as excinfo:
                    socket.receive_json()
                assert excinfo.value.code == 4004

    assert client.get(f"/api/v1/rooms/{room_id}", headers=alice["headers"]).status_code == 404
    listing = client.get("/api/v1/rooms", headers=alice["headers"]).json()
    assert all(item["id"] != room_id for item in listing["items"])
    _expect_ws_close(client, ws_url(room_id, alice["token"]), 4404)
    _expect_ws_close(client, ws_url(room_id, bob["token"]), 4404)


def test_owner_cannot_leave_and_socket_stays_connected(
    client: TestClient, alice: dict
) -> None:
    room = create_room(client, alice, name="Owner stays")
    room_id = room["id"]
    alice_id = alice["user"]["id"]

    with client.websocket_connect(ws_url(room_id, alice["token"])) as ws:
        _receive_initial(ws, {alice_id}, username="alice")

        response = client.post(f"/api/v1/rooms/{room_id}/leave", headers=alice["headers"])
        assert response.status_code == 409
        assert response.json()["error"]["code"] == "owner_cannot_leave"

        ws.send_json({"type": "ping"})
        pong = recv_until(ws, "pong")
        assert pong["data"]["timestamp"]

        members = client.get(
            f"/api/v1/rooms/{room_id}/members", headers=alice["headers"]
        ).json()
        assert [member["user"]["username"] for member in members] == ["alice"]
