"""Order preview and server-side confirmation safety service."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP

from fastapi import HTTPException, status
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.cart import Cart, CartItem
from app.models.dish import Dish
from app.models.order import Order, OrderConfirmation, OrderItem
from app.models.restaurant import Restaurant
from app.models.user import User
from app.schemas.order import (
    OrderItemResponse,
    OrderPreviewItem,
    OrderPreviewResponse,
    OrderResponse,
)
from app.services.catalogue_service import (
    dish_has_user_allergen,
    dish_matches_diet,
    estimate_travel_minutes,
)

CONFIRMATION_EXPIRY_MINUTES = 5
EXTRA_CONFIRMATION_THRESHOLD = Decimal("2000.00")
TWO_PLACES = Decimal("0.01")
LIFECYCLE_ORDER: tuple[str, ...] = (
    "PLACED",
    "ACCEPTED",
    "PREPARING",
    "OUT_FOR_DELIVERY",
    "DELIVERED",
)


class ExtraConfirmationRequiredError(HTTPException):
    """Raised on the first place_order attempt for orders above ₹2,000.

    Carries a brand-new step-2 confirmation_id that must be submitted with
    extra_confirmed=True in a separate subsequent call.
    """

    def __init__(self, second_confirmation_id: uuid.UUID, total_amount: Decimal) -> None:
        self.second_confirmation_id = second_confirmation_id
        self.total_amount = total_amount
        super().__init__(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"Order total ₹{total_amount} exceeds ₹2,000 and requires a second confirmation step. "
                f"Submit a new place_order call with confirmation_id='{second_confirmation_id}' "
                f"and extra_confirmed=true."
            ),
        )


def _to_money(value: object) -> Decimal:
    """Convert numeric/string values to 2-decimal-place Decimal."""
    return Decimal(str(value)).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)


def preview_order(db: Session, user: User) -> OrderPreviewResponse:
    """Revalidate user's cart and create an expiring, single-use confirmation."""
    cart = db.scalar(
        select(Cart).where(Cart.user_id == user.id).with_for_update()
    )
    if cart is None or cart.restaurant_id is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Your cart is empty.",
        )

    items = db.scalars(
        select(CartItem).where(CartItem.cart_id == cart.id).order_by(CartItem.id)
    ).all()
    if not items:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Your cart is empty.",
        )

    restaurant = db.get(Restaurant, cart.restaurant_id)
    if restaurant is None or not restaurant.is_open:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Restaurant is currently closed and cannot accept orders.",
        )

    preview_items: list[OrderPreviewItem] = []
    snapshot_items: list[dict[str, object]] = []
    subtotal = Decimal("0.00")
    max_prep = 0

    for item in items:
        dish = db.get(Dish, item.dish_id)
        if dish is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Dish '{item.dish_id}' is no longer available.",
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

        stored_price = _to_money(item.unit_price)
        current_price = _to_money(dish.price)
        if stored_price != current_price:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Price for '{dish.name}' has changed from {stored_price} to {current_price}. Please update your cart.",
            )

        line_total = (stored_price * item.quantity).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
        subtotal = (subtotal + line_total).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
        max_prep = max(max_prep, int(dish.prep_minutes))

        preview_items.append(
            OrderPreviewItem(
                dish_id=dish.id,
                dish_name=dish.name,
                quantity=item.quantity,
                unit_price=stored_price,
                line_total=line_total,
            )
        )
        snapshot_items.append(
            {
                "dish_id": dish.id,
                "dish_name": dish.name,
                "quantity": item.quantity,
                "unit_price": str(stored_price),
                "line_total": str(line_total),
            }
        )

    total_amount = subtotal
    if user.default_budget is not None and total_amount > _to_money(user.default_budget):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Order total ({total_amount}) exceeds your budget ({_to_money(user.default_budget)}).",
        )

    travel_min, is_approx = estimate_travel_minutes(restaurant, user)
    estimated_eta = max_prep + travel_min
    requires_extra = total_amount > EXTRA_CONFIRMATION_THRESHOLD

    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(minutes=CONFIRMATION_EXPIRY_MINUTES)
    confirmation_id = uuid.uuid4()

    # Invalidate any previous active confirmations for this cart in the same transaction
    db.execute(
        update(OrderConfirmation)
        .where(
            OrderConfirmation.cart_id == cart.id,
            OrderConfirmation.used_at.is_(None),
            OrderConfirmation.invalidated_at.is_(None),
        )
        .values(invalidated_at=now)
    )

    snapshot = {
        "restaurant_id": restaurant.id,
        "restaurant_name": restaurant.name,
        "cart_id": str(cart.id),
        "cart_version": cart.version,
        "items": snapshot_items,
        "subtotal": str(subtotal),
        "total_amount": str(total_amount),
        "estimated_eta_minutes": estimated_eta,
        "eta_is_approximate": is_approx,
        "requires_extra_confirmation": requires_extra,
        "confirmation_step": 1,
    }

    confirmation = OrderConfirmation(
        id=confirmation_id,
        user_id=user.id,
        cart_id=cart.id,
        cart_version=cart.version,
        cart_snapshot=snapshot,
        total_amount=total_amount,
        expires_at=expires_at,
    )
    db.add(confirmation)
    db.commit()

    return OrderPreviewResponse(
        confirmation_id=confirmation_id,
        restaurant_id=restaurant.id,
        restaurant_name=restaurant.name,
        items=preview_items,
        subtotal=subtotal,
        total_amount=total_amount,
        estimated_eta_minutes=estimated_eta,
        eta_is_approximate=is_approx,
        requires_extra_confirmation=requires_extra,
        expires_at=expires_at,
    )


