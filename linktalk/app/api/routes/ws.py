"""WebSocket endpoint for real-time room messaging, typing, and presence."""

from __future__ import annotations

import json
import logging
from typing import Any

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from pydantic import ValidationError
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.core.exceptions import ForbiddenError, NotFoundError
from app.core.security import TokenError, decode_access_token
from app.db.base import utcnow
from app.models.user import User
from app.realtime.manager import (
    WS_FORBIDDEN,
    WS_ROOM_NOT_FOUND,
    WS_UNAUTHORIZED,
    Connection,
    ConnectionManager,
    make_event,
)
from app.schemas.message import MessageCreate
from app.schemas.user import UserPublic
from app.services import chat_service

logger = logging.getLogger("linktalk.ws")

router = APIRouter(tags=["realtime"])

MAX_FRAME_BYTES = 64 * 1024


def extract_ws_auth(websocket: WebSocket) -> tuple[str | None, str | None]:
    """Extract a token and optional subprotocol from a WebSocket handshake.

    Priority:
    1. ``Authorization: Bearer <token>`` header (non-browser clients).
    2. Subprotocol pair ``["bearer", "<token>"]`` (the browser UI uses this so
       tokens never appear in URLs or access logs).
    3. ``?token=<token>`` query parameter (simple CLI/debug clients).
    """
    authorization = websocket.headers.get("authorization", "")
    if authorization.lower().startswith("bearer "):
        token = authorization[7:].strip()
        if token:
            return token, None

    raw_protocols = websocket.headers.get("sec-websocket-protocol", "")
    protocols = [part.strip() for part in raw_protocols.split(",") if part.strip()]
    if len(protocols) >= 2 and protocols[0] == "bearer":
        return protocols[1], "bearer"

    token = (websocket.query_params.get("token") or "").strip()
    if token:
        return token, None
    return None, None


async def _close(websocket: WebSocket, code: int, reason: str) -> None:
    try:
        await websocket.close(code=code, reason=reason)
    except RuntimeError:
        pass


def _validation_error_event(exc: ValidationError) -> dict[str, Any]:
    details = []
    for error in exc.errors(include_url=False, include_context=False, include_input=False):
        location = [str(part) for part in error.get("loc", ())]
        details.append(
            {
                "field": ".".join(location) or "event",
                "message": str(error.get("msg", "Invalid value")),
                "type": str(error.get("type", "value_error")),
            }
        )
    return make_event(
        "error",
        {
            "code": "validation_error",
            "message": "The event payload is invalid.",
            "details": details,
        },
    )


