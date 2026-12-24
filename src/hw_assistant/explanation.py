"""Grounded explanations (Phase 5, step B): why each recommended product suits the customer.

Decision agreed on 2026-12-17: code shows every product fact (name, price, specs, budget
label) straight from the database; the LLM writes ONLY a short "why" per product, from the
facts it is given. Each "why" is validated, and replaced by a fixed template when it fails:

- every number in it must appear in that product's facts (no invented specs or prices),
- it may not name another brand (no talk of products that are not on the screen),
- it must be in the customer's language, and short.

So a misbehaving model can make an explanation plainer, never wrong.

Measured on the development machine (CPU only, 2026-12-17): explaining all three products took
67-88 s, on top of about 25 s of extraction. Decision (option C): the LLM explains only the TOP
product; the others get rule-based sentences built from the same facts. Generation runs at about
4 tokens/s, so the cost is the length of the text: with the 30-word limit the top product takes
17-25 s (Arabic needs more tokens per word). A one-sentence prompt was faster but made the model
return an empty list in Arabic, so it was not used.
"""

import json
import re
import time
from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal
from typing import Literal

import ollama
from pydantic import BaseModel

from hw_assistant.benefits import benefit_sentences, storage_text as _storage, true_parts
from hw_assistant.extraction import DEFAULT_MODEL, KEEP_ALIVE
from hw_assistant.matching import Specs
from hw_assistant.ranking import Recommendation, RecommendationResult
from hw_assistant.rules import detect_reply_language

Language = Literal["ar", "en"]
MAX_WHY_CHARS = 320
TIMEOUT_SECONDS = 60
LLM_EXPLAINED_ITEMS = 1   # option C: only the top product
LIGHT_KG = Decimal("1.5")  # at or below this, a laptop is called light

USE_CASE_NAMES: dict[str, dict[Language, str]] = {
    "office": {"en": "office work", "ar": "أعمال المكتب"},
    "study": {"en": "studying", "ar": "الدراسة"},
    "programming": {"en": "programming", "ar": "البرمجة"},
    "gaming": {"en": "gaming", "ar": "الألعاب"},
    "video_editing": {"en": "video editing", "ar": "مونتاج الفيديو"},
    "graphic_design": {"en": "graphic design", "ar": "التصميم الجرافيكي"},
    "cad": {"en": "engineering and CAD", "ar": "التصميم الهندسي"},
    "general": {"en": "everyday use", "ar": "الاستخدام اليومي"},
}
_SPEC_NAMES = {"cpu_tier": "processor", "gpu_tier": "graphics", "ram_gb": "memory", "storage_gb": "storage"}

_PROMPT_V1 = """You explain computer recommendations to customers of an electronics store in the UAE.
You receive the customer's needs and up to three products, as JSON facts from the store database.
For EACH product write a short explanation (at most 30 words) of why it suits this customer.

Rules:
- Write in {language}. Technical terms such as RAM, SSD, GPU and model names may stay in English.
- Use ONLY the facts given. Never invent specifications, benchmarks, prices or features.
- Do not mention prices or the budget: the store shows them next to each product.
- Do not mention other products or brands.
- Link the facts to the customer's uses, in plain words a non-technical customer understands.
- If "below_recommended" is not empty, say only that this spec is below the recommended value.
  Do not guess what the customer can or cannot do with it.
- Return one entry per product, with its "product" number."""

# v2 (2026-12-17, after the project owner's tests): the model explains ONE product, strengths
# only. Limitations are added by code, word for word, so they can never be exaggerated, and the
# schema is a single "why" field, so the model cannot return an empty list.
_PROMPT_V2 = """You explain a computer recommendation to a customer of an electronics store in the UAE.
You receive the customer's uses and one product, as JSON facts from the store database.
Write a short explanation (at most 30 words) of why this product suits the customer's uses.

Rules:
- Write in {language}. Technical terms such as RAM, SSD, GPU and model names may stay in English.
- Use ONLY the facts given. Never invent specifications, benchmarks, prices or features.
- Talk only about strengths: the specs listed in "meets_recommended", and "light" if it is given.
- Do not mention weaknesses, limits or anything missing: the store adds that note itself.
- Do not mention prices, the budget, other products or other brands.
- Use plain words a non-technical customer understands."""

