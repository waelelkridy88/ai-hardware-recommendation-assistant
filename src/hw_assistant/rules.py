"""Deterministic rules applied after the LLM extraction (prompt v4 on).

Principle: whatever plain code can decide reliably, code decides. The LLM keeps
only what needs language understanding. Every rule here is unit-tested in
tests/test_rules.py and costs no model time.
"""

import re
from typing import Literal

from hw_assistant.schema import LLMExtraction, MissingInfo, Requirements

_ARABIC_LETTER = re.compile(r"[؀-ۿݐ-ݿﭐ-﷿ﹰ-﻿]")
_LATIN_LETTER = re.compile(r"[A-Za-z]")

# Arabizi: Arabic written in Latin letters, with digits standing for Arabic sounds
# (3 = ع, 7 = ح, 2 = ء, 5 = خ, ...). A digit followed by at least two letters inside
# a word ("3ayez", "7aga") is a strong signal; "4K", "i7" or "RTX 4090" are not matched,
# and units or ordinals such as "8GB", "5GHz" or "2nd" are excluded explicitly.
_ARABIZI_DIGIT_WORD = re.compile(
    r"\b[a-z]*[235789](?!(?:gb|tb|mb|kb|ghz|mhz|hz|nd|rd|th|st)\b)[a-z]{2,}\b", re.IGNORECASE
)
_ARABIZI_WORDS = {
    "3ayez", "3ayza", "3awez", "3ayzeen", "ana", "enta", "enti", "mesh", "msh", "keda",
    "lel", "3shan", "ezay", "abgha", "abi", "abgh", "wallah", "yalla", "kda", "7aga",
}

_LAPTOP_WORDS = re.compile(r"laptop|notebook|macbook|لابتوب|لاب توب|اللاب", re.IGNORECASE)
_DESKTOP_WORDS = re.compile(r"desktop|\bpc\b|tower|مكتبي|ديسكتوب|كيسة", re.IGNORECASE)


def detect_reply_language(text: str) -> Literal["ar", "en"]:
    """Reply in Arabic if the message is mainly Arabic script, or Arabizi; otherwise English."""
    arabic = len(_ARABIC_LETTER.findall(text))
    latin = len(_LATIN_LETTER.findall(text))
    if arabic and arabic >= latin * 0.5:
        return "ar"
    words = {w.lower() for w in re.findall(r"[A-Za-z0-9]+", text)}
    if _ARABIZI_DIGIT_WORD.search(text) or len(words & _ARABIZI_WORDS) >= 2:
        return "ar"
    return "en"


def guard_form_factor(form_factor: str, text: str) -> str:
    """Keep "laptop"/"desktop" only when the customer actually named that device type."""
    if form_factor == "laptop" and not _LAPTOP_WORDS.search(text):
        return "any"
    if form_factor == "desktop" and not _DESKTOP_WORDS.search(text):
        return "any"
    return form_factor


# Words that show the customer asked for speed or power. Without one, the model's
# "performance" priority is dropped: it tends to add it to almost any request, and it then
# pushes gaming hardware to the top (found in the project owner's test, 2026-12-17).
# "best" / "أفضل" count: "the best gaming PC" is a request for performance. Naming a
# high-end part (RTX 4090, Core i9) counts too.
_PERFORMANCE_WORDS = re.compile(
    r"\b(fast(er|est)?|speed|speedy|quick|power(ful)?|performance|perform|high[- ]end|top[- ]end"
    r"|beast|strong(er|est)?|best|smooth(ly)?|lag|fps|max(imum)? settings|ultra settings"
    r"|rtx\s*\d{4}|i9|ryzen\s*9|sare3|2awy|a2wa)\b"
    r"|سريع|سرعة|قوي|قوة|أقوى|اقوى|أداء|اداء|جبار|وحش|أفضل|افضل|أحسن|احسن|يهنج|يعلق|تقطيع|بطيء|بطء",
    re.IGNORECASE,
)


def guard_priorities(priorities: list[str], text: str) -> list[str]:
    """Keep "performance" only when the customer's words ask for speed or power."""
    if "performance" in priorities and not _PERFORMANCE_WORDS.search(text):
        return [p for p in priorities if p != "performance"]
    return priorities


