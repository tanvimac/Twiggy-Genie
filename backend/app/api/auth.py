"""Authentication and evaluation token API routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models.user import User
from app.schemas.auth import (
    EvalTokenRequest,
    EvalTokenResponse,
    LoginRequest,
    RegisterRequest,
    TokenResponse,
    UserPublic,
)
from app.services.auth_service import authenticate_user, create_eval_user_token, register_user

router = APIRouter(prefix="/api", tags=["auth"])


@router.post("/auth/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
def register(payload: RegisterRequest, db: Session = Depends(get_db)) -> TokenResponse:
    """Register a new user and return a JWT access token."""
    user, token = register_user(db, payload)
    return TokenResponse(access_token=token, user=UserPublic.model_validate(user))


@router.post("/auth/login", response_model=TokenResponse)
def login(payload: LoginRequest, db: Session = Depends(get_db)) -> TokenResponse:
    """Authenticate an existing user and return a JWT access token."""
    user, token = authenticate_user(db, payload.email, payload.password)
    return TokenResponse(access_token=token, user=UserPublic.model_validate(user))


@router.post("/eval/token", response_model=EvalTokenResponse)
def eval_token(payload: EvalTokenRequest, db: Session = Depends(get_db)) -> EvalTokenResponse:
    """Create a fresh evaluation user with the given profile and return {"token": "..."}."""
    token = create_eval_user_token(db, payload)
    return EvalTokenResponse(token=token)


@router.get("/auth/me", response_model=UserPublic)
def read_me(current_user: User = Depends(get_current_user)) -> UserPublic:
    """Return the currently authenticated user's public profile."""
    return UserPublic.model_validate(current_user)