# v3 (2026-12-23, Phase 7 step C): v2 texts were generic (1 of 30 named a product fact) and some
# praised a spec that the note right after called too low ("enough memory ... Note: 16 GB is below
# the recommended 32 GB"). Now code hands the model ONLY the strengths, as ready phrases, so it
# never sees a value it must not praise. Code also checks the result (check_grounded).
_PROMPT_V3 = """You explain a computer recommendation to a customer of an electronics store in the UAE.
You receive the customer's uses and the strengths of one product, as facts from the store database.
Write one or two short sentences (at most 35 words) on why these strengths help with the customer's uses.

Rules:
- Write in {language}. Copy names and values such as "16 GB RAM" exactly as given, in English letters and digits.
- Name two or three of the strengths with their exact values, and say in plain words what each one helps with.
- Use ONLY the strengths given. Do not mention any other part, and never invent values, speeds, games, programs or features.
- No empty praise such as "powerful", "perfect" or "ideal" without the value behind it.
- Do not mention weaknesses, prices, the budget, other products or other brands."""

# v4 (2026-12-23): the project owner wants the model to write the explanation. It now rewrites the
# reviewed sentences of benefits.py, already true for this product, instead of finding reasons
# itself. When a check fails, the customer sees those reviewed sentences unchanged.
_PROMPT_V4 = """You are a friendly salesperson in an electronics store in the UAE.
You receive the customer's uses and approved reasons why one product suits them.
Tell the customer why this product suits them, by joining the reasons into one natural, warm paragraph of two or three short sentences (at most 45 words).

Rules:
- Write in {language}, speaking to the customer directly.
- Use ONLY the approved reasons. Keep their meaning. Add no other feature, benefit, program or promise.
- Keep at least two of the names and values, such as "16 GB", exactly as written.
- Never say that something is fast, smooth, powerful, strong, perfect, ideal or the best.
- Do not mention weaknesses, prices, the budget, other products or other brands."""

PROMPTS = {"v1-list": _PROMPT_V1, "v2-strengths": _PROMPT_V2, "v3-named-facts": _PROMPT_V3,
           "v4-from-benefits": _PROMPT_V4}
# Decision 2026-12-23 (ADR-0004, update): the default needs no model. Code writes the top product's
# explanation from reviewed sentences (benefits.py). The prompts stay for comparison.
BENEFITS_VERSION = "benefits"
DEFAULT_EXPLAIN_VERSION = BENEFITS_VERSION
SYSTEM_PROMPT = _PROMPT_V1   # kept for reference; select a version with PROMPTS


class Reason(BaseModel):
    product: int
    why: str


class LLMExplanation(BaseModel):
    reasons: list[Reason]


class LLMWhy(BaseModel):
    why: str


@dataclass(frozen=True)
class Explained:
    recommendation: Recommendation
    why: str
    source: Literal["benefits", "llm", "template"]
    rejected_because: str | None = None   # why the LLM text was replaced, for evaluation


@dataclass(frozen=True)
class ExplanationResult:
    items: list[Explained]
    seconds: float
    error: str | None = None              # model call failed entirely (all templates)


def product_facts(n: int, rec: Recommendation, recommended_specs: dict) -> dict:
    """Everything the LLM may say about one product. Price is deliberately left out."""
    p = rec.product
    facts = {
        "product": n,
        "type": p.type,
        "processor": p.cpu,
        "graphics": p.gpu + (f" ({p.gpu_vram_gb} GB)" if p.gpu_vram_gb else ""),
        "memory": f"{p.ram_gb} GB RAM",
        "storage": _storage(p.storage_gb),
        "meets_recommended": [_SPEC_NAMES[s] for s in rec.recommended_specs_met],
        "below_recommended": [
            f"{_SPEC_NAMES[s]} (recommended: {recommended_specs[s]})"
            for s in _SPEC_NAMES if s not in rec.recommended_specs_met
        ],
    }
    if p.screen_inches is not None:
        facts["screen"] = f"{p.screen_inches:g} inch"
    # Code decides what "light" means: the model called 1.70 kg laptops "lightweight".
    if p.weight_kg is not None and p.weight_kg <= LIGHT_KG:
        facts["light"] = f"{p.weight_kg:g} kg"
    return facts


def strengths(rec: Recommendation, recommended: Specs) -> list[str]:
    """The facts worth telling the customer, as ready phrases: only specs that reach the
    recommended level, plus the screen and a low weight."""
    p, met, found = rec.product, set(rec.recommended_specs_met), []
    if "gpu_tier" in met and recommended.gpu_tier > 1:
        found.append(f"{p.gpu} graphics")
    if "cpu_tier" in met:
        found.append(f"{p.cpu} processor")
    if "ram_gb" in met:
        found.append(f"{p.ram_gb} GB RAM")
    if "storage_gb" in met:
        found.append(_storage(p.storage_gb))
    if p.screen_inches is not None:
        found.append(f"{p.screen_inches:g} inch screen")
    if p.weight_kg is not None and p.weight_kg <= LIGHT_KG:
        found.append(f"light, {p.weight_kg:g} kg")
    return found


