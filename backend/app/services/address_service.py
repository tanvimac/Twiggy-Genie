"""Service for managing user-scoped delivery addresses."""

from __future__ import annotations

import uuid

from fastapi import HTTPException, status
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.models.address import UserAddress
from app.models.user import User
from app.schemas.address import AddressCreateRequest, AddressUpdateRequest


def _sync_default_to_user(user: User, address: UserAddress) -> None:
    """Keep users.delivery_address/city/lat/lng synced with the default address."""
    user.delivery_address = address.address_line
    user.city = address.city
    user.lat = address.lat
    user.lng = address.lng


def list_addresses(db: Session, user: User) -> list[UserAddress]:
    return list(
        db.scalars(
            select(UserAddress)
            .where(UserAddress.user_id == user.id)
            .order_by(UserAddress.is_default.desc(), UserAddress.created_at.desc())
        ).all()
    )


def create_address(db: Session, user: User, payload: AddressCreateRequest) -> UserAddress:
    existing = list_addresses(db, user)
    make_default = payload.is_default or len(existing) == 0

    if make_default:
        db.execute(
            update(UserAddress)
            .where(UserAddress.user_id == user.id, UserAddress.is_default.is_(True))
            .values(is_default=False)
        )

    addr = UserAddress(
        user_id=user.id,
        label=payload.label.strip(),
        address_line=payload.address_line.strip(),
        city=payload.city.strip(),
        lat=payload.lat,
        lng=payload.lng,
        is_default=make_default,
    )
    db.add(addr)
    if make_default:
        _sync_default_to_user(user, addr)
    db.commit()
    db.refresh(addr)
    return addr


def update_address(
    db: Session, user: User, address_id: uuid.UUID, payload: AddressUpdateRequest
) -> UserAddress:
    addr = db.scalar(
        select(UserAddress).where(UserAddress.id == address_id, UserAddress.user_id == user.id)
    )
    if addr is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Address not found.")

    updates = payload.model_dump(exclude_unset=True)
    if updates.get("is_default") is True:
        db.execute(
            update(UserAddress)
            .where(UserAddress.user_id == user.id, UserAddress.id != addr.id)
            .values(is_default=False)
        )

    for field, value in updates.items():
        if isinstance(value, str):
            value = value.strip()
        setattr(addr, field, value)

    if addr.is_default:
        _sync_default_to_user(user, addr)

    db.commit()
    db.refresh(addr)
    return addr


def set_default_address(db: Session, user: User, address_id: uuid.UUID) -> UserAddress:
    addr = db.scalar(
        select(UserAddress).where(UserAddress.id == address_id, UserAddress.user_id == user.id)
    )
    if addr is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Address not found.")

    db.execute(
        update(UserAddress)
        .where(UserAddress.user_id == user.id)
        .values(is_default=False)
    )
    addr.is_default = True
    _sync_default_to_user(user, addr)
    db.commit()
    db.refresh(addr)
    return addr


def delete_address(db: Session, user: User, address_id: uuid.UUID) -> None:
    addr = db.scalar(
        select(UserAddress).where(UserAddress.id == address_id, UserAddress.user_id == user.id)
    )
    if addr is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Address not found.")

    was_default = addr.is_default
    db.delete(addr)
    db.flush()

    if was_default:
        next_addr = db.scalar(
            select(UserAddress)
            .where(UserAddress.user_id == user.id)
            .order_by(UserAddress.created_at.desc())
            .limit(1)
        )
        if next_addr is not None:
            next_addr.is_default = True
            _sync_default_to_user(user, next_addr)
    db.commit()
