"""In-process WebSocket connection registry and room broadcaster."""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field
from typing import Any

from fastapi import WebSocket

from app.schemas.user import UserPublic

logger = logging.getLogger("linktalk.realtime")

# Application-specific close codes (the 4000–4999 range is reserved for apps).
WS_UNAUTHORIZED = 4401
WS_FORBIDDEN = 4403
WS_ROOM_NOT_FOUND = 4404
WS_ROOM_DELETED = 4004
WS_MEMBER_LEFT = 4003


def make_event(event_type: str, data: Any = None) -> dict[str, Any]:
    """Build a WebSocket event envelope."""
    return {"type": event_type, "data": data}


@dataclass(eq=False)
class Connection:
    """A single authenticated WebSocket attached to one room."""

    websocket: WebSocket
    room_id: int
    user: UserPublic
    send_lock: asyncio.Lock = field(default_factory=asyncio.Lock)


class ConnectionManager:
    """Track live sockets per room and fan out events.

    One user may have several tabs open, so a room holds a ``set`` of
    connections while presence information is deduplicated per user.
    """

    def __init__(self) -> None:
        self._rooms: dict[int, set[Connection]] = {}
        self._lock = asyncio.Lock()

    # ------------------------------------------------------------------ reads
    def connection_count(self, room_id: int) -> int:
        return len(self._rooms.get(room_id, ()))

    def online_users(self, room_id: int) -> list[UserPublic]:
        """Return unique users currently connected to a room, sorted by name."""
        return self._online_users_unlocked(room_id)

    def _online_users_unlocked(self, room_id: int) -> list[UserPublic]:
        unique: dict[int, UserPublic] = {}
        for connection in self._rooms.get(room_id, ()):
            unique.setdefault(connection.user.id, connection.user)
        return sorted(unique.values(), key=lambda user: (user.username.casefold(), user.id))

    def _event_for_presence(self, room_id: int) -> dict[str, Any]:
        return make_event(
            "presence",
            {
                "room_id": room_id,
                "online_users": [
                    user.model_dump(mode="json") for user in self._online_users_unlocked(room_id)
                ],
            },
        )

    # ------------------------------------------------------------ connections
    async def connect(
        self, *, room_id: int, websocket: WebSocket, user: UserPublic
    ) -> Connection:
        """Register an already-accepted WebSocket and announce the presence."""
        connection = Connection(websocket=websocket, room_id=room_id, user=user)
        async with self._lock:
            self._rooms.setdefault(room_id, set()).add(connection)
            online = self._online_users_unlocked(room_id)

        await self._send_event(
            connection,
            make_event(
                "connected",
                {
                    "room_id": room_id,
                    "user": user.model_dump(mode="json"),
                    "online_users": [item.model_dump(mode="json") for item in online],
                },
            ),
        )
        await self.broadcast_presence(room_id)
        return connection

    async def disconnect(self, connection: Connection) -> None:
        """Remove a socket and notify the room when its presence changed."""
        removed = await self._remove(connection)
        if removed:
            await self.broadcast_presence(connection.room_id)

    async def _remove(self, connection: Connection) -> bool:
        async with self._lock:
            room = self._rooms.get(connection.room_id)
            if room is None or connection not in room:
                return False
            room.discard(connection)
            if not room:
                self._rooms.pop(connection.room_id, None)
            return True

    # ---------------------------------------------------------------- sending
    async def send_event(self, connection: Connection, event: dict[str, Any]) -> bool:
        """Send one event to a single connection; failures never propagate."""
        return await self._send_event(connection, event)

    async def _send_event(self, connection: Connection, event: dict[str, Any]) -> bool:
        try:
            async with connection.send_lock:
                await connection.websocket.send_json(event)
            return True
        except Exception:  # socket closed, disconnected, or event loop shutting down
            return False

    async def broadcast(
        self,
        room_id: int,
        event: dict[str, Any],
        *,
        exclude: Connection | None = None,
    ) -> int:
        """Send an event to every connection in a room except ``exclude``."""
        async with self._lock:
            targets = [
                connection
                for connection in self._rooms.get(room_id, ())
                if connection is not exclude
            ]
        if not targets:
            return 0
        results = await asyncio.gather(
            *(self._send_event(connection, event) for connection in targets)
        )
        return sum(1 for delivered in results if delivered)

    async def send_to_user(
        self, room_id: int, user_id: int, event: dict[str, Any]
    ) -> int:
        """Send an event to every open tab of one user in a room."""
        async with self._lock:
            targets = [
                connection
                for connection in self._rooms.get(room_id, ())
                if connection.user.id == user_id
            ]
        if not targets:
            return 0
        results = await asyncio.gather(
            *(self._send_event(connection, event) for connection in targets)
        )
        return sum(1 for delivered in results if delivered)

    async def broadcast_presence(self, room_id: int) -> None:
        """Broadcast the current online user list for a room."""
        async with self._lock:
            targets = list(self._rooms.get(room_id, ()))
            if not targets:
                return
            event = self._event_for_presence(room_id)
        await asyncio.gather(*(self._send_event(connection, event) for connection in targets))

    # --------------------------------------------------------------- closures
    async def close_room(
        self, room_id: int, *, code: int = WS_ROOM_DELETED, reason: str = "Room was deleted"
    ) -> None:
        """Notify and close every connection in a room (used on room deletion)."""
        async with self._lock:
            connections = list(self._rooms.pop(room_id, ()))
        if not connections:
            return
        deleted_event = make_event("room_deleted", {"room_id": room_id})
        await asyncio.gather(
            *(self._send_event(connection, deleted_event) for connection in connections)
        )
        await asyncio.gather(
            *(
                _safe_close(connection.websocket, code=code, reason=reason)
                for connection in connections
            )
        )

    async def close_user_in_room(
        self,
        room_id: int,
        user_id: int,
        *,
        code: int = WS_MEMBER_LEFT,
        reason: str = "You left the room",
    ) -> int:
        """Detach and close all of a user's sockets in a room (used on leave)."""
        async with self._lock:
            room = self._rooms.get(room_id)
            if not room:
                return 0
            targets = [
                connection for connection in list(room) if connection.user.id == user_id
            ]
            for connection in targets:
                room.discard(connection)
            if not room:
                self._rooms.pop(room_id, None)

        if not targets:
            return 0
        await self.broadcast_presence(room_id)
        await asyncio.gather(
            *(
                _safe_close(connection.websocket, code=code, reason=reason)
                for connection in targets
            )
        )
        return len(targets)


async def _safe_close(websocket: WebSocket, *, code: int, reason: str) -> None:
    try:
        await websocket.close(code=code, reason=reason)
    except Exception:
        logger.debug("WebSocket was already closed while closing with code %s", code)
