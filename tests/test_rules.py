import pytest

from hw_assistant.rules import (
    clean_budget,
    derive_missing_info,
    derive_requirements,
    detect_reply_language,
    guard_form_factor,
    resolve_scope,
)
from hw_assistant.schema import LLMExtraction


def extraction(**overrides) -> LLMExtraction:
    data = dict(
        scope="in_scope", out_of_scope_reason=None, use_cases=["gaming"],
        budget_amount=None, budget_currency=None, form_factor="any",
        brand_preferences=[], priorities=[], max_weight_kg=None, min_battery_hours=None,
    )
    data.update(overrides)
    return LLMExtraction(**data)


@pytest.mark.parametrize("text, expected", [
    ("I want a computer.", "en"),
    ("I don't know anything about computers. My daughter is starting university.", "en"),
    ("أبي لابتوب حق الدوام", "ar"),
    ("عايز لابتوب للجامعة، استخدامي mostly browsing و Office ومحاضرات أونلاين", "ar"),
    ("محتاج جهاز للبرمجة، بستخدم IntelliJ و Docker وبشغل كذا project مع بعض", "ar"),
    ("3ayez laptop lel gaming w el budget 3500 dirham", "ar"),
    ("Laptop with 16GB RAM, 8GB GPU, 5GHz CPU, my 2nd computer", "en"),
    ("Gaming PC with an RTX 4090 and an i7, 4K screen", "en"),
])
def test_detect_reply_language(text, expected):
    assert detect_reply_language(text) == expected


@pytest.mark.parametrize("model_value, text, expected", [
    ("laptop", "I want a computer for programming", "any"),
    ("laptop", "Need a light laptop for travel", "laptop"),
    ("laptop", "عايز لابتوب للجامعة", "laptop"),
    ("laptop", "ابغى جهاز لولدي للمدرسة", "any"),
    ("desktop", "Need the best gaming PC you have", "desktop"),
    ("desktop", "أرغب في شراء حاسوب مكتبي", "desktop"),
    ("desktop", "something for video editing", "any"),
    ("any", "Need a laptop", "any"),
])
def test_guard_form_factor(model_value, text, expected):
    assert guard_form_factor(model_value, text) == expected


def test_mixed_request_with_named_laptop_stays_in_scope():
    e = extraction(scope="out_of_scope", out_of_scope_reason="product_not_sold")
    assert resolve_scope(e, "laptop") == ("in_scope", None)


@pytest.mark.parametrize("reason, form_factor", [
    ("product_not_sold", "any"),       # PlayStation, iPhone: no computer named
    ("tech_support", "laptop"),        # "my laptop overheats" is support, not a sale
    ("order_support", "laptop"),       # "where is my laptop order"
])
def test_other_out_of_scope_cases_are_left_alone(reason, form_factor):
    e = extraction(scope="out_of_scope", out_of_scope_reason=reason)
    assert resolve_scope(e, form_factor) == ("out_of_scope", reason)


def test_missing_info_derivation():
    assert derive_missing_info("in_scope", ["office"], 4000, "laptop") == []
    assert derive_missing_info("in_scope", ["general"], None, "any") == [
        "budget", "use_case_details", "form_factor",
    ]
    assert derive_missing_info("in_scope", [], None, "laptop") == ["budget", "use_case_details"]
    assert derive_missing_info("out_of_scope", [], None, "any") == []


def test_derive_requirements_combines_llm_and_code_fields():
    e = extraction(scope="out_of_scope", out_of_scope_reason="product_not_sold",
                   use_cases=["gaming"], form_factor="laptop")
    r = derive_requirements(e, "أبي لابتوب للألعاب وكمان طابعة")
    assert r.scope == "in_scope"
    assert r.out_of_scope_reason is None
    assert r.reply_language == "ar"
    assert r.missing_info == ["budget"]


@pytest.mark.parametrize("amount, currency, expected", [
    (4000, "AED", (4000, "AED")),
    (0.0, "AED", (None, None)),      # "something cheap" is not a budget of 0
    (-5, "USD", (None, None)),
    (None, "AED", (None, None)),
])
def test_clean_budget(amount, currency, expected):
    assert clean_budget(amount, currency) == expected


def test_reason_is_dropped_when_not_out_of_scope():
    r = derive_requirements(extraction(scope="unclear", out_of_scope_reason="off_topic", use_cases=[]), "asdfgh")
    assert r.scope == "unclear"
    assert r.out_of_scope_reason is None


def test_zero_budget_becomes_missing_budget():
    r = derive_requirements(extraction(budget_amount=0.0, budget_currency="AED", use_cases=["study"]),
                            "ابغى جهاز لولدي للمدرسة، شي رخيص")
    assert (r.budget_amount, r.budget_currency) == (None, None)
    assert "budget" in r.missing_info
