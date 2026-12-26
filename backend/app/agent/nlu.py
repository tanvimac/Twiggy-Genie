"""General-purpose English/Hindi/Hinglish NLU & constraint extractor for Twiggy Genie.

Works both as:
1. The primary deterministic + dataset-vocabulary NLU when no local Ollama LLM is running.
2. A strict schema/entity normalizer alongside Ollama structured intent output.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Optional

from app.agent.dataset_retrieval import DatasetIndex, detect_unavailable_field

NUMBER_WORDS: dict[str, int] = {
    "one": 1,
    "ek": 1,
    "two": 2,
    "do": 2,
    "three": 3,
    "teen": 3,
    "four": 4,
    "char": 4,
    "five": 5,
    "paanch": 5,
    "six": 6,
    "chhe": 6,
    "seven": 7,
    "saat": 7,
    "eight": 8,
    "aath": 8,
    "nine": 9,
    "nau": 9,
    "ten": 10,
    "das": 10,
}

ORDINAL_PATTERNS: tuple[tuple[str, int], ...] = (
    (r"\b(?:1st|first|pehla|pehli|pehle|number\s*1|#1)\b", 0),
    (r"\b(?:2nd|second|doosra|dusra|doosri|dusri|number\s*2|#2)\b", 1),
    (r"\b(?:3rd|third|teesra|tisra|teesri|tisri|number\s*3|#3)\b", 2),
    (r"\b(?:4th|fourth|chautha|chauthi|number\s*4|#4)\b", 3),
    (r"\b(?:5th|fifth|paanchva|number\s*5|#5)\b", 4),
    (r"\b(?:last|aakhri|akhri)\b", -1),
)

TYPO_CORRECTIONS: tuple[tuple[str, str], ...] = (
    (r"\b(?:biriyani|briyani|birani)\b", "biryani"),
    (r"\b(?:paner|panir|panner)\b", "paneer"),
    (r"\b(?:vegitarian|vegeterian|vegiterian)\b", "vegetarian"),
    (r"\b(?:glutten|glutan)\b", "gluten"),
    (r"\b(?:piza|pizzza)\b", "pizza"),
    (r"\b(?:resturant|restraunt|restarent|restaurent)\b", "restaurant"),
    (r"\b(?:allargy|alergy|alergic|allergic)\b", "allergy"),
    (r"\b(?:chiken|chickn)\b", "chicken"),
    (r"\b(?:spcy|spicey)\b", "spicy"),
    (r"\b(?:afordable|affortable)\b", "affordable"),
    (r"\b(?:cheper|cheapst)\b", "cheapest"),
)

CUISINE_SYNONYMS: list[tuple[tuple[str, ...], str]] = [
    (("biryani", "pulao", "dum"), "Biryani"),
    (("north indian", "naan", "roti", "butter chicken", "dal", "kulcha", "paratha", "thali", "tandoori"), "North Indian"),
    (("south indian", "dosa", "idli", "vada", "sambar", "uttapam"), "South Indian"),
    (("chinese", "noodles", "hakka", "manchurian", "fried rice", "momos", "chili"), "Chinese"),
    (("dessert", "desserts", "sweet", "mithai", "cake", "ice cream", "gulab jamun", "brownie", "halwa", "meetha", "rasmalai"), "Desserts"),
    (("healthy", "salad", "bowl", "protein", "oats"), "Healthy"),
    (("seafood", "fish", "prawn", "crab"), "Seafood"),
    (("street food", "chaat", "pani puri", "golgappa", "pav bhaji", "samosa", "vada pav", "tikki"), "Street Food"),
]

# Items that are valid food queries even if absent from the 3,000-dish dataset
EXTERNAL_FOOD_TERMS: tuple[str, ...] = (
    "pizza",
    "burger",
    "burgers",
    "pasta",
    "sushi",
    "tacos",
    "sandwich",
    "momos",
    "wrap",
    "rolls",
    "kebab",
    "kebabs",
    "shawarma",
    "avocado toast",
    "ramen",
    "waffle",
)

ALLERGEN_SYNONYMS: list[tuple[tuple[str, ...], str]] = [
    (("gluten", "wheat", "maida"), "gluten"),
    (("peanut", "peanuts", "moongfali"), "peanut"),
    (("dairy", "milk", "lactose"), "dairy"),
    (("egg", "eggs", "anda"), "egg"),
    (("shellfish", "shrimp", "prawn", "crab"), "shellfish"),
    (("soy", "soya"), "soy"),
    (("tree nut", "tree_nut", "nut", "nuts", "almond", "cashew", "walnut"), "tree_nut"),
]

FOOD_DISCOVERY_KEYWORDS = (
    "search",
    "find",
    "restaurant",
    "restaurants",
    "food",
    "hungry",
    "eat",
    "order",
    "suggest",
    "recommend",
    "show",
    "dikhao",
    "batao",
    "khana",
    "bhook",
    "bhukh",
    "khane",
    "chahiye",
    "milega",
    "spicy",
    "teekha",
    "chatpata",
    "mild",
    "veg",
    "vegetarian",
    "shakahari",
    "jain",
    "nonveg",
    "non-veg",
    "egg",
    "lunch",
    "dinner",
    "breakfast",
    "snack",
    "craving",
    "near me",
    "nearby",
    "paas",
    "under",
    "below",
    "within",
    "andar",
    "budget",
    "affordable",
    "cheap",
    "sasta",
    "fast",
    "jaldi",
    "top rated",
    "best",
    "rated",
    "pizza",
    "burger",
    "sushi",
    "pasta",
    "tacos",
)

OFF_TOPIC_PATTERNS = (
    "capital of",
    "president of",
    "prime minister",
    "weather",
    "temperature",
    "write code",
    "python",
    "javascript",
    "solve",
    "math",
    "cricket",
    "score",
    "movie",
    "song",
    "joke",
    "poem",
    "news",
    "stock",
    "bitcoin",
    "homework",
    "translate",
)

GREETING_WORDS = {
    "hi",
    "hello",
    "hey",
    "namaste",
    "hii",
    "hlo",
    "good morning",
    "good evening",
    "good afternoon",
}


def normalize_typos(lower: str) -> str:
    out = lower
    for pat, repl in TYPO_CORRECTIONS:
        out = re.sub(pat, repl, out)
    return out


def extract_allergens(lower: str) -> list[str]:
    found: list[str] = []
    has_exclusion_cue = any(
        k in lower
        for k in (
            "allergy",
            "allergic",
            "safe",
            "mat karna",
            "mat dena",
            "without",
            "free",
            "avoid",
            "bina",
            "no ",
            "hai kya",
            "contain",
            "contains",
            "isme",
            "mein",
        )
    )
    if not has_exclusion_cue:
        return found
    for synonyms, canonical in ALLERGEN_SYNONYMS:
        if any(re.search(rf"\b{re.escape(s)}\b", lower) for s in synonyms):
            if canonical not in found:
                found.append(canonical)
    return found


def extract_budget(lower: str) -> Optional[float]:
    patterns = (
        r"(?:under|below|within|max|less\s+than|upto|up\s+to)\s*₹?\s*(\d+)",
        r"₹\s*(\d+)\s*(?:ke\s*andar|se\s*kam|tak|mein|me|budget)?",
        r"(\d+)\s*(?:rupaye|rupees|rs|inr)?\s*(?:ke\s*andar|se\s*kam|tak|mein|me)\b",
        r"budget\s*(?:is|of|hai)?\s*₹?\s*(\d+)",
    )
    for pat in patterns:
        m = re.search(pat, lower)
        if m:
            return float(m.group(1))
    return None


def extract_affordable(lower: str) -> bool:
    return any(
        k in lower
        for k in (
            "affordable",
            "budget thoda kam",
            "kam budget",
            "low budget",
            "pocket friendly",
            "inexpensive",
            "sasta",
            "cheap",
            "cheaper",
            "cheapest",
        )
    )


def extract_eta(lower: str) -> Optional[int]:
    patterns = (
        r"(?:in|within|under)\s*(\d+)\s*(?:min|mins|minutes)",
        r"(\d+)\s*(?:min|mins|minutes)\s*(?:ke\s*andar|mein|me)",
    )
    for pat in patterns:
        m = re.search(pat, lower)
        if m:
            return int(m.group(1))
    if any(k in lower for k in ("jaldi", "fast delivery", "quick delivery", "asap", "something faster")):
        return 30
    return None


def extract_cuisine(lower: str) -> Optional[str]:
    for keywords, canonical in CUISINE_SYNONYMS:
        if any(re.search(rf"\b{re.escape(k)}\b", lower) for k in keywords):
            return canonical
    return None


def extract_external_food_term(lower: str) -> Optional[str]:
    for term in EXTERNAL_FOOD_TERMS:
        if re.search(rf"\b{re.escape(term)}\b", lower):
            return term
    return None


def extract_diet(lower: str) -> Optional[str]:
    if re.search(r"\bjain\b", lower) or "no onion" in lower or "bina pyaz" in lower:
        return "jain"
    if any(
        re.search(rf"\b{re.escape(k)}\b", lower)
        for k in ("non veg", "non-veg", "nonveg", "chicken", "mutton", "meat")
    ):
        return "nonveg"
    if any(
        re.search(rf"\b{re.escape(k)}\b", lower)
        for k in ("pure veg", "vegetarian", "veg", "shakahari")
    ):
        return "veg"
    return None


def extract_ordinals(lower: str) -> list[int]:
    found: list[tuple[int, int]] = []
    for pat, idx in ORDINAL_PATTERNS:
        for m in re.finditer(pat, lower):
            found.append((m.start(), idx))
    found.sort(key=lambda item: item[0])
    indices: list[int] = []
    for _, idx in found:
        if idx not in indices:
            indices.append(idx)
    return indices


def extract_quantity(lower: str) -> Optional[int]:
    # Ignore numbers that represent rupees/budget/minutes/ordinals
    cleaned = re.sub(r"₹\s*\d+", " ", lower)
    cleaned = re.sub(r"\b\d+\s*(?:rupaye|rupees|rs|inr|min|mins|minutes)\b", " ", cleaned)
    cleaned = re.sub(r"\b(?:number\s*#?\d+|#\d+)\b", " ", cleaned)
    digit_match = re.search(r"\b(\d+)\b", cleaned)
    if digit_match:
        val = int(digit_match.group(1))
        if 1 <= val <= 50:
            return val
    for word, val in NUMBER_WORDS.items():
        if re.search(rf"\b{word}\b", cleaned):
            return val
    return None


def has_context_reference(lower: str) -> bool:
    return any(
        p in lower
        for p in (
            "that one",
            "this one",
            "wahi wala",
            "wohi wala",
            "wahi add",
            "iska price",
            "iske price",
            "how much is it",
            "how much is that",
            "add this",
            "add it",
            "isko cart",
            "ye add",
            "yeh add",
            "ye order",
            "yeh order",
            "isko order",
            "order this",
            "these options",
            "inmein",
            "ismein",
            "in sabka",
        )
    )


@dataclass
class ParsedTurn:
    lower: str
    missing_field: Optional[str] = None
    allergens: list[str] = field(default_factory=list)
    is_allergen_question: bool = False
    is_price_question: bool = False
    is_rating_question: bool = False
    wants_comparison: bool = False
    wants_cheaper: bool = False
    wants_faster: bool = False
    wants_more: bool = False
    wants_alternate: bool = False
    ordinals: list[int] = field(default_factory=list)
    cuisine: Optional[str] = None
    dish_query: Optional[str] = None
    external_food_term: Optional[str] = None
    diet: Optional[str] = None
    max_price: Optional[float] = None
    affordable: bool = False
    min_spice: Optional[int] = None
    max_eta: Optional[int] = None
    quantity: Optional[int] = None
    has_context_ref: bool = False


def parse_user_turn(text: str, dataset: DatasetIndex) -> ParsedTurn:
    """Parse any unseen English/Hindi/Hinglish message into structured intent & constraints."""
    lower = normalize_typos(text.strip().lower())
    missing_field = detect_unavailable_field(lower)
    allergens = extract_allergens(lower)
    is_allergen_question = any(
        k in lower for k in ("hai kya", "contain", "contains", "allergen", "allergens")
    ) and (bool(allergens) or "allergen" in lower)
    is_price_question = any(
        k in lower for k in ("price kya", "kya price", "how much", "kitne ka", "cost", "rate kya")
    )
    is_rating_question = any(
        k in lower
        for k in (
            "highest rated",
            "highly rated",
            "highly-rated",
            "best rated",
            "best-rated",
            "top rated",
            "top-rated",
            "sabse accha rated",
            "sabse achha rated",
            "best rating",
            "highest rating",
        )
    )
    wants_comparison = any(
        k in lower for k in ("compare", "comparison", "in sabka comparison", "in dono")
    )
    wants_cheaper = any(
        k in lower
        for k in ("cheaper", "cheapest", "lowest price", "sabse sasta", "sasta", "less expensive")
    )
    wants_faster = any(
        k in lower
        for k in (
            "fastest",
            "quickest",
            "faster",
            "something faster",
            "sabse jaldi",
            "shortest eta",
            "fast delivery",
        )
    )
    wants_more = any(
        k in lower
        for k in (
            "aur options",
            "more options",
            "show more",
            "aur dikhao",
            "more dishes",
            "what else",
            "anything else",
            "aur kya",
        )
    )
    wants_alternate = any(
        k in lower
        for k in (
            "doosra option",
            "dusra option",
            "another option",
            "next option",
            "something else",
            "doosra dikhao",
            "dusra dikhao",
        )
    )

    cuisine = extract_cuisine(lower)
    ext_food = extract_external_food_term(lower)
    dish_query = dataset.extract_dish_query(lower)
    if ext_food and not dataset.dish_exists_in_dataset(ext_food):
        # Preserve external food query (e.g. "sushi", "pizza") so we search & return 0 instead of guessing
        dish_query = ext_food

    min_spice: Optional[int] = None
    if any(k in lower for k in ("spicy", "teekha", "tikha", "chatpata", "masaledar", "hot")):
        min_spice = 3

    return ParsedTurn(
        lower=lower,
        missing_field=missing_field,
        allergens=allergens,
        is_allergen_question=is_allergen_question,
        is_price_question=is_price_question,
        is_rating_question=is_rating_question,
        wants_comparison=wants_comparison,
        wants_cheaper=wants_cheaper,
        wants_faster=wants_faster,
        wants_more=wants_more,
        wants_alternate=wants_alternate,
        ordinals=extract_ordinals(lower),
        cuisine=cuisine,
        dish_query=dish_query,
        external_food_term=ext_food,
        diet=extract_diet(lower),
        max_price=extract_budget(lower),
        affordable=extract_affordable(lower),
        min_spice=min_spice,
        max_eta=extract_eta(lower),
        quantity=extract_quantity(lower),
        has_context_ref=has_context_reference(lower),
    )
