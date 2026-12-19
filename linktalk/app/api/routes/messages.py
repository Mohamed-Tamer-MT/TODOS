"""Message history (REST) and sending (REST with WebSocket fan-out)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Path, Query, Request, status

from app.api.deps import CurrentUser, DbSession
from app.realtime.manager import ConnectionManager, make_event
from app.schemas.common import ErrorResponse
from app.schemas.message import MessageCreate, MessagePage, MessageRead
from app.schemas.user import UserPublic
from app.services import chat_service

router = APIRouter(tags=["messages"])

RoomId = Annotated[int, Path(ge=1)]


@router.get(
    "/rooms/{room_id}/messages",
    response_model=MessagePage,
    summary="Read message history",
    description=(
        "Returns messages in chronological order. Pass `before_id` with the "
        "`next_before_id` from a previous page to load older history."
    ),
    responses={
        401: {"model": ErrorResponse, "description": "Missing or invalid token"},
        403: {"model": ErrorResponse, "description": "Join the room first"},
        404: {"model": ErrorResponse, "description": "Room not found"},
    },
)
async def list_messages(
    room_id: RoomId,
    session: DbSession,
    current_user: CurrentUser,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    before_id: Annotated[int | None, Query(ge=1)] = None,
) -> MessagePage:
    return await chat_service.list_messages(
        session,
        room_id=room_id,
        user_id=current_user.id,
        limit=limit,
        before_id=before_id,
    )


@router.post(
    "/rooms/{room_id}/messages",
    response_model=MessageRead,
    status_code=status.HTTP_201_CREATED,
    summary="Send a message",
    description=(
        "Persists a message and immediately broadcasts it to every WebSocket "
        "client connected to the room, including the sender if connected."
    ),
    responses={
        401: {"model": ErrorResponse, "description": "Missing or invalid token"},
        403: {"model": ErrorResponse, "description": "Join the room first"},
        404: {"model": ErrorResponse, "description": "Room not found"},
        422: {"model": ErrorResponse, "description": "Empty or too long message"},
    },
)
async def send_message(
    room_id: RoomId,
    payload: MessageCreate,
    request: Request,
    session: DbSession,
    current_user: CurrentUser,
) -> MessageRead:
    message = await chat_service.create_message(
        session,
        room_id=room_id,
        author=UserPublic.model_validate(current_user),
        content=payload.content,
    )
    manager: ConnectionManager = request.app.state.connection_manager
    await manager.broadcast(room_id, make_event("message", message.model_dump(mode="json")))
    return message
