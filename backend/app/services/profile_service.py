"""User profile management service."""

from __future__ import annotations

from sqlalchemy.orm import Session

from app.core.allergens import normalize_allergens_strict
from app.models.user import User
from app.schemas.profile import ProfileUpdateRequest


def update_user_profile(db: Session, user: User, payload: ProfileUpdateRequest) -> User:
    """Apply partial profile updates to the authenticated user."""
    updates = payload.model_dump(exclude_unset=True)

    if "allergens" in updates and updates["allergens"] is not None:
        updates["allergens"] = normalize_allergens_strict(updates["allergens"])
    if "city" in updates and updates["city"] is not None:
        updates["city"] = updates["city"].strip()
    if "delivery_address" in updates and updates["delivery_address"] is not None:
        updates["delivery_address"] = updates["delivery_address"].strip()

    for field, value in updates.items():
        setattr(user, field, value)

    db.add(user)
    db.commit()
    db.refresh(user)
    return user
