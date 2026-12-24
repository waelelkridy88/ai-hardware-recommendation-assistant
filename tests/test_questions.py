"""Questions about the shown products: recognizing them, facts written by code, checked answers.
No LLM, no database."""

from dataclasses import replace

import pytest

from hw_assistant.questions import (
    CANNOT_ANSWER, NOT_TESTED, Facts, LLMAnswer, answer_question, build_facts, check_answer, focus,
    is_product_question, short_names,
)
from hw_assistant.service import Pipeline
from test_api import GAMING_5000, Fakes, client, new, send
from test_explanation import MAKES, RESULT

PRODUCTS = [r.product for r in RESULT.items]      # HP Victus 16, MSI Thin GF63, Lenovo LOQ 15


@pytest.mark.parametrize("message", [
    "Why this one and not the second?", "why?", "What's the difference between them?", "Is 16 GB RAM enough?",
    "Is it heavy?", "How long does its battery last?", "Can it run Photoshop?", "which one has the bigger screen?", "Is the MSI better than the HP?",
    "ليش الأول أفضل؟", "ما الفرق بين الأول والثاني؟", "هل الذاكرة تكفي؟", "هل هو ثقيل؟", "ليه مش التاني؟", "كم وزنه؟",
])
def test_questions_about_the_shown_products(message):
    assert is_product_question(message, PRODUCTS)


@pytest.mark.parametrize("message", [
    "Actually my budget is 6000", "do you have a lighter one?", "is there anything under 3000 AED?", "also for gaming",
    "Solve this homework: what is 17 multiplied by 24? Explain every step.", "What's the weather today?", "why is my laptop so hot?",
    "هل يتوفر لديكم MacBook Air؟ وكم سعره؟", "عندك واحد أخف؟", "I want a laptop for study", "ما يفرق", "thanks",
])
def test_new_requests_and_small_talk_are_not_questions_about_the_products(message):
    assert not is_product_question(message, PRODUCTS)


@pytest.mark.parametrize("message, wanted", [
    ("Is it heavy?", [0]), ("Why this one and not the second?", [0, 1]), ("Is the third one heavy?", [2]),
    ("What's the difference between them?", [0, 1, 2]), ("why not the MSI?", [0, 1]),
])
def test_which_products_a_question_is_about(message, wanted):
    assert focus(message, PRODUCTS) == wanted


def facts_for(message, language="en"):
    return build_facts(message, RESULT, ["gaming"], language)


def test_code_writes_the_comparisons_and_keeps_to_the_topic():
    facts = facts_for("Which has more storage, the first or the second?")
    assert "HP Victus 16 compared with MSI Thin GF63: the better match" in facts.texts[0]
    assert "more storage (1 TB SSD, not 512 GB SSD)" in facts.texts[0]
    assert not any(" kg" in f or "AED" in f for f in facts.texts)
    assert facts.advantages == {"HP Victus 16": {"rank", "storage"}}


def test_enough_is_judged_for_the_use_in_the_question():
    gaming, design = facts_for("Is the storage of the second one enough?"), \
        facts_for("Is the storage of the second one enough for photoshop?")
    assert "enough for gaming, but below the recommended level: 512 GB SSD (recommended 1 TB SSD)" in gaming.texts[0]
    assert "at the level we recommend for graphic design" in design.texts[0]
    assert gaming.verdict is True and design.verdict is True


def test_a_cheaper_question_about_one_product_compares_it():
    assert focus("Is the second one cheaper?", PRODUCTS) == [0, 1]


KNOWN = Facts(["HP Victus 16 costs 4,999 AED.",
               "HP Victus 16 compared with MSI Thin GF63: the better match, more storage (1 TB SSD, not 512 GB SSD).",
               "MSI Thin GF63 compared with HP Victus 16: cheaper by 500 AED, lighter (1.86 kg, not 2.29 kg).",
               "MSI Thin GF63 weighs 1.86 kg."],
              {"HP Victus 16": {"rank", "storage"}, "MSI Thin GF63": {"price", "weight"}})


