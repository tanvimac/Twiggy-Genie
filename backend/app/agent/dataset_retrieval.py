"""Read-only, grounded dataset retrieval layer over the official Twiggy Genie dataset.

Loads:
- dataset/restaurants.json (120 restaurants)
- dataset/dishes.json (3,000 dishes)

Provides:
- Exact, token-based, and fuzzy dish/restaurant/cuisine search
- Missing-field detection so Genie never fabricates unavailable attributes
  (e.g., ingredients, calories, nutrition, phone numbers, halal certification)
"""

from __future__ import annotations

import difflib
import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Any, Optional

ROOT_DIR = Path(__file__).resolve().parents[3]
DATASET_DIR = ROOT_DIR / "dataset"

RESTAURANT_FIELDS = frozenset(
    {
        "id",
        "name",
        "city",
        "cuisine",
        "description",
        "lat",
        "lng",
        "rating",
        "open_hours",
        "is_open",
        "price_band",
    }
)

DISH_FIELDS = frozenset(
    {
        "id",
        "restaurant_id",
        "name",
        "veg_type",
        "jain_friendly",
        "spice_level",
        "allergens",
        "price",
        "prep_minutes",
        "rating",
    }
)

# Concepts/attributes that do NOT exist in restaurants.json or dishes.json
UNAVAILABLE_FIELD_PATTERNS: tuple[tuple[str, tuple[str, ...]], ...] = (
    (
        "ingredients",
        (
            "ingredient",
            "ingredients",
            "kya dala",
            "kya kya hai isme",
            "recipe",
            "made of",
            "kis cheez se bana",
            "kis se bana",
            "kya padta hai",
        ),
    ),
    (
        "nutrition",
        (
            "calorie",
            "calories",
            "kcal",
            "protein",
            "carbs",
            "carbohydrates",
            "fat",
            "sugar",
            "nutrition",
            "nutritional",
            "macro",
            "macros",
        ),
    ),
    (
        "certifications",
        (
            "halal",
            "kosher",
            "organic",
            "vegan",
            "keto",
            "sugar free",
            "sugar-free",
            "jain certified",
        ),
    ),
    (
        "contact_or_venue",
        (
            "phone",
            "phone number",
            "contact number",
            "mobile number",
            "address",
            "parking",
            "wifi",
            "seating",
            "dine in",
            "dine-in",
        ),
    ),
)

# Generic stopwords that should not be treated as dish search tokens
STOPWORDS = frozenset(
    {
        "a",
        "an",
        "and",
        "are",
        "available",
        "best",
        "batao",
        "bhi",
        "budget",
        "can",
        "chahiye",
        "cheap",
        "cheapest",
        "compare",
        "cost",
        "de",
        "dikhao",
        "dish",
        "dishes",
        "do",
        "eat",
        "fast",
        "fastest",
        "find",
        "food",
        "for",
        "from",
        "give",
        "good",
        "hai",
        "have",
        "highest",
        "how",
        "i",
        "in",
        "is",
        "it",
        "ka",
        "karo",
        "ke",
        "khana",
        "khane",
        "ki",
        "ko",
        "koi",
        "kuch",
        "kya",
        "like",
        "low",
        "main",
        "mann",
        "me",
        "mein",
        "menu",
        "milega",
        "more",
        "mujhe",
        "my",
        "near",
        "nearby",
        "option",
        "options",
        "or",
        "order",
        "please",
        "price",
        "rated",
        "rating",
        "recommend",
        "restaurant",
        "restaurants",
        "rupaye",
        "rupees",
        "sabse",
        "search",
        "show",
        "something",
        "spicy",
        "suggest",
        "tak",
        "the",
        "this",
        "to",
        "top",
        "under",
        "want",
        "what",
        "which",
        "with",
        "within",
        "without",
        "would",
        "you",
        "veg",
        "vegetarian",
        "shakahari",
        "nonveg",
        "jain",
        "eggetarian",
        "teekha",
        "tikha",
        "mild",
        "hot",
        "less",
        "more",
        "first",
        "second",
        "third",
        "fourth",
        "cheaper",
        "faster",
        "free",
        "gluten",
        "dairy",
        "peanut",
        "peanuts",
        "soy",
        "shellfish",
        "egg",
        "eggs",
    }
)


