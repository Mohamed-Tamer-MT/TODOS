"""Public short-link redirect endpoint."""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import RedirectResponse

from app.api.deps import DbSession
from app.schemas.common import ErrorResponse
from app.services import link_service

router = APIRouter(tags=["redirect"])


@router.get(
    "/{code}",
    status_code=302,
    response_class=RedirectResponse,
    summary="Follow a short link",
    description=(
        "Redirects to the original URL and atomically increments the click count. "
        "Inactive or expired links return `410 Gone`."
    ),
    responses={
        302: {"description": "Redirect to the destination URL"},
        404: {"model": ErrorResponse, "description": "Short code not found"},
        410: {"model": ErrorResponse, "description": "Link is inactive or expired"},
    },
)
async def redirect_short_link(code: str, request: Request, session: DbSession) -> RedirectResponse:
    original_url = await link_service.resolve_redirect(
        session,
        code=code,
        referrer=request.headers.get("referer"),
        user_agent=request.headers.get("user-agent"),
    )
    # no-store prevents browsers/proxies from caching the redirect and skipping
    # click tracking on repeat visits.
    return RedirectResponse(
        url=original_url,
        status_code=302,
        headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"},
    )
