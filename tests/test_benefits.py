"""Benefit explanations: true sentences only, real values, no model. No LLM, no database."""

import re
from dataclasses import replace
from decimal import Decimal

import pytest

from hw_assistant.benefits import MAX_BENEFITS, benefit_sentences, default_benefits, load_benefits, true_parts
from hw_assistant.explanation import LIGHT_KG, benefits_why, explain, praises_a_weak_spec, promises
from hw_assistant.service import Pipeline
from test_api import GAMING_5000, Fakes, client, events, new
from test_explanation import GAMING, MAKES, FakeModel, RESULT, product, rec

ALL_PARTS = {"cpu": "Intel Core i7-13700H", "gpu": "NVIDIA GeForce RTX 4060", "ram": "16",
             "storage": "1 TB SSD", "weight": "1.2", "screen": "15.6"}


def test_no_sentence_promises_performance():
    for use, items in default_benefits().items():
        for b in items:
            assert promises(b.en) is None and promises(b.ar) is None, (use, b)


def test_file_errors_are_found_at_start_up(tmp_path):
    good = load_benefits.__defaults__[0].read_text(encoding="utf-8")
    broken = tmp_path / "benefits.yaml"
    broken.write_text(good.replace("{ram} GB RAM helps keep several files", "Memory helps keep several files"), encoding="utf-8")
    with pytest.raises(ValueError, match="office/ram"):
        load_benefits(broken)
    broken.write_text(good.split("\ngeneral:")[0], encoding="utf-8")
    with pytest.raises(ValueError, match="general"):
        load_benefits(broken)


def test_several_uses_take_turns_and_no_part_is_told_twice():
    sentences = benefit_sentences(["gaming", "study"], ALL_PARTS, "en")
    assert len(sentences) == MAX_BENEFITS
    assert "RTX 4060" in sentences[0] and "lessons" in sentences[1]
    assert sum("GB RAM" in s for s in sentences) == 1


@pytest.mark.parametrize("language", ["en", "ar"])
def test_a_spec_below_the_recommendation_is_never_praised(language):
    weak = rec(product(1, storage=512), met=("cpu_tier", "gpu_tier"))
    why = benefits_why(weak, ["gaming"], language, GAMING.recommended)
    own_words = re.split(r" Note: | ملاحظة: ", why)[0]
    assert praises_a_weak_spec(own_words, weak) is None and own_words != why


def test_weight_and_screen_only_when_true():
    met, spec = ("cpu_tier",), GAMING.recommended
    heavy, light = product(1), product(2, weight="1.24")
    assert "weight" not in true_parts(heavy, met, spec, LIGHT_KG)
    assert true_parts(light, met, spec, LIGHT_KG)["weight"] == "1.24"
    assert "weight" not in true_parts(replace(light, type="desktop"), met, spec, LIGHT_KG)
    assert "screen" not in true_parts(replace(light, screen_inches=Decimal("14.0")), met, spec, LIGHT_KG)


def test_no_strength_falls_back_to_the_template():
    bare = rec(replace(product(1), screen_inches=None), met=())
    assert benefits_why(bare, ["office"], "en", GAMING.recommended).startswith("A good fit for office work.")


def test_default_explains_without_calling_the_model():
    def ask(*_):
        raise AssertionError("the model must not be called")
    result = explain(RESULT, ["gaming"], "en", MAKES, ask=ask)
    assert [x.source for x in result.items] == ["benefits", "template", "template"] and result.error is None


def test_the_card_arrives_complete_without_an_explanation_event():
    from hw_assistant.service import default_pipeline
    assert default_pipeline().llm_items == 0
    fakes = Fakes({"gaming laptop 5000": GAMING_5000})
    pipeline = Pipeline(fakes.extractor, fakes.recommender,
                        lambda result, uses, language, n: explain(result, uses, language, MAKES), llm_items=0)
    fakes.pipeline = lambda: pipeline
    c = client(fakes)
    out = events(c.post("/api/chat", json={"session_id": new(c), "message": "gaming laptop 5000"}))
    assert [e["type"] for e in out] == ["status", "reply", "products", "done"]
    assert out[2]["items"][0]["why_source"] == "benefits" and out[2]["items"][0]["why"]


def test_the_benefit_text_is_in_the_chat_log(tmp_path):
    from hw_assistant.chatlog import ChatLogger
    from hw_assistant.service import SessionStore
    from test_chatlog import records
    fakes = Fakes({"gaming laptop 5000": GAMING_5000})
    pipeline = Pipeline(fakes.extractor, fakes.recommender,
                        lambda result, uses, language, n: explain(result, uses, language, MAKES), llm_items=0)
    store = SessionStore(pipeline, chat_logger=ChatLogger(tmp_path))
    list(store.chat(store.new(), "gaming laptop 5000"))
    [explained] = records(tmp_path)[0]["explanations"]
    assert explained["source"] == "benefits" and "RTX 4060" in explained["why"]


# --- Prompt v4: the model words the reviewed sentences ----------------------------------------

def _v4(text, language="en"):
    fake = FakeModel({1: text})
    top = explain(RESULT, ["gaming"], language, MAKES, ask=fake, version="v4-from-benefits").items[0]
    return top, fake.requests[0]


def test_v4_gives_the_model_the_reviewed_sentences_and_shows_its_text():
    top, request = _v4("For gaming, the RTX 4060 draws the game, and 16 GB RAM keeps your voice chat open too.")
    assert top.source == "llm" and "RTX 4060" in request["reasons"][0]


@pytest.mark.parametrize("text, language, reason", [
    ("The RTX 4060 runs games smoothly with 16 GB RAM.", "en", "promises"),
    ("كرت RTX 4060 يشغل الألعاب بسلاسة مع ذاكرة 16 GB.", "ar", "promises"),
    ("With 64 GB RAM your games stay open.", "en", "numbers"),
    ("A nice laptop for your games.", "en", "names no product fact"),
])
def test_v4_shows_the_reviewed_sentences_when_a_check_fails(text, language, reason):
    top, _ = _v4(text, language)
    assert top.source == "benefits" and reason in top.rejected_because
    assert top.why == benefits_why(top.recommendation, ["gaming"], language, GAMING.recommended)
