"""Chat room and message use cases."""

from __future__ import annotations

import re

from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ConflictError, ForbiddenError, NotFoundError
from app.db.base import utcnow
from app.models.message import Message
from app.models.room import ROLE_MEMBER, ROLE_OWNER, Room, RoomMember
from app.models.user import User
from app.schemas.message import MessagePage, MessageRead
from app.schemas.room import RoomCreate, RoomMemberRead, RoomRead, RoomUpdate
from app.schemas.user import UserPublic

_WHITESPACE_RE = re.compile(r"\s+")


def _normalize_room_name(name: str) -> str:
    """Mirror schema normalization so uniqueness is always case-insensitive."""
    return _WHITESPACE_RE.sub(" ", name).strip().lower()


async def _load_room(session: AsyncSession, room_id: int) -> Room:
    """Fetch a room and refresh its eagerly loaded owner/member collections."""
    room = await session.scalar(
        select(Room)
        .where(Room.id == room_id)
        .execution_options(populate_existing=True)
    )
    if room is None:
        raise NotFoundError("Room not found.", code="room_not_found")
    return room


def _membership_for(room: Room, user_id: int) -> RoomMember | None:
    return next((member for member in room.members if member.user_id == user_id), None)


def serialize_room(room: Room, *, user_id: int) -> RoomRead:
    """Build the viewer-specific representation of a room."""
    membership = _membership_for(room, user_id)
    return RoomRead(
        id=room.id,
        name=room.name,
        description=room.description,
        owner=UserPublic.model_validate(room.owner),
        member_count=len(room.members),
        is_member=membership is not None,
        role=membership.role if membership is not None else None,
        created_at=room.created_at,
        updated_at=room.updated_at,
    )


async def create_room(session: AsyncSession, *, owner_id: int, data: RoomCreate) -> RoomRead:
    """Create a room and enroll its creator as the owner."""
    existing = await session.scalar(
        select(Room.id).where(func.lower(Room.name) == _normalize_room_name(data.name))
    )
    if existing is not None:
        raise ConflictError("A room with that name already exists.", code="room_name_taken")

    room = Room(name=data.name, description=data.description, owner_id=owner_id)
    session.add(room)
    try:
        await session.flush()
        session.add(RoomMember(room_id=room.id, user_id=owner_id, role=ROLE_OWNER))
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise ConflictError("A room with that name already exists.", code="room_name_taken") from exc

    refreshed = await _load_room(session, room.id)
    return serialize_room(refreshed, user_id=owner_id)


async def list_rooms(
    session: AsyncSession, *, user_id: int, page: int, page_size: int
) -> tuple[list[RoomRead], int]:
    """Return one page of rooms with viewer-specific membership fields."""
    total = await session.scalar(select(func.count()).select_from(Room))
    rooms = list(
        (
            await session.scalars(
                select(Room)
                .order_by(Room.created_at.desc(), Room.id.desc())
                .offset((page - 1) * page_size)
                .limit(page_size)
            )
        ).all()
    )
    return [serialize_room(room, user_id=user_id) for room in rooms], int(total or 0)


async def get_room(session: AsyncSession, *, room_id: int) -> Room:
    """Return a room by id or raise 404."""
    return await _load_room(session, room_id)


async def get_room_for_user(session: AsyncSession, *, room_id: int, user_id: int) -> RoomRead:
    """Return a room representation for any authenticated viewer."""
    room = await _load_room(session, room_id)
    return serialize_room(room, user_id=user_id)


async def join_room(
    session: AsyncSession, *, room_id: int, user: User
) -> tuple[RoomRead, bool]:
    """Join a room. Returns ``(room, joined_now)``; joining twice is idempotent."""
    room = await _load_room(session, room_id)
    if _membership_for(room, user.id) is not None:
        return serialize_room(room, user_id=user.id), False

    session.add(RoomMember(room_id=room_id, user_id=user.id, role=ROLE_MEMBER))
    try:
        await session.commit()
    except IntegrityError:
        # A concurrent request may have enrolled this user first.
        await session.rollback()
        refreshed = await _load_room(session, room_id)
        return serialize_room(refreshed, user_id=user.id), False

    refreshed = await _load_room(session, room_id)
    return serialize_room(refreshed, user_id=user.id), True


async def leave_room(session: AsyncSession, *, room_id: int, user_id: int) -> RoomRead:
    """Remove a non-owner member from a room and return the updated room."""
    room = await _load_room(session, room_id)
    membership = _membership_for(room, user_id)
    if membership is None:
        raise ForbiddenError("You are not a member of this room.", code="not_a_member")
    if membership.role == ROLE_OWNER:
        raise ConflictError(
            "Room owners cannot leave their room. Delete the room instead.",
            code="owner_cannot_leave",
        )

    await session.execute(
        delete(RoomMember).where(
            RoomMember.room_id == room_id, RoomMember.user_id == user_id
        )
    )
    await session.commit()
    refreshed = await _load_room(session, room_id)
    return serialize_room(refreshed, user_id=user_id)


