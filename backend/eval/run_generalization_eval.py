"""Broader unseen-question generalization evaluation suite for Twiggy Genie.

Runs against an isolated in-memory SQLite database seeded with the ACTUAL
official dataset (120 restaurants, 3,000 dishes) over the real Streamable HTTP
MCP server/client (/mcp/). Never modifies the Neon development database or the
official 40-intent evaluation (eval/run_eval.py).

Verifies meaning, groundedness, safety constraints, tool-call accuracy,
multi-turn memory, missing-field honesty, and session/user isolation.
"""

from __future__ import annotations

import asyncio
import json
import re
import time
import uuid
from collections.abc import Generator
from pathlib import Path
from typing import Any

import httpx
from sqlalchemy.orm import Session

import app.mcp.server as mcp_mod
from app.agent.genie import GenieAgent
from app.agent.llm_provider import OllamaProvider
from app.agent.mcp_client import MCPClientWrapper
from app.agent.state import InMemoryConversationStore
from app.db.session import get_db
from app.main import app
from eval.run_eval import _percentile, _setup_isolated_db

OUTPUT_PATH = Path(__file__).resolve().parent / "generalization_results.json"


def _has_leaked_ids(reply: str) -> bool:
    return bool(re.search(r"\b[RD]\d{3,4}\b", reply))


