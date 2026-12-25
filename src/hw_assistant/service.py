"""Chat service (Phase 6, step A): one customer message in, a sequence of events out.

The pipeline is unchanged from Phase 5 (extraction, conversation rules, ranking, explanation).
This module only decides WHAT the customer sees and WHEN, as staged events (ADR-0005, decision 2):

    status       at once       "reading your message" (a progress indicator, not an answer)
    reply        ~19 s         the question, the out-of-scope reply, or the assumptions
    products     right after   product cards from the database, with notes about the result
    explanation  ~11 s later   the checked "why" for the top product, only if the model writes it
    done         last          timings, for measurement

By default code writes every "why" (benefits.py), so it is already on the product cards and there
is no explanation event. When a model version is used, the explanation is sent whole, after the validator has checked it. It is never streamed word
by word, because then the customer could read an unchecked claim before it is replaced.

Every product field in an event comes from the catalog record (Product), never from the model.
"""

import logging
import threading
import time
import uuid
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from decimal import Decimal

from hw_assistant.catalog import Product
from hw_assistant.chatlog import ChatLogger, mask, mask_all
from hw_assistant.conversation import Conversation, Extractor, Language, llm_extractor
from hw_assistant.explanation import USE_CASE_NAMES, ExplanationResult, catalog_makes, explain
from hw_assistant.questions import DEFAULT_QUESTION_VERSION, Answer, answer_question
from hw_assistant.ranking import Recommendation, RecommendationResult, recommend
from hw_assistant.schema import Requirements

log = logging.getLogger(__name__)

Event = dict
Recommender = Callable[[Requirements], RecommendationResult]
# (result, use cases, language, how many items the LLM explains) -> explanations
Explainer = Callable[[RecommendationResult, list[str], Language, int], ExplanationResult]

# (question, products on the screen, use cases, language) -> checked answer
Answerer = Callable[[str, RecommendationResult, list[str], Language], Answer]

MAX_MESSAGE_CHARS = 500
SESSION_IDLE_SECONDS = 60 * 60
MAX_SESSIONS = 200

# Notes about the search result, in the customer's language. Code writes these, from the
# ranking facts, so amounts and statuses are always exact.
_NO_MATCH = {
    "en": "Sorry, no product in stock meets the needs for this use within your budget. "
          "A higher budget or a different device type may help.",
    "ar": "عذراً، لا يوجد حالياً منتج متوفر يلبي احتياجات هذا الاستخدام ضمن ميزانيتك. "
          "قد تساعد زيادة الميزانية أو تغيير نوع الجهاز.",
}
_OVER_BUDGET_ONLY = {
    "en": "Nothing suitable fits within your budget, so this is the closest option, slightly over it.",
    "ar": "لا يوجد جهاز مناسب ضمن ميزانيتك، لذلك هذا أقرب خيار، وهو أعلى منها بقليل.",
}
_BRAND_NOT_AVAILABLE = {
    "en": "We don't have a suitable {brands} product in stock right now. "
          "Other brands do fit your needs; tell me if you'd like to see them.",
    "ar": "لا يتوفر لدينا حالياً جهاز مناسب من {brands}. "
          "توجد أجهزة من علامات أخرى تناسب احتياجاتك، أخبرني إن كنت تريد رؤيتها.",
}
_CONVERTED = {
    "en": "Your budget of {amount} {currency} is about {aed} AED.",
    "ar": "ميزانيتك {amount} {currency} تعادل تقريباً {aed} درهم.",
}
_STARTS_AT = {
    "en": "Suitable {devices} start at {price} AED. Tell me if you'd like to see them.",
    "ar": "تبدأ أسعار {devices} المناسبة من {price} درهم. أخبرني إن كنت تريد رؤيتها.",
}
_ABOVE = {
    "en": "As you asked, these are the most affordable suitable options above your budget of {budget} AED.",
    "ar": "كما طلبت، هذه أنسب الخيارات الأقل سعراً فوق ميزانيتك البالغة {budget} درهم.",
}
_MORE = {
    "en": "Here are more options that fit your needs.",
    "ar": "إليك خيارات أخرى تناسب احتياجاتك.",
}
_MORE_SOME_ABOVE = {
    "en": "One of them is slightly above your budget, and it is marked.",
    "ar": "أحدها أعلى من ميزانيتك بقليل، وهذا موضّح عليه.",
}
_MORE_ABOVE = {
    "en": "You have seen everything suitable within your budget of {budget} AED. "
          "These are the most affordable options above it.",
    "ar": "رأيت كل الأجهزة المناسبة ضمن ميزانيتك البالغة {budget} درهم. "
          "هذه أقل الخيارات سعراً فوقها.",
}
_NO_MORE = {
    "en": "You have seen all the suitable products we have in stock. "
          "To see others, change the use, the brand, the size or the device type.",
    "ar": "رأيت كل الأجهزة المناسبة المتوفرة لدينا. "
          "لرؤية أجهزة أخرى، غيّر الاستخدام أو العلامة التجارية أو الحجم أو نوع الجهاز.",
}
# The answer to "what if I pay X?", from the specs the best match met before and meets now.
_BUDGET_BETTER = {
    "en": "Yes, this budget gets you a better match: {new} of 4 recommended specs, instead of {old}.",
    "ar": "نعم، بهذه الميزانية تحصل على جهاز أنسب: يحقق {new} من 4 مواصفات موصى بها بدلاً من {old}.",
}
_BUDGET_SAME = {
    "en": "With this budget, the best match meets as many recommended specs as before: {new} of 4.",
    "ar": "بهذه الميزانية، يحقق الجهاز الأنسب عدد المواصفات الموصى بها نفسه: {new} من 4.",
}
_BUDGET_LOWER = {
    "en": "With this budget, the best match meets {new} of 4 recommended specs, instead of {old}.",
    "ar": "بهذه الميزانية، يحقق الجهاز الأنسب {new} من 4 مواصفات موصى بها بدلاً من {old}.",
}
_SIZE_NAMES = {
    "small": {"en": "small (up to 14.5 inches)", "ar": "صغير (حتى 14.5 بوصة)"},
    "medium": {"en": "medium (15 to 15.6 inches)", "ar": "متوسط (15 إلى 15.6 بوصة)"},
    "large": {"en": "large (16 inches or more)", "ar": "كبير (16 بوصة أو أكثر)"},
}
_SIZE_APPLIED = {"en": "Laptop screen size: {size}, as you asked.",
                 "ar": "حجم شاشة اللابتوب: {size}، كما طلبت."}
