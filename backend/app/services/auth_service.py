"""Authentication and evaluation user creation services."""

from __future__ import annotations

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.allergens import normalize_allergens_strict
from app.core.config import settings
from app.core.security import create_access_token, hash_password, verify_password
from app.models.user import User
from app.schemas.auth import EvalTokenRequest, RegisterRequest


def register_user(db: Session, payload: RegisterRequest) -> tuple[User, str]:
    """Create a new registered user and return (user, access_token)."""
    normalized_email = payload.email.strip().lower()
    existing = db.scalar(select(User).where(User.email == normalized_email))
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Email is already registered.",
        )

    user = User(
        email=normalized_email,
        password_hash=hash_password(payload.password),
        is_eval=False,
        diet=payload.diet,
        allergens=normalize_allergens_strict(payload.allergens),
        city=payload.city.strip(),
        default_budget=payload.default_budget,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user, create_access_token(user.id)


def authenticate_user(db: Session, email: str, password: str) -> tuple[User, str]:
    """Verify credentials and return (user, access_token)."""
    normalized_email = email.strip().lower()
    user = db.scalar(select(User).where(User.email == normalized_email))
    if user is None or not user.password_hash or not verify_password(password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
        )
    return user, create_access_token(user.id)


def create_eval_user_token(db: Session, payload: EvalTokenRequest) -> str:
    """Create a fresh evaluation user on every request and return its Bearer token."""
    user = User(
        email=None,
        password_hash=None,
        is_eval=True,
        diet=payload.diet,
        allergens=normalize_allergens_strict(payload.allergens),
        city=payload.city.strip(),
        default_budget=payload.budget,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return create_access_token(user.id, expires_minutes=settings.EVAL_TOKEN_EXPIRE_MINUTES)
