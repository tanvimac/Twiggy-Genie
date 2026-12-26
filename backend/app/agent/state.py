"""User- and session-scoped conversation state for GenieAgent."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Optional


@dataclass
class PendingConfirmation:
    confirmation_id: str
    total_amount: float
    requires_extra_confirmation: bool
    expires_at: Optional[datetime] = None
    step: int = 1
    second_confirmation_id: Optional[str] = None
    normal_approved: bool = False
    extra_approved: bool = False


@dataclass
class PendingSwap:
    remove_dish_id: str
    remove_dish_name: str
    add_dish_id: str
    add_dish_name: str
    restaurant_name: str
    quantity: int = 1


@dataclass
class ConversationState:
    user_id: uuid.UUID
    session_id: str
    messages: list[dict[str, str]] = field(default_factory=list)
    last_restaurants: list[dict[str, Any]] = field(default_factory=list)
    last_dishes: list[dict[str, Any]] = field(default_factory=list)
    last_restaurant_id: Optional[str] = None
    last_restaurant_name: Optional[str] = None
    last_restaurant_index: int = 0
    last_dish_id: Optional[str] = None
    last_dish_name: Optional[str] = None
    last_dish_offset: int = 0
    last_mode: Optional[str] = None  # "dishes" or "restaurants"
    last_intent: Optional[str] = None
    last_search_filters: dict[str, Any] = field(default_factory=dict)
    session_allergens: list[str] = field(default_factory=list)
    session_diet: Optional[str] = None
    session_budget: Optional[float] = None
    session_max_eta: Optional[int] = None
    session_max_spice: Optional[int] = None
    pending_question: Optional[str] = None
    pending_confirmation: Optional[PendingConfirmation] = None
    pending_swap: Optional[PendingSwap] = None
    pending_budget_confirm: Optional[dict[str, Any]] = None
    last_order_id: Optional[str] = None
    last_order_status: Optional[str] = None

    def clear_confirmation(self) -> None:
        self.pending_confirmation = None


class InMemoryConversationStore:
    """In-memory store keyed by (user_id, session_id).

    Limitation: State is per-process and lost on restart or across multiple workers.
    """

    def __init__(self) -> None:
        self._store: dict[tuple[uuid.UUID, str], ConversationState] = {}

    def get_or_create(self, user_id: uuid.UUID, session_id: str) -> ConversationState:
        key = (user_id, session_id)
        if key not in self._store:
            self._store[key] = ConversationState(user_id=user_id, session_id=session_id)
        return self._store[key]


conversation_store = InMemoryConversationStore()