def _recommended_specs(result: RecommendationResult) -> dict:
    r = result.criteria.recommended
    return {"cpu_tier": "a faster processor", "gpu_tier": "stronger graphics",
            "ram_gb": f"{r.ram_gb} GB RAM", "storage_gb": _storage(r.storage_gb)}


_NUMBER = re.compile(r"\d+(?:[.,]\d+)?")
_ARABIC_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")


def _numbers(text: str) -> set[str]:
    """Numbers by value, so "14" matches "14.0" and "1.7" matches "1.70"."""
    found = _NUMBER.findall(text.translate(_ARABIC_DIGITS))
    return {format(Decimal(n.replace(",", ".")).normalize(), "f") for n in found}


def validate(why: str, facts: dict, language: Language, own_make: str, all_makes: set[str]) -> str | None:
    """None when the text is acceptable, else the reason it is rejected."""
    if not why.strip():
        return "empty"
    if len(why) > MAX_WHY_CHARS:
        return "too long"
    invented = _numbers(why) - _numbers(json.dumps(facts, ensure_ascii=False))
    if invented:
        return f"numbers not in the facts: {sorted(invented)}"
    for make in all_makes - {own_make}:
        if re.search(rf"\b{re.escape(make)}\b", why, re.IGNORECASE):
            return f"names another brand: {make}"
    if detect_reply_language(why) != language:
        return "wrong language"
    return None


_DIACRITICS = re.compile(r"[\u064B-\u0652]")   # the model writes مُعالج as well as معالج
_SPEC_WORDS = {
    "cpu_tier": re.compile(r"\b(processor|cpu)\b|معالج", re.IGNORECASE),
    "gpu_tier": re.compile(r"\b(graphics|gpu)\b|كرت|كارت|(?:بطاقة|وحدة) الرسوم", re.IGNORECASE),
    "ram_gb": re.compile(r"\b(memory|ram)\b|ذاكرة|الرام", re.IGNORECASE),
    "storage_gb": re.compile(r"\b(storage|ssd)\b|تخزين", re.IGNORECASE),
}
_LIGHT_WORDS = re.compile(r"\b(light|lightweight|portable)\b|خفيف", re.IGNORECASE)
_NAME_STOPWORDS = {"intel", "amd", "nvidia", "apple", "core", "laptop", "graphics", "geforce", "radeon",
                   "with", "ultra", "processor"}


def names_a_fact(why: str, product) -> bool:
    """The text names a fact of this product: a number, or a word from its CPU or GPU name."""
    words = {w.lower() for w in re.findall(r"[A-Za-z][A-Za-z0-9-]+", f"{product.cpu} {product.gpu}")} - _NAME_STOPWORDS
    return bool(re.search(r"\d", why)) or any(re.search(rf"\b{re.escape(w)}\b", why.lower()) for w in words)


def praises_a_weak_spec(why: str, rec: Recommendation) -> str | None:
    """The spec the text talks about although it is below the recommended level (or a weight that
    is not light), else None. The limitation note says the opposite right after it."""
    text = _DIACRITICS.sub("", why)
    for spec, words in _SPEC_WORDS.items():
        if spec not in rec.recommended_specs_met and words.search(text):
            return _SPEC_NAMES[spec]
    weight = rec.product.weight_kg
    if _LIGHT_WORDS.search(text) and (weight is None or weight > LIGHT_KG):
        return "weight"
    return None


# Claims the catalog has no data for. The reviewed sentences avoid them too (tests/test_benefits.py).
PROMISES = re.compile(r"\b(smooth\w*|fast\w*|quick\w*|speed\w*|powerful\w*|strong\w*|perfect\w*|ideal\w*|best|better"
                      r"|always|effortless\w*|seamless\w*|any game)\b"
                      r"|سلاس|سلس|بسرعة|سريع|أسرع|مثالي|أفضل|دون توقف|دون تأخير|قوي", re.IGNORECASE)


def promises(why: str) -> str | None:
    """The first claim about performance or quality that the catalog cannot support, else None."""
    found = PROMISES.search(_DIACRITICS.sub("", why))
    return found.group(0) if found else None


