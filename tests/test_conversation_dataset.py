"""eval/conversations.yaml must stay well-formed: a typo in an expectation would silently
never be checked, and the conversation eval takes about 15 minutes to find out."""

from pathlib import Path
from typing import get_args

import yaml

from hw_assistant.conversation import ASK_ORDER, Action
from hw_assistant.ranking import Status
from hw_assistant.schema import UseCase

DATASET = Path(__file__).resolve().parents[1] / "eval" / "conversations.yaml"
KEYS = {"action", "asked", "use_cases", "budget_aed", "form_factor", "ranking_status", "restarted", "language", "office_assumed", "about_products", "screen_size"}


def as_list(value):
    return value if isinstance(value, list) else [value]


def test_dataset_is_well_formed():
    conversations = yaml.safe_load(DATASET.read_text(encoding="utf-8"))
    ids = [c["id"] for c in conversations]
    assert len(ids) == len(set(ids)), "duplicate conversation id"
    for c in conversations:
        assert c["language"] in ("ar", "en") and c["title"] and c["turns"]
        for turn in c["turns"]:
            assert isinstance(turn["customer"], str) and turn["customer"].strip()
            expect = turn.get("expect", {})
            assert set(expect) <= KEYS, f"#{c['id']}: unknown key {set(expect) - KEYS}"
            assert all(a in get_args(Action) for a in as_list(expect.get("action", [])))
            assert all(i in ASK_ORDER for i in expect.get("asked", []))
            uses = expect.get("use_cases", [])
            uses = [u for option in uses for u in option] if uses and isinstance(uses[0], list) else uses
            assert all(u in get_args(UseCase) for u in uses)
            assert all(s in get_args(Status) for s in as_list(expect.get("ranking_status", [])))
            assert expect.get("form_factor", "any") in ("laptop", "desktop", "any")
            assert expect.get("language", "en") in ("ar", "en")