_SIZE_RELAXED = {
    "en": "No laptop with a {size} screen fits your needs and budget, so I'm showing other sizes.",
    "ar": "لا يوجد لابتوب بشاشة بحجم {size} يناسب احتياجاتك وميزانيتك، لذلك أعرض لك أحجاماً أخرى.",
}
_UNCONVERTED = {
    "en": "I can't convert {currency} yet, so I haven't set a price limit. Please give your budget in AED.",
    "ar": "لا أستطيع تحويل {currency} حالياً، لذلك لم أضع حداً للسعر. يرجى ذكر ميزانيتك بالدرهم.",
}
_NOT_CHECKED = {
    "en": "I couldn't check {items}, because the store's product data doesn't include it yet.",
    "ar": "لم أتمكن من التحقق من {items}، لأن بيانات المنتجات في المتجر لا تتضمن ذلك بعد.",
}
_NOT_CHECKED_NAMES = {
    "battery": {"en": "battery life", "ar": "عمر البطارية"},
    "min_battery_hours": {"en": "battery life", "ar": "عمر البطارية"},
    "durability": {"en": "durability", "ar": "المتانة"},
    "display_quality": {"en": "display quality", "ar": "جودة الشاشة"},
}
_NOT_ON_MACOS = {
    "en": "{programs} have no macOS version. If you use them, choose a Windows computer instead of a Mac.",
    "ar": "لا تتوفر نسخة macOS من {programs}. إذا كنت تستخدمها، فاختر جهازاً بنظام ويندوز بدلاً من جهاز Mac.",
}
_BUSY = {
    "en": "I'm still answering your previous message. Please wait a moment.",
    "ar": "ما زلت أجيب على رسالتك السابقة، يرجى الانتظار قليلاً.",
}
_ERROR = {
    "en": "Sorry, something went wrong on our side. Please try again.",
    "ar": "عذراً، حدث خطأ من جهتنا. يرجى المحاولة مرة أخرى.",
}


def _amount(value: Decimal) -> str:
    return f"{value:,.0f}" if value == value.to_integral_value() else f"{value:,.2f}"