def check_grounded(why: str, rec: Recommendation) -> str | None:
    """Extra checks from prompt v3 on: concrete, and only about real strengths."""
    weak = praises_a_weak_spec(why, rec)
    if weak:
        return f"talks about a spec that is not a strength: {weak}"
    return None if names_a_fact(why, rec.product) else "names no product fact"


_GPU_USES = {"gaming", "video_editing", "graphic_design", "cad"}


def template_why(rec: Recommendation, use_cases: list[str], language: Language, recommended: Specs) -> str:
    """Rule-based explanation, built only from database facts. Used for products 2 and 3, and
    whenever the LLM text is rejected."""
    p, met = rec.product, set(rec.recommended_specs_met)
    uses = use_cases or ["general"]
    ar = language == "ar"
    uses_text = (" و" if ar else " and ").join(USE_CASE_NAMES[u][language] for u in uses)

    strengths: list[str] = []
    if "gpu_tier" in met and recommended.gpu_tier > 1 and _GPU_USES & set(uses):
        strengths.append(f"كرت شاشة قوي ({p.gpu})" if ar else f"a strong graphics card ({p.gpu})")
    if "cpu_tier" in met:
        strengths.append(f"معالج مناسب ({p.cpu})" if ar else f"a capable processor ({p.cpu})")
    if "ram_gb" in met:
        strengths.append(f"ذاكرة {p.ram_gb} GB RAM" if ar else f"{p.ram_gb} GB RAM")
    if "storage_gb" in met:
        strengths.append(f"مساحة تخزين {_storage(p.storage_gb)}" if ar else f"{_storage(p.storage_gb)} of storage")
    if p.weight_kg is not None and p.weight_kg <= LIGHT_KG:
        strengths.append(f"خفيف الوزن ({p.weight_kg:g} kg)" if ar else f"light to carry ({p.weight_kg:g} kg)")

    joiner = "، " if ar else ", "
    if ar:
        # Arabic "for" attaches to the word: لأعمال; with the article it becomes لل (للألعاب).
        for_uses = "لل" + uses_text[2:] if uses_text.startswith("ال") else "ل" + uses_text
        text = f"مناسب {for_uses}" + (f": {joiner.join(strengths[:3])}." if strengths else ".")
    else:
        text = f"A good fit for {uses_text}" + (f": {joiner.join(strengths[:3])}." if strengths else ".")
    return text + limitation_note(rec, language, recommended)


def benefits_why(rec: Recommendation, use_cases: list[str], language: Language, recommended: Specs) -> str:
    """What the product's real strengths help with, for the customer's uses, then the honest note."""
    uses = use_cases or ["general"]
    parts = true_parts(rec.product, rec.recommended_specs_met, recommended, LIGHT_KG)
    sentences = benefit_sentences(uses, parts, language)
    if not sentences:
        return template_why(rec, use_cases, language, recommended)
    return " ".join(sentences) + limitation_note(rec, language, recommended)


def limitation_note(rec: Recommendation, language: Language, recommended: Specs) -> str:
    """The honest note about specs below the recommended level, written by code (" Note: ...")."""
    p, met, ar = rec.product, set(rec.recommended_specs_met), language == "ar"
    below = []
    if "ram_gb" not in met:
        below.append(f"الذاكرة {p.ram_gb} GB أقل من الموصى به ({recommended.ram_gb} GB)" if ar
                     else f"its {p.ram_gb} GB RAM is below the recommended {recommended.ram_gb} GB")
    if "storage_gb" not in met:
        below.append(f"مساحة التخزين {_storage(p.storage_gb)} أقل من الموصى به ({_storage(recommended.storage_gb)})"
                     if ar else f"its {_storage(p.storage_gb)} is below the recommended {_storage(recommended.storage_gb)}")
    if "cpu_tier" not in met:
        below.append("المعالج يكفي لكنه ليس الأسرع لهذا الاستخدام" if ar
                     else "the processor is enough, but not the fastest for this use")
    if "gpu_tier" not in met:
        below.append("كرت الشاشة يكفي لكنه ليس الأقوى لهذا الاستخدام" if ar
                     else "the graphics are enough, but not the strongest for this use")

    if not below:
        return ""
    return (" ملاحظة: " + "، و".join(below) + ".") if ar else (" Note: " + "; ".join(below) + ".")


# Asks the model for one "why" per product; returns {product number: text}. Injected in tests.
AskModel = Callable[[dict, Language, str, str], dict[int, str]]