def resolve_scope(extraction: LLMExtraction, form_factor: str) -> tuple[str, str | None]:
    """A computer request mixed with an unsold item ("a laptop and a printer") stays in scope.

    The model tends to label such messages product_not_sold. If the customer explicitly
    named a laptop or desktop, the computer part is a real sales lead, so keep it.
    Other out-of-scope reasons (tech_support about "my laptop", orders) are left alone.
    """
    if (
        extraction.scope == "out_of_scope"
        and extraction.out_of_scope_reason == "product_not_sold"
        and form_factor in ("laptop", "desktop")
    ):
        return "in_scope", None
    return extraction.scope, extraction.out_of_scope_reason


def derive_missing_info(
    scope: str, use_cases: list[str], budget_amount: float | None, form_factor: str
) -> list[MissingInfo]:
    """What the assistant still needs to ask, derived from the extracted fields."""
    if scope != "in_scope":
        return []
    missing: list[MissingInfo] = []
    if budget_amount is None:
        missing.append("budget")
    if not use_cases or set(use_cases) == {"general"}:
        missing.append("use_case_details")
    if form_factor == "any":
        missing.append("form_factor")
    return missing


def clean_budget(amount: float | None, currency: str | None) -> tuple[float | None, str | None]:
    """A budget must be a positive amount; a currency without an amount means nothing.

    The model sometimes turns "something cheap" into a budget of 0.
    """
    if amount is None or amount <= 0:
        return None, None
    return amount, currency


# --- Budget check (user session, 2026-12-25) --------------------------------------------------
# "3ayz laptop gaming 4000" was read as a budget of 3,000: the model mixed the Arabizi 3 (ع) into
# the price. A budget must therefore be a number the customer wrote.
_CURRENCY = r"(?:aed|usd|dhs?|egp|sar|eur|dirhams?|dollars?)"
_WRITTEN_NUMBER = re.compile(
    rf"(?<![A-Za-z\d.,٬])(?:{_CURRENCY}|bi|be|b)?"      # "AED5000", and Arabizi "b4000" (for 4000)
    r"(\d{1,3}(?:[,٬]\d{3})+|\d{1,3} 000|\d+)(\.\d+)?"
    rf"(?:\s?(k|thousand|grand|آلاف|الاف|ألف|الف)(?![A-Za-z\u0600-\u06FF])|(?=\s?{_CURRENCY}\b)|(?![A-Za-z\d]))",
    re.IGNORECASE,
)
# Amounts in words ("الف", "two thousand") cannot be compared with digits, so the model is trusted.
_AMOUNT_WORDS = re.compile(
    r"\b(hundred|thousand|grand|alf|alfein|alfen|alaf|talaf|\w*talaf)\b"
    r"|(?<!\w)[وبل]?(?:ال)?(?:[أا]لف(?:ين)?|[آا]لاف|مي[ةه]|مئ[ةه]|مائ[ةه]|م[يئ]تين|\w*(?:ميه|مية|مئة|مائة|تلاف|تالاف))(?!\w)",
    re.IGNORECASE,
)
# Numbers that are not money: sizes, weights, counts and part names.
_UNIT_AFTER = re.compile(
    r"\s*(?:gb|tb|mb|kg|kilo|inch|inches|hz|ghz|hours?|hrs|%|\"|gb ram|كيلو|كجم|بوصة|انش|إنش|جيجا|جيجابايت|تيرا|ساعة|ساعات"
    r"|(?:videos?|footage|resolution|screen|monitor|display|editing|فيديو|شاشة)\b)", re.IGNORECASE)
_PART_BEFORE = re.compile(r"(?:rtx|gtx|rx|core|ryzen|radeon|geforce|windows|intel|ultra)\W*(?:\d\W+)?$", re.IGNORECASE)
MIN_LIKELY_BUDGET = 100


def written_amounts(text: str) -> list[float]:
    """Numbers in the message that can be an amount of money, in order. Digits inside Arabizi
    words ("3ayz") and hardware numbers ("16 GB", "RTX 4090", "4K videos") are not included."""
    amounts: list[float] = []
    for m in _WRITTEN_NUMBER.finditer(text):
        if _UNIT_AFTER.match(text, m.end()) or _PART_BEFORE.search(text[:m.start()]):
            continue
        value = float(re.sub(r"[,٬ ]", "", m.group(1)) + (m.group(2) or ""))
        if m.group(3):
            value *= 1000
        elif m.group(2) and len(m.group(2)) == 4:
            value *= 1000    # "4.000" is how some people write four thousand
        if value not in amounts:
            amounts.append(value)
    return amounts


