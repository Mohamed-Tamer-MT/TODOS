"""Authenticated URL shortener management endpoints."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Path, Query, Request, Response, status

from app.api.deps import AppSettings, CurrentUser, DbSession
from app.schemas.common import ErrorResponse, Page
from app.schemas.link import LinkCreate, LinkRead, LinkStats, LinkUpdate
from app.services import link_service

router = APIRouter(prefix="/links", tags=["links"])

CodePath = Annotated[str, Path(min_length=1, max_length=64, examples=["fastapi-guide"])]


def _base_url(request: Request) -> str:
    return str(request.base_url)


@router.post(
    "",
    response_model=LinkRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create a short link",
    description=(
        "Shorten an `http://` or `https://` URL. Omit `custom_alias` to receive a "
        "random 7-character code."
    ),
    responses={
        409: {"model": ErrorResponse, "description": "Custom alias already in use"},
        422: {"model": ErrorResponse, "description": "Invalid URL, alias, or expiry"},
    },
)
async def create_link(
    payload: LinkCreate,
    request: Request,
    session: DbSession,
    current_user: CurrentUser,
    settings: AppSettings,
) -> LinkRead:
    link = await link_service.create_link(
        session, owner_id=current_user.id, data=payload, settings=settings
    )
    return link_service.serialize_link(link, base_url=_base_url(request), settings=settings)


@router.get(
    "",
    response_model=Page[LinkRead],
    summary="List your short links",
    responses={401: {"model": ErrorResponse, "description": "Missing or invalid token"}},
)
async def list_links(
    request: Request,
    session: DbSession,
    current_user: CurrentUser,
    settings: AppSettings,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> Page[LinkRead]:
    links, total = await link_service.list_links(
        session, owner_id=current_user.id, page=page, page_size=page_size
    )
    base_url = _base_url(request)
    items = [
        link_service.serialize_link(link, base_url=base_url, settings=settings)
        for link in links
    ]
    pages = (total + page_size - 1) // page_size if total else 0
    return Page(items=items, total=total, page=page, page_size=page_size, pages=pages)


@router.get(
    "/{code}",
    response_model=LinkRead,
    summary="Get one of your links",
    responses={
        401: {"model": ErrorResponse, "description": "Missing or invalid token"},
        404: {"model": ErrorResponse, "description": "Link not found"},
    },
)
async def get_link(
    code: CodePath,
    request: Request,
    session: DbSession,
    current_user: CurrentUser,
    settings: AppSettings,
) -> LinkRead:
    link = await link_service.get_owned_link(session, owner_id=current_user.id, code=code)
    return link_service.serialize_link(link, base_url=_base_url(request), settings=settings)


@router.patch(
    "/{code}",
    response_model=LinkRead,
    summary="Update a link",
    description="Change the destination, title, active state, or expiry. The short code is immutable.",
    responses={
        401: {"model": ErrorResponse, "description": "Missing or invalid token"},
        404: {"model": ErrorResponse, "description": "Link not found"},
        422: {"model": ErrorResponse, "description": "Invalid input"},
    },
)
async def update_link(
    code: CodePath,
    payload: LinkUpdate,
    request: Request,
    session: DbSession,
    current_user: CurrentUser,
    settings: AppSettings,
) -> LinkRead:
    link = await link_service.get_owned_link(session, owner_id=current_user.id, code=code)
    link = await link_service.update_link(session, link=link, data=payload)
    return link_service.serialize_link(link, base_url=_base_url(request), settings=settings)


@router.delete(
    "/{code}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    summary="Delete a link",
    responses={
        204: {"description": "Link deleted"},
        401: {"model": ErrorResponse, "description": "Missing or invalid token"},
        404: {"model": ErrorResponse, "description": "Link not found"},
    },
)
async def delete_link(
    code: CodePath, session: DbSession, current_user: CurrentUser
) -> Response:
    link = await link_service.get_owned_link(session, owner_id=current_user.id, code=code)
    await link_service.delete_link(session, link=link)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get(
    "/{code}/stats",
    response_model=LinkStats,
    summary="Get click analytics",
    description="Returns total click counts plus the 20 most recent click events.",
    responses={
        401: {"model": ErrorResponse, "description": "Missing or invalid token"},
        404: {"model": ErrorResponse, "description": "Link not found"},
    },
)
async def link_stats(
    code: CodePath,
    request: Request,
    session: DbSession,
    current_user: CurrentUser,
    settings: AppSettings,
) -> LinkStats:
    link = await link_service.get_owned_link(session, owner_id=current_user.id, code=code)
    return await link_service.get_link_stats(
        session, link=link, base_url=_base_url(request), settings=settings
    )