def ask_model(request: dict, language: Language, model: str,
              version: str = "v2-strengths") -> dict[int, str]:
    single = version != "v1-list"
    if version == "v4-from-benefits":
        payload = {"customer_uses": request["customer_uses"],
                   "product_type": request["products"][0]["type"], "approved_reasons": request["reasons"]}
    elif version == "v3-named-facts":
        payload = {"customer_uses": request["customer_uses"],
                   "product_type": request["products"][0]["type"], "strengths": request["strengths"]}
    elif single:   # v2: one product, without the "below" facts the model must not talk about
        product = {k: v for k, v in request["products"][0].items() if k != "below_recommended"}
        payload = {"customer_uses": request["customer_uses"], "product": product}
    else:
        payload = request
    response = ollama.Client(timeout=TIMEOUT_SECONDS).chat(
        model=model,
        keep_alive=KEEP_ALIVE,
        messages=[
            {"role": "system", "content": PROMPTS[version].format(
                language="Arabic" if language == "ar" else "English")},
            {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
        ],
        format=(LLMWhy if single else LLMExplanation).model_json_schema(),
        # Arabic needs more tokens per word: 120 cut v2 Arabic answers off mid-JSON.
        options={"temperature": 0, "num_ctx": 4096,
                 "num_predict": 200 if single else 120 * len(request["products"])},
    )
    content = response.message.content or ""
    if single:
        return {request["products"][0]["product"]: LLMWhy.model_validate_json(content).why.strip()}
    return {r.product: r.why.strip() for r in LLMExplanation.model_validate_json(content).reasons}


def explain(result: RecommendationResult, use_cases: list[str], language: Language,
            all_makes: set[str], model: str = DEFAULT_MODEL, ask: AskModel = ask_model,
            llm_items: int = LLM_EXPLAINED_ITEMS, version: str = DEFAULT_EXPLAIN_VERSION
            ) -> ExplanationResult:
    if not result.items:
        return ExplanationResult([], 0.0)
    recommended = result.criteria.recommended
    if version == BENEFITS_VERSION:   # no model call: the best match gets the full explanation
        return ExplanationResult([
            Explained(rec, benefits_why(rec, use_cases, language, recommended), "benefits") if n == 1
            else Explained(rec, template_why(rec, use_cases, language, recommended), "template")
            for n, rec in enumerate(result.items, 1)], 0.0)
    specs_text = _recommended_specs(result)
    facts = [product_facts(n, rec, specs_text) for n, rec in enumerate(result.items, 1)]
    request = {"customer_uses": [USE_CASE_NAMES[u]["en"] for u in use_cases or ["general"]],
               "products": facts[:llm_items], "strengths": strengths(result.items[0], recommended)}
    from_benefits = version == "v4-from-benefits"
    if from_benefits:
        top = result.items[0]
        request["reasons"] = benefit_sentences(
            use_cases or ["general"],
            true_parts(top.product, top.recommended_specs_met, recommended, LIGHT_KG), language)
        if not request["reasons"]:   # no real strength: nothing for the model to say
            llm_items = 0

    start = time.perf_counter()
    reasons: dict[int, str] = {}
    error = None
    if llm_items > 0:
        try:
            reasons = ask(request, language, model, version)
        except Exception as exc:   # timeout, connection or invalid JSON: templates for all
            error = type(exc).__name__
    seconds = time.perf_counter() - start

    items = []
    for n, (rec, fact) in enumerate(zip(result.items, facts), 1):
        template = template_why(rec, use_cases, language, recommended)
        if n > llm_items:
            items.append(Explained(rec, template, "template"))
            continue
        why = reasons.get(n)
        problem = "missing" if why is None else validate(why, fact, language, rec.product.make, all_makes)
        if from_benefits and problem is not None and problem.startswith("numbers"):
            # "3D" stands in a reviewed sentence, not in the product facts.
            problem = validate(why, fact | {"reasons": request["reasons"]}, language, rec.product.make, all_makes)
        if problem is None and version in ("v3-named-facts", "v4-from-benefits"):
            problem = check_grounded(why, rec)
        if problem is None and from_benefits and promises(why):
            problem = f"promises what the catalog cannot support: {promises(why)}"
        if problem is None:
            # v2: the model wrote only strengths; code adds the limitation note word for word.
            note = limitation_note(rec, language, recommended) if version != "v1-list" else ""
            items.append(Explained(rec, why + note, "llm"))
        else:
            fallback = (benefits_why(rec, use_cases, language, recommended), "benefits") if from_benefits \
                else (template, "template")
            items.append(Explained(rec, *fallback, problem))
    return ExplanationResult(items, seconds, error)


def catalog_makes(conn) -> set[str]:
    return {row[0] for row in conn.execute("SELECT DISTINCT make FROM products").fetchall()}