NEXT_ORDER_STATUS: dict[str, str] = {
    "PLACED": "ACCEPTED",
    "ACCEPTED": "PREPARING",
    "PREPARING": "OUT_FOR_DELIVERY",
    "OUT_FOR_DELIVERY": "DELIVERED",
}
CANCELLABLE_STATUSES = {"PLACED", "ACCEPTED"}


def _build_order_response(db: Session, order: Order) -> OrderResponse:
    items = db.scalars(
        select(OrderItem).where(OrderItem.order_id == order.id).order_by(OrderItem.id)
    ).all()
    return OrderResponse(
        id=order.id,
        restaurant_id=order.restaurant_id,
        confirmation_id=order.confirmation_id,
        status=order.status,
        total_amount=_to_money(order.total_amount),
        eta_minutes=order.eta_minutes,
        items=[
            OrderItemResponse(
                id=i.id,
                dish_id=i.dish_id,
                dish_name=i.dish_name,
                quantity=i.quantity,
                unit_price=_to_money(i.unit_price),
            )
            for i in items
        ],
        created_at=order.created_at,
        updated_at=order.updated_at,
    )


def place_order(
    db: Session,
    user: User,
    confirmation_id: uuid.UUID,
    extra_confirmed: bool = False,
) -> OrderResponse:
    """Validate everything, atomically consume confirmation, create order, and clear cart."""
    now = datetime.now(timezone.utc)
    cart = db.scalar(select(Cart).where(Cart.user_id == user.id).with_for_update())
    if cart is None or cart.restaurant_id is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Your cart is empty.")

    conf = db.scalar(
        select(OrderConfirmation).where(
            OrderConfirmation.id == confirmation_id,
            OrderConfirmation.user_id == user.id,
        )
    )
    if conf is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Confirmation not found.")
    if conf.used_at is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Confirmation already used.")
    if conf.invalidated_at is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Confirmation was invalidated.")
    expires_at = conf.expires_at
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    if expires_at <= now:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Confirmation has expired.")
    if conf.cart_id != cart.id or conf.cart_version != cart.version:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cart has changed since preview. Please preview your order again.",
        )

    items = db.scalars(select(CartItem).where(CartItem.cart_id == cart.id).order_by(CartItem.id)).all()
    if not items:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Your cart is empty.")

    restaurant = db.get(Restaurant, cart.restaurant_id)
    if restaurant is None or not restaurant.is_open:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Restaurant is currently closed and cannot accept orders.",
        )

    subtotal = Decimal("0.00")
    max_prep = 0
    order_item_specs: list[tuple[str, str, int, Decimal]] = []

    for item in items:
        dish = db.get(Dish, item.dish_id)
        if dish is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Dish '{item.dish_id}' is no longer available.",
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
        stored_price = _to_money(item.unit_price)
        current_price = _to_money(dish.price)
        if stored_price != current_price:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Price for '{dish.name}' has changed. Please update your cart.",
            )
        line_total = (stored_price * item.quantity).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
        subtotal = (subtotal + line_total).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
        max_prep = max(max_prep, int(dish.prep_minutes))
        order_item_specs.append((dish.id, dish.name, item.quantity, stored_price))

    if user.default_budget is not None and subtotal > _to_money(user.default_budget):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Order total exceeds your budget.",
        )

    if subtotal > EXTRA_CONFIRMATION_THRESHOLD:
        snapshot = dict(conf.cart_snapshot or {})
        step = int(snapshot.get("confirmation_step", 1))
        if step == 1:
            # First call on an order > ₹2,000 is ALWAYS rejected, even if extra_confirmed=True.
            # Issue a brand-new step-2 confirmation ID that must be confirmed in a second call.
            db.execute(
                update(OrderConfirmation)
                .where(OrderConfirmation.id == confirmation_id)
                .values(invalidated_at=now)
            )
            step2_id = uuid.uuid4()
            step2_snapshot = {
                **snapshot,
                "confirmation_step": 2,
                "parent_confirmation_id": str(confirmation_id),
            }
            step2_conf = OrderConfirmation(
                id=step2_id,
                user_id=user.id,
                cart_id=cart.id,
                cart_version=cart.version,
                cart_snapshot=step2_snapshot,
                total_amount=subtotal,
                expires_at=now + timedelta(minutes=CONFIRMATION_EXPIRY_MINUTES),
            )
            db.add(step2_conf)
            db.commit()
            raise ExtraConfirmationRequiredError(
                second_confirmation_id=step2_id,
                total_amount=subtotal,
            )
        if not extra_confirmed:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Orders above ₹2,000 require explicit extra_confirmed=true on the second confirmation.",
            )

    # Atomically consume confirmation only after all validations pass
    consumed = db.execute(
        update(OrderConfirmation)
        .where(
            OrderConfirmation.id == confirmation_id,
            OrderConfirmation.user_id == user.id,
            OrderConfirmation.used_at.is_(None),
            OrderConfirmation.invalidated_at.is_(None),
            OrderConfirmation.expires_at > now,
        )
        .values(used_at=now)
        .returning(OrderConfirmation.id)
        .execution_options(synchronize_session=False)
    ).scalar_one_or_none()
    if consumed is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Confirmation could not be consumed (already used, invalidated, or expired).",
        )

    travel_min, _ = estimate_travel_minutes(restaurant, user)
    order = Order(
        user_id=user.id,
        restaurant_id=restaurant.id,
        confirmation_id=confirmation_id,
        status="PLACED",
        total_amount=subtotal,
        eta_minutes=max_prep + travel_min,
    )
    db.add(order)
    db.flush()

    for dish_id, dish_name, qty, unit_price in order_item_specs:
        db.add(
            OrderItem(
                order_id=order.id,
                dish_id=dish_id,
                dish_name=dish_name,
                quantity=qty,
                unit_price=unit_price,
            )
        )

    for item in items:
        db.delete(item)
    db.flush()
    cart.restaurant_id = None
    cart.version += 1

    db.commit()
    db.refresh(order)
    return _build_order_response(db, order)


