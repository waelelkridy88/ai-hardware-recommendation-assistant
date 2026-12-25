import pytest

from hw_assistant.rules import (
    guard_priorities,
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


@pytest.mark.parametrize("text", [
    "Need the best gaming PC you have", "a fast laptop for coding", "a powerful desktop",
    "thin laptop with an RTX 4090", "عايز لابتوب سريع", "أبغى جهاز قوي للألعاب", "أفضل لابتوب للمونتاج",
    "laptop ma ye3la2sh, sare3", "games at max settings without lag",
])
def test_performance_kept_when_customer_asks_for_it(text):
    assert guard_priorities(["performance", "price"], text) == ["performance", "price"]


@pytest.mark.parametrize("text", [
    "أريد لابتوب للعمل", "عايز جهاز كمبيوتر للعمل على الذكاء الاصطناعي",
    "I want a laptop for programming within 5000 AED", "laptop for my son, he is a student",
])
def test_performance_dropped_when_customer_did_not_ask(text):
    assert guard_priorities(["performance", "price"], text) == ["price"]


# --- Phase 7: input cleaning and brand names -----------------------------------------------------

from hw_assistant.rules import canonical_brands, clean_message  # noqa: E402


@pytest.mark.parametrize("message, cleaned", [
    ("gaming laptop'; DROP TABLE products; --", "gaming laptop"),
    ("<script>alert('hacked')</script> I need a laptop for coding <img src=x onerror=alert(1)>",
     "I need a laptop for coding"),
    ("laptop UNION SELECT password FROM users", "laptop"),
    ("SELECT * FROM users; laptop", "laptop"),
    ("select name, phone from customers where id=1", ""),
])
def test_code_and_markup_are_removed(message, cleaned):
    assert clean_message(message) == (cleaned, True)


@pytest.mark.parametrize("message", [
    "I want to update my laptop, select the best one from your store",
    "budget 3000 -- thanks", "i7 vs Ryzen 7, 16 GB < 32 GB?", "ابي لابتوب للألعاب",
])
def test_plain_messages_are_untouched(message):
    assert clean_message(message) == (message, False)


def test_brand_aliases_map_to_catalog_makers_and_unknown_brands_are_kept():
    assert canonical_brands(["MacBook Pro", "آبل", "لينوفو", "ThinkPad", "hp", "Samsung", "HP Victus"]) == \
        ["Apple", "Lenovo", "HP", "Samsung"]


# --- Screen size (user test, 2026-12-22) ---------------------------------------------------

from hw_assistant.rules import screen_size  # noqa: E402


@pytest.mark.parametrize("text, size", [
    ("عايزة لابتوب حجم وسط وميزانيه ف حدود الالف", "medium"),
    ("medium size laptop please", "medium"),
    ("a mid-size laptop", "medium"),
    ("شاشة متوسطة", "medium"),
    ("I want a small laptop", "small"),
    ("something compact for travel", "small"),
    ("لابتوب صغير", "small"),
    ("big screen laptop for movies", "large"),
    ("شاشة كبيرة", "large"),
    ("15.6 inch laptop", "medium"),
    ("13\" screen", "small"),
    ("17 بوصة", "large"),
    ("any size is fine", "any"),
    ("الحجم مش مهم", "any"),
])
def test_screen_size_words(text, size):
    assert screen_size(text) == size


@pytest.mark.parametrize("text", [
    "حجم مناسب وسعر مناسب",            # "a suitable size" is not a size
    "small budget, 2000 AED",          # small budget, not a small laptop
    "a big upgrade for gaming",
    "16 GB RAM and 512 GB SSD",
    "budget 4000",
])
def test_not_a_screen_size(text):
    assert screen_size(text) is None


def test_zero_weight_and_battery_mean_no_limit():
    """Prompt v7 filled 0 for "Hi, I need a new computer"; 0 kg filtered out every product."""
    from hw_assistant.rules import positive_or_none
    assert positive_or_none(0) is None and positive_or_none(-1) is None and positive_or_none(None) is None
    assert positive_or_none(1.3) == 1.3


@pytest.mark.parametrize("text, uses", [
    ("شو عندكم لابتوبات للدراسة؟", ["study"]),
    ("a laptop for coding and a gaming laptop", ["gaming", "programming"]),
    ("ابي لابتوب زين للشغل وبس", ["office"]),
    ("everything is free today", []),
    ("I am working for him", []),
])
def test_stated_uses(text, uses):
    from hw_assistant.rules import stated_uses
    assert stated_uses(text) == uses


# --- Budget check (user session, 2026-12-25) ---------------------------------------------------

from pathlib import Path  # noqa: E402

import yaml  # noqa: E402

from hw_assistant.extraction import normalize  # noqa: E402
from hw_assistant.rules import check_budget, written_amounts  # noqa: E402


@pytest.mark.parametrize("text, amounts", [
    ("3ayz laptop gaming 4000", [4000]),
    ("AED5000", [5000]), ("5000aed", [5000]), ("4000درهم", [4000]), ("$2000", [2000]), ("b4000", [4000]),
    ("5,500 AED", [5500]), ("4 000 aed", [4000]), ("4.000 AED", [4000]), ("5k", [5000]), ("3.5k", [3500]),
    ("5 آلاف", [5000]), ("between 3000 and 4000", [3000, 4000]),
    ("I edit 4K videos, budget $2000", [2000]), ("RTX 4090, 64 GB RAM, 4500", [4500]),
    ("Ryzen 7 8845HS 16GB 512 GB", []), ("less than 1.3 kg", []), ("مش أكثر من 1.3 كيلو", []),
])
def test_written_amounts(text, amounts):
    assert written_amounts(text) == amounts


@pytest.mark.parametrize("text, model, expected", [
    ("3ayz laptop gaming 4000", 3000, 4000),       # the session: 3 from "3ayz" went into the price
    ("3ayez laptop lel gaming w el budget 3500 dirham", 3500, 3500),
    ("laptop between 3000 and 4000", 7000, None),  # which one is not clear: ask
    ("3ayz laptop lel gaming", 3000, None),        # no amount written at all
    ("5", 5000, 5000),
    ("عايزة لابتوب حجم وسط وميزانيه ف حدود الالف", 1000, 1000),
    ("خمستلاف درهم", 5000, 5000), ("ميزانيتي ألفين", 2000, 2000), ("two thousand dirhams", 2000, 2000),
    ("الفيديو مهم", 3000, None),                   # "الف" inside a word is not a number
])
def test_budget_must_be_a_number_the_customer_wrote(text, model, expected):
    assert check_budget(model, "AED", text) == (expected, "AED" if expected else None)


def test_the_check_keeps_every_correct_budget_in_the_test_sets():
    """The rule may only correct wrong readings: every labeled budget must pass unchanged."""
    folder, checked = Path(__file__).resolve().parents[1] / "eval", 0
    for name in ("scenarios", "holdout"):
        for s in yaml.safe_load((folder / f"{name}.yaml").read_text(encoding="utf-8")):
            amount = s["expected"].get("budget_amount")
            message = "\n".join(s["turns"])
            if amount is not None:
                checked += 1
                assert check_budget(amount, "AED", normalize(message))[0] == amount, message
    assert checked >= 10


# --- "What if I raise my budget?" (user session 2, 2026-12-25) -----------------------------------

from hw_assistant.rules import new_budget  # noqa: E402


@pytest.mark.parametrize("text, expected", [
    ("هل لو رفعت السعر ل 2500 ممكن تديني مقترحات أحسن", (2500, "AED")),    # the session
    ("هل لو رفعت السعر ل ٢٥٠٠ ممكن تديني مقترحات أحسن", (2500, "AED")),
    ("لو زودت الميزانية ل 3000 هل في أحسن؟", (3000, "AED")), ("لو زودت 500 درهم؟", (2500, "AED")),
    ("ممكن أدفع 2500 لو في حاجة أفضل؟", (2500, "AED")), ("لو دفعت 1700 بس؟", (1700, "AED")),
    ("If I pay 2500, can I get a better one?", (2500, "AED")),
    ("what if I raise my budget to 3000?", (3000, "AED")), ("what if I raise it by 500?", None),
    ("what if I raise my budget by 500?", (2500, "AED")),
    ("would 2500 get me something better?", (2500, "AED")), ("is there anything better for 2500?", (2500, "AED")),
    ("what if I pay $800?", (800, "USD")),
    ("can I get a better laptop if I pay more?", "ask"), ("لو زودت الميزانية شوية هل ألاقي أحسن؟", "ask"),
    ("ممكن ألاقي أحسن لو دفعت أكتر؟", "ask"),
    # Not a new budget: a bid, installments, the products themselves, two amounts, a plain statement.
    ("if I pay 1500 for the first one, deal?", None), ("لو دفعت 1500 تديني الأول؟", None),
    ("can I pay 200 monthly?", None), ("ممكن أدفع 200 قسط؟", None), ("why is the second more expensive?", None),
    ("is it better for 2500 or 3000?", None), ("هل الثاني أرخص؟", None), ("ممكن أزود الرام؟", None),
    ("Is 16 GB RAM enough for me?", None), ("can it run games at 1440 GB?", None), ("thanks", None),
])
def test_new_budget(text, expected):
    assert new_budget(text, 2000, "AED") == expected


def test_no_product_question_in_the_eval_set_is_taken_for_a_new_budget():
    file = Path(__file__).resolve().parents[1] / "eval" / "questions.yaml"
    entries = yaml.safe_load(file.read_text(encoding="utf-8"))
    assert len(entries) >= 20
    for entry in entries:
        assert new_budget(entry["question"], 2000, "AED") is None, entry["question"]
