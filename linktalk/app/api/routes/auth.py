"""Registration, login, and current-account endpoints."""

from __future__ import annotations

from fastapi import APIRouter, status

from app.api.deps import AppSettings, CurrentUser, DbSession
from app.schemas.auth import LoginRequest, RegisterRequest, TokenResponse
from app.schemas.common import ErrorResponse
from app.schemas.user import UserRead
from app.services import auth_service

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post(
    "/register",
    response_model=TokenResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create an account",
    description="Register with a unique username and email. Returns a Bearer token immediately.",
    responses={
        409: {"model": ErrorResponse, "description": "Username or email already registered"},
        422: {"model": ErrorResponse, "description": "Invalid input"},
    },
)
async def register(
    payload: RegisterRequest, session: DbSession, settings: AppSettings
) -> TokenResponse:
    user = await auth_service.register_user(
        session,
        username=payload.username,
        email=str(payload.email),
        password=payload.password,
    )
    return auth_service.build_token_response(user, settings)


@router.post(
    "/login",
    response_model=TokenResponse,
    summary="Sign in",
    responses={
        401: {"model": ErrorResponse, "description": "Invalid credentials"},
        422: {"model": ErrorResponse, "description": "Invalid input"},
    },
)
async def login(
    payload: LoginRequest, session: DbSession, settings: AppSettings
) -> TokenResponse:
    user = await auth_service.authenticate_user(
        session, username=payload.username, password=payload.password
    )
    return auth_service.build_token_response(user, settings)


@router.get(
    "/me",
    response_model=UserRead,
    summary="Get the signed-in account",
    responses={401: {"model": ErrorResponse, "description": "Missing or invalid token"}},
)
async def read_me(current_user: CurrentUser) -> UserRead:
    return UserRead.model_validate(current_user)
