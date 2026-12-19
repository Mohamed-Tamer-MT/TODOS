"""Service health endpoint used by uptime checks and containers."""

from __future__ import annotations

from fastapi import APIRouter
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.api.deps import AppSettings, DbSession
from app.core.exceptions import AppError

router = APIRouter(tags=["system"])


class HealthResponse(BaseModel):
    status: str = "ok"
    database: str = "ok"
    version: str
    environment: str


@router.get("/health", response_model=HealthResponse, summary="Health check")
async def health(session: DbSession, settings: AppSettings) -> HealthResponse:
    try:
        await session.execute(text("SELECT 1"))
    except SQLAlchemyError as exc:
        raise AppError(
            "The database is unavailable.",
            status_code=503,
            code="database_unavailable",
        ) from exc
    return HealthResponse(
        status="ok",
        database="ok",
        version=settings.version,
        environment=settings.environment,
    )