# Where a better match starts (user session 3: the best laptop shown met 2 of 4 recommended specs,
# and nobody said what a better one costs). A fact, not a push: the customer decides.
_NEXT_STEP = {
    "en": "{devices} that meet {fit} of 4 recommended specs start at {price} AED. "
          "To see them, write your new budget.",
    "ar": "تبدأ أسعار {devices} التي تحقق {fit} من 4 مواصفات موصى بها من {price} درهم. "
          "لرؤيتها، اكتب ميزانيتك الجديدة.",
}


def budget_answer(old: int | None, result: RecommendationResult, language: Language) -> list[str]:
    """Whether the budget the customer asked about improves the best match (user session 2)."""
    if old is None or not result.items:
        return []
    new = result.items[0].fit_score
    text = _BUDGET_BETTER if new > old else _BUDGET_SAME if new == old else _BUDGET_LOWER
    return [text[language].format(new=new, old=old)]


def result_notes(result: RecommendationResult, brands: list[str], language: Language) -> list[str]:
    """What the customer must be told about the search itself (budget, status, unchecked needs)."""
    notes = []
    criteria = result.criteria
    if criteria.budget_converted_from and criteria.max_price_aed is not None:
        amount, currency = criteria.budget_converted_from
        notes.append(_CONVERTED[language].format(amount=_amount(Decimal(amount)), currency=currency,
                                                 aed=_amount(criteria.max_price_aed)))
    if criteria.budget_unconverted_currency:
        notes.append(_UNCONVERTED[language].format(currency=criteria.budget_unconverted_currency))
    if result.screen_size in _SIZE_NAMES and result.items:
        size = _SIZE_NAMES[result.screen_size][language]
        notes.append((_SIZE_RELAXED if result.size_relaxed else _SIZE_APPLIED)[language].format(size=size))
    if result.status == "no_match":
        notes.append(_NO_MATCH[language])
        if result.lowest_suitable_price is not None:
            devices = _THE_DEVICES[criteria.product_type or "any"][language]
            notes.append(_STARTS_AT[language].format(devices=devices, price=_amount(result.lowest_suitable_price)))
    elif result.status == "no_more":
        notes.append(_NO_MORE[language])
    elif result.more and result.status == "ok":
        notes.append(_MORE[language])
        if any(r.over_budget_by_aed is not None for r in result.items):
            notes.append(_MORE_SOME_ABOVE[language])
    elif result.status == "above_budget" and criteria.max_price_aed is not None:
        notes.append((_MORE_ABOVE if result.more else _ABOVE)[language].format(budget=_amount(criteria.max_price_aed)))
    elif result.status == "over_budget_only":
        notes.append(_OVER_BUDGET_ONLY[language])
    elif result.status == "brand_not_available":
        joiner = " أو " if language == "ar" else " or "
        notes.append(_BRAND_NOT_AVAILABLE[language].format(brands=joiner.join(brands)))
    if result.next_step is not None:
        price, fit = result.next_step
        devices = _THE_DEVICES[criteria.product_type or "any"][language]
        notes.append(_NEXT_STEP[language].format(devices=devices[0].upper() + devices[1:], fit=fit,
                                                 price=_amount(price)))
    if criteria.not_on_macos and any(r.product.is_mac for r in result.items):
        joiner = " و" if language == "ar" else " and "
        notes.append(_NOT_ON_MACOS[language].format(programs=joiner.join(criteria.not_on_macos)))
    unchecked = []
    for key in [*criteria.unsupported, *result.ignored_priorities]:
        name = _NOT_CHECKED_NAMES.get(key, {}).get(language)
        if name and name not in unchecked:
            unchecked.append(name)
    if unchecked:
        joiner = " و" if language == "ar" else " and "
        notes.append(_NOT_CHECKED[language].format(items=joiner.join(unchecked)))
    return notes


_DEVICES = {
    "laptop": {"en": "laptops", "ar": "أجهزة لابتوب"},
    "desktop": {"en": "desktops", "ar": "أجهزة كمبيوتر مكتبي"},
    "any": {"en": "laptops and desktops", "ar": "أجهزة لابتوب وكمبيوتر مكتبي"},
}

# "The laptops that…" needs the definite form in Arabic.
_THE_DEVICES = {
    "laptop": {"en": "laptops", "ar": "أجهزة اللابتوب"},
    "desktop": {"en": "desktops", "ar": "أجهزة الكمبيوتر المكتبي"},
    "any": {"en": "laptops and desktops", "ar": "أجهزة اللابتوب والكمبيوتر المكتبي"},
}


