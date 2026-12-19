"""Chat room lifecycle, visibility, and membership tests."""

from __future__ import annotations

from fastapi.testclient import TestClient

from tests.utils import create_room, join_room


def test_room_endpoints_require_auth(client: TestClient) -> None:
    assert client.post("/api/v1/rooms", json={"name": "Lounge"}).status_code == 401
    assert client.get("/api/v1/rooms").status_code == 401
    assert client.get("/api/v1/rooms/1").status_code == 401
    assert client.patch("/api/v1/rooms/1", json={"name": "New"}).status_code == 401
    assert client.delete("/api/v1/rooms/1").status_code == 401
    assert client.post("/api/v1/rooms/1/join").status_code == 401
    assert client.post("/api/v1/rooms/1/leave").status_code == 401
    assert client.get("/api/v1/rooms/1/members").status_code == 401


def test_create_room_normalizes_fields_and_makes_owner_member(
    client: TestClient, alice: dict
) -> None:
    response = client.post(
        "/api/v1/rooms",
        json={"name": "  Design   Crew  ", "description": "  Share work in progress.  "},
        headers=alice["headers"],
    )
    assert response.status_code == 201, response.text
    room = response.json()
    assert room["name"] == "Design Crew"
    assert room["description"] == "Share work in progress."
    assert room["owner"] == {
        "id": alice["user"]["id"],
        "username": "alice",
        "created_at": alice["user"]["created_at"],
    }
    assert "email" not in room["owner"]
    assert room["member_count"] == 1
    assert room["is_member"] is True
    assert room["role"] == "owner"
    assert room["created_at"] and room["updated_at"]

    second = create_room(client, alice, name="No description", description="   ")
    assert second["description"] is None

    missing_description = client.post(
        "/api/v1/rooms", json={"name": "Plain room"}, headers=alice["headers"]
    )
    assert missing_description.status_code == 201
    assert missing_description.json()["description"] is None


def test_create_room_validation(client: TestClient, alice: dict) -> None:
    for payload in (
        {},
        {"name": ""},
        {"name": "a"},
        {"name": "   "},
        {"name": "x" * 61},
        {"name": "Valid", "description": "d" * 281},
        {"name": 123},
    ):
        response = client.post("/api/v1/rooms", json=payload, headers=alice["headers"])
        assert response.status_code == 422, payload
        assert response.json()["error"]["code"] == "validation_error"


def test_duplicate_room_names_are_case_insensitive(
    client: TestClient, alice: dict, bob: dict
) -> None:
    create_room(client, alice, name="Design Crew")
    for other, name in ((alice, "design crew"), (bob, "  DESIGN    CREW  ")):
        response = client.post(
            "/api/v1/rooms", json={"name": name}, headers=other["headers"]
        )
        assert response.status_code == 409, response.text
        body = response.json()
        assert body["error"]["code"] == "room_name_taken"


def test_list_and_get_rooms_for_members_and_visitors(
    client: TestClient, alice: dict, bob: dict
) -> None:
    alpha = create_room(client, alice, name="Alpha")
    beta = create_room(client, alice, name="Beta", description="Second room")

    page_one = client.get("/api/v1/rooms?page=1&page_size=1", headers=alice["headers"])
    assert page_one.status_code == 200
    data = page_one.json()
    assert data["total"] == 2
    assert data["pages"] == 2
    assert [room["id"] for room in data["items"]] == [beta["id"]]
    assert data["items"][0]["is_member"] is True
    assert data["items"][0]["role"] == "owner"

    page_two = client.get("/api/v1/rooms?page=2&page_size=1", headers=alice["headers"]).json()
    assert [room["id"] for room in page_two["items"]] == [alpha["id"]]

    empty_page = client.get("/api/v1/rooms?page=3&page_size=1", headers=alice["headers"]).json()
    assert empty_page["items"] == []

    visitor_view = client.get("/api/v1/rooms?page_size=100", headers=bob["headers"]).json()
    assert visitor_view["total"] == 2
    for room in visitor_view["items"]:
        assert room["is_member"] is False
        assert room["role"] is None
        assert room["member_count"] == 1
        assert room["owner"]["username"] == "alice"

    visitor_room = client.get(f"/api/v1/rooms/{beta['id']}", headers=bob["headers"])
    assert visitor_room.status_code == 200
    assert visitor_room.json()["is_member"] is False
    assert visitor_room.json()["description"] == "Second room"

    missing = client.get("/api/v1/rooms/99999", headers=bob["headers"])
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "room_not_found"

    invalid = client.get("/api/v1/rooms/0", headers=bob["headers"])
    assert invalid.status_code == 422

    for query in ("page=0", "page_size=0", "page_size=101"):
        bad = client.get(f"/api/v1/rooms?{query}", headers=bob["headers"])
        assert bad.status_code == 422


