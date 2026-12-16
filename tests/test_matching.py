from decimal import Decimal

import pytest

from hw_assistant.matching import build_criteria, load_rules
from hw_assistant.schema import Requirements


def req(**overrides) -> Requirements:
    data = dict(
        scope="in_scope", out_of_scope_reason=None, use_cases=["office"],
        budget_amount=None, budget_currency=None, form_factor="any", reply_language="en",
        brand_preferences=[], priorities=[], max_weight_kg=None, min_battery_hours=None,
        missing_info=[],
    )
    data.update(overrides)
    return Requirements(**data)


def test_rules_file_loads_and_covers_every_use_case():
    rules = load_rules()
    expected = {"general", "office", "study", "programming", "graphic_design", "gaming", "video_editing", "cad"}
    assert set(rules.use_cases) == expected


@pytest.mark.parametrize("use_cases, cpu, gpu, ram, storage", [
    (["office"], 1, 1, 8, 256),
    (["study"], 1, 1, 8, 256),
    (["programming"], 3, 1, 16, 512),
    (["graphic_design"], 2, 2, 16, 512),
    (["gaming"], 3, 3, 16, 512),
    (["video_editing"], 3, 3, 16, 512),
    (["cad"], 3, 3, 16, 512),
    ([], 1, 1, 8, 256),                              # no use case: general
    (["office", "graphic_design"], 2, 2, 16, 512),   # highest of each spec
    (["programming", "gaming"], 3, 3, 16, 512),
])
def test_minimum_specs(use_cases, cpu, gpu, ram, storage):
    m = build_criteria(req(use_cases=use_cases)).minimum
    assert (m.cpu_tier, m.gpu_tier, m.ram_gb, m.storage_gb) == (cpu, gpu, ram, storage)


def test_recommended_combines_too():
    r = build_criteria(req(use_cases=["programming", "video_editing"])).recommended
    assert (r.cpu_tier, r.gpu_tier, r.ram_gb, r.storage_gb) == (4, 4, 32, 1024)


def test_form_factor():
    assert build_criteria(req(form_factor="any")).product_type is None
    assert build_criteria(req(form_factor="laptop")).product_type == "laptop"


def test_aed_budget_is_used_as_is():
    c = build_criteria(req(budget_amount=4000, budget_currency="AED"))
    assert c.max_price_aed == Decimal("4000.00")
    assert c.budget_converted_from is None


def test_usd_budget_is_converted_and_reported():
    c = build_criteria(req(budget_amount=1000, budget_currency="USD"))
    assert c.max_price_aed == Decimal("3672.50")
    assert c.budget_converted_from == (Decimal("1000"), "USD")


def test_egp_budget_is_converted_at_14_per_aed():
    c = build_criteria(req(budget_amount=56000, budget_currency="EGP"))
    assert c.max_price_aed == Decimal("4000.00")
    assert c.budget_converted_from == (Decimal("56000"), "EGP")


def test_currency_without_configured_rate_is_not_guessed():
    rules = load_rules().model_copy(update={"currency_to_aed": {"AED": Decimal(1), "USD": Decimal("3.6725"), "EGP": None}})
    c = build_criteria(req(budget_amount=50000, budget_currency="EGP"), rules)
    assert c.max_price_aed is None
    assert c.budget_unconverted_currency == "EGP"


def test_budget_without_currency_defaults_to_aed():
    assert build_criteria(req(budget_amount=3000)).max_price_aed == Decimal("3000.00")


def test_battery_requirement_is_reported_not_dropped():
    c = build_criteria(req(min_battery_hours=10))
    assert c.unsupported == ["min_battery_hours"]


def test_weight_limit_passes_through():
    assert build_criteria(req(max_weight_kg=1.5)).catalog_filters()["max_weight_kg"] == 1.5
