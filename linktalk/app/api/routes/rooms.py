"""Chat room lifecycle and membership endpoints."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Path, Query, Request, Response, status

from app.api.deps import CurrentUser, DbSession
from app.realtime.manager import ConnectionManager, make_event
from app.schemas.common import ErrorResponse, Page
from app.schemas.room import RoomCreate, RoomMemberRead, RoomRead, RoomUpdate
from app.schemas.user import UserPublic
from app.services import chat_service

router = APIRouter(prefix="/rooms", tags=["rooms"])

RoomId = Annotated[int, Path(ge=1)]


def _manager(request: Request) -> ConnectionManager:
    return request.app.state.connection_manager


@router.post(
    "",
    response_model=RoomRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create a chat room",
    description="The creator automatically becomes the room owner and first member.",
    responses={
        409: {"model": ErrorResponse, "description": "A room with that name already exists"},
        422: {"model": ErrorResponse, "description": "Invalid room name or description"},
    },
)
async def create_room(
    payload: RoomCreate, session: DbSession, current_user: CurrentUser
) -> RoomRead:
    return await chat_service.create_room(session, owner_id=current_user.id, data=payload)


@router.get(
    "",
    response_model=Page[RoomRead],
    summary="List chat rooms",
    description="Lists all public rooms and marks which ones you have joined.",
    responses={401: {"model": ErrorResponse, "description": "Missing or invalid token"}},
)
async def list_rooms(
    session: DbSession,
    current_user: CurrentUser,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> Page[RoomRead]:
    rooms, total = await chat_service.list_rooms(
        session, user_id=current_user.id, page=page, page_size=page_size
    )
    pages = (total + page_size - 1) // page_size if total else 0
    return Page(items=rooms, total=total, page=page, page_size=page_size, pages=pages)


@router.get(
    "/{room_id}",
    response_model=RoomRead,
    summary="Get a chat room",
    responses={
        401: {"model": ErrorResponse, "description": "Missing or invalid token"},
        404: {"model": ErrorResponse, "description": "Room not found"},
    },
)
async def get_room(room_id: RoomId, session: DbSession, current_user: CurrentUser) -> RoomRead:
    return await chat_service.get_room_for_user(
        session, room_id=room_id, user_id=current_user.id
    )


@router.patch(
    "/{room_id}",
    response_model=RoomRead,
    summary="Update a room",
    description="Rename or change the description. Only the room owner may update a room.",
    responses={
        401: {"model": ErrorResponse, "description": "Missing or invalid token"},
        403: {"model": ErrorResponse, "description": "Not the room owner"},
        404: {"model": ErrorResponse, "description": "Room not found"},
        409: {"model": ErrorResponse, "description": "Room name already in use"},
    },
)
async def update_room(
    room_id: RoomId,
    payload: RoomUpdate,
    request: Request,
    session: DbSession,
    current_user: CurrentUser,
) -> RoomRead:
    room = await chat_service.update_room(
        session, room_id=room_id, user_id=current_user.id, data=payload
    )
    await _manager(request).broadcast(
        room_id,
        make_event(
            "room_updated",
            {
                "id": room.id,
                "name": room.name,
                "description": room.description,
                "updated_at": room.updated_at.isoformat(),
            },
        ),
    )
    return room


@router.delete(
    "/{room_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    summary="Delete a room",
    description="Deletes the room, its messages, and memberships. Only the owner may delete a room.",
    responses={
        204: {"description": "Room deleted"},
        401: {"model": ErrorResponse, "description": "Missing or invalid token"},
        403: {"model": ErrorResponse, "description": "Not the room owner"},
        404: {"model": ErrorResponse, "description": "Room not found"},
    },
)
async def delete_room(
    room_id: RoomId, request: Request, session: DbSession, current_user: CurrentUser
) -> Response:
    await chat_service.delete_room(session, room_id=room_id, user_id=current_user.id)
    await _manager(request).close_room(room_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/{room_id}/join",
    response_model=RoomRead,
    summary="Join a room",
    description="Join a room to read history and send messages. Calling join twice is safe.",
    responses={
        401: {"model": ErrorResponse, "description": "Missing or invalid token"},
        404: {"model": ErrorResponse, "description": "Room not found"},
    },
)
async def join_room(
    room_id: RoomId, request: Request, session: DbSession, current_user: CurrentUser
) -> RoomRead:
    room, joined_now = await chat_service.join_room(session, room_id=room_id, user=current_user)
    if joined_now:
        await _manager(request).broadcast(
            room_id,
            make_event(
                "member_joined",
                {
                    "room_id": room.id,
                    "member_count": room.member_count,
                    "user": UserPublic.model_validate(current_user).model_dump(mode="json"),
                },
            ),
        )
    return room


@router.post(
    "/{room_id}/leave",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    summary="Leave a room",
    description="Leaves a room and closes any live sockets you have open in it. Owners cannot leave.",
    responses={
        204: {"description": "Left the room"},
        401: {"model": ErrorResponse, "description": "Missing or invalid token"},
        403: {"model": ErrorResponse, "description": "Not a member of this room"},
        404: {"model": ErrorResponse, "description": "Room not found"},
        409: {"model": ErrorResponse, "description": "Owners must delete the room instead"},
    },
)
async def leave_room(
    room_id: RoomId, request: Request, session: DbSession, current_user: CurrentUser
) -> Response:
    user_public = UserPublic.model_validate(current_user)
    room = await chat_service.leave_room(session, room_id=room_id, user_id=current_user.id)
    manager = _manager(request)
    await manager.close_user_in_room(room_id, current_user.id)
    await manager.broadcast(
        room_id,
        make_event(
            "member_left",
            {
                "room_id": room.id,
                "member_count": room.member_count,
                "user": user_public.model_dump(mode="json"),
            },
        ),
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get(
    "/{room_id}/members",
    response_model=list[RoomMemberRead],
    summary="List room members",
    description="Lists members with the room owner first.",
    responses={
        401: {"model": ErrorResponse, "description": "Missing or invalid token"},
        404: {"model": ErrorResponse, "description": "Room not found"},
    },
)
async def list_members(
    room_id: RoomId, session: DbSession, current_user: CurrentUser
) -> list[RoomMemberRead]:
    return await chat_service.list_members(session, room_id=room_id)