def test_join_and_leave_membership(
    client: TestClient, alice: dict, bob: dict, user_factory
) -> None:
    charlie = user_factory("charlie")
    room = create_room(client, alice, name="General")
    room_id = room["id"]

    joined = client.post(f"/api/v1/rooms/{room_id}/join", headers=bob["headers"])
    assert joined.status_code == 200, joined.text
    joined_room = joined.json()
    assert joined_room["is_member"] is True
    assert joined_room["role"] == "member"
    assert joined_room["member_count"] == 2

    again = client.post(f"/api/v1/rooms/{room_id}/join", headers=bob["headers"])
    assert again.status_code == 200
    assert again.json()["member_count"] == 2
    assert again.json()["role"] == "member"

    owner_join = client.post(f"/api/v1/rooms/{room_id}/join", headers=alice["headers"])
    assert owner_join.status_code == 200
    assert owner_join.json()["role"] == "owner"
    assert owner_join.json()["member_count"] == 2

    bob_view = client.get(f"/api/v1/rooms/{room_id}", headers=bob["headers"]).json()
    assert bob_view["is_member"] is True
    assert bob_view["member_count"] == 2

    owner_leave = client.post(f"/api/v1/rooms/{room_id}/leave", headers=alice["headers"])
    assert owner_leave.status_code == 409
    assert owner_leave.json()["error"]["code"] == "owner_cannot_leave"

    non_member_leave = client.post(f"/api/v1/rooms/{room_id}/leave", headers=charlie["headers"])
    assert non_member_leave.status_code == 403
    assert non_member_leave.json()["error"]["code"] == "not_a_member"

    left = client.post(f"/api/v1/rooms/{room_id}/leave", headers=bob["headers"])
    assert left.status_code == 204
    assert left.content == b""

    after_leave = client.get(f"/api/v1/rooms/{room_id}", headers=bob["headers"]).json()
    assert after_leave["is_member"] is False
    assert after_leave["role"] is None
    assert after_leave["member_count"] == 1

    leave_twice = client.post(f"/api/v1/rooms/{room_id}/leave", headers=bob["headers"])
    assert leave_twice.status_code == 403
    assert leave_twice.json()["error"]["code"] == "not_a_member"

    missing_join = client.post("/api/v1/rooms/99999/join", headers=bob["headers"])
    assert missing_join.status_code == 404
    assert missing_join.json()["error"]["code"] == "room_not_found"
    missing_leave = client.post("/api/v1/rooms/99999/leave", headers=bob["headers"])
    assert missing_leave.status_code == 404


def test_members_listing_puts_owner_first(
    client: TestClient, alice: dict, bob: dict, user_factory
) -> None:
    charlie = user_factory("charlie")
    dave = user_factory("dave")
    room = create_room(client, alice, name="Members test")
    room_id = room["id"]
    join_room(client, bob, room_id)
    join_room(client, charlie, room_id)
    join_room(client, charlie, room_id)  # idempotent

    response = client.get(f"/api/v1/rooms/{room_id}/members", headers=bob["headers"])
    assert response.status_code == 200
    members = response.json()
    assert [member["user"]["username"] for member in members] == [
        "alice",
        "bob",
        "charlie",
    ]
    assert [member["role"] for member in members] == ["owner", "member", "member"]
    for member in members:
        assert set(member) == {"user", "role", "joined_at"}
        assert set(member["user"]) == {"id", "username", "created_at"}
        assert member["joined_at"]

    # Room member lists are visible to any authenticated viewer.
    visitor = client.get(f"/api/v1/rooms/{room_id}/members", headers=dave["headers"])
    assert visitor.status_code == 200
    assert len(visitor.json()) == 3

    missing = client.get("/api/v1/rooms/99999/members", headers=alice["headers"])
    assert missing.status_code == 404