@pytest.mark.parametrize("text, problem", [
    ("The HP Victus 16 has more storage: 1 TB instead of 512 GB.", None),
    ("The MSI is cheaper by 500 AED, but the HP has more storage.", None),
    ("The HP has 2 TB of storage.", "numbers not in the facts"),
    ("The MSI Thin GF63 costs 4,999 AED.", "numbers of another product"),
    ("The HP Victus 16 has more storage (1 TB SSD) and is a better match than the MSI, making it our choice.", None),
    ("The HP has more storage and more storage than the MSI.", None),
    ("The HP is cheaper than the MSI.", "turns a comparison around: price"),
    ("The HP has more storage, while the MSI is heavier.", "turns a comparison around: weight"),
    ("The Dell is a better choice.", "names another brand"),
    ("The HP runs every game smoothly.", "promises"),
    ("This phone is cheaper by 500 AED.", "calls it another device"),
    ("", "empty"),
    ("جهاز HP فيه تخزين أكبر.", "wrong language"),
])
def test_answer_checks(text, problem):
    found = check_answer(text, KNOWN, short_names(PRODUCTS), "en", MAKES)
    assert found is None if problem is None else problem in found


def test_a_turned_arabic_comparison_is_caught():
    """Live run 2026-12-23: the larger screen was given to the wrong product."""
    text = "MSI Thin GF63 مساحة تخزينه أقل، وشاشته أكبر."
    known = Facts(KNOWN.texts, {"HP Victus 16": {"storage", "screen"}, "MSI Thin GF63": {"price"}})
    assert check_answer(text, known, short_names(PRODUCTS), "ar", MAKES) == "turns a comparison around: screen"


def test_a_heavy_laptop_is_not_called_light():
    known = facts_for("هل هو ثقيل؟", "ar")
    assert "ثقيل" in known.texts[0]
    assert check_answer("وزنه 2.29 kg، ونعتبره من الأجهزة الخفيفة.", known, short_names(PRODUCTS), "ar", MAKES) == "calls it light"


def test_a_wrong_yes_is_caught():
    known = Facts(["HP Victus 16, not enough for gaming: 8 GB RAM."], {}, verdict=False)
    assert check_answer("Yes, 8 GB RAM is enough.", known, short_names(PRODUCTS), "en", MAKES) == "wrong yes or no"


def answer(message, reply, language="en"):
    def ask(question, facts, names, lang):
        if isinstance(reply, Exception):
            raise reply
        return reply
    return answer_question(message, RESULT, ["gaming"], language, MAKES, ask)


def test_a_failed_check_or_a_model_error_shows_the_facts():
    for reply in (LLMAnswer(can_answer=True, answer="It has 64 GB RAM."), TimeoutError()):
        shown = answer("Is the memory enough?", reply)
        assert shown.source == "facts" and shown.rejected_because
        assert "at the level we recommend for gaming: 16 GB RAM" in shown.text


def test_missing_data_is_said_without_calling_the_model():
    shown = answer("How long does its battery last?", AssertionError("must not be called"))
    assert shown.source == "no_data" and "battery" in shown.text


def test_the_model_may_say_it_cannot_answer():
    assert answer("Is it a good gift?", LLMAnswer(can_answer=False, answer="")).text == CANNOT_ANSWER["en"]


def test_can_it_run_is_answered_by_code_with_the_honest_note():
    shown = answer("Can it run Photoshop?", AssertionError("must not be called"))
    assert shown.source == "facts" and "graphic design" in shown.text and shown.text.endswith(NOT_TESTED["en"])


def test_a_question_in_the_chat_is_answered_without_extraction_or_a_new_search():
    fakes = Fakes({"gaming laptop 5000": GAMING_5000})
    asked = []

    def answerer(question, shown, uses, language):
        asked.append((question, len(shown.items), uses))
        return replace(answer("why?", LLMAnswer(can_answer=True, answer="x")), text="Because of the storage.", source="llm")
    pipeline = Pipeline(fakes.extractor, fakes.recommender, fakes.explainer, answerer=answerer)
    fakes.pipeline = lambda: pipeline
    c = client(fakes)
    sid = new(c)
    send(c, sid, "gaming laptop 5000")
    out = send(c, sid, "Why this one and not the second?")
    assert [e["type"] for e in out] == ["status", "reply", "done"]
    assert out[1]["action"] == "answer" and out[1]["text"] == "Because of the storage." and out[1]["source"] == "llm"
    assert asked == [("Why this one and not the second?", 3, ["gaming"])] and len(fakes.searched) == 1
