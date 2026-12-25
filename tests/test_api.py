"""Chat API and staged events (Phase 6, step A). No model and no database: the extractor,
the catalog search and the model's explanation are replaced with fakes."""

import json
from pathlib import Path
from dataclasses import replace
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from hw_assistant.api import create_app
from hw_assistant.conversation import empty_requirements
from hw_assistant.explanation import explain
from hw_assistant.ranking import RecommendationResult
from hw_assistant.service import Busy, Pipeline, SessionStore, result_notes, search_summary

from test_explanation import GAMING, MAKES, RESULT

GOOD_WHY = "Its RTX graphics and 16 GB of memory run modern games smoothly."


def req(**fields):
    return empty_requirements().model_copy(update=fields)


GAMING_5000 = req(use_cases=["gaming"], budget_amount=5000, budget_currency="AED", form_factor="laptop")


class Fakes:
    def __init__(self, answers, result=RESULT, why=GOOD_WHY, model_error=None):
        self.answers, self.result, self.why, self.model_error = answers, result, why, model_error
        self.searched = []

    def extractor(self, message, context):
        answer = self.answers.get(message, req())
        if isinstance(answer, Exception):
            raise answer
        return answer

    def recommender(self, requirements):
        self.searched.append(requirements)
        return self.result

    def ask(self, request, language, model, version):
        if self.model_error:
            raise self.model_error
        return {1: self.why}

    def explainer(self, result, use_cases, language, llm_items):
        return explain(result, use_cases, language, MAKES, ask=self.ask, llm_items=llm_items, version="v2-strengths")

    def pipeline(self):
        return Pipeline(self.extractor, self.recommender, self.explainer)


def client(fakes):
    return TestClient(create_app(fakes.pipeline(), lister=lambda: [RESULT.items[0].product]))


def events(response):
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    out = []
    for block in response.text.strip().split("\n\n"):
        lines = dict(line.split(": ", 1) for line in block.splitlines())
        event = json.loads(lines["data"])
        assert lines["event"] == event["type"]
        out.append(event)
    return out


def send(c, sid, message):
    return events(c.post("/api/chat", json={"session_id": sid, "message": message}))


def new(c):
    response = c.post("/api/chat/new")
    assert response.status_code == 200
    return response.json()["session_id"]


def test_health():
    assert TestClient(create_app(Fakes({}).pipeline())).get("/api/health").json() == {"status": "ok"}


def test_question_turn_events():
    c = client(Fakes({"I need a computer": req(scope="unclear")}))
    out = send(c, new(c), "I need a computer")
    assert [e["type"] for e in out] == ["status", "reply", "done"]
    reply = out[1]
    assert reply["action"] == "ask" and reply["language"] == "en"
    assert reply["asked"] == ["use_case_details", "budget"]
    assert "budget" in reply["text"].lower()


def test_recommendation_turn_sends_cards_first_then_the_checked_explanation():
    c = client(Fakes({"gaming laptop 5000": GAMING_5000}))
    out = send(c, new(c), "gaming laptop 5000")
    assert [e["type"] for e in out] == ["status", "reply", "products", "explanation", "done"]

    products = out[2]
    assert products["status"] == "ok" and products["notes"] == []
    assert products["summary"] == "I looked for: laptops for gaming, up to 5,000 AED."
    first, second, third = products["items"]
    # The top product's "why" is pending until the model's text has been checked.
    assert first["why"] is None and first["why_source"] is None
    assert second["why_source"] == third["why_source"] == "template" and second["why"]

    # Card fields come from the catalog record, prices as exact strings.
    product = RESULT.items[0].product
    assert first["code"] == product.code and first["name"] == product.name
    assert first["price_aed"] == "4999.00" and first["in_stock"] is True
    assert first["weight_kg"] == "2.29" and first["over_budget_by_aed"] is None

    explanation = out[3]
    assert explanation["code"] == product.code and explanation["source"] == "llm"
    assert explanation["why"].startswith(GOOD_WHY)
    assert set(out[4]["timings"]) == {"understanding_s", "search_s", "explanation_s"}


def test_rejected_model_text_is_replaced_before_it_is_sent():
    c = client(Fakes({"gaming laptop 5000": GAMING_5000}, why="Its 32 GB of memory is plenty."))
    explanation = send(c, new(c), "gaming laptop 5000")[3]
    assert explanation["source"] == "template" and "32" not in explanation["why"]