def detect_unavailable_field(text: str) -> Optional[str]:
    """Return the category name if the user asks about a field absent from the dataset."""
    lower = text.lower()
    for category, patterns in UNAVAILABLE_FIELD_PATTERNS:
        for pat in patterns:
            if re.search(rf"\b{re.escape(pat)}\b", lower):
                return category
    return None


class DatasetIndex:
    """In-memory read-only index over the official 120 restaurants and 3,000 dishes."""

    def __init__(self, dataset_dir: Path = DATASET_DIR) -> None:
        with (dataset_dir / "restaurants.json").open("r", encoding="utf-8") as f:
            self.restaurants: list[dict[str, Any]] = json.load(f)
        with (dataset_dir / "dishes.json").open("r", encoding="utf-8") as f:
            self.dishes: list[dict[str, Any]] = json.load(f)

        self.restaurants_by_id: dict[str, dict[str, Any]] = {
            r["id"]: r for r in self.restaurants
        }
        self.dishes_by_id: dict[str, dict[str, Any]] = {d["id"]: d for d in self.dishes}
        self.dishes_by_restaurant: dict[str, list[dict[str, Any]]] = {}
        for d in self.dishes:
            self.dishes_by_restaurant.setdefault(d["restaurant_id"], []).append(d)

        self.cuisines: list[str] = sorted(
            {str(r["cuisine"]) for r in self.restaurants if r.get("cuisine")}
        )
        self.cities: list[str] = sorted(
            {str(r["city"]) for r in self.restaurants if r.get("city")}
        )

        # Build vocabulary of all dish tokens & full dish names for fuzzy/unseen matching
        self.dish_tokens: set[str] = set()
        self.dish_names_lower: list[str] = []
        for d in self.dishes:
            name_l = str(d.get("name", "")).lower()
            self.dish_names_lower.append(name_l)
            for tok in re.findall(r"[a-z]+", name_l):
                if len(tok) >= 3 and tok not in STOPWORDS:
                    self.dish_tokens.add(tok)

        self.restaurant_names_lower: list[str] = [
            str(r.get("name", "")).lower() for r in self.restaurants
        ]

    def extract_dish_query(self, text: str) -> Optional[str]:
        """Extract a dish search term from free-form text using the full 3,000-dish vocabulary."""
        lower = text.lower()
        tokens = re.findall(r"[a-z]+", lower)
        matched_tokens: list[str] = []

        for tok in tokens:
            if len(tok) < 3 or tok in STOPWORDS:
                continue
            if tok in self.dish_tokens:
                matched_tokens.append(tok)
                continue
            # Fuzzy match typos against real dataset dish tokens (e.g. "paner" -> "paneer")
            close = difflib.get_close_matches(tok, self.dish_tokens, n=1, cutoff=0.82)
            if close:
                matched_tokens.append(close[0])

        if not matched_tokens:
            return None

        # Prefer multi-word phrase if consecutive matched tokens form an actual dish substring
        if len(matched_tokens) >= 2:
            phrase = " ".join(matched_tokens[:2])
            if any(phrase in dn for dn in self.dish_names_lower):
                return phrase

        # Otherwise return the most specific (rarest) token or first meaningful dish token
        # e.g., in "paneer tikka", "paneer" is great; in "butter chicken", "butter chicken" matched above
        return matched_tokens[0]

    def find_restaurant(self, query: str) -> Optional[dict[str, Any]]:
        """Find a restaurant by exact, substring, or fuzzy name match."""
        q = query.strip().lower()
        if not q:
            return None
        for r in self.restaurants:
            if r["name"].lower() == q:
                return r
        for r in self.restaurants:
            if q in r["name"].lower():
                return r
        close = difflib.get_close_matches(q, self.restaurant_names_lower, n=1, cutoff=0.75)
        if close:
            target = close[0]
            return next((r for r in self.restaurants if r["name"].lower() == target), None)
        return None

    def dish_exists_in_dataset(self, query: str) -> bool:
        """Return True if any dish in the 3,000-dish dataset matches the query."""
        q = query.strip().lower()
        if not q:
            return False
        if any(q in dn for dn in self.dish_names_lower):
            return True
        tokens = [t for t in re.findall(r"[a-z]+", q) if len(t) >= 3 and t not in STOPWORDS]
        return any(t in self.dish_tokens for t in tokens)

    def search_dishes(
        self,
        query: Optional[str] = None,
        city: Optional[str] = None,
        cuisine: Optional[str] = None,
        diet: Optional[str] = None,
        allergens: Optional[list[str]] = None,
        max_price: Optional[float] = None,
        min_spice: Optional[int] = None,
        open_only: bool = True,
        limit: int = 20,
    ) -> list[dict[str, Any]]:
        """Retrieve grounded dish records joined with restaurant metadata."""
        q_l = query.strip().lower() if query else None
        q_tokens = (
            [t for t in re.findall(r"[a-z]+", q_l) if len(t) >= 3 and t not in STOPWORDS]
            if q_l
            else []
        )
        allergen_set = {a.strip().lower() for a in (allergens or []) if a.strip()}
        results: list[tuple[tuple[int, float, float], dict[str, Any]]] = []

        for d in self.dishes:
            rest = self.restaurants_by_id.get(d["restaurant_id"])
            if not rest:
                continue
            if open_only and not rest.get("is_open", True):
                continue
            if city and city.lower() != "all" and rest.get("city", "").lower() != city.lower():
                continue
            if cuisine and cuisine.lower() not in rest.get("cuisine", "").lower():
                continue
            if diet == "veg" and d.get("veg_type") != "veg":
                continue
            if diet == "jain" and (d.get("veg_type") != "veg" or not d.get("jain_friendly")):
                continue
            if diet == "eggetarian" and d.get("veg_type") not in ("veg", "egg"):
                continue
            if diet == "nonveg" and d.get("veg_type") != "nonveg":
                continue
            if allergen_set:
                d_all = d.get("allergens")
                if not isinstance(d_all, list):
                    continue
                if allergen_set & {str(a).strip().lower() for a in d_all}:
                    continue
            if max_price is not None and float(d.get("price", 0)) > float(max_price):
                continue
            if min_spice is not None and int(d.get("spice_level", 0)) < min_spice:
                continue

            name_l = str(d.get("name", "")).lower()
            if q_l:
                if q_l in name_l:
                    match_score = 0
                elif q_tokens and all(t in name_l for t in q_tokens):
                    match_score = 1
                elif q_tokens and any(t in name_l for t in q_tokens):
                    match_score = 2
                else:
                    continue
            else:
                match_score = 0

            is_salad = 1 if (q_l and "salad" in name_l and "salad" not in q_l) else 0
            rank = (match_score + is_salad, -float(d.get("rating", 0)), float(d.get("price", 0)))
            enriched = {
                **d,
                "restaurant_name": rest["name"],
                "restaurant_rating": rest["rating"],
                "restaurant_cuisine": rest["cuisine"],
                "restaurant_city": rest["city"],
                "restaurant_is_open": rest["is_open"],
            }
            results.append((rank, enriched))

        results.sort(key=lambda item: item[0])
        return [item[1] for item in results[:limit]]


@lru_cache(maxsize=1)
def get_dataset_index() -> DatasetIndex:
    """Return a cached singleton DatasetIndex."""
    return DatasetIndex()