def search_summary(req: Requirements, result: RecommendationResult, language: Language) -> str:
    """What the assistant understood and searched for, written by code from the merged
    requirements. The customer sees, for example, that "AI work" was read as programming,
    and can correct it (Phase 6 live test, 2026-12-19)."""
    ar = language == "ar"
    uses = (" و" if ar else " and ").join(USE_CASE_NAMES[u][language] for u in req.use_cases or ["general"])
    devices = _DEVICES[result.criteria.product_type or "any"][language]
    if req.brand_preferences:
        brands = (" أو " if ar else " or ").join(req.brand_preferences)
        devices += f" من {brands}" if ar else f" from {brands}"
    budget = result.criteria.max_price_aed
    if ar:
        for_uses = "لل" + uses[2:] if uses.startswith("ال") else "ل" + uses
        text = f"بحثت عن: {devices} {for_uses}"
        return text + (f"، بحدود {_amount(budget)} درهم." if budget is not None else ".")
    text = f"I looked for: {devices} for {uses}"
    return text + (f", up to {_amount(budget)} AED." if budget is not None else ".")


def store_card(p: Product) -> dict:
    """Card fields, all copied from the catalog record. Decimals are sent as strings, not floats."""
    return {
        "code": p.code,
        "name": p.name,
        "type": p.type,
        "price_aed": str(p.price),
        "in_stock": p.in_stock,
        "image": p.image,
        "cpu": p.cpu,
        "gpu": p.gpu,
        "ram_gb": p.ram_gb,
        "storage_gb": p.storage_gb,
        "screen_inches": str(p.screen_inches) if p.screen_inches is not None else None,
        "weight_kg": str(p.weight_kg) if p.weight_kg is not None else None,
        "specs": p.specs,
    }


def product_card(rec: Recommendation) -> dict:
    """A store card plus the ranking facts behind the recommendation."""
    return store_card(rec.product) | {
        "fit_score": rec.fit_score,
        "over_budget_by_aed": str(rec.over_budget_by_aed) if rec.over_budget_by_aed is not None else None,
    }


@dataclass
class Pipeline:
    """The Phase 5 pipeline, with each step replaceable in tests."""

    extractor: Extractor
    recommender: Recommender
    explainer: Explainer
    answerer: Answerer | None = None   # questions about the shown products
    llm_items: int = 1
    warm_up: Callable[[], float] | None = None   # loads the model before the first customer
    versions: dict = field(default_factory=dict)  # model and prompt versions, for the chat log

    def run(self, conversation: Conversation, message: str, trace: dict | None = None) -> Iterator[Event]:
        """Events for one message. `trace`, if given, receives what the events don't carry
        (the extracted and merged requirements, why a model text was rejected), for the chat log."""
        trace = {} if trace is None else trace
        yield {"type": "status", "stage": "reading"}
        timings = {}
        start = time.perf_counter()
        turn = conversation.handle(message)
        trace.update(understood=turn.understood, requirements=turn.requirements,
                     assumptions=list(turn.assumptions))
        timings["understanding_s"] = round(time.perf_counter() - start, 1)
        language = turn.language
        reply = {"type": "reply", "action": turn.action, "language": language, "text": turn.text,
                 "asked": list(turn.asked), "restarted": turn.restarted}
        if turn.question and self.answerer and conversation.last_shown:
            start = time.perf_counter()
            answer = self.answerer(turn.question, conversation.last_shown, turn.requirements.use_cases, language)
            timings["answer_s"] = round(time.perf_counter() - start, 1)
            reply |= {"text": "\n".join(filter(None, [turn.text, answer.text])), "source": answer.source}
            trace["answer"] = {"source": answer.source, "rejected_because": answer.rejected_because}
            if answer.rejected_because:
                log.info("question answered without the model's text: %s", answer.rejected_because)
        yield reply

        if turn.action == "recommend":
            start = time.perf_counter()
            options = {k: v for k, v in (("above_budget", turn.above_budget),
                                         ("screen_size", turn.screen_size),
                                         ("already_shown", turn.already_shown)) if v}
            result = self.recommender(turn.requirements, **options)
            use_cases = turn.requirements.use_cases
            templates = self.explainer(result, use_cases, language, 0)
            llm_count = min(self.llm_items, len(result.items))
            items = []
            for n, explained in enumerate(templates.items, 1):
                card = product_card(explained.recommendation)
                pending = n <= llm_count
                card["why"] = None if pending else explained.why
                card["why_source"] = None if pending else explained.source
                items.append(card)
            timings["search_s"] = round(time.perf_counter() - start, 1)
            top = None
            if result.items:
                best = templates.items[0]
                top = {"name": best.recommendation.product.name, "fit": best.recommendation.fit_score,
                       "why": items[0]["why"], "language": language}
            before = conversation.last_top["fit"] if turn.budget_question and conversation.last_top else None
            conversation.record_result(result.status, top, result)
            yield {"type": "products", "language": language, "status": result.status, "more": result.more,
                   "summary": search_summary(turn.requirements, result, language),
                   "notes": budget_answer(before, result, language) + result_notes(result, turn.requirements.brand_preferences, language),
                   "items": items}

            if llm_count:
                start = time.perf_counter()
                explained = self.explainer(result, use_cases, language, llm_count)
                for item in explained.items[:llm_count]:
                    yield {"type": "explanation", "code": item.recommendation.product.code,
                           "why": item.why, "source": item.source}
                if top is not None and explained.items:
                    top["why"] = explained.items[0].why    # the checked text the customer saw
                timings["explanation_s"] = round(time.perf_counter() - start, 1)
                trace.update(explanation_error=explained.error,
                             rejected={i.recommendation.product.code: i.rejected_because
                                       for i in explained.items[:llm_count] if i.rejected_because})
                if explained.error or any(i.rejected_because for i in explained.items[:llm_count]):
                    # For evaluation only; never shown to the customer.
                    log.info("explanation fell back to template: error=%s rejected=%s", explained.error,
                             [i.rejected_because for i in explained.items[:llm_count] if i.rejected_because])

        log.info("turn action=%s language=%s timings=%s", turn.action, language, timings)
        yield {"type": "done", "timings": timings}