def test_model_failure_falls_back_to_the_template():
    c = client(Fakes({"gaming laptop 5000": GAMING_5000}, model_error=TimeoutError()))
    explanation = send(c, new(c), "gaming laptop 5000")[3]
    assert explanation["source"] == "template" and explanation["why"]


def test_no_match_sends_a_note_and_no_explanation():
    empty = RecommendationResult("no_match", [], GAMING)
    c = client(Fakes({"gaming laptop 5000": GAMING_5000}, result=empty))
    out = send(c, new(c), "gaming laptop 5000")
    assert [e["type"] for e in out] == ["status", "reply", "products", "done"]
    assert out[2]["items"] == [] and out[2]["notes"][0].startswith("Sorry, no product in stock")


def test_arabic_conversation_gets_arabic_notes():
    empty = RecommendationResult("no_match", [], GAMING)
    message = "ابغى لابتوب ألعاب بـ 5000"
    c = client(Fakes({message: GAMING_5000.model_copy(update={"reply_language": "ar"})}, result=empty))
    out = send(c, new(c), message)
    assert out[1]["language"] == out[2]["language"] == "ar"
    assert out[2]["notes"][0].startswith("عذراً")
    assert out[2]["summary"] == "بحثت عن: أجهزة لابتوب للألعاب، بحدود 5,000 درهم."


def test_result_notes_tell_the_converted_budget_and_unchecked_needs():
    criteria = replace(GAMING, max_price_aed=Decimal("7345.00"),
                       budget_converted_from=(Decimal(2000), "USD"), unsupported=["min_battery_hours"])
    result = RecommendationResult("ok", RESULT.items, criteria, ignored_priorities=["battery", "durability"])
    assert result_notes(result, [], "en") == [
        "Your budget of 2,000 USD is about 7,345 AED.",
        "I couldn't check battery life and durability, because the store's product data doesn't include it yet.",
    ]


def test_result_notes_for_other_statuses():
    over = RecommendationResult("over_budget_only", RESULT.items[:1], GAMING)
    assert "slightly over" in result_notes(over, [], "en")[0]
    brand = RecommendationResult("brand_not_available", [], GAMING)
    assert "Apple" in result_notes(brand, ["Apple"], "en")[0]
    unconverted = RecommendationResult("ok", RESULT.items, replace(GAMING, budget_unconverted_currency="GBP"))
    assert "GBP" in result_notes(unconverted, [], "ar")[0]


def test_the_conversation_is_kept_between_messages():
    fakes = Fakes({"gaming laptop": req(use_cases=["gaming"], form_factor="laptop"),
                   "5000": req(budget_amount=5000, budget_currency="AED")})
    c = client(fakes)
    sid = new(c)
    assert send(c, sid, "gaming laptop")[1]["asked"] == ["budget"]
    assert send(c, sid, "5000")[1]["action"] == "recommend"
    assert fakes.searched[-1].use_cases == ["gaming"] and fakes.searched[-1].budget_amount == 5000


def test_new_chat_starts_empty():
    fakes = Fakes({"gaming laptop": req(use_cases=["gaming"], form_factor="laptop")})
    c = client(fakes)
    send(c, new(c), "gaming laptop")
    assert send(c, new(c), "hello")[1]["asked"] == ["use_case_details", "budget"]


@pytest.mark.parametrize("body, status", [
    ({"session_id": "nope", "message": "hi"}, 404),
    ({"session_id": "x", "message": ""}, 422),
    ({"session_id": "x", "message": "   "}, 422),
    ({"session_id": "x", "message": "a" * 501}, 422),
    ({"message": "hi"}, 422),
])
def test_bad_requests(body, status):
    c = client(Fakes({}))
    if status == 422 and "session_id" in body:
        body = dict(body, session_id=new(c))
    assert c.post("/api/chat", json=body).status_code == status


def test_busy_session_is_refused_and_released_after_errors():
    fakes = Fakes({"boom": RuntimeError("model down"), "hello": req(scope="unclear")})
    store = SessionStore(fakes.pipeline())
    sid = store.new()
    session = store._sessions[sid]
    session.lock.acquire()
    with pytest.raises(Busy):
        store.chat(sid, "hello")
    session.lock.release()

    out = list(store.chat(sid, "boom"))
    assert out[-1]["type"] == "error" and "something went wrong" in out[-1]["text"]
    assert "model down" not in json.dumps(out)       # no internal details for the customer
    assert not session.lock.locked()
    assert list(store.chat(sid, "hello"))[1]["action"] == "ask"


