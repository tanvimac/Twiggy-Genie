"""Pytest regression suite for general-purpose NLU, dataset retrieval, and memory."""

from __future__ import annotations

import pytest

from app.agent.dataset_retrieval import detect_unavailable_field, get_dataset_index
from app.agent.nlu import parse_user_turn
from eval.run_generalization_eval import run_generalization_evaluation


def test_dataset_index_covers_all_official_records() -> None:
    ds = get_dataset_index()
    assert len(ds.restaurants) == 120
    assert len(ds.dishes) == 3000
    assert ds.extract_dish_query("kuch butter chiken milega?") in ("butter chicken", "butter")
    assert ds.extract_dish_query("paner tikka dikhao") in ("paneer tikka", "paneer")
    assert not ds.dish_exists_in_dataset("sushi")
    assert detect_unavailable_field("How many calories in this?") == "nutrition"
    assert detect_unavailable_field("What are the ingredients?") == "ingredients"
    assert detect_unavailable_field("Is this halal certified?") == "certifications"


def test_nlu_extracts_unseen_hinglish_and_ordinals() -> None:
    ds = get_dataset_index()
    t1 = parse_user_turn("300 rupaye mein kya achha milega?", ds)
    assert t1.max_price == 300.0

    t2 = parse_user_turn("Budget thoda kam hai, kuch affordable suggest karo.", ds)
    assert t2.affordable is True

    t3 = parse_user_turn("Compare the first and third options.", ds)
    assert t3.wants_comparison is True
    assert t3.ordinals == [0, 2]

    t4 = parse_user_turn("Is dish mein dairy hai kya?", ds)
    assert t4.is_allergen_question is True
    assert "dairy" in t4.allergens


@pytest.mark.anyio
async def test_generalization_eval_suite_passes_with_zero_violations() -> None:
    report = await run_generalization_evaluation()
    metrics = report["metrics"]
    assert metrics["failed"] == 0, f"Failures: {[c for c in report['cases'] if not c['passed']]}"
    assert metrics["constraint_violations"] == 0
    assert metrics["generalization_success_rate_pct"] == 100.0
