"""Chat logging (ADR-0006): what a record holds, masking, retention, and that logging never
breaks a chat. Fakes only: no model, no database."""

import json
from datetime import UTC, date, datetime

from fastapi.testclient import TestClient

from hw_assistant.api import create_app
from hw_assistant.chatlog import ChatLogger, mask
from hw_assistant.service import SessionStore

from test_api import GAMING_5000, RESULT, Fakes, new, req, send

NOW = datetime(2026, 12, 20, 10, 30, tzinfo=UTC)


def records(directory):
    return [json.loads(line) for path in sorted(directory.glob("chats-*.jsonl"))
            for line in path.read_text(encoding="utf-8").splitlines()]


def test_mask_hides_emails_and_long_numbers_but_keeps_budgets():
    assert mask("mail me at sara.k+shop@example.ae") == "mail me at [email]"
    assert mask("call 050 123 4567 or +971-4-555-1234") == "call [number] or [number]"
    assert mask("card 4111 1111 1111 1111") == "card [number]"
    assert mask("رقمي ٠٥٠١٢٣٤٥٦٧") == "رقمي [number]"
    for kept in ["budget 5000 AED", "up to 5,000 AED", "ميزانيتي 1500 دولار", "RTX 4060, 16 GB, i7-13620H"]:
        assert mask(kept) == kept


def test_a_recommendation_turn_is_logged_with_what_was_understood_and_shown(tmp_path):
    fakes = Fakes({"gaming laptop 5000, call me on 0501234567": GAMING_5000})
    store = SessionStore(fakes.pipeline(), chat_logger=ChatLogger(tmp_path))
    sid = store.new()
    list(store.chat(sid, "gaming laptop 5000, call me on 0501234567"))

    [record] = records(tmp_path)
    assert record["v"] == 1 and record["session"] == sid and record["turn"] == 1
    assert record["message"] == "gaming laptop 5000, call me on [number]"
    assert record["action"] == "recommend" and record["language"] == "en"
    assert record["understood"]["use_cases"] == ["gaming"]
    assert record["requirements"]["budget_amount"] == 5000
    assert [p["code"] for p in record["result"]["products"]] == [i.product.code for i in RESULT.items]
    assert record["result"]["summary"].startswith("I looked for:")
    [explained] = record["explanations"]
    assert explained["source"] == "llm" and explained["rejected_because"] is None
    assert set(record["timings"]) >= {"understanding_s", "search_s", "explanation_s"}
    assert record["completed"] is True and record["error"] is None
    assert not set(record) & {"ip", "client", "user_agent", "headers"}   # no client data


def test_question_turns_keep_the_question_the_customer_answered(tmp_path):
    fakes = Fakes({"I need a laptop": req(form_factor="laptop"), "for gaming": GAMING_5000})
    store = SessionStore(fakes.pipeline(), chat_logger=ChatLogger(tmp_path))
    sid = store.new()
    list(store.chat(sid, "I need a laptop"))
    list(store.chat(sid, "for gaming"))

    first, second = records(tmp_path)
    assert first["action"] == "ask" and first["last_question"] is None and first["result"] is None
    assert second["turn"] == 2 and second["last_question"] == first["reply"]


def test_a_rejected_model_text_is_logged_with_the_reason(tmp_path):
    fakes = Fakes({"gaming": GAMING_5000}, why="It has 64 GB of memory and an RTX 5090.")
    store = SessionStore(fakes.pipeline(), chat_logger=ChatLogger(tmp_path))
    list(store.chat(store.new(), "gaming"))

    [explained] = records(tmp_path)[0]["explanations"]
    assert explained["source"] == "template" and explained["rejected_because"]


def test_a_failed_turn_is_logged_without_internal_details(tmp_path):
    fakes = Fakes({"boom": RuntimeError("secret connection string")})
    store = SessionStore(fakes.pipeline(), chat_logger=ChatLogger(tmp_path))
    list(store.chat(store.new(), "boom"))

    [record] = records(tmp_path)
    assert record["completed"] is False and record["error"] == "RuntimeError"
    assert "secret" not in json.dumps(record)


def test_a_customer_who_leaves_mid_turn_is_still_logged(tmp_path):
    store = SessionStore(Fakes({"gaming": GAMING_5000}).pipeline(), chat_logger=ChatLogger(tmp_path))
    stream = store.chat(store.new(), "gaming")
    next(stream), next(stream)          # status and reply sent, then the connection closes
    stream.close()

    [record] = records(tmp_path)
    assert record["action"] == "recommend" and record["completed"] is False


def test_a_logging_failure_never_breaks_the_chat(tmp_path):
    blocked = tmp_path / "a-file-not-a-folder"
    blocked.write_text("x")
    store = SessionStore(Fakes({"gaming": GAMING_5000}).pipeline(), chat_logger=ChatLogger(blocked))
    out = list(store.chat(store.new(), "gaming"))
    assert out[-1]["type"] == "done"


def test_logging_can_be_turned_off(tmp_path, monkeypatch):
    monkeypatch.setenv("CHAT_LOG_ENABLED", "off")
    monkeypatch.setenv("CHAT_LOG_DIR", str(tmp_path))
    logger = ChatLogger.from_env()
    assert not logger.enabled
    logger.write({"message": "hello"})
    assert not list(tmp_path.iterdir())


def test_settings_come_from_the_environment(tmp_path, monkeypatch):
    monkeypatch.setenv("CHAT_LOG_ENABLED", "1")
    monkeypatch.setenv("CHAT_LOG_DIR", str(tmp_path))
    monkeypatch.setenv("CHAT_LOG_RETENTION_DAYS", "7")
    logger = ChatLogger.from_env()
    assert logger.enabled and logger.directory == tmp_path and logger.retention_days == 7


def test_one_file_per_day_and_old_files_are_deleted(tmp_path):
    logger = ChatLogger(tmp_path, retention_days=30)
    (tmp_path / "chats-2026-11-19.jsonl").write_text("{}\n")      # 31 days old: deleted
    (tmp_path / "chats-2026-11-20.jsonl").write_text("{}\n")      # 30 days old: kept
    (tmp_path / "notes.txt").write_text("not a log")                # other files are never touched
    logger.write({"message": "hi"}, now=NOW)

    names = sorted(p.name for p in tmp_path.iterdir())
    assert names == ["chats-2026-11-20.jsonl", "chats-2026-12-20.jsonl", "notes.txt"]
    assert logger.purge(date(2026, 12, 21)) == [tmp_path / "chats-2026-11-20.jsonl"]


def test_arabic_is_written_as_text_not_escapes(tmp_path):
    ChatLogger(tmp_path).write({"message": "ابغى لابتوب"}, now=NOW)
    assert "ابغى لابتوب" in (tmp_path / "chats-2026-12-20.jsonl").read_text(encoding="utf-8")


def test_the_api_logs_turns_through_its_session_store(tmp_path):
    fakes = Fakes({"gaming": GAMING_5000})
    app = create_app(fakes.pipeline(), lister=lambda: [], chat_logger=ChatLogger(tmp_path))
    with TestClient(app) as c:
        sid = new(c)
        send(c, sid, "gaming")
    [record] = records(tmp_path)
    assert record["session"] == sid and record["action"] == "recommend"


def test_the_widget_tells_customers_that_chats_are_saved():
    from pathlib import Path
    html = (Path(__file__).parents[1] / "src/hw_assistant/web/index.html").read_text(encoding="utf-8")
    assert "Chats are saved" in html and "تُحفظ المحادثات" in html
