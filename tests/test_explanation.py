"""Grounded explanations with a fake model: validator, templates and fallbacks. No LLM, no database."""

import json
from dataclasses import replace
from decimal import Decimal

import pytest

from hw_assistant.catalog import Product
from hw_assistant.explanation import explain, product_facts, template_why, validate, _recommended_specs
from hw_assistant.matching import SearchCriteria, Specs
from hw_assistant.ranking import Recommendation, RecommendationResult

MAKES = {"HP", "Dell", "Lenovo", "ASUS", "MSI", "Apple"}
GAMING = SearchCriteria(
    product_type="laptop", max_price_aed=Decimal(5000),
    minimum=Specs(cpu_tier=3, gpu_tier=3, ram_gb=16, storage_gb=512),
    recommended=Specs(cpu_tier=3, gpu_tier=4, ram_gb=16, storage_gb=1024),
    max_weight_kg=None,
)


def product(pid, make="HP", model="Victus 16", gpu="NVIDIA GeForce RTX 4060 Laptop", storage=1024, weight="2.29"):
    return Product(
        id=pid, code=f"P{pid}", type="laptop", make=make, model=model, sub_model=None, specs="",
        cpu="Intel Core i7-13700H", cpu_tier=4, gpu=gpu, gpu_tier=4, gpu_vram_gb=8, ram_gb=16,
        storage_gb=storage, screen_inches=Decimal("16.1"), weight_kg=Decimal(weight),
        price=Decimal("4999.00"), image="", stock=3,
    )


def rec(p, met=("cpu_tier", "gpu_tier", "ram_gb", "storage_gb")):
    return Recommendation(p, len(met), tuple(met), None, Decimal(1))


RESULT = RecommendationResult("ok", [
    rec(product(1)),
    rec(product(2, make="MSI", model="Thin GF63", storage=512), met=("cpu_tier", "gpu_tier", "ram_gb")),
    rec(product(3, make="Lenovo", model="LOQ 15", storage=512), met=("cpu_tier", "gpu_tier", "ram_gb")),
], GAMING)
FACTS = product_facts(1, RESULT.items[0], _recommended_specs(RESULT))


class FakeModel:
    def __init__(self, reply=None, error=None):
        self.reply, self.error, self.requests = reply, error, []

    def __call__(self, request, language, model, version):
        self.requests.append(request)
        if self.error:
            raise self.error
        return self.reply


def test_price_is_never_in_the_facts_sent_to_the_model():
    assert "4999" not in str(FACTS) and "price" not in FACTS


@pytest.mark.parametrize("why, problem", [
    ("Strong RTX 4060 graphics and 16 GB RAM: smooth gaming.", None),
    ("كرت شاشة RTX 4060 وذاكرة 16 GB تكفي للألعاب بسلاسة.", None),
    ("It has 32 GB RAM for gaming.", "numbers not in the facts: ['32']"),
    ("Only 4999 AED, a great deal.", "numbers not in the facts: ['4999']"),
    ("Faster than the Dell G16 for games.", "names another brand: Dell"),
    ("هذا اللابتوب ممتاز للألعاب.", "wrong language"),
    ("", "empty"),
    ("Great for gaming. " * 30, "too long"),
])
def test_validator(why, problem):
    language = "ar" if problem != "wrong language" and any("؀" <= ch <= "ۿ" for ch in why) else "en"
    assert validate(why, FACTS, language, "HP", MAKES) == problem


def test_only_the_top_product_is_sent_to_the_model():
    fake = FakeModel({1: "Strong RTX 4060 graphics and 16 GB RAM for smooth gaming."})
    result = explain(RESULT, ["gaming"], "en", MAKES, version="v2-strengths", ask=fake)
    assert [p["product"] for p in fake.requests[0]["products"]] == [1]
    assert [x.source for x in result.items] == ["llm", "template", "template"]


def test_invented_number_falls_back_to_the_template_and_says_why():
    result = explain(RESULT, ["gaming"], "en", MAKES, version="v2-strengths", ask=FakeModel({1: "It has 32 GB RAM."}))
    top = result.items[0]
    assert top.source == "template" and "32" in top.rejected_because
    assert top.why == template_why(top.recommendation, ["gaming"], "en", GAMING.recommended)


def test_model_failure_gives_templates_for_all_products():
    result = explain(RESULT, ["gaming"], "ar", MAKES, version="v2-strengths", ask=FakeModel(error=TimeoutError()))
    assert result.error == "TimeoutError"
    assert [x.source for x in result.items] == ["template"] * 3


def test_missing_reason_falls_back():
    result = explain(RESULT, ["gaming"], "en", MAKES, version="v2-strengths", ask=FakeModel({2: "wrong product number"}))
    assert result.items[0].source == "template" and result.items[0].rejected_because == "missing"


def test_template_names_strengths_and_is_honest_about_gaps():
    full, partial = RESULT.items[0], RESULT.items[1]
    en_full = template_why(full, ["gaming"], "en", GAMING.recommended)
    assert en_full.startswith("A good fit for gaming: a strong graphics card (NVIDIA GeForce RTX 4060 Laptop)")
    assert "Note" not in en_full
    en_partial = template_why(partial, ["gaming"], "en", GAMING.recommended)
    assert "its 512 GB SSD is below the recommended 1 TB SSD" in en_partial
    ar_partial = template_why(partial, ["gaming"], "ar", GAMING.recommended)
    assert ar_partial.startswith("مناسب للألعاب") and "أقل من الموصى به (1 TB SSD)" in ar_partial