def test_update_room_owner_only(
    client: TestClient, alice: dict, bob: dict, user_factory
) -> None:
    charlie = user_factory("charlie")
    room = create_room(client, alice, name="Original", description="First")
    room_id = room["id"]
    join_room(client, bob, room_id)
    other_room = create_room(client, bob, name="Taken Name")

    updated = client.patch(
        f"/api/v1/rooms/{room_id}",
        json={"name": "  Renamed   Room ", "description": "  Fresh details  "},
        headers=alice["headers"],
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["name"] == "Renamed Room"
    assert updated.json()["description"] == "Fresh details"
    assert updated.json()["role"] == "owner"

    recased = client.patch(
        f"/api/v1/rooms/{room_id}", json={"name": "renamed room"}, headers=alice["headers"]
    )
    assert recased.status_code == 200
    assert recased.json()["name"] == "renamed room"

    cleared = client.patch(
        f"/api/v1/rooms/{room_id}", json={"description": None}, headers=alice["headers"]
    )
    assert cleared.status_code == 200
    assert cleared.json()["description"] is None

    conflict = client.patch(
        f"/api/v1/rooms/{room_id}",
        json={"name": other_room["name"].upper()},
        headers=alice["headers"],
    )
    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "room_name_taken"

    for payload in ({"name": None}, {"name": "a"}, {"name": "x" * 61}, {"description": "d" * 281}):
        bad = client.patch(f"/api/v1/rooms/{room_id}", json=payload, headers=alice["headers"])
        assert bad.status_code == 422, payload

    for other in (bob, charlie):
        forbidden = client.patch(
            f"/api/v1/rooms/{room_id}", json={"name": "Hijacked"}, headers=other["headers"]
        )
        assert forbidden.status_code == 403
        assert forbidden.json()["error"]["code"] == "not_room_owner"

    missing = client.patch(
        "/api/v1/rooms/99999", json={"name": "Ghost"}, headers=alice["headers"]
    )
    assert missing.status_code == 404


def test_delete_room_owner_only_and_name_reuse(
    client: TestClient, alice: dict, bob: dict
) -> None:
    from tests.utils import send_message

    room = create_room(client, alice, name="Temporary", description="Will go")
    room_id = room["id"]
    join_room(client, bob, room_id)
    send_message(client, alice, room_id, "Goodbye soon")
    second = create_room(client, alice, name="Second room")

    forbidden = client.delete(f"/api/v1/rooms/{room_id}", headers=bob["headers"])
    assert forbidden.status_code == 403
    assert forbidden.json()["error"]["code"] == "not_room_owner"

    deleted = client.delete(f"/api/v1/rooms/{room_id}", headers=alice["headers"])
    assert deleted.status_code == 204
    assert deleted.content == b""

    assert client.get(f"/api/v1/rooms/{room_id}", headers=alice["headers"]).status_code == 404
    assert client.get(f"/api/v1/rooms/{room_id}/members", headers=alice["headers"]).status_code == 404
    assert (
        client.get(f"/api/v1/rooms/{room_id}/messages", headers=alice["headers"]).status_code == 404
    )
    assert (
        client.post(f"/api/v1/rooms/{room_id}/messages", json={"content": "hi"}, headers=alice["headers"]).status_code
        == 404
    )
    assert client.post(f"/api/v1/rooms/{room_id}/join", headers=bob["headers"]).status_code == 404
    assert client.delete(f"/api/v1/rooms/{room_id}", headers=alice["headers"]).status_code == 404
    assert client.delete(f"/api/v1/rooms/{room_id}", headers=bob["headers"]).status_code == 404

    listing = client.get("/api/v1/rooms", headers=alice["headers"]).json()
    assert [item["id"] for item in listing["items"]] == [second["id"]]

    reused = create_room(client, bob, name="temporary")
    assert reused["name"] == "temporary"
    assert reused["owner"]["username"] == "bob"


def test_rooms_are_discoverable_when_created_by_others(
    client: TestClient, alice: dict, bob: dict
) -> None:
    room = create_room(client, bob, name="Bob's lounge", description="Open to all")
    listing = client.get("/api/v1/rooms", headers=alice["headers"]).json()
    found = next(item for item in listing["items"] if item["id"] == room["id"])
    assert found["is_member"] is False
    assert found["owner"]["username"] == "bob"
    assert found["description"] == "Open to all"