async def _handle_event(
    *,
    raw_text: str,
    connection: Connection,
    manager: ConnectionManager,
    session_factory: async_sessionmaker[AsyncSession],
    websocket: WebSocket,
) -> bool:
    """Process one client frame. Returns ``False`` when the socket must close."""
    if len(raw_text.encode("utf-8", errors="ignore")) > MAX_FRAME_BYTES:
        await manager.send_event(
            connection,
            make_event(
                "error",
                {"code": "frame_too_large", "message": "The event payload is too large."},
            ),
        )
        return True

    try:
        payload = json.loads(raw_text)
    except json.JSONDecodeError:
        await manager.send_event(
            connection,
            make_event(
                "error", {"code": "invalid_json", "message": "Events must be valid JSON."}
            ),
        )
        return True

    if not isinstance(payload, dict):
        await manager.send_event(
            connection,
            make_event(
                "error",
                {"code": "invalid_event", "message": "Events must be JSON objects."},
            ),
        )
        return True

    event_type = payload.get("type")
    room_id = connection.room_id
    user = connection.user

    if event_type == "ping":
        await manager.send_event(
            connection, make_event("pong", {"timestamp": utcnow().isoformat()})
        )
        return True

    if event_type == "typing":
        is_typing = payload.get("is_typing")
        if not isinstance(is_typing, bool):
            await manager.send_event(
                connection,
                make_event(
                    "error",
                    {
                        "code": "validation_error",
                        "message": "`is_typing` must be a boolean.",
                    },
                ),
            )
            return True
        await manager.broadcast(
            room_id,
            make_event(
                "typing",
                {
                    "room_id": room_id,
                    "user": user.model_dump(mode="json"),
                    "is_typing": is_typing,
                },
            ),
            exclude=connection,
        )
        return True

    if event_type == "message":
        try:
            data = MessageCreate.model_validate({"content": payload.get("content")})
        except ValidationError as exc:
            await manager.send_event(connection, _validation_error_event(exc))
            return True

        try:
            async with session_factory() as session:
                message = await chat_service.create_message(
                    session, room_id=room_id, author=user, content=data.content
                )
        except NotFoundError as exc:
            await manager.send_event(
                connection, make_event("error", {"code": exc.code, "message": exc.message})
            )
            await _close(websocket, WS_ROOM_NOT_FOUND, exc.message)
            return False
        except ForbiddenError as exc:
            await manager.send_event(
                connection, make_event("error", {"code": exc.code, "message": exc.message})
            )
            await _close(websocket, WS_FORBIDDEN, exc.message)
            return False
        except SQLAlchemyError:
            logger.exception("Could not persist WebSocket message in room %s", room_id)
            await manager.send_event(
                connection,
                make_event(
                    "error",
                    {
                        "code": "message_not_saved",
                        "message": "The message could not be saved. Please try again.",
                    },
                ),
            )
            return True

        await manager.broadcast(
            room_id, make_event("message", message.model_dump(mode="json"))
        )
        return True

    await manager.send_event(
        connection,
        make_event(
            "error",
            {
                "code": "unsupported_event",
                "message": f"Unsupported event type: {event_type!r}.",
            },
        ),
    )
    return True


@router.websocket("/ws/rooms/{room_id}")
async def room_websocket(websocket: WebSocket, room_id: int) -> None:
    """Real-time room channel.

    Connect with a valid access token (see ``extract_ws_auth``) and membership
    in ``room_id``. Client events: ``{"type": "message", "content": "..."}``,
    ``{"type": "typing", "is_typing": true}``, and ``{"type": "ping"}``.
    """
    token, subprotocol = extract_ws_auth(websocket)
    # Accept first so authentication failures can use explicit close codes.
    await websocket.accept(subprotocol=subprotocol)

    settings: Settings = websocket.app.state.settings
    session_factory: async_sessionmaker[AsyncSession] = websocket.app.state.session_factory
    manager: ConnectionManager = websocket.app.state.connection_manager

    if not token:
        await _close(websocket, WS_UNAUTHORIZED, "Authentication required")
        return

    try:
        user_id = decode_access_token(
            token, secret_key=settings.secret_key, algorithm=settings.jwt_algorithm
        )
    except TokenError as exc:
        await _close(websocket, WS_UNAUTHORIZED, str(exc))
        return

    async with session_factory() as session:
        user = await session.get(User, user_id)
        if user is None:
            await _close(websocket, WS_UNAUTHORIZED, "Account no longer exists")
            return
        try:
            await chat_service.ensure_room_access(session, room_id=room_id, user_id=user.id)
        except NotFoundError as exc:
            await _close(websocket, WS_ROOM_NOT_FOUND, exc.message)
            return
        except ForbiddenError as exc:
            await _close(websocket, WS_FORBIDDEN, exc.message)
            return
        user_public = UserPublic.model_validate(user)

    connection = await manager.connect(room_id=room_id, websocket=websocket, user=user_public)
    try:
        while True:
            frame = await websocket.receive()
            if frame["type"] == "websocket.disconnect":
                break
            raw_text = frame.get("text")
            if raw_text is None:
                await manager.send_event(
                    connection,
                    make_event(
                        "error",
                        {"code": "invalid_frame", "message": "Only text frames are supported."},
                    ),
                )
                continue
            should_continue = await _handle_event(
                raw_text=raw_text,
                connection=connection,
                manager=manager,
                session_factory=session_factory,
                websocket=websocket,
            )
            if not should_continue:
                break
    except WebSocketDisconnect:
        pass
    finally:
        await manager.disconnect(connection)


__all__ = ["router", "extract_ws_auth"]
