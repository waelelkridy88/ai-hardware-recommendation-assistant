"""Phase 4 evaluation: every in-scope scenario, using its EXPECTED requirements (not the LLM).

This isolates ranking from extraction and checks the brief's targets (section 4):
- 100% product existence and price/stock consistency with the database,
- every product meets the rules and the budget rule (criterion 9),
- no duplicate make + model, at most 3 in-budget products and at most 1 over-budget product.
"""

from pathlib import Path

import pytest
import yaml

from hw_assistant.catalog import connect, get_product
from hw_assistant.ranking import OVER_BUDGET_LIMIT, recommend
from hw_assistant.schema import Requirements

SCENARIOS = Path(__file__).resolve().parents[1] / "eval" / "scenarios.yaml"


def in_scope_scenarios():
    data = yaml.safe_load(SCENARIOS.read_text(encoding="utf-8"))
    return [s for s in data if s["expected"]["scope"] == "in_scope"]


def expected_requirements(expected: dict) -> Requirements:
    form_factor = expected.get("form_factor", "any")
    if isinstance(form_factor, list):   # any of several answers is accepted: use the first
        form_factor = form_factor[0]
    return Requirements(
        scope="in_scope", out_of_scope_reason=None,
        use_cases=expected["use_cases_required"],
        budget_amount=expected.get("budget_amount"),
        budget_currency=expected.get("budget_currency"),
        form_factor=form_factor, reply_language="en",
        brand_preferences=expected.get("brand_preferences", []),
        priorities=expected.get("priorities_must_include", []),
        max_weight_kg=expected.get("max_weight_kg"),
        min_battery_hours=expected.get("min_battery_hours"),
        missing_info=[],
    )


@pytest.fixture(scope="module")
def conn():
    try:
        connection = connect()
    except Exception as exc:
        pytest.skip(f"catalog database not reachable ({type(exc).__name__}); check DATABASE_URL in .env")
    yield connection
    connection.close()


@pytest.mark.parametrize("scenario", in_scope_scenarios(), ids=lambda s: f"scenario-{s['id']}")
def test_recommendations_follow_every_rule(conn, scenario):
    result = recommend(conn, expected_requirements(scenario["expected"]))
    c = result.criteria
    in_budget = [r for r in result.items if r.over_budget_by_aed is None]
    over_budget = [r for r in result.items if r.over_budget_by_aed is not None]

    assert len(in_budget) <= 3 and len(over_budget) <= 1
    families = [(r.product.make, r.product.model) for r in result.items]
    assert len(families) == len(set(families)), "duplicate make + model"
    if over_budget:
        assert not in_budget, "over-budget product shown although in-budget products fit"

    for r in result.items:
        p = r.product
        db = get_product(conn, p.code)
        assert db == p, f"{p.code}: not identical to the database record"
        assert p.in_stock
        assert p.cpu_tier >= c.minimum.cpu_tier and p.gpu_tier >= c.minimum.gpu_tier
        assert p.ram_gb >= c.minimum.ram_gb and p.storage_gb >= c.minimum.storage_gb
        if c.product_type:
            assert p.type == c.product_type
        if c.max_weight_kg is not None:
            assert p.weight_kg is not None and p.weight_kg <= c.max_weight_kg
        if c.max_price_aed is not None:
            assert p.price <= c.max_price_aed * OVER_BUDGET_LIMIT
            assert (p.price > c.max_price_aed) == (r.over_budget_by_aed is not None), "budget label wrong"