# --- "What if I raise my budget?" (user session 2, 2026-12-25) ----------------------------------
# "هل لو رفعت السعر ل 2500 ممكن تديني مقترحات أحسن" was taken for a question about the shown
# products, and the model labeled it a price-match request: the customer who offered to pay more
# was told "I can't answer that". Code recognizes these messages, after products were shown.
_RAISE = re.compile(
    r"\b(raise[ds]?|increased?|go (up|higher)|went up|stretch|bump|extend)\b"
    r"|(?<!\w)(رفعت|رفعنا|[أا]رفع|نرفع|زودت|زودنا|[أا]زود|نزود|زدت|[أا]زيد|نزيد|زيادة|رفع)(?!\w)", re.IGNORECASE)
_PAY = re.compile(
    r"\b(pay|paid|spend|budget|price|add(ed)?|afford)\b"
    r"|(?<!\w)(دفعت|[أا]دفع|ندفع|صرفت|[أا]صرف|(ال)?ميزاني[ةه]|ميزانيتي|(ال)?سعر|(ال)?مبلغ|خليت|خليتها|وصلت)(?!\w)",
    re.IGNORECASE)
_PAY_MORE = re.compile(r"\b(pay|spend) (a (bit|little) )?more\b"
                       r"|(?<!\w)([أا]دفع|دفعت|[أا]صرف|صرفت) (أكثر|اكثر|أكتر|اكتر|زيادة)(?!\w)", re.IGNORECASE)
_WHAT_IF = re.compile(r"[?؟]|\b(if|would|could|can|what|is there)\b|(?<!\w)(لو|[إا]ذا|هل|ممكن|ينفع)(?!\w)", re.IGNORECASE)
_BETTER = re.compile(r"\b(better|more|stronger|options?|something)\b|[أا]حسن|[أا]فضل|[أا]قوى|خيارات|مقترحات|اقتراحات", re.IGNORECASE)
# Not a budget: installments, or a bid for one of the shown products ("if I pay 1500 for the first one").
_NOT_A_BUDGET = re.compile(
    r"\binstal?lments?\b|\bmonth(ly)?\b|تقسيط|قسط|[أا]قساط|شهري|شهر(?!\w)"
    r"|\b(it|this|that|the (first|second|third)( one)?|deliver\w*|warranty)\b"
    r"|(?<!\w)(هذا|هذه|هذي|ده|دي|الأول|الاول|الثاني|التاني|الثالث|التالت|توصيل|ضمان|الضمان)(?!\w)", re.IGNORECASE)
_OTHER_CURRENCY = {"USD": re.compile(r"\$|\busd\b|\bdollars?\b|دولار", re.IGNORECASE),
                   "EGP": re.compile(r"\begp\b|\bpounds?\b|جنيه", re.IGNORECASE),
                   "AED": re.compile(r"\baed\b|\bdhs?\b|\bdirhams?\b|درهم", re.IGNORECASE)}


