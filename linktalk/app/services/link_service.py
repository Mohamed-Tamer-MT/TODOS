"""Short link business logic: creation, ownership, redirects, and analytics."""

from __future__ import annotations

import secrets
import string
from datetime import datetime

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.exceptions import (
    AppError,
    ConflictError,
    GoneError,
    NotFoundError,
    UnprocessableEntityError,
)
from app.db.base import utcnow
from app.models.link import Click, Link
from app.schemas.link import ClickRead, LinkCreate, LinkRead, LinkStats, LinkUpdate

SHORT_CODE_ALPHABET = string.ascii_letters + string.digits
MAX_GENERATION_ATTEMPTS = 10
RECENT_CLICKS_LIMIT = 20

# Paths served by the application itself. They can never be used as a short
# code, otherwise ``GET /{code}`` would be shadowed or confusing.
RESERVED_CODES = frozenset(
    {
        "api",
        "docs",
        "redoc",
        "openapi",
        "openapi.json",
        "health",
        "static",
        "favicon.ico",
        "favicon.svg",
        "robots.txt",
        "ws",
        "r",
        "app",
        "login",
        "register",
        "admin",
        "assets",
        "well-known",
    }
)


def generate_short_code(length: int) -> str:
    """Return a cryptographically random base62 code."""
    return "".join(secrets.choice(SHORT_CODE_ALPHABET) for _ in range(length))


def is_expired(link: Link, *, now: datetime | None = None) -> bool:
    """Return ``True`` when the link has an expiry time in the past."""
    if link.expires_at is None:
        return False
    return link.expires_at <= (now or utcnow())


def build_short_url(code: str, base_url: str, settings: Settings) -> str:
    """Build the public short URL from configuration or the current request."""
    base = settings.public_base_url or base_url.rstrip("/")
    return f"{base}/{code}"


def serialize_link(link: Link, *, base_url: str, settings: Settings) -> LinkRead:
    """Convert a ``Link`` row into its API representation."""
    return LinkRead(
        id=link.id,
        code=link.code,
        short_url=build_short_url(link.code, base_url, settings),
        original_url=link.original_url,
        title=link.title,
        click_count=link.click_count,
        is_active=link.is_active,
        expired=is_expired(link),
        expires_at=link.expires_at,
        created_at=link.created_at,
        updated_at=link.updated_at,
    )


def _ensure_alias_allowed(alias: str) -> None:
    if alias.lower() in RESERVED_CODES:
        raise UnprocessableEntityError(
            f"'{alias}' is a reserved word and cannot be used as an alias.",
            code="reserved_alias",
        )


async def create_link(
    session: AsyncSession, *, owner_id: int, data: LinkCreate, settings: Settings
) -> Link:
    """Create a short link, handling custom aliases and random code collisions."""
    custom_alias = data.custom_alias
    if custom_alias is not None:
        _ensure_alias_allowed(custom_alias)
        existing = await session.scalar(select(Link.id).where(Link.code == custom_alias))
        if existing is not None:
            raise ConflictError("That custom alias is already in use.", code="alias_taken")

    for _ in range(MAX_GENERATION_ATTEMPTS):
        if custom_alias is not None:
            code = custom_alias
        else:
            code = generate_short_code(settings.short_code_length)
            if code.lower() in RESERVED_CODES:
                continue

        link = Link(
            code=code,
            original_url=str(data.original_url),
            title=data.title,
            owner_id=owner_id,
            expires_at=data.expires_at,
        )
        session.add(link)
        try:
            await session.commit()
        except IntegrityError as exc:
            await session.rollback()
            if custom_alias is not None:
                raise ConflictError(
                    "That custom alias is already in use.", code="alias_taken"
                ) from exc
            continue
        await session.refresh(link)
        return link

    raise AppError(
        "Could not generate a unique short code. Please try again.",
        status_code=503,
        code="code_generation_failed",
    )


async def list_links(
    session: AsyncSession, *, owner_id: int, page: int, page_size: int
) -> tuple[list[Link], int]:
    """Return one page of links owned by ``owner_id`` (newest first)."""
    total = await session.scalar(
        select(func.count()).select_from(Link).where(Link.owner_id == owner_id)
    )
    result = await session.scalars(
        select(Link)
        .where(Link.owner_id == owner_id)
        .order_by(Link.created_at.desc(), Link.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    return list(result.all()), int(total or 0)


async def get_owned_link(session: AsyncSession, *, owner_id: int, code: str) -> Link:
    """Return a link owned by the caller or raise a non-leaking 404."""
    link = await session.scalar(
        select(Link).where(Link.code == code, Link.owner_id == owner_id)
    )
    if link is None:
        raise NotFoundError("Link not found.", code="link_not_found")
    return link


async def update_link(session: AsyncSession, *, link: Link, data: LinkUpdate) -> Link:
    """Apply a partial update to an owned link. Short codes are immutable."""
    changes = data.model_dump(exclude_unset=True)
    if "original_url" in changes and changes["original_url"] is not None:
        link.original_url = str(changes["original_url"])
    if "title" in changes:
        link.title = changes["title"]
    if "is_active" in changes and changes["is_active"] is not None:
        link.is_active = changes["is_active"]
    if "expires_at" in changes:
        link.expires_at = changes["expires_at"]
    link.updated_at = utcnow()
    await session.commit()
    await session.refresh(link)
    return link


async def delete_link(session: AsyncSession, *, link: Link) -> None:
    """Delete a link and its click history."""
    await session.delete(link)
    await session.commit()


async def get_link_stats(
    session: AsyncSession, *, link: Link, base_url: str, settings: Settings
) -> LinkStats:
    """Return totals and the most recent click events for a link."""
    clicks = list(
        (
            await session.scalars(
                select(Click)
                .where(Click.link_id == link.id)
                .order_by(Click.clicked_at.desc(), Click.id.desc())
                .limit(RECENT_CLICKS_LIMIT)
            )
        ).all()
    )
    return LinkStats(
        id=link.id,
        code=link.code,
        short_url=build_short_url(link.code, base_url, settings),
        original_url=link.original_url,
        title=link.title,
        click_count=link.click_count,
        is_active=link.is_active,
        expired=is_expired(link),
        expires_at=link.expires_at,
        created_at=link.created_at,
        last_clicked_at=clicks[0].clicked_at if clicks else None,
        recent_clicks=[ClickRead.model_validate(click) for click in clicks],
    )


def _truncate(value: str | None, max_length: int) -> str | None:
    if not value:
        return None
    value = value.strip()
    return value[:max_length] if value else None


async def resolve_redirect(
    session: AsyncSession,
    *,
    code: str,
    referrer: str | None,
    user_agent: str | None,
) -> str:
    """Resolve a short code, atomically record a click, and return the target URL."""
    if code.lower() in RESERVED_CODES:
        raise NotFoundError("Short link not found.", code="link_not_found")

    link = await session.scalar(select(Link).where(Link.code == code))
    if link is None:
        raise NotFoundError("Short link not found.", code="link_not_found")
    if not link.is_active:
        raise GoneError("This short link has been deactivated.", code="link_inactive")
    if is_expired(link):
        raise GoneError("This short link has expired.", code="link_expired")

    # A single UPDATE avoids lost increments when many visitors click at once.
    await session.execute(
        update(Link).where(Link.id == link.id).values(click_count=Link.click_count + 1)
    )
    session.add(
        Click(
            link_id=link.id,
            referrer=_truncate(referrer, 1024),
            user_agent=_truncate(user_agent, 512),
        )
    )
    await session.commit()
    return link.original_url
