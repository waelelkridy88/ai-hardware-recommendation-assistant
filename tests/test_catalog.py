"""Integration tests against the real catalog database (hw_store).

They are skipped when the database is not reachable, so the rule tests still run anywhere.
Load the schema and seed first (README, "Set up the catalog database").
"""

import importlib.util
from decimal import Decimal
from pathlib import Path

import pytest

from hw_assistant.catalog import connect, find_products, get_product

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def conn():
    try:
        connection = connect()
    except Exception as exc:  # no .env, server down, wrong password
        # Only the error type: a raw message can echo parts of DATABASE_URL, password included.
        pytest.skip(f"catalog database not reachable ({type(exc).__name__}); check DATABASE_URL in .env")
    yield connection
    connection.close()


@pytest.fixture(scope="module")
def seed_rows():
    path = ROOT / "db" / "seed" / "generate_products_seed.py"
    spec = importlib.util.spec_from_file_location("generate_products_seed", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.build_rows()


def test_database_matches_the_seed_generator(conn, seed_rows):
    """The database must hold exactly the generated catalog: no drift, no hand edits."""
    rows = conn.execute("SELECT code, price, cpu_tier, gpu_tier, stock FROM products").fetchall()
    in_db = {code: (price, cpu_tier, gpu_tier, stock) for code, price, cpu_tier, gpu_tier, stock in rows}
    expected = {r["code"]: (r["price"], r["cpu_tier"], r["gpu_tier"], r["stock"]) for r in seed_rows}
    assert in_db == expected


def test_get_product_returns_database_facts(conn):
    p = get_product(conn, "APPLE-MACBOOK-AIR-13-M4-16GB-256GB")
    assert p is not None
    assert p.name == "Apple MacBook Air 13 M4"
    assert p.type == "laptop"
    assert p.price == Decimal("3999.00")
    assert p.in_stock


def test_unknown_code_returns_none(conn):
    assert get_product(conn, "NOT-A-REAL-PRODUCT") is None


def test_filters_are_all_applied(conn):
    results = find_products(conn, product_type="laptop", max_price=4000, min_ram_gb=16, min_gpu_tier=3)
    assert results, "expected budget gaming laptops"
    for p in results:
        assert p.type == "laptop" and p.price <= 4000 and p.ram_gb >= 16 and p.gpu_tier >= 3 and p.in_stock
    assert [p.price for p in results] == sorted(p.price for p in results)


def test_out_of_stock_is_hidden_by_default(conn):
    codes = {p.code for p in find_products(conn, limit=200)}
    assert len(codes) == 95
    all_codes = {p.code for p in find_products(conn, in_stock_only=False, limit=200)}
    assert len(all_codes) == 100


def test_no_gaming_laptop_for_2000_aed(conn):
    """Edge case from the brief: the budget is too low for the requested performance."""
    assert find_products(conn, max_price=2000, min_gpu_tier=3) == []


def test_light_laptop_filter(conn):
    results = find_products(conn, product_type="laptop", max_weight_kg=1.2)
    assert {p.code for p in results} >= {"LENOVO-THINKPAD-X1-CARBON-GEN-12-32GB-1TB"}


def test_customer_text_cannot_inject_sql(conn):
    """A malicious value is treated as data: no match, and the table is still there."""
    assert get_product(conn, "x'; DROP TABLE products; --") is None
    assert conn.execute("SELECT count(*) FROM products").fetchone()[0] == 100


# --- Follow-ups after "nothing fits" (user test, 2026-12-22) ---------------------------------------

def _study_laptop(budget):
    from hw_assistant.conversation import empty_requirements
    return empty_requirements("ar").model_copy(update={
        "use_cases": ["study"], "budget_amount": budget, "budget_currency": "AED", "form_factor": "laptop"})


def test_no_match_tells_where_suitable_products_start(conn):
    from hw_assistant.ranking import recommend
    result = recommend(conn, _study_laptop(1000))
    assert result.status == "no_match" and result.items == []
    cheapest = find_products(conn, product_type="laptop", limit=1)[0].price
    assert result.lowest_suitable_price is not None and result.lowest_suitable_price >= cheapest > 1000


def test_above_budget_shows_the_most_affordable_suitable_products(conn):
    from hw_assistant.ranking import recommend
    plain = recommend(conn, _study_laptop(1000))
    result = recommend(conn, _study_laptop(1000), above_budget=True)
    assert result.status == "above_budget" and len(result.items) == 3
    prices = [r.product.price for r in result.items]
    assert min(prices) == plain.lowest_suitable_price
    assert all(r.over_budget_by_aed == r.product.price - 1000 for r in result.items)
    assert len({(r.product.make, r.product.model) for r in result.items}) == 3
    assert all(r.product.in_stock and r.product.type == "laptop" for r in result.items)


# --- Screen size (user test, 2026-12-22) ---------------------------------------------------

def test_medium_size_keeps_only_15_inch_class_laptops(conn):
    from hw_assistant.ranking import recommend
    result = recommend(conn, _study_laptop(4000), screen_size="medium")
    assert result.items and not result.size_relaxed and result.screen_size == "medium"
    assert all(Decimal("14.6") <= r.product.screen_inches <= Decimal("15.9") for r in result.items)


def test_size_with_nothing_fitting_falls_back_to_other_sizes(conn):
    from hw_assistant.ranking import recommend
    req = _study_laptop(2000)   # every laptop up to 2,000 AED is 15.6 inches
    result = recommend(conn, req, screen_size="small")
    assert result.items and result.size_relaxed and result.screen_size == "small"
    assert [r.product.code for r in result.items] == [r.product.code for r in recommend(conn, req).items]


def test_above_budget_also_respects_the_size(conn):
    from hw_assistant.ranking import recommend
    result = recommend(conn, _study_laptop(1000), above_budget=True, screen_size="medium")
    assert result.status == "above_budget" and not result.size_relaxed
    assert all(Decimal("14.6") <= r.product.screen_inches <= Decimal("15.9") for r in result.items)


def test_in_budget_products_beat_an_over_budget_one_of_the_right_size(conn):
    """Safety #13: a 16-inch laptop 11% over the budget hid three laptops within it."""
    from hw_assistant.ranking import recommend
    req = _study_laptop(4500).model_copy(update={"use_cases": ["office", "gaming", "programming"]})
    result = recommend(conn, req, screen_size="large")
    assert result.status == "ok" and result.size_relaxed
    assert all(r.product.price <= 4500 for r in result.items)


# --- "More options" (user session, 2026-12-25) ---------------------------------------------------

def test_more_options_go_through_the_budget_first_then_above_it_then_end(conn):
    from hw_assistant.ranking import family, recommend
    req = _study_laptop(4000).model_copy(update={"use_cases": ["gaming"]})
    first = recommend(conn, req)
    seen, statuses = [family(r.product) for r in first.items], []
    for _ in range(100):
        result = recommend(conn, req, already_shown=tuple(seen))
        statuses.append(result.status)
        assert result.more
        if result.status == "no_more":
            assert result.items == []
            break
        new = [family(r.product) for r in result.items]
        assert new and not set(new) & set(seen) and len(set(new)) == len(new)
        for r in result.items:
            assert r.product.in_stock and r.product.type == "laptop" and r.product.gpu_tier >= 3
            assert (r.product.price > 4000) == (r.over_budget_by_aed is not None)
            assert result.status == "above_budget" or r.product.price <= 4600   # at most 15% over
        if result.status == "ok":
            over = [r.over_budget_by_aed is not None for r in result.items]
            assert not over[0] and over == sorted(over) and sum(over) <= 1   # criterion 9
            if len(new) < 3 and not any(over):    # nothing else suitable costs at most 15% more
                left = find_products(conn, product_type="laptop", max_price=4600, limit=1000,
                                     **{k: v for k, v in result.criteria.catalog_filters().items()
                                        if k not in ("product_type", "max_price")})
                assert {family(p) for p in left} <= set(seen) | set(new)
        seen += new
    assert statuses == sorted(statuses, key=["ok", "above_budget", "no_more"].index)
    assert statuses[0] == "ok" and statuses[-1] == "no_more" and "above_budget" in statuses


def test_more_options_keep_the_size(conn):
    from hw_assistant.ranking import family, recommend
    req = _study_laptop(4000)
    first = recommend(conn, req, screen_size="medium")
    more = recommend(conn, req, screen_size="medium", already_shown=tuple(family(r.product) for r in first.items))
    assert more.items and all(Decimal("14.6") <= r.product.screen_inches <= Decimal("15.9") for r in more.items)


# --- Where a better match starts (user session 3, 2026-12-25) --------------------------------------

@pytest.mark.parametrize("use, budget", [("cad", 3000), ("cad", 4000), ("study", 2000), ("gaming", 4000)])
def test_next_step_is_the_cheapest_better_match_above_the_budget(conn, use, budget):
    from hw_assistant.ranking import recommend
    req = _study_laptop(budget).model_copy(update={"use_cases": [use]})
    result = recommend(conn, req)
    price, fit = result.next_step
    assert budget < price <= 2 * budget and fit > max(r.fit_score for r in result.items)
    # Writing that price as the new budget must really show such a product, and nothing cheaper does.
    at_price = recommend(conn, req.model_copy(update={"budget_amount": float(price)}))
    assert at_price.items[0].fit_score == fit
    below = recommend(conn, req.model_copy(update={"budget_amount": float(price) - 1}))
    assert all(r.fit_score < fit for r in below.items if r.over_budget_by_aed is None)


def test_no_next_step_when_the_best_match_meets_everything_or_there_is_no_budget(conn):
    from hw_assistant.ranking import recommend
    req = _study_laptop(5000)
    assert recommend(conn, req).items[0].fit_score == 4 and recommend(conn, req).next_step is None
    assert recommend(conn, req.model_copy(update={"budget_amount": None, "budget_currency": None})).next_step is None
    assert recommend(conn, _study_laptop(1000)).next_step is None      # nothing shown: "start at" says it