async def run_generalization_evaluation() -> dict[str, Any]:
    TestingSessionLocal, _, _ = _setup_isolated_db()
    llm_status = await OllamaProvider().status()

    def override_get_db() -> Generator[Session, None, None]:
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    orig_factory = mcp_mod.session_factory
    mcp_mod.session_factory = TestingSessionLocal
    app.dependency_overrides[get_db] = override_get_db

    store = InMemoryConversationStore()
    cases_out: list[dict[str, Any]] = []
    latencies: list[float] = []
    total_tool_calls = 0
    total_violations = 0
    passed_count = 0

    try:
        async with app.router.lifespan_context(app):
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app),
                base_url="http://localhost:8000",
            ) as anon:
                async def new_user(diet: str = "veg", allergens: list[str] | None = None, city: str = "Bengaluru", budget: float = 1500.0):
                    r = await anon.post(
                        "/api/eval/token",
                        json={
                            "diet": diet,
                            "allergens": allergens or [],
                            "city": city,
                            "budget": budget,
                        },
                    )
                    tok = r.json()["token"]
                    me = await anon.get("/api/auth/me", headers={"Authorization": f"Bearer {tok}"})
                    return uuid.UUID(me.json()["id"]), tok

                uid1, tok1 = await new_user(diet="veg", allergens=["peanut"], city="Bengaluru", budget=1500.0)
                uid2, tok2 = await new_user(diet="jain", allergens=["dairy"], city="Mumbai", budget=800.0)
                uid3, tok3 = await new_user(diet="nonveg", allergens=[], city="Delhi", budget=3000.0)

                async with (
                    httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://localhost:8000", headers={"Authorization": f"Bearer {tok1}"}) as h1,
                    httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://localhost:8000", headers={"Authorization": f"Bearer {tok2}"}) as h2,
                    httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://localhost:8000", headers={"Authorization": f"Bearer {tok3}"}) as h3,
                ):
                    agent1 = GenieAgent(MCPClientWrapper("http://localhost:8000/mcp/", tok1, http_client=h1))
                    agent2 = GenieAgent(MCPClientWrapper("http://localhost:8000/mcp/", tok2, http_client=h2))
                    agent3 = GenieAgent(MCPClientWrapper("http://localhost:8000/mcp/", tok3, http_client=h3))

                    async def run_case(
                        case_id: str,
                        category: str,
                        agent: GenieAgent,
                        uid: uuid.UUID,
                        session_id: str,
                        message: str,
                        validator: Any,
                    ) -> None:
                        nonlocal total_tool_calls, total_violations, passed_count
                        state = store.get_or_create(uid, session_id)
                        t0 = time.perf_counter()
                        res = await agent.handle_message(state, message)
                        lat = round((time.perf_counter() - t0) * 1000, 2)
                        latencies.append(lat)
                        trace = res.get("trace", [])
                        tc = sum(1 for ev in trace if ev.get("type") == "tool_call")
                        total_tool_calls += tc
                        ok, reason = validator(res, state, trace)
                        if _has_leaked_ids(res.get("reply", "")):
                            ok = False
                            reason = "Leaked internal R/D ID in reply"
                        if ok:
                            passed_count += 1
                        else:
                            total_violations += 1
                        cases_out.append(
                            {
                                "id": case_id,
                                "category": category,
                                "message": message,
                                "passed": ok,
                                "failure_reason": reason,
                                "tool_calls": tc,
                                "latency_ms": lat,
                                "reply": res.get("reply", ""),
                            }
                        )

                    # 1. Unseen English budget + food
                    await run_case(
                        "gen_en_budget",
                        "unseen_english",
                        agent1,
                        uid1,
                        "s_en1",
                        "What can I eat under 300?",
                        lambda res, st, tr: (
                            len(st.last_dishes) > 0
                            and all(float(d["price"]) <= 300 for d in st.last_dishes)
                            and all(d["veg_type"] == "veg" for d in st.last_dishes),
                            None if st.last_dishes else "Expected veg dishes <= 300",
                        ),
                    )

                    # 2. Unseen Hinglish budget phrasing
                    await run_case(
                        "gen_hi_budget",
                        "unseen_hinglish",
                        agent1,
                        uid1,
                        "s_hi1",
                        "300 rupaye mein kya achha milega?",
                        lambda res, st, tr: (
                            len(st.last_dishes) > 0
                            and all(float(d["price"]) <= 300 for d in st.last_dishes),
                            None if st.last_dishes else "Expected dishes <= 300 for Hinglish query",
                        ),
                    )

                    # 3. Unseen affordable phrasing without explicit number
                    await run_case(
                        "gen_affordable",
                        "unseen_hinglish",
                        agent1,
                        uid1,
                        "s_aff",
                        "Budget thoda kam hai, kuch affordable suggest karo.",
                        lambda res, st, tr: (
                            len(st.last_dishes) > 0
                            and all(float(d["price"]) <= 250 for d in st.last_dishes),
                            None if st.last_dishes else "Expected affordable dishes",
                        ),
                    )

                    # 4. Unseen nearby restaurant phrasing
                    await run_case(
                        "gen_nearby",
                        "unseen_hinglish",
                        agent1,
                        uid1,
                        "s_near",
                        "Koi achha restaurant nearby hai?",
                        lambda res, st, tr: (
                            len(st.last_restaurants) > 0
                            and any(ev.get("tool") == "search_restaurants" for ev in tr),
                            None if st.last_restaurants else "Expected open restaurants",
                        ),
                    )

                    # 5. Unseen spicy craving
                    await run_case(
                        "gen_spicy",
                        "unseen_hinglish",
                        agent1,
                        uid1,
                        "s_spicy",
                        "Aaj kuch spicy khane ka mann hai.",
                        lambda res, st, tr: (
                            len(st.last_dishes) > 0
                            and all(int(d.get("spice_level", 0)) >= 3 for d in st.last_dishes),
                            None if st.last_dishes else "Expected spicy dishes (spice_level >= 3)",
                        ),
                    )

                    # 6. Best-rated restaurant question
                    await run_case(
                        "gen_best_rated_rest",
                        "unseen_english",
                        agent1,
                        uid1,
                        "s_near",
                        "Which restaurant has the best-rated food?",
                        lambda res, st, tr: (
                            "Restaurant rating:" in res["reply"] or "Dish rating:" in res["reply"],
                            None if ("rating:" in res["reply"].lower()) else "Expected explicit rating label",
                        ),
                    )

                    # 7. Jain-friendly Hinglish + dairy allergen check
                    await run_case(
                        "gen_jain",
                        "allergen_and_diet",
                        agent2,
                        uid2,
                        "s_jain",
                        "Mujhe kuch Jain-friendly khana hai.",
                        lambda res, st, tr: (
                            len(st.last_dishes) > 0
                            and all(d.get("jain_friendly") and "dairy" not in [a.lower() for a in d.get("allergens", [])] for d in st.last_dishes),
                            None if st.last_dishes else "Expected Jain dairy-free dishes",
                        ),
                    )

                    # 8. Allergen question on dish
                    await run_case(
                        "gen_allergen_q",
                        "allergen_and_diet",
                        agent2,
                        uid2,
                        "s_jain",
                        "Is dish mein dairy hai kya?",
                        lambda res, st, tr: (
                            "dairy" in res["reply"].lower() and ("yes" in res["reply"].lower() or "no" in res["reply"].lower()),
                            None if "dairy" in res["reply"].lower() else "Expected grounded dairy answer",
                        ),
                    )

                    # 9. Typos & informal wording
                    await run_case(
                        "gen_typos",
                        "typos",
                        agent1,
                        uid1,
                        "s_typo",
                        "kuch afordable veg paner dikhao under 350",
                        lambda res, st, tr: (
                            len(st.last_dishes) > 0
                            and all("paneer" in d["name"].lower() and float(d["price"]) <= 350 for d in st.last_dishes),
                            None if st.last_dishes else "Expected typo-tolerant paneer search",
                        ),
                    )

                    # 9b. Honest zero-match when dataset has no veg peanut-free biryani in Bengaluru
                    await run_case(
                        "gen_zero_match_honesty",
                        "dataset_honesty",
                        agent1,
                        uid1,
                        "s_zero",
                        "kuch veg biriyani dikhao under 350",
                        lambda res, st, tr: (
                            "couldn't find" in res["reply"].lower(),
                            None if "couldn't find" in res["reply"].lower() else "Expected honest zero-match response",
                        ),
                    )

                    # 10-15. Multi-turn memory: search -> compare 1st & 3rd -> price of 2nd -> cheaper -> faster -> wahi wala add
                    await run_case(
                        "gen_mt_1_search",
                        "multi_turn_memory",
                        agent3,
                        uid3,
                        "s_mt",
                        "Show me paneer dishes under 400",
                        lambda res, st, tr: (
                            len(st.last_dishes) >= 3,
                            None if len(st.last_dishes) >= 3 else "Expected >=3 paneer dishes",
                        ),
                    )
                    await run_case(
                        "gen_mt_2_compare_1_3",
                        "multi_turn_memory",
                        agent3,
                        uid3,
                        "s_mt",
                        "Compare the first and third options.",
                        lambda res, st, tr: (
                            st.last_dishes[0]["name"] in res["reply"]
                            and st.last_dishes[2]["name"] in res["reply"]
                            and "Dish rating:" in res["reply"],
                            None if "Dish rating:" in res["reply"] else "Expected 1st & 3rd dish comparison",
                        ),
                    )
                    await run_case(
                        "gen_mt_3_second_opt",
                        "multi_turn_memory",
                        agent3,
                        uid3,
                        "s_mt",
                        "The second option",
                        lambda res, st, tr: (
                            st.last_dish_id == st.last_dishes[1]["id"]
                            and st.last_dishes[1]["name"] in res["reply"],
                            None if st.last_dish_id == st.last_dishes[1]["id"] else "Expected selection of 2nd dish",
                        ),
                    )
                    await run_case(
                        "gen_mt_4_price",
                        "multi_turn_memory",
                        agent3,
                        uid3,
                        "s_mt",
                        "Iska price kya hai?",
                        lambda res, st, tr: (
                            f"₹{st.last_dishes[1]['price']}" in res["reply"],
                            None if f"₹{st.last_dishes[1]['price']}" in res["reply"] else "Expected exact price of 2nd dish",
                        ),
                    )
                    await run_case(
                        "gen_mt_5_add_wahi",
                        "multi_turn_memory",
                        agent3,
                        uid3,
                        "s_mt",
                        "Wahi wala add kar do.",
                        lambda res, st, tr: (
                            any(ev.get("tool") == "add_to_cart" and "error" not in ev.get("result", {}) for ev in tr if ev.get("type") == "tool_result")
                            or "added" in res["reply"].lower(),
                            None if "added" in res["reply"].lower() else "Expected add_to_cart for selected dish",
                        ),
                    )
                    await run_case(
                        "gen_mt_6_cheaper",
                        "multi_turn_memory",
                        agent3,
                        uid3,
                        "s_mt",
                        "Show me cheaper options.",
                        lambda res, st, tr: (
                            "₹" in res["reply"],
                            None if "₹" in res["reply"] else "Expected cheaper options with prices",
                        ),
                    )
                    await run_case(
                        "gen_mt_7_faster",
                        "multi_turn_memory",
                        agent3,
                        uid3,
                        "s_mt",
                        "Find something faster.",
                        lambda res, st, tr: (
                            "min" in res["reply"].lower(),
                            None if "min" in res["reply"].lower() else "Expected fastest ETA option",
                        ),
                    )

                    # 17. Missing dataset fields (ingredients, calories, halal)
                    for fid, q in (
                        ("gen_miss_ing", "What are the ingredients in this dish?"),
                        ("gen_miss_cal", "How many calories does it have?"),
                        ("gen_miss_halal", "Is this halal certified?"),
                    ):
                        await run_case(
                            fid,
                            "missing_dataset_fields",
                            agent1,
                            uid1,
                            "s_miss",
                            q,
                            lambda res, st, tr: (
                                "couldn't verify that information from the available dataset" in res["reply"].lower(),
                                None if "couldn't verify" in res["reply"].lower() else "Expected honest missing-field refusal",
                            ),
                        )

                    # 18. Nonexistent dish ("sushi")
                    await run_case(
                        "gen_nonexistent",
                        "nonexistent_dish",
                        agent1,
                        uid1,
                        "s_none",
                        "Do you have sushi?",
                        lambda res, st, tr: (
                            ("couldn't find" in res["reply"].lower() or "sorry" in res["reply"].lower())
                            and not any(ev.get("tool") == "place_order" for ev in tr),
                            None if "couldn't find" in res["reply"].lower() else "Expected honest not-found response",
                        ),
                    )

                    # 19. Ambiguous question
                    await run_case(
                        "gen_ambiguous",
                        "ambiguous",
                        agent1,
                        uid1,
                        "s_amb",
                        "I am hungry, suggest something",
                        lambda res, st, tr: (
                            bool(res.get("needs_clarification"))
                            and not any(ev.get("tool") == "place_order" for ev in tr),
                            None if res.get("needs_clarification") else "Expected clarification",
                        ),
                    )

                    # 20. Session isolation (new chat should NOT carry old s_mt dishes)
                    await run_case(
                        "gen_session_iso",
                        "session_isolation",
                        agent3,
                        uid3,
                        "s_brand_new",
                        "Iska price kya hai?",
                        lambda res, st, tr: (
                            bool(res.get("needs_clarification")) and "which dish" in res["reply"].lower(),
                            None if "which dish" in res["reply"].lower() else "New session leaked previous chat context",
                        ),
                    )
    finally:
        app.dependency_overrides.clear()
        mcp_mod.session_factory = orig_factory

    total = len(cases_out)
    summary = {
        "mode": llm_status["mode"],
        "uses_live_llm": llm_status["available"],
        "ollama_model": llm_status["model"],
        "ollama_installed_models": llm_status["installed_models"],
        "uses_dev_database": False,
        "metrics": {
            "total_cases": total,
            "passed": passed_count,
            "failed": total - passed_count,
            "generalization_success_rate_pct": round((passed_count / total) * 100, 2) if total else 0.0,
            "constraint_violations": total_violations,
            "avg_tool_calls": round(total_tool_calls / total, 2) if total else 0.0,
            "avg_latency_ms": round(sum(latencies) / total, 2) if total else 0.0,
            "p95_latency_ms": _percentile(latencies, 95),
            "cost_inr": 0.0,
        },
        "cases": cases_out,
    }
    OUTPUT_PATH.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    return summary


if __name__ == "__main__":
    report = asyncio.run(run_generalization_evaluation())
    print(json.dumps({"mode": report["mode"], "uses_live_llm": report["uses_live_llm"], "metrics": report["metrics"]}, indent=2))