def _sync_order_status(db: Session, order: Order) -> None:
    """Advance order status automatically based on elapsed time since created_at.

    Survives restarts and never moves a CANCELLED or DELIVERED order.
    """
    interval = int(getattr(settings, "ORDER_AUTO_ADVANCE_SECONDS", 0) or 0)
    if interval <= 0 or order.status in ("CANCELLED", "DELIVERED"):
        return
    if order.status not in LIFECYCLE_ORDER:
        return
    created = order.created_at
    if created.tzinfo is None:
        created = created.replace(tzinfo=timezone.utc)
    elapsed_sec = max(0.0, (datetime.now(timezone.utc) - created).total_seconds())
    expected_idx = min(len(LIFECYCLE_ORDER) - 1, int(elapsed_sec // interval))
    current_idx = LIFECYCLE_ORDER.index(order.status)
    if expected_idx > current_idx:
        order.status = LIFECYCLE_ORDER[expected_idx]
        db.add(order)
        db.commit()
        db.refresh(order)


def get_order(db: Session, user: User, order_id: uuid.UUID) -> OrderResponse:
    """Return an order belonging to the authenticated user."""
    order = db.scalar(select(Order).where(Order.id == order_id, Order.user_id == user.id))
    if order is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Order not found.")
    _sync_order_status(db, order)
    return _build_order_response(db, order)


def list_orders(db: Session, user: User) -> list[OrderResponse]:
    """Return all orders belonging to the authenticated user, newest first."""
    orders = db.scalars(
        select(Order)
        .where(Order.user_id == user.id)
        .order_by(Order.created_at.desc())
    ).all()
    for o in orders:
        _sync_order_status(db, o)
    return [_build_order_response(db, o) for o in orders]


def cancel_order(db: Session, user: User, order_id: uuid.UUID) -> OrderResponse:
    """Cancel an order if it is still in PLACED or ACCEPTED status."""
    order = db.scalar(
        select(Order).where(Order.id == order_id, Order.user_id == user.id).with_for_update()
    )
    if order is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Order not found.")
    _sync_order_status(db, order)
    if order.status not in CANCELLABLE_STATUSES:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Order in status '{order.status}' cannot be cancelled.",
        )
    order.status = "CANCELLED"
    db.commit()
    db.refresh(order)
    return _build_order_response(db, order)


def advance_order_status(db: Session, user: User, order_id: uuid.UUID) -> OrderResponse:
    """Evaluation/dev simulator: advance order along PLACED -> ... -> DELIVERED."""
    order = db.scalar(
        select(Order).where(Order.id == order_id, Order.user_id == user.id).with_for_update()
    )
    if order is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Order not found.")
    _sync_order_status(db, order)
    next_status = NEXT_ORDER_STATUS.get(order.status)
    if next_status is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Order in status '{order.status}' cannot be advanced.",
        )
    order.status = next_status
    db.commit()
    db.refresh(order)
    return _build_order_response(db, order)