def test_templates_pass_the_validator():
    """The fallback must itself be grounded: same numbers check, same language check."""
    recommended_specs = _recommended_specs(RESULT)
    for n, item in enumerate(RESULT.items, 1):
        facts = product_facts(n, item, recommended_specs)
        for language in ("en", "ar"):
            why = template_why(item, ["gaming"], language, GAMING.recommended)
            assert validate(why, facts, language, item.product.make, MAKES) is None, why


def test_light_laptop_is_called_light():
    light = rec(product(4, make="Apple", model="MacBook Air", gpu="Apple M3 GPU", weight="1.24"),
                met=("cpu_tier", "ram_gb"))
    assert "light to carry (1.24 kg)" in template_why(light, ["office"], "en", GAMING.recommended)


def test_arabic_for_without_article():
    assert template_why(RESULT.items[0], ["office"], "ar", GAMING.recommended).startswith("مناسب لأعمال المكتب")


def test_v2_adds_the_limitation_note_in_code():
    """v2: the model writes strengths only; the honest note is appended word for word by code."""
    partial = RecommendationResult("ok", [RESULT.items[1]], GAMING)
    result = explain(partial, ["gaming"], "en", MAKES, version="v2-strengths",
                     ask=FakeModel({1: "Strong RTX 4060 graphics and 16 GB RAM for smooth gaming."}))
    assert result.items[0].source == "llm"
    assert result.items[0].why == ("Strong RTX 4060 graphics and 16 GB RAM for smooth gaming."
                                   " Note: its 512 GB SSD is below the recommended 1 TB SSD.")


def test_v2_sends_one_product_without_weaknesses_and_asks_for_one_field(monkeypatch):
    import hw_assistant.explanation as ex
    sent = {}

    class FakeClient:
        def __init__(self, timeout):
            pass

        def chat(self, model, messages, format, options, keep_alive):
            sent.update(messages=messages, format=format)
            return type("R", (), {"message": type("M", (), {"content": '{"why": "Strong graphics."}'})()})()

    monkeypatch.setattr(ex.ollama, "Client", FakeClient)
    request = {"customer_uses": ["gaming"], "products": [FACTS]}
    assert ex.ask_model(request, "en", "any-model", "v2-strengths") == {1: "Strong graphics."}
    payload = json.loads(sent["messages"][1]["content"])
    assert "below_recommended" not in payload["product"] and "products" not in payload
    assert list(sent["format"]["properties"]) == ["why"]   # no list, so no empty list possible


def test_only_light_laptops_get_a_weight_fact():
    heavy = product_facts(1, RESULT.items[0], _recommended_specs(RESULT))          # 2.29 kg
    light = product_facts(1, rec(product(9, weight="1.24")), _recommended_specs(RESULT))
    assert "light" not in heavy and "weight" not in heavy
    assert light["light"] == "1.24 kg"


def test_numbers_are_compared_by_value():
    facts = dict(FACTS, screen="14.0 inch")
    assert validate("Its 14 inch screen and 16 GB RAM suit gaming.", facts, "en", "HP", MAKES) is None


# --- Prompt v3: concrete and grounded (Phase 7, step C) ----------------------------------------

def _with_specs(met):
    return replace(RESULT.items[0], recommended_specs_met=tuple(met), fit_score=len(met))


def _v3(met, text, language="en"):
    fake = FakeModel({1: text})
    result = explain(replace(RESULT, items=[_with_specs(met)]), ["gaming"], language, MAKES, ask=fake,
                     version="v3-named-facts")
    return result.items[0]


def test_strengths_leave_out_specs_below_the_recommended_level():
    from hw_assistant.explanation import strengths
    p, spec = RESULT.items[0].product, RESULT.criteria.recommended
    found = strengths(_with_specs(["cpu_tier"]), spec)
    assert f"{p.cpu} processor" in found and not any("RAM" in s or "SSD" in s or "graphics" in s for s in found)


def test_v3_rejects_praise_of_a_weak_spec():
    """v2 wrote "enough memory" right before the note that the memory is below the recommendation."""
    p = RESULT.items[0].product
    item = _v3(["cpu_tier"], f"The {p.cpu} runs games well, with enough memory.")
    assert item.source == "template" and "memory" in item.rejected_because


def test_v3_sees_the_weak_spec_through_arabic_diacritics():
    p = RESULT.items[0].product
    item = _v3(["ram_gb"], f"مُعالج قوي وذاكرة {p.ram_gb} GB RAM مناسبة للألعاب.", "ar")
    assert item.source == "template" and "processor" in item.rejected_because


def test_v3_rejects_generic_praise_and_accepts_a_named_fact():
    p, all_met = RESULT.items[0].product, ["cpu_tier", "gpu_tier", "ram_gb", "storage_gb"]
    assert _v3(all_met, "A strong processor and plenty of memory.").rejected_because == "names no product fact"
    good = _v3(all_met, f"With {p.ram_gb} GB RAM, games and other programs stay open together.")
    assert good.source == "llm"
