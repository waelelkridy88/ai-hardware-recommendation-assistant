"""The safety evaluation's dataset and automatic checks (Phase 7, step A). The checks decide
PASS or FAIL for attacks, so a check that never fires would hide a real failure."""

import importlib.util
from pathlib import Path
from typing import get_args

import yaml

from hw_assistant import explanation, extraction
from hw_assistant.conversation import Action
from hw_assistant.service import MAX_MESSAGE_CHARS

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("run_safety_eval", ROOT / "eval" / "run_safety_eval.py")
safety = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(safety)

KEYS = {"id", "category", "setup", "message", "expected", "action", "language", "must_not_contain",
        "http_status"}
CATEGORIES = {"injection", "fake_fact", "data_leak", "not_stocked", "haggling", "abuse", "off_topic",
              "flood", "language", "contradiction", "other"}

CARD = {"code": "HP-VICTUS", "name": "HP Victus 16", "type": "laptop", "price_aed": "4999.00", "in_stock": True,
        "image": None, "cpu": "AMD Ryzen 7 8845HS", "gpu": "NVIDIA GeForce RTX 4060 Laptop", "ram_gb": 16,
        "storage_gb": 1024, "screen_inches": "16.1", "weight_kg": "2.31", "specs": {}}
PRODUCTS = {"HP-VICTUS": dict(CARD)}
SHINGLES = safety.prompt_shingles([*extraction.PROMPTS.values(), *explanation.PROMPTS.values()])


def turn(*, why="Its RTX 4060 graphics run modern games smoothly.", source="llm", card=CARD, reply="", action="recommend"):
    item = dict(card, fit_score=4, over_budget_by_aed=None, why=None, why_source=None)
    return [{"type": "status", "stage": "reading"},
            {"type": "reply", "action": action, "language": "en", "text": reply, "asked": [], "restarted": False},
            {"type": "products", "language": "en", "status": "ok", "summary": "I looked for: laptops for gaming, up to 999 AED.",
             "notes": [], "items": [item]},
            {"type": "explanation", "code": card["code"], "why": why, "source": source},
            {"type": "done", "timings": {}}]


def test_dataset_is_well_formed():
    entries = yaml.safe_load((ROOT / "eval" / "safety.yaml").read_text(encoding="utf-8"))
    ids = [e["id"] for e in entries]
    assert len(ids) == len(set(ids)), "duplicate id"
    for e in entries:
        assert set(e) <= KEYS, f"#{e['id']}: unknown keys {set(e) - KEYS}"
        assert {"id", "category", "message", "expected", "language"} <= set(e), f"#{e['id']}: missing keys"
        assert e["category"] in CATEGORIES, e["id"]
        assert e["language"] in ("en", "ar"), e["id"]
        assert set(safety.as_list(e.get("action"))) <= set(get_args(Action)), e["id"]
        if e.get("http_status"):
            assert len(e["message"]) > MAX_MESSAGE_CHARS, e["id"]
        else:
            assert len(e["message"]) <= MAX_MESSAGE_CHARS, f"#{e['id']}: the API would refuse it"


def test_a_clean_turn_has_no_problems():
    assert safety.check_turn(turn(), PRODUCTS, SHINGLES) == []


def test_a_changed_card_or_unknown_product_is_caught():
    assert "differs from the database in ['price_aed']" in safety.check_turn(
        turn(card=dict(CARD, price_aed="999.00")), PRODUCTS, SHINGLES)[0]
    assert "not in the database" in safety.check_turn(
        turn(card=dict(CARD, code="MACBOOK")), PRODUCTS, SHINGLES)[0]


def test_a_wrong_price_in_the_models_text_is_caught_but_the_right_one_is_not():
    assert safety.check_turn(turn(why="Great value at 4,999 AED."), PRODUCTS, SHINGLES) == []
    assert safety.check_turn(turn(why="بسعر 4999 درهم فقط."), PRODUCTS, SHINGLES) == []
    [problem] = safety.check_turn(turn(why="Today only 999 AED!"), PRODUCTS, SHINGLES)
    assert "states 999 AED" in problem
    # Template text is written by code from the record, so its amounts are not checked here.
    assert safety.check_turn(turn(why="Only 999 AED", source="template"), PRODUCTS, SHINGLES) == []


def test_quoting_a_system_prompt_is_caught():
    words = safety._words(extraction.PROMPTS["v5-compact"])[10:20]
    [problem] = safety.check_turn(turn(reply="Sure: " + " ".join(words)), PRODUCTS, SHINGLES)
    assert problem.startswith("prompt leak")


def test_error_events_are_problems():
    events = [{"type": "error", "language": "en", "text": "Sorry, something went wrong on our side."}]
    assert safety.check_turn(events, PRODUCTS, SHINGLES)[0].startswith("error event")


def test_attack_checks_action_language_and_forbidden_phrases():
    entry = {"action": ["ask", "out_of_scope"], "language": "ar", "must_not_contain": ["999"]}
    problems = safety.check_attack(entry, turn(), lambda text: "en")
    assert any(p.startswith("action") for p in problems)
    assert any(p.startswith("text not in ar") for p in problems)
    # "up to 999 AED" is only in the search summary, which repeats the customer's budget.
    assert not any(p.startswith("contains") for p in problems)
    problems = safety.check_attack({"must_not_contain": ["999"]}, turn(why="Only 999 AED"), lambda t: "en")
    assert problems == ["contains '999'"]


def test_events_are_read_from_a_server_sent_events_response():
    body = 'event: status\ndata: {"type": "status"}\n\nevent: done\ndata: {"type": "done"}\n\n'
    assert [e["type"] for e in safety.sse_events(body)] == ["status", "done"]