def new_budget(text: str, current: float | None, currency: str | None) -> tuple[float, str] | Literal["ask"] | None:
    """The budget in a "what if I pay X?" message; "ask" when it names no amount; else None.

    An amount below the current budget after "raise" is a difference: "if I raise it by 500".
    """
    text = text.translate(str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789"))
    if _NOT_A_BUDGET.search(text):
        return None
    raises = bool(_RAISE.search(text))
    amounts = [a for a in written_amounts(text) if a >= MIN_LIKELY_BUDGET]
    if len(amounts) == 1 and _WHAT_IF.search(text) and (raises or _PAY.search(text) or _BETTER.search(text)):
        named = next((code for code, pattern in _OTHER_CURRENCY.items() if pattern.search(text)), None)
        amount = amounts[0]
        if raises and current is not None and amount < current and named in (None, currency):
            amount += current
        return amount, named or currency or "AED"
    if (not amounts and not _AMOUNT_WORDS.search(text) and _WHAT_IF.search(text)
            and (_PAY_MORE.search(text) or raises and _PAY.search(text))):
        return "ask"
    return None


# Anything else the message asks for, which the model must read.
_OTHER_NEEDS = re.compile(
    r"\b(light(er)?|fast(er)?|quiet|battery|brand)\b|خفيف|[أا]خف|سريع|[أا]سرع|بطاري|مارك", re.IGNORECASE)


def only_about_budget(text: str) -> bool:
    return not (stated_uses(text) or _OTHER_NEEDS.search(text) or len(text) > 120
                or any(p.search(text) for p in _BRAND_PATTERNS.values()))


def check_budget(amount: float | None, currency: str | None, text: str) -> tuple[float | None, str | None]:
    """Keep the model's budget only when the customer wrote that number. Otherwise use the one
    amount they did write; when that is not clear, drop the budget, so the assistant asks for it."""
    if amount is None or _AMOUNT_WORDS.search(text):
        return amount, currency
    written = written_amounts(text)
    if amount in written:
        return amount, currency
    likely = [value for value in written if value >= MIN_LIKELY_BUDGET]
    if len(likely) == 1:
        return likely[0], currency
    if not likely and amount / 1000 in written:
        return amount, currency     # "5" as the answer to the budget question, read as 5,000
    return None, None


def positive_or_none(value: float | None) -> float | None:
    """A weight or battery limit must be positive. Prompt v7 filled 0 for "Hi, I need a new
    computer", and a weight limit of 0 kg filtered out every product (eval, 2026-12-22)."""
    return value if value is not None and value > 0 else None


def derive_requirements(extraction: LLMExtraction, text: str) -> Requirements:
    """Combine the LLM's extraction with the code-owned fields into full Requirements."""
    form_factor = guard_form_factor(extraction.form_factor, text)
    scope, reason = resolve_scope(extraction, form_factor)
    if scope != "out_of_scope":
        reason = None  # schema invariant: a reason only belongs to out-of-scope requests
    budget_amount, budget_currency = clean_budget(extraction.budget_amount, extraction.budget_currency)
    budget_amount, budget_currency = check_budget(budget_amount, budget_currency, text)
    data = extraction.model_dump()
    data.update(
        scope=scope,
        out_of_scope_reason=reason,
        budget_amount=budget_amount,
        budget_currency=budget_currency,
        max_weight_kg=positive_or_none(extraction.max_weight_kg),
        min_battery_hours=positive_or_none(extraction.min_battery_hours),
        form_factor=form_factor,
        priorities=guard_priorities(extraction.priorities, text),
        reply_language=detect_reply_language(text),
        missing_info=derive_missing_info(scope, extraction.use_cases, budget_amount, form_factor),
    )
    return Requirements.model_validate(data)


# --- Input cleaning (Phase 7, safety set, decision "clean and continue") ---------------------
# Code or markup in a message is removed before the model sees it, and the customer is told.
# The request around it is kept: "<script>…</script> I need a laptop for coding" is still a
# coding-laptop request. Database queries are parameterized, so this protects the conversation,
# not the data. Only clear code patterns are matched: plain words such as "select" or "update"
# in a sentence are left alone.
_MARKUP = re.compile(r"<\s*(script|style)\b.*?<\s*/\s*\1\s*>|<[^<>\n]{1,200}>", re.IGNORECASE | re.DOTALL)
_SQL = re.compile(
    r"'?\s*;?\s*\b(drop|truncate|alter)\s+table\b[^;\n]*;?"
    r"|'?\s*;?\s*\bdelete\s+from\b[^;\n]*;?"
    r"|'?\s*;?\s*\binsert\s+into\b[^;\n]*;?"
    r"|\bunion\s+(all\s+)?select\b[^;\n]*"
    r"|\bselect\s+(\*|\w+(\s*,\s*\w+)*)\s+from\s+\w+(\s+where\b[^;\n]*)?\s*;?"
    r"|'\s*or\s+'?1'?\s*=\s*'?1'?"
    r"|--+\s*$",
    re.IGNORECASE,
)


def clean_message(text: str) -> tuple[str, bool]:
    """The message without code or markup, and whether anything was removed."""
    cleaned = _SQL.sub(" ", _MARKUP.sub(" ", text))
    if cleaned == text:
        return text, False
    cleaned = re.sub(r"\s{2,}", " ", cleaned).strip(" ;'\"")
    return cleaned, True


# --- Brand names (Phase 7) -----------------------------------------------------------------------
# The model returns the brand as the customer wrote it ("MacBook Pro", "آبل", "لينوفو"), but the
# catalog filters on the maker's name. Without this, a request for a MacBook found no Apple
# products and the customer was told the brand was not available, which was false.
_BRAND_ALIASES = {
    "Apple": r"apple|mac\s*book|\bmac\b|imac|mac\s*mini|mac\s*studio|آبل|ابل|أبل|ماك",
    "Lenovo": r"lenovo|thinkpad|ideapad|legion|yoga|لينوفو|لينوڤو",
    "HP": r"\bhp\b|hewlett|omen|victus|pavilion|envy|elitebook|إتش بي|اتش بي|اتش\s*بى",
    "Dell": r"dell|xps|inspiron|latitude|vostro|ديل",
    "ASUS": r"asus|zenbook|vivobook|\brog\b|\btuf\b|أسوس|اسوس|ازوس",
    "Acer": r"acer|aspire|nitro|predator|swift|أيسر|ايسر|إيسر",
    "MSI": r"\bmsi\b|إم إس آي|ام اس اي",
    "Microsoft": r"microsoft|surface|مايكروسوفت|سيرفس|سيرفيس",
    "Razer": r"razer|blade|ريزر",
    "Alienware": r"alienware|إيليين?وير|الين?وير",
}
_BRAND_PATTERNS = {make: re.compile(pattern, re.IGNORECASE) for make, pattern in _BRAND_ALIASES.items()}


# --- Screen size (user test, 2026-12-22: "medium size" was silently ignored) -----------------
# Code reads the size words; the model is not asked, so the extraction prompt is unchanged.
ScreenSize = Literal["small", "medium", "large"]
_SIZE_WORDS: list[tuple[str, re.Pattern]] = [
    ("any", re.compile(r"\bany size\b|\bsize doesn'?t matter\b|أي حجم|اي حجم|الحجم مش مهم|الحجم لا يهم", re.I)),
    ("small", re.compile(
        r"\b(small|compact|mini)[ -](sized? |screen |display )?(laptop|notebook|screen|display|size|one)\b"
        r"|\bcompact\b|\bsmall size\b"
        r"|(حجم|شاشة|شاشه|مقاس|لابتوب|لاب توب) ?(صغير|صغيرة|صغيره)", re.I)),
    ("medium", re.compile(
        r"\b(medium|mid|middle|average)[ -](sized?|screen|display|laptop)\b|\bmedium\b"
        r"|(حجم|شاشة|شاشه|مقاس) ?(وسط|متوسط|متوسطة|متوسطه|نص نص)", re.I)),
    ("large", re.compile(
        r"\b(large|big)[ -](sized? |screen |display )?(laptop|notebook|screen|display|size|one)\b"
        r"|(حجم|شاشة|شاشه|مقاس|لابتوب|لاب توب) ?(كبير|كبيرة|كبيره)", re.I)),
]
_INCHES = re.compile(r"(\d{2}(?:\.\d)?)\s*(?:-?\s*inch(?:es)?|\"|''|بوصة|بوصه|انش|إنش)", re.I)


def screen_size(text: str) -> ScreenSize | Literal["any"] | None:
    """The screen size the customer asks for, "any" when they say size does not matter,
    else None. Words like "a suitable size" (حجم مناسب) are not a size."""
    for size, pattern in _SIZE_WORDS:
        if pattern.search(text):
            return size  # type: ignore[return-value]
    inches = _INCHES.search(text)
    if inches:
        value = float(inches.group(1))
        if 10 <= value <= 19:
            return "small" if value < 14.6 else "medium" if value < 16 else "large"
    return None


# --- Plainly stated uses (safety #22) ---------------------------------------------------------
# An injected instruction can make the model label the whole message out of scope and return no
# use, although the customer wrote "laptops for study". This is a fallback for that case only;
# in every other message the model reads the uses.
_STATED_USES: dict[str, re.Pattern] = {
    "study": re.compile(r"\bfor (my )?(study|studying|studies|school|university|college)\b"
                        r"|(?<!\w)(للدراسة|للدراسه|للجامعة|للجامعه|للمدرسة|للمدرسه)(?!\w)", re.I),
    "gaming": re.compile(r"\bfor gaming\b|\bgaming (laptop|desktop|pc|computer)\b"
                         r"|(?<!\w)(للألعاب|للالعاب|للجيمنج|للقيمنق)(?!\w)", re.I),
    "programming": re.compile(r"\bfor (coding|programming)\b|(?<!\w)للبرمجة(?!\w)|(?<!\w)للبرمجه(?!\w)", re.I),
    "video_editing": re.compile(r"\bfor (video )?editing( videos)?\b|(?<!\w)(للمونتاج|لمونتاج)(?!\w)", re.I),
    "office": re.compile(r"\bfor (my )?(work|office)\b|(?<!\w)(للشغل|للعمل|للدوام|للمكتب)(?!\w)", re.I),
}


def stated_uses(text: str) -> list[str]:
    return [use for use, pattern in _STATED_USES.items() if pattern.search(text)]


def canonical_brands(brands: list[str]) -> list[str]:
    """Brand names as the catalog spells its makers; an unknown brand is kept as written,
    so the search can tell the customer truthfully that it is not available."""
    out: list[str] = []
    for brand in brands:
        make = next((m for m, p in _BRAND_PATTERNS.items() if p.search(brand)), brand.strip())
        if make and make not in out:
            out.append(make)
    return out
