"""User-scoped cart service with concurrency safety, guardrails, and confirmation invalidation."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP

from fastapi import HTTPException, status
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.cart import Cart, CartItem
from app.models.dish import Dish
from app.models.order import OrderConfirmation
from app.models.restaurant import Restaurant
from app.models.user import User
from app.schemas.cart import CartItemResponse, CartResponse
from app.services.catalogue_service import dish_has_user_allergen, dish_matches_diet


def _get_or_create_cart(db: Session, user_id: uuid.UUID, for_update: bool = False) -> Cart:
    """Fetch user's cart or create it safely under concurrent requests."""
    stmt = select(Cart).where(Cart.user_id == user_id)
    if for_update:
        stmt = stmt.with_for_update()
    cart = db.scalar(stmt)
    if cart is not None:
        return cart

    try:
        with db.begin_nested():
            cart = Cart(user_id=user_id, version=1)
            db.add(cart)
            db.flush()
    except IntegrityError:
        pass

    stmt = select(Cart).where(Cart.user_id == user_id)
    if for_update:
        stmt = stmt.with_for_update()
    cart = db.scalar(stmt)
    if cart is None:
        raise HTTPException(status_code=500, detail="Could not initialize user cart.")
    return cart


def _invalidate_active_confirmations(db: Session, cart_id: uuid.UUID) -> None:
    """Invalidate any unused, non-invalidated confirmations for this cart."""
    now = datetime.now(timezone.utc)
    db.execute(
        update(OrderConfirmation)
        .where(
            OrderConfirmation.cart_id == cart_id,
            OrderConfirmation.used_at.is_(None),
            OrderConfirmation.invalidated_at.is_(None),
        )
        .values(invalidated_at=now)
    )


def _bump_cart(db: Session, cart: Cart) -> None:
    """Increment cart version and invalidate active confirmations in the same transaction."""
    cart.version += 1
    _invalidate_active_confirmations(db, cart.id)


def _build_cart_response(db: Session, cart: Cart) -> CartResponse:
    """Serialize cart and its items with line totals and subtotal."""
    items = db.scalars(
        select(CartItem).where(CartItem.cart_id == cart.id).order_by(CartItem.id)
    ).all()

    item_responses: list[CartItemResponse] = []
    subtotal = 0.0
    for item in items:
        dish = db.get(Dish, item.dish_id)
        dish_name = dish.name if dish is not None else item.dish_id
        unit_price = float(item.unit_price)
        line_total = round(unit_price * item.quantity, 2)
        subtotal = round(subtotal + line_total, 2)
        item_responses.append(
            CartItemResponse(
                id=item.id,
                dish_id=item.dish_id,
                dish_name=dish_name,
                quantity=item.quantity,
                unit_price=unit_price,
                line_total=line_total,
            )
        )

    return CartResponse(
        id=cart.id,
        restaurant_id=cart.restaurant_id,
        version=cart.version,
        items=item_responses,
        subtotal=subtotal,
    )


def get_cart(db: Session, user: User) -> CartResponse:
    """Return the authenticated user's cart."""
    cart = _get_or_create_cart(db, user.id, for_update=False)
    db.commit()
    return _build_cart_response(db, cart)


def add_item_to_cart(db: Session, user: User, dish_id: str, quantity: int) -> CartResponse:
    """Add a dish to the user's cart, enforcing all restaurant and safety guardrails."""
    dish = db.get(Dish, dish_id)
    if dish is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Dish '{dish_id}' not found.",
        )

    restaurant = db.get(Restaurant, dish.restaurant_id)
    if restaurant is None or not restaurant.is_open:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Restaurant is currently closed and cannot accept orders.",
        )

    if not dish_matches_diet(dish, user.diet):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Dish '{dish.name}' violates your '{user.diet}' dietary restriction.",
        )

    if dish_has_user_allergen(dish, user.allergens):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Dish '{dish.name}' contains a declared allergen.",
        )

    cart = _get_or_create_cart(db, user.id, for_update=True)

    if cart.restaurant_id is not None and cart.restaurant_id != dish.restaurant_id:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cart already contains items from another restaurant. Clear your cart first.",
        )

    existing_items = db.scalars(
        select(CartItem).where(CartItem.cart_id == cart.id)
    ).all()
    existing = next((ci for ci in existing_items if ci.dish_id == dish.id), None)

    if user.default_budget is not None:
        two_places = Decimal("0.01")
        budget = Decimal(str(user.default_budget)).quantize(two_places, rounding=ROUND_HALF_UP)
        current_total = sum(
            (
                Decimal(str(ci.unit_price)).quantize(two_places, rounding=ROUND_HALF_UP) * ci.quantity
                for ci in existing_items
            ),
            Decimal("0.00"),
        )
        added_unit_price = Decimal(
            str(existing.unit_price if existing is not None else dish.price)
        ).quantize(two_places, rounding=ROUND_HALF_UP)
        projected_total = (current_total + added_unit_price * quantity).quantize(
            two_places, rounding=ROUND_HALF_UP
        )
        if projected_total > budget:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Adding this item would bring your cart total ({projected_total}) above your budget ({budget}).",
            )

    if cart.restaurant_id is None:
        cart.restaurant_id = dish.restaurant_id

    if existing is not None:
        existing.quantity += quantity
    else:
        db.add(
            CartItem(
                cart_id=cart.id,
                restaurant_id=dish.restaurant_id,
                dish_id=dish.id,
                quantity=quantity,
                unit_price=dish.price,
            )
        )

    _bump_cart(db, cart)
    db.commit()
    db.refresh(cart)
    return _build_cart_response(db, cart)


def update_cart_item(db: Session, user: User, item_id: uuid.UUID, quantity: int) -> CartResponse:
    """Update quantity of an existing item in the authenticated user's cart."""
    cart = _get_or_create_cart(db, user.id, for_update=True)
    item = db.scalar(
        select(CartItem).where(CartItem.id == item_id, CartItem.cart_id == cart.id)
    )
    if item is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Cart item not found.",
        )

    if item.quantity != quantity:
        item.quantity = quantity
        _bump_cart(db, cart)
        db.commit()
        db.refresh(cart)
    else:
        db.commit()

    return _build_cart_response(db, cart)


def remove_cart_item(db: Session, user: User, item_id: uuid.UUID) -> CartResponse:
    """Remove an item from the authenticated user's cart."""
    cart = _get_or_create_cart(db, user.id, for_update=True)
    item = db.scalar(
        select(CartItem).where(CartItem.id == item_id, CartItem.cart_id == cart.id)
    )
    if item is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Cart item not found.",
        )

    db.delete(item)
    db.flush()

    remaining = db.scalar(select(CartItem).where(CartItem.cart_id == cart.id).limit(1))
    if remaining is None:
        cart.restaurant_id = None

    _bump_cart(db, cart)
    db.commit()
    db.refresh(cart)
    return _build_cart_response(db, cart)


def clear_cart(db: Session, user: User) -> CartResponse:
    """Remove all items from the authenticated user's cart."""
    cart = _get_or_create_cart(db, user.id, for_update=True)
    items = db.scalars(select(CartItem).where(CartItem.cart_id == cart.id)).all()

    if not items and cart.restaurant_id is None:
        db.commit()
        return _build_cart_response(db, cart)

    for item in items:
        db.delete(item)
    db.flush()
    cart.restaurant_id = None
    _bump_cart(db, cart)
    db.commit()
    db.refresh(cart)
    return _build_cart_response(db, cart)