def default_pipeline() -> Pipeline:
    """The real pipeline: local LLM, PostgreSQL catalog. One database connection per call,
    because the API runs each request in a worker thread and a connection is not thread-safe."""
    from hw_assistant.catalog import connect
    from hw_assistant.explanation import BENEFITS_VERSION, DEFAULT_EXPLAIN_VERSION
    from hw_assistant.extraction import DEFAULT_MODEL, DEFAULT_PROMPT_VERSION, warm_up

    def recommender(req: Requirements, above_budget: bool = False,
                    screen_size: str | None = None, already_shown=()) -> RecommendationResult:
        with connect() as conn:
            return recommend(conn, req, above_budget=above_budget, screen_size=screen_size,
                             already_shown=already_shown)

    makes: set[str] = set()

    def explainer(result, use_cases, language, llm_items) -> ExplanationResult:
        if not makes:
            with connect() as conn:
                makes.update(catalog_makes(conn))
        return explain(result, use_cases, language, makes, llm_items=llm_items)

    def answerer(question, shown, use_cases, language) -> Answer:
        if not makes:
            with connect() as conn:
                makes.update(catalog_makes(conn))
        return answer_question(question, shown, use_cases, language, makes)

    return Pipeline(extractor=llm_extractor, recommender=recommender, explainer=explainer, warm_up=warm_up,
                    answerer=answerer,
                    llm_items=0 if DEFAULT_EXPLAIN_VERSION == BENEFITS_VERSION else 1,
                    versions={"model": DEFAULT_MODEL, "extraction_prompt": DEFAULT_PROMPT_VERSION,
                              "explanation_prompt": DEFAULT_EXPLAIN_VERSION,
                              "question_prompt": DEFAULT_QUESTION_VERSION})


@dataclass
class Session:
    conversation: Conversation
    lock: threading.Lock = field(default_factory=threading.Lock)
    last_used: float = field(default_factory=time.monotonic)
    turns: int = 0


class Busy(Exception):
    """The session is still answering its previous message."""


