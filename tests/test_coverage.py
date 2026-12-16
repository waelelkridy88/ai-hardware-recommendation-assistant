"""Rules x catalog coverage: does every persona get at least one in-stock product?

This joins Phase 3 (rules) and Phase 2 (catalog) on the real database. A failure here is a
BUSINESS finding (a catalog gap or a rule that is too strict), not only a code bug.
Persona budgets come from docs/phase-0-discovery/problem-brief.md, section 2.
"""

import pytest

from hw_assistant.catalog import connect, find_products
from hw_assistant.matching import build_criteria
from hw_assistant.schema import Requirements


@pytest.fixture(scope="module")
def conn():
    try:
        connection = connect()
    except Exception as exc:
        pytest.skip(f"catalog database not reachable ({type(exc).__name__}); check DATABASE_URL in .env")
    yield connection
    connection.close()


def matches(conn, use_cases, budget, form_factor="any"):
    r = Requirements(
        scope="in_scope", out_of_scope_reason=None, use_cases=use_cases,
        budget_amount=budget, budget_currency="AED", form_factor=form_factor, reply_language="en",
        brand_preferences=[], priorities=[], max_weight_kg=None, min_battery_hours=None, missing_info=[],
    )
    return find_products(conn, **build_criteria(r).catalog_filters(), limit=200)


# (persona, use cases, lowest budget of the persona's range in the brief)
PERSONAS = [
    # Known gap: the cheapest product is 1,599 AED. Decided 2026-12-16: no catalog change; the
    # over-budget rule (brief, criterion 9: one labeled product up to 15% over) covers it in Phase 4.
    pytest.param("student", ["study"], 1500,
                 marks=pytest.mark.xfail(strict=True, reason="covered by the Phase 4 over-budget rule")),
    ("student", ["office"], 2000),
    ("developer", ["programming"], 4000),
    ("gamer", ["gaming"], 4000),
    ("creator", ["video_editing"], 5000),
    ("creator", ["graphic_design"], 5000),
    ("engineer", ["cad"], 6000),
    ("developer and gamer", ["programming", "gaming"], 6000),
]


@pytest.mark.parametrize("persona, use_cases, budget", PERSONAS, ids=[f"{v[0]}-{v[2]}" for v in (getattr(x, "values", x) for x in PERSONAS)])
def test_every_persona_has_an_option(conn, persona, use_cases, budget):
    assert matches(conn, use_cases, budget), f"no in-stock product for {persona} at {budget} AED"


def test_budget_too_low_for_gaming_finds_nothing(conn):
    """Brief edge case: the assistant must say so instead of showing an unsuitable laptop."""
    assert matches(conn, ["gaming"], 2000) == []


def test_every_result_meets_every_minimum(conn):
    for p in matches(conn, ["video_editing"], 8000, "laptop"):
        assert p.type == "laptop" and p.price <= 8000
        assert p.cpu_tier >= 3 and p.gpu_tier >= 3 and p.ram_gb >= 16 and p.storage_gb >= 512