async def update_room(
    session: AsyncSession, *, room_id: int, user_id: int, data: RoomUpdate
) -> RoomRead:
    """Update room metadata. Only the room owner may do this."""
    room = await _load_room(session, room_id)
    if room.owner_id != user_id:
        raise ForbiddenError("Only the room owner can update this room.", code="not_room_owner")

    changes = data.model_dump(exclude_unset=True)
    if "name" in changes:
        new_name: str = changes["name"]
        duplicate = await session.scalar(
            select(Room.id).where(
                func.lower(Room.name) == _normalize_room_name(new_name),
                Room.id != room_id,
            )
        )
        if duplicate is not None:
            raise ConflictError("A room with that name already exists.", code="room_name_taken")
        room.name = new_name
    if "description" in changes:
        room.description = changes["description"]

    room.updated_at = utcnow()
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise ConflictError("A room with that name already exists.", code="room_name_taken") from exc

    refreshed = await _load_room(session, room_id)
    return serialize_room(refreshed, user_id=user_id)


async def delete_room(session: AsyncSession, *, room_id: int, user_id: int) -> None:
    """Delete a room, its membership rows, and its messages. Owner only."""
    room = await _load_room(session, room_id)
    if room.owner_id != user_id:
        raise ForbiddenError("Only the room owner can delete this room.", code="not_room_owner")

    # Explicit child deletes work identically on SQLite and PostgreSQL, even if
    # a database connection was opened without foreign-key cascades enabled.
    await session.execute(delete(Message).where(Message.room_id == room_id))
    await session.execute(delete(RoomMember).where(RoomMember.room_id == room_id))
    await session.execute(delete(Room).where(Room.id == room_id))
    await session.commit()
    session.expire_all()


async def list_members(session: AsyncSession, *, room_id: int) -> list[RoomMemberRead]:
    """List room members with the owner first."""
    room = await _load_room(session, room_id)
    members = sorted(
        room.members,
        key=lambda member: (
            0 if member.role == ROLE_OWNER else 1,
            member.joined_at,
            member.user_id,
        ),
    )
    return [
        RoomMemberRead(
            user=UserPublic.model_validate(member.user),
            role=member.role,
            joined_at=member.joined_at,
        )
        for member in members
    ]


async def ensure_room_access(session: AsyncSession, *, room_id: int, user_id: int) -> None:
    """Verify a room exists and ``user_id`` is a member.

    Raises:
        NotFoundError: if the room does not exist.
        ForbiddenError: if the user has not joined the room.
    """
    membership = await session.scalar(
        select(RoomMember.room_id).where(
            RoomMember.room_id == room_id, RoomMember.user_id == user_id
        )
    )
    if membership is not None:
        return
    room_exists = await session.scalar(select(Room.id).where(Room.id == room_id))
    if room_exists is None:
        raise NotFoundError("Room not found.", code="room_not_found")
    raise ForbiddenError("Join this room to access its messages.", code="not_a_member")


async def create_message(
    session: AsyncSession, *, room_id: int, author: UserPublic, content: str
) -> MessageRead:
    """Persist a message from a room member and return its API representation."""
    await ensure_room_access(session, room_id=room_id, user_id=author.id)
    message = Message(room_id=room_id, author_id=author.id, content=content)
    session.add(message)
    await session.commit()
    await session.refresh(message)
    return MessageRead(
        id=message.id,
        room_id=message.room_id,
        content=message.content,
        created_at=message.created_at,
        author=author,
    )


async def list_messages(
    session: AsyncSession,
    *,
    room_id: int,
    user_id: int,
    limit: int,
    before_id: int | None = None,
) -> MessagePage:
    """Return a page of messages in chronological order.

    The newest ``limit`` messages are selected (optionally older than
    ``before_id``) and then reversed so clients can append them directly.
    """
    await ensure_room_access(session, room_id=room_id, user_id=user_id)
    query = select(Message).where(Message.room_id == room_id)
    if before_id is not None:
        query = query.where(Message.id < before_id)
    rows = list(
        (await session.scalars(query.order_by(Message.id.desc()).limit(limit + 1))).all()
    )
    has_more = len(rows) > limit
    rows = rows[:limit]
    rows.reverse()
    items = [MessageRead.model_validate(row) for row in rows]
    return MessagePage(
        items=items,
        has_more=has_more,
        next_before_id=items[0].id if has_more and items else None,
    )
