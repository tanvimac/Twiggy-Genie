"""API routes for user-scoped delivery addresses."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models.user import User
from app.schemas.address import AddressCreateRequest, AddressResponse, AddressUpdateRequest
from app.services.address_service import (
    create_address,
    delete_address,
    list_addresses,
    set_default_address,
    update_address,
)

router = APIRouter(prefix="/api/addresses", tags=["addresses"])


@router.get("", response_model=list[AddressResponse])
def get_addresses(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[AddressResponse]:
    return [AddressResponse.model_validate(a) for a in list_addresses(db, current_user)]


@router.post("", response_model=AddressResponse, status_code=status.HTTP_201_CREATED)
def add_address(
    payload: AddressCreateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AddressResponse:
    return AddressResponse.model_validate(create_address(db, current_user, payload))


@router.patch("/{address_id}", response_model=AddressResponse)
def patch_address(
    address_id: uuid.UUID,
    payload: AddressUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AddressResponse:
    return AddressResponse.model_validate(update_address(db, current_user, address_id, payload))


@router.post("/{address_id}/default", response_model=AddressResponse)
def mark_default_address(
    address_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AddressResponse:
    return AddressResponse.model_validate(set_default_address(db, current_user, address_id))


@router.delete("/{address_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_address(
    address_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    delete_address(db, current_user, address_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
