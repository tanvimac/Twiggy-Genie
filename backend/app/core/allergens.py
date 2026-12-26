"""Single source of truth for allergen normalization and validation.

Dataset canonical allergen names:
    dairy, egg, gluten, peanut, shellfish, soy, tree_nut
"""

from __future__ import annotations

import re

CANONICAL_ALLERGENS: frozenset[str] = frozenset(
    {
        "dairy",
        "egg",
        "gluten",
        "peanut",
        "shellfish",
        "soy",
        "tree_nut",
    }
)

# Normalized token (lowercase, hyphens/underscores collapsed to single spaces) -> canonical tuple
_ALLERGEN_SYNONYMS: dict[str, tuple[str, ...]] = {
    # dairy
    "dairy": ("dairy",),
    "dairies": ("dairy",),
    "milk": ("dairy",),
    "lactose": ("dairy",),
    "cheese": ("dairy",),
    "butter": ("dairy",),
    "paneer": ("dairy",),
    "cream": ("dairy",),
    "curd": ("dairy",),
    "yogurt": ("dairy",),
    "ghee": ("dairy",),
    # egg
    "egg": ("egg",),
    "eggs": ("egg",),
    "anda": ("egg",),
    "ande": ("egg",),
    # gluten
    "gluten": ("gluten",),
    "wheat": ("gluten",),
    "maida": ("gluten",),
    "barley": ("gluten",),
    "rye": ("gluten",),
    # peanut
    "peanut": ("peanut",),
    "peanuts": ("peanut",),
    "groundnut": ("peanut",),
    "groundnuts": ("peanut",),
    "moongfali": ("peanut",),
    "mungfali": ("peanut",),
    # shellfish
    "shellfish": ("shellfish",),
    "prawn": ("shellfish",),
    "prawns": ("shellfish",),
    "shrimp": ("shellfish",),
    "shrimps": ("shellfish",),
    "crab": ("shellfish",),
    "crabs": ("shellfish",),
    "lobster": ("shellfish",),
    "lobsters": ("shellfish",),
    # soy
    "soy": ("soy",),
    "soya": ("soy",),
    "soybean": ("soy",),
    "soybeans": ("soy",),
    "tofu": ("soy",),
    # tree_nut
    "tree nut": ("tree_nut",),
    "tree nuts": ("tree_nut",),
    "treenut": ("tree_nut",),
    "treenuts": ("tree_nut",),
    "almond": ("tree_nut",),
    "almonds": ("tree_nut",),
    "cashew": ("tree_nut",),
    "cashews": ("tree_nut",),
    "walnut": ("tree_nut",),
    "walnuts": ("tree_nut",),
    "pistachio": ("tree_nut",),
    "pistachios": ("tree_nut",),
    "hazelnut": ("tree_nut",),
    "hazelnuts": ("tree_nut",),
    "pecan": ("tree_nut",),
    "pecans": ("tree_nut",),
    # ambiguous "nut"/"nuts" maps to BOTH peanut and tree_nut for safety
    "nut": ("peanut", "tree_nut"),
    "nuts": ("peanut", "tree_nut"),
}


def _clean_key(raw: str) -> str:
    """Lowercase, replace hyphens/underscores with spaces, collapse whitespace."""
    cleaned = re.sub(r"[-_]+", " ", raw.strip().lower())
    cleaned = re.sub(r"\s+", " ", cleaned)
    return cleaned


def normalize_allergen_token(raw: str) -> tuple[str, ...]:
    """Map a single raw allergen string to canonical allergen tuple(s).

    Raises ValueError if the allergen is unknown.
    """
    key = _clean_key(raw)
    if not key:
        return ()
    if key in _ALLERGEN_SYNONYMS:
        return _ALLERGEN_SYNONYMS[key]
    # Simple plural stripping fallback (e.g., "soybeans" -> "soybean")
    if key.endswith("s") and key[:-1] in _ALLERGEN_SYNONYMS:
        return _ALLERGEN_SYNONYMS[key[:-1]]
    raise ValueError(
        f"Unknown allergen '{raw.strip()}'. Allowed allergens: {', '.join(sorted(CANONICAL_ALLERGENS))} "
        "(or common synonyms such as peanuts, groundnut, milk, lactose, prawn, shrimp, soya, wheat, nuts)."
    )


def normalize_allergens_strict(allergens: list[str] | None) -> list[str]:
    """Normalize and deduplicate allergens for API input; raise ValueError on any unknown value."""
    if not allergens:
        return []
    result: list[str] = []
    seen: set[str] = set()
    for raw in allergens:
        if not isinstance(raw, str):
            raise ValueError(f"Invalid allergen value: {raw!r}.")
        if not raw.strip():
            continue
        for canon in normalize_allergen_token(raw):
            if canon not in seen:
                seen.add(canon)
                result.append(canon)
    return result


def expand_allergens_for_check(allergens: list[str] | None) -> tuple[set[str], bool]:
    """Normalize stored/session allergens for dish safety checks.

    Returns (canonical_set, has_unknown).
    If has_unknown is True, callers must fail closed (treat dishes as unsafe)
    so an unrecognized legacy allergen stored in the DB can never be bypassed.
    """
    if not allergens:
        return set(), False
    canonical: set[str] = set()
    has_unknown = False
    for raw in allergens:
        if not isinstance(raw, str) or not raw.strip():
            continue
        try:
            for item in normalize_allergen_token(raw):
                canonical.add(item)
        except ValueError:
            has_unknown = True
    return canonical, has_unknown
