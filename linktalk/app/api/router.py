"""Aggregated API router mounted under ``/api/v1``."""

from fastapi import APIRouter

from app.api.routes import auth, health, links, messages, rooms, ws

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(auth.router)
api_router.include_router(links.router)
api_router.include_router(rooms.router)
api_router.include_router(messages.router)
api_router.include_router(ws.router)