def test_idle_sessions_expire():
    store = SessionStore(Fakes({}).pipeline(), idle_seconds=-1)   # any idle time counts as expired
    old = store.new()
    store.new()
    assert not store.exists(old)


def test_session_limit_drops_the_oldest_idle_session():
    store = SessionStore(Fakes({}).pipeline(), max_sessions=2)
    first, second = store.new(), store.new()
    third = store.new()
    assert not store.exists(first) and store.exists(second) and store.exists(third)



def test_search_summary_shows_how_the_request_was_read():
    any_device = RecommendationResult("ok", [], replace(GAMING, product_type=None, max_price_aed=None))
    office = req(use_cases=["office", "study"], brand_preferences=["HP"])
    assert search_summary(office, any_device, "en") == (
        "I looked for: laptops and desktops from HP for office work and studying.")
    assert search_summary(office, any_device, "ar") == (
        "بحثت عن: أجهزة لابتوب وكمبيوتر مكتبي من HP لأعمال المكتب والدراسة.")
    assert search_summary(req(), any_device, "en") == "I looked for: laptops and desktops for everyday use."


def test_the_model_is_warmed_up_when_the_server_starts():
    import threading
    loaded = threading.Event()
    pipeline = replace(Fakes({}).pipeline(), warm_up=lambda: loaded.set() or 0.0)
    with TestClient(create_app(pipeline)):     # entering the client runs the startup
        assert loaded.wait(5)


def test_a_failed_warm_up_does_not_stop_the_server():
    def fail():
        raise ConnectionError("Ollama is not running")
    with TestClient(create_app(replace(Fakes({}).pipeline(), warm_up=fail))) as c:
        assert c.get("/api/health").status_code == 200


def test_products_for_the_store_page_come_from_the_catalog():
    c = client(Fakes({}))
    [card] = c.get("/api/products").json()
    product = RESULT.items[0].product
    assert card["code"] == product.code and card["price_aed"] == "4999.00" and card["in_stock"] is True
    assert "fit_score" not in card      # ranking facts belong to recommendations only


def test_store_page_and_widget_files_are_served_with_a_content_security_policy():
    c = client(Fakes({}))
    page = c.get("/")
    assert page.status_code == 200 and "chat.js" in page.text
    assert "script-src 'self'" in page.headers["content-security-policy"]
    assert page.headers["x-content-type-options"] == "nosniff"
    assert c.get("/chat.js").status_code == 200 and c.get("/store.css").status_code == 200
    assert "content-security-policy" not in c.get("/docs").headers   # /docs loads a CDN script


def test_widget_never_inserts_server_text_as_html():
    js = (Path(__file__).parent.parent / "src/hw_assistant/web/chat.js").read_text(encoding="utf-8")
    assert ".innerHTML" not in js and ".insertAdjacentHTML" not in js and ".outerHTML" not in js


@pytest.mark.parametrize("name, status", [
    ("hp-victus-16-s1000ne-16gb-1tb.jpg", 200),
    ("..%2F..%2Fpyproject.toml", 404),
    ("evil.svg", 404),
    ("UPPER.jpg", 404),
])
def test_product_images_are_placeholders_and_names_are_checked(name, status):
    response = client(Fakes({})).get(f"/images/products/{name}")
    assert response.status_code == status
    if status == 200:
        assert response.headers["content-type"].startswith("image/svg+xml")


# --- Follow-ups (user test, 2026-12-22) --------------------------------------------------------

def test_no_match_note_says_where_suitable_products_start():
    result = replace(RESULT, status="no_match", items=[], lowest_suitable_price=Decimal("1599.00"))
    assert "Suitable laptops start at 1,599 AED." in " ".join(result_notes(result, [], "en"))