def get_usual_order_suggestion(
    db: Session,
    user: User,
    restaurant_id: str | None = None,
    extra_allergens: list[str] | None = None,
) -> dict[str, object] | None:
    """Find the user's most frequently ordered safe past dish (optionally scoped to a restaurant)."""
    stmt = (
        select(Order)
        .where(Order.user_id == user.id, Order.status != "CANCELLED")
        .order_by(Order.created_at.desc())
    )
    if restaurant_id:
        stmt = stmt.where(Order.restaurant_id == restaurant_id)
    past_orders = db.scalars(stmt).all()
    if not past_orders:
        return None

    all_allergens = list(user.allergens or []) + list(extra_allergens or [])
    counts: dict[str, dict[str, object]] = {}
    for o in past_orders:
        items = db.scalars(select(OrderItem).where(OrderItem.order_id == o.id)).all()
        for it in items:
            entry = counts.setdefault(
                it.dish_id,
                {"count": 0, "dish_id": it.dish_id, "restaurant_id": o.restaurant_id, "qty": it.quantity},
            )
            entry["count"] = int(entry["count"]) + int(it.quantity)

    ranked = sorted(counts.values(), key=lambda x: int(x["count"]), reverse=True)
    for entry in ranked:
        dish = db.get(Dish, str(entry["dish_id"]))
        if dish is None:
            continue
        rest = db.get(Restaurant, dish.restaurant_id)
        if rest is None or not rest.is_open:
            continue
        if not dish_matches_diet(dish, user.diet):
            continue
        if dish_has_user_allergen(dish, all_allergens):
            continue
        if user.default_budget is not None and _to_money(dish.price) > _to_money(user.default_budget):
            continue
        return {
            "restaurant_id": rest.id,
            "restaurant_name": rest.name,
            "dish_id": dish.id,
            "dish_name": dish.name,
            "price": float(dish.price),
            "times_ordered": int(entry["count"]),
        }
    return None