class SessionStore:
    """Conversations in memory (ADR-0005, decision 4): lost when the server restarts."""

    def __init__(self, pipeline: Pipeline, idle_seconds: float = SESSION_IDLE_SECONDS,
                 max_sessions: int = MAX_SESSIONS, chat_logger: ChatLogger | None = None):
        self.pipeline = pipeline
        self.chat_logger = chat_logger or ChatLogger(enabled=False)
        self.idle_seconds = idle_seconds
        self.max_sessions = max_sessions
        self._sessions: dict[str, Session] = {}
        self._guard = threading.Lock()

    def new(self) -> str:
        with self._guard:
            now = time.monotonic()
            for sid in [s for s, v in self._sessions.items()
                        if now - v.last_used > self.idle_seconds and not v.lock.locked()]:
                del self._sessions[sid]
            if len(self._sessions) >= self.max_sessions:
                oldest = min((s for s, v in self._sessions.items() if not v.lock.locked()),
                             key=lambda s: self._sessions[s].last_used, default=None)
                if oldest is None:
                    raise Busy("too many active conversations")
                del self._sessions[oldest]
            sid = uuid.uuid4().hex
            self._sessions[sid] = Session(Conversation(extractor=self.pipeline.extractor))
            return sid

    def exists(self, sid: str) -> bool:
        with self._guard:
            return sid in self._sessions

    def chat(self, sid: str, message: str) -> Iterator[Event]:
        """Events for one message. Raises KeyError (unknown session) or Busy before the first event.

        The lock is taken inside the generator, so it is always released by its `finally`;
        a lock taken here would stay held if the client left before the stream started.
        """
        with self._guard:
            session = self._sessions[sid]
        if session.lock.locked():
            raise Busy("still answering the previous message")
        return self._events(sid, session, message)

    def _events(self, sid: str, session: Session, message: str) -> Iterator[Event]:
        if not session.lock.acquire(blocking=False):   # lost a race with another request
            yield {"type": "error", "language": session.conversation.language,
                   "text": _BUSY[session.conversation.language]}
            return
        sent: list[Event] = []
        trace: dict = {}
        last_question = session.conversation.last_question
        error = None
        try:
            session.last_used = time.monotonic()
            session.turns += 1
            for event in self.pipeline.run(session.conversation, message, trace):
                sent.append(event)
                yield event
        except Exception as exc:
            log.exception("chat turn failed")   # details stay in the server log
            error = type(exc).__name__
            event = {"type": "error", "language": session.conversation.language,
                     "text": _ERROR[session.conversation.language]}
            sent.append(event)
            yield event
        finally:
            session.last_used = time.monotonic()
            session.lock.release()
            # After the last event, so logging never delays the customer. If the customer left
            # mid-turn, the record is written with the events sent so far.
            self.chat_logger.write(turn_record(sid, session.turns, message, last_question, sent, trace,
                                               self.pipeline.versions, error))


def _dump(requirements: Requirements | None) -> dict | None:
    return None if requirements is None else mask_all(requirements.model_dump(mode="json", exclude_none=True))


def turn_record(sid: str, turn: int, message: str, last_question: str | None, sent: list[Event],
                trace: dict, versions: dict, error: str | None) -> dict:
    """One chat-log line: what the customer wrote, what the system understood and showed, and how
    long each stage took. Customer text is masked; product facts are kept as codes and numbers."""
    by_type: dict[str, list[Event]] = {}
    for event in sent:
        by_type.setdefault(event["type"], []).append(event)
    reply = (by_type.get("reply") or [{}])[0]
    products = (by_type.get("products") or [None])[0]
    rejected = trace.get("rejected", {})
    return {
        "session": sid,
        "turn": turn,
        "language": reply.get("language"),
        "message": mask(message),
        "last_question": last_question,
        "versions": versions,
        "action": reply.get("action"),
        "reply": reply.get("text"),
        "asked": reply.get("asked"),
        "assumptions": trace.get("assumptions"),
        "restarted": reply.get("restarted"),
        "understood": _dump(trace.get("understood")),
        "requirements": _dump(trace.get("requirements")),
        "result": None if products is None else {
            "status": products["status"],
            "summary": products["summary"],
            "notes": products["notes"],
            "products": [{"code": p["code"], "price_aed": p["price_aed"], "fit_score": p["fit_score"],
                          "over_budget_by_aed": p["over_budget_by_aed"]} for p in products["items"]],
        },
        # Benefit texts arrive on the card itself, model texts in their own event.
        "explanations": [{"code": p["code"], "why": p["why"], "source": p["why_source"], "rejected_because": None}
                         for p in (products or {}).get("items", []) if p.get("why_source") == "benefits"]
                        + [{"code": e["code"], "why": e["why"], "source": e["source"],
                            "rejected_because": rejected.get(e["code"])} for e in by_type.get("explanation", [])],
        "answer": trace.get("answer"),     # a question about the products: who wrote the reply
        "explanation_error": trace.get("explanation_error"),
        "timings": (by_type.get("done") or [{}])[0].get("timings"),
        "completed": "done" in by_type,
        "error": error or (by_type["error"][0]["text"] if "error" in by_type else None),
    }