def test_above_budget_turn_searches_above_and_says_so():
    calls = []

    class Above(Fakes):
        def recommender(self, requirements, above_budget=False):
            calls.append(above_budget)
            budget = Decimal(1000)
            criteria = replace(RESULT.criteria, max_price_aed=budget)
            if not above_budget:
                return replace(RESULT, status="no_match", items=[], criteria=criteria,
                               lowest_suitable_price=Decimal("1599.00"))
            return replace(RESULT, status="above_budget", criteria=criteria)

    study = req(use_cases=["study"], budget_amount=1000, budget_currency="AED", form_factor="laptop")
    c = client(Above({"study laptop 1000": study, "show me what you have": req()}))
    sid = new(c)
    first = send(c, sid, "study laptop 1000")
    assert next(e for e in first if e["type"] == "products")["status"] == "no_match"
    second = send(c, sid, "show me what you have")
    products = next(e for e in second if e["type"] == "products")
    assert products["status"] == "above_budget" and calls == [False, True]
    assert any("above your budget of 1,000 AED" in n for n in products["notes"])


def test_which_one_after_a_recommendation_names_the_best_match():
    c = client(Fakes({"gaming laptop 5000": GAMING_5000}))
    sid = new(c)
    send(c, sid, "gaming laptop 5000")
    out = send(c, sid, "Which one do you recommend?")
    reply = next(e for e in out if e["type"] == "reply")
    assert reply["action"] == "answer" and RESULT.items[0].product.name in reply["text"]
    assert GOOD_WHY in reply["text"]           # the checked explanation the customer already saw
    assert not any(e["type"] == "products" for e in out)


def test_size_notes():
    applied = replace(RESULT, screen_size="medium")
    assert "Laptop screen size: medium (15 to 15.6 inches), as you asked." in result_notes(applied, [], "en")
    relaxed = replace(RESULT, screen_size="small", size_relaxed=True)
    assert any("No laptop with a small (up to 14.5 inches) screen" in n for n in result_notes(relaxed, [], "en"))


# --- "More options" (user session, 2026-12-25) ---------------------------------------------------

@pytest.mark.parametrize("status, items, text", [
    ("ok", True, "more options that fit"), ("above_budget", True, "everything suitable within your budget"),
    ("no_more", False, "all the suitable products we have")])
def test_more_options_say_what_is_shown(status, items, text):
    criteria = replace(RESULT.criteria, max_price_aed=Decimal(4000))
    result = replace(RESULT, status=status, more=True, criteria=criteria, items=RESULT.items if items else [])
    assert text in " ".join(result_notes(result, [], "en"))


def test_more_options_turn_leaves_out_the_shown_products():
    calls = []

    class More(Fakes):
        def recommender(self, requirements, already_shown=()):
            calls.append(already_shown)
            return replace(RESULT, more=bool(already_shown))

    c = client(More({"gaming laptop 5000": GAMING_5000}))
    sid = new(c)
    first = next(e for e in send(c, sid, "gaming laptop 5000") if e["type"] == "products")
    second = next(e for e in send(c, sid, "more options") if e["type"] == "products")
    assert first["more"] is False and second["more"] is True
    assert calls[0] == () and len(calls[1]) == len(RESULT.items)


# --- "What if I raise my budget?" (user session 2, 2026-12-25) -----------------------------------

@pytest.mark.parametrize("old, now, text", [(2, 3, "Yes, this budget gets you a better match: 3 of 4"),
                                            (3, 3, "as many recommended specs as before: 3 of 4"),
                                            (4, 2, "2 of 4 recommended specs, instead of 4")])
def test_a_budget_question_says_whether_the_new_budget_is_better(old, now, text):
    def result(fit):
        return replace(RESULT, items=[replace(RESULT.items[0], fit_score=fit)])

    class Budget(Fakes):
        def recommender(self, requirements):
            return result(old if requirements.budget_amount == 5000 else now)

    c = client(Budget({"gaming laptop 5000": GAMING_5000}))
    sid = new(c)
    first = next(e for e in send(c, sid, "gaming laptop 5000") if e["type"] == "products")
    second = next(e for e in send(c, sid, "what if I pay 6000?") if e["type"] == "products")
    assert not any("recommended specs" in n for n in first["notes"])
    assert text in second["notes"][0]


def test_next_step_note_says_what_a_better_match_costs():
    result = replace(RESULT, next_step=(Decimal("4799.00"), 3))
    assert "Laptops that meet 3 of 4 recommended specs start at 4,799 AED." in " ".join(result_notes(result, [], "en"))
    arabic = " ".join(result_notes(result, [], "ar"))
    assert "3 من 4" in arabic and "4,799 درهم" in arabic
