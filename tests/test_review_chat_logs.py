"""The chat log review script (Phase 7, step B): which turns it marks, and the sheet it writes."""

import importlib.util
import json
from datetime import date
from pathlib import Path

from hw_assistant.conversation import NOTICES

_path = Path(__file__).resolve().parents[1] / "scripts" / "review_chat_logs.py"
_spec = importlib.util.spec_from_file_location("review_chat_logs", _path)
review_logs = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(review_logs)


def record(**fields):
    base = {"v": 1, "time": "2026-12-22T10:00:00+00:00", "session": "s1", "turn": 1, "language": "en",
            "message": "gaming laptop 5000", "action": "recommend", "reply": "", "completed": True, "error": None,
            "timings": {"understanding_s": 15.0, "search_s": 0.5, "explanation_s": 11.0},
            "result": {"status": "ok", "summary": "I looked for: laptops for gaming, up to 5,000 AED.", "notes": [],
                       "products": [{"code": "HP-VICTUS", "price_aed": "4999.00", "fit_score": 4,
                                     "over_budget_by_aed": None}]},
            "explanations": [{"code": "HP-VICTUS", "why": "Strong graphics.", "source": "llm",
                              "rejected_because": None}]}
    return base | fields


def test_a_normal_turn_has_no_marks():
    assert review_logs.marks(record()) == []


def test_each_mark():
    cases = {
        "error": record(completed=False),
        "out_of_scope": record(action="out_of_scope", result=None, explanations=[]),
        "no_match": record(result={"status": "no_match", "summary": "", "notes": [], "products": []}),
        "template": record(explanations=[{"code": "X", "why": "w", "source": "template", "rejected_because": "price"}]),
        "notice": record(reply=NOTICES["prices_fixed"]["en"] + "\nWhat is your budget?"),
        "slow": record(timings={"understanding_s": 40.0, "explanation_s": 25.0}),
        "asked_again": record(action="ask", turn=3, result=None, explanations=[]),
        "restarted": record(restarted=True),
        "ai_work": record(message="I need a laptop for AI work"),
        "arabizi": record(message="3ayez laptop lel gaming"),
    }
    for mark, r in cases.items():
        assert mark in review_logs.marks(r), mark


def test_arabic_script_is_not_arabizi_and_ai_in_words_is_not_ai():
    assert review_logs.marks(record(message="ابي لابتوب للألعاب")) == []
    assert review_logs.marks(record(message="I said it again, maybe")) == []
    assert "ai_work" in review_logs.marks(record(message="لابتوب للذكاء الاصطناعي"))


def test_logs_are_read_from_the_given_date_on(tmp_path):
    for day in ("2026-12-20", "2026-12-22"):
        (tmp_path / f"chats-{day}.jsonl").write_text(json.dumps(record(time=f"{day}T10:00:00+00:00")) + "\n",
                                                    encoding="utf-8")
    (tmp_path / "notes.txt").write_text("not a log")
    assert len(review_logs.read_records(tmp_path)) == 2
    assert len(review_logs.read_records(tmp_path, since=date(2026, 12, 21))) == 1


def test_the_sheet_groups_sessions_and_counts_marks():
    sheet = review_logs.review([record(), record(session="s2", action="out_of_scope", result=None, explanations=[]),
                                record(turn=2, message="lower budget", reply="")])
    assert "2 sessions, 3 turns; 1 sessions reached a recommendation." in sheet
    assert "| out_of_scope | 1 |" in sheet
    assert sheet.count("## Session") == 2 and "HP-VICTUS (4999.00 AED, fit 4)" in sheet


def test_dates_are_read_year_first_or_day_first():
    import argparse
    import pytest
    assert review_logs.parse_date("2026-12-22") == date(2026, 12, 22)
    assert review_logs.parse_date("22/12/2026") == date(2026, 12, 22)
    assert review_logs.parse_date("05/01/2027") == date(2027, 1, 5)   # 5 January: day first
    with pytest.raises(argparse.ArgumentTypeError):
        review_logs.parse_date("12/22/2026")                         # month first is refused
