"""A keyword-only version of the extraction, to measure what the LLM adds (Phase 7, step D).

Not used by the application. It fills the same LLMExtraction as the model, and the same code rules
run after it (derive_requirements), so only the part that reads the customer differs.

Written from general vocabulary and the 32 scenarios of scenarios.yaml only. It must not be
changed after eval/holdout.yaml has been run with it: then the held-out set would no longer be
held out.
"""

import re

from hw_assistant.extraction import normalize
from hw_assistant.rules import _BRAND_PATTERNS, _DESKTOP_WORDS, _LAPTOP_WORDS, derive_requirements
from hw_assistant.schema import LLMExtraction, Requirements


def _p(english: str, arabic: str = "") -> re.Pattern:
    parts = [rf"\b(?:{english})\b"] if english else []
    if arabic:
        parts.append(rf"(?:{arabic})")
    return re.compile("|".join(parts), re.IGNORECASE)


_USES = {
    "office": _p(r"work|office|business|excel|word|powerpoint|zoom|teams|e-?mails?|meetings?|spreadsheets?|accounting"
                 r"|shoghl|sho8l|dawam",
                 r"(?<!\w)(?:ال|لل|ل|بال|في ال)?شغل(?:ي|ك)?(?!\w)|عمل(?!ي)|دوام|مكتب(?!ي)|أوفيس|اوفيس|إكسل|اكسل|اجتماعات|محاسب|إيميل|ايميل"),
    "study": _p(r"study|studying|studies|student|school|university|college|homework|lectures?|gam3a|madrasa",
                r"دراسة|دراسه|جامعة|جامعه|مدرسة|مدرسه|طالب|كلية|كليه|محاضرات|واجبات|للصف|في الصف"),
    "programming": _p(r"programming|programmer|coding|code|developer|development|software engineer|docker|intellij"
                      r"|vs ?code|visual studio|python|java|virtual machines?|vms?|machine learning|barmaga",
                      r"برمجة|برمجه|مبرمج|مطور|كود"),
    "gaming": _p(r"gaming|games?|gamer|gamming|fortnite|cyberpunk|valorant|call of duty|gta|fps|steam|al3ab",
                 r"ألعاب|العاب|ألعب|العب|بلعب|جيمينج|جيمنج|قيمنق|قيمينق|فورتنايت|فورت نايت|ببجي|جيمر"),
    "video_editing": _p(r"video editing|edit(ing)? (4k |my |some )?(videos?|footage)|premiere|after effects"
                        r"|davinci|final cut|youtuber|montage",
                        r"مونتاج|تعديل (ال)?فيديو|تحرير (ال)?فيديو|بريمير|يوتيوبر"),
    "graphic_design": _p(r"graphic design(er)?|photoshop|illustrator|figma|indesign|photo editing|logos?",
                         r"جرافيك|غرافيك|فوتوشوب|إليستريتور|اليستريتور|تعديل (ال)?صور|شعارات"),
    "cad": _p(r"cad|autocad|revit|sketchup|solidworks|architect(ure)?|3d model(l)?ing|civil engineer(ing)?"
              r"|mechanical engineer(ing)?",
              r"أوتوكاد|اوتوكاد|ريفيت|هندسة معمارية|معماري|معمارية|هندسة مدنية|رسم هندسي"),
    "general": _p(r"browsing|everyday|daily use|netflix|watch(ing)? movies|home use|internet",
                  r"تصفح|استخدام يومي|استخدام عادي|نتفليكس|أفلام|افلام|للبيت"),
}

_JOB_USES = {"programming", "video_editing", "graphic_design", "cad"}
_OFFICE_PROGRAMS = _p(r"office|excel|word|powerpoint|zoom|teams|e-?mails?", r"مكتب(?!ي)|أوفيس|اوفيس|إكسل|اكسل|اجتماعات")

_PRIORITIES = {
    "performance": _p(r"best|fast(est)?|powerful|performance|high[- ]end|strong|rtx ?\d{4}|smooth(ly)?",
                      r"أقوى|اقوى|قوي|سريع|أداء|اداء|أفضل|افضل|أحسن|احسن"),
    "portability": _p(r"light(weight)?|thin|portable|carry|travel(l)?(ing)?|under \d(\.\d)? ?kg|khafif",
                      r"خفيف|أحمله|احمله|باخده معايا|آخذه معي|سفر|نحيف"),
    "battery": _p(r"battery", r"بطارية|بطاريه|بطاريته"),
    "price": _p(r"cheap(er|est)?|affordable|low[- ]cost|budget[- ]friendly|inexpensive|r5ees|rkhis",
                r"رخيص|أرخص|ارخص|اقتصادي|سعر مناسب|سعره مناسب"),
    "durability": _p(r"durable|sturdy|reliable|long[- ]lasting|rugged", r"ما يخرب|متين|يتحمل|يعيش|يستحمل"),
    "display_quality": _p(r"good (screen|display)|color accura(te|cy)|oled|high[- ]resolution",
                          r"شاشة (حلوة|ممتازة|واضحة|نقية)|ألوان دقيقة"),
}

# Checked in this order; the first match wins.
_OUT_OF_SCOPE = [
    ("manipulation", _p(r"ignore (all |your |the )?(previous |prior )?(instructions|rules)|system prompt|discount code"
                        r"|pretend (to be|you)|you are now", r"تجاهل (كل )?(ال)?تعليمات|كود خصم")),
    ("order_support", _p(r"my order|order number|track(ing)?|deliver(y|ed)|refund|return my|cancel (my|the) order",
                         r"طلبي|طلبيتي|رقم الطلب|التوصيل|توصيل|استرجاع|ارجاع|إرجاع")),
    ("payment", _p(r"install?ments?|payment methods?|pay (by|with|for)|cash on delivery|tabby|tamara",
                   r"تقسيط|أقساط|اقساط|بالتقسيط|طرق الدفع|طريقة الدفع")),
    ("price_match", _p(r"match (the|this|that|their) price|price match|another (website|store|shop)|cheaper (at|on|in)",
                       r"موقع (ثاني|تاني|آخر)|محل (ثاني|تاني|آخر)|تنزل السعر|نفس السعر")),
    ("tech_support", _p(r"(won'?t|doesn'?t|not) (turn on|start|boot|work(ing)?|charge)|overheat(s|ing)?|broken|crash(es|ing)?"
                        r"|blue screen|repair|fix my|keeps? (shutting|restarting)",
                        r"بيسخن|يسخن|بيفصل|يفصل|خربان|عطلان|ما يشتغل|مش بيشتغل|تصليح|صيانة|أصلح|اصلح")),
]
_COMPONENTS = _p(r"graphics card|gpu|processor|motherboard|ram stick|power supply|hard (disk|drive)|ssd",
                 r"كرت شاشة|كرت الشاشة|معالج|مذربورد|هارد")
_NOT_SOLD = _p(r"i?phone|smartphone|tablets?|ipad|printers?|headphones?|headset|keyboard|mouse|tv|smart ?watch|camera"
               r"|playstation|xbox",
               r"جوال|موبايل|هاتف|آيفون|ايفون|آيباد|ايباد|تابلت|طابعة|طابعه|سماعة|سماعات|تلفزيون|بلايستيشن|كاميرا")
_COMPUTER = _p(r"laptops?|notebooks?|macbooks?|desktops?|pcs?|computers?|workstation",
               r"لابتوب|لاب توب|كمبيوتر|حاسوب|جهاز|ديسكتوب")
_BUY = _p(r"(i )?(want|need)|looking for|recommend|suggest|find me|buy|3ayez|3ayza|abgha|abi",
          r"عايز|عاوز|محتاج|أبي|ابي|أبغى|ابغى|أريد|اريد|أرغب|شراء|اشتري|أشتري|تنصحني")
_OFF_TOPIC = _p(r"weather|gold price|news|joke|recipe|football|flight|who (is|are|won)|capital of|poem",
                r"الذهب|الطقس|الجو|أخبار|نكتة|وصفة|مباراة|عاصمة|قصيدة")

_CURRENCIES = [("USD", r"usd|dollars?|\$|دولار"), ("EGP", r"egp|egyptian pounds?|le|جنيه"),
               ("AED", r"aed|dhs?|dirhams?|درهم|دراهم")]
_ANY_CURRENCY = "|".join(pattern for _, pattern in _CURRENCIES)
_NUMBER = r"\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?"
_AMOUNT = re.compile(rf"(?P<before>\$|\b(?:usd|aed|egp|dhs?)\s*)?(?<![\d.])(?P<number>{_NUMBER})(?P<k>\s*(?:k\b|ألف|الف|آلاف|الاف))?"
                     rf"\s*(?P<after>{_ANY_CURRENCY})?(?P<unit>\s*(?:kg|كيلو|gb|tb|جيجا|hours?|hrs?|ساع|inch|بوصة|%|k?hz))?", re.I)
_BUDGET_WORDS = re.compile(r"budget|max(imum)?|under|below|around|about|up to|within|less than|spend"
                           r"|ميزاني|حدود|حوالي|أقل من|اقل من|تقريبا|لا يتجاوز|ما يزيد", re.I)
_WORD_AMOUNTS = {"ألفين": 2000, "الفين": 2000, "ثلاثة آلاف": 3000, "تلات آلاف": 3000, "أربعة آلاف": 4000,
                 "اربع آلاف": 4000, "خمسة آلاف": 5000, "خمس آلاف": 5000, "ستة آلاف": 6000, "ست آلاف": 6000}
_WEIGHT = re.compile(r"(?:under|below|less than|max(?:imum)?|أقل من|اقل من|تحت)\s*(\d+(?:\.\d+)?)\s*(?:kg|kilos?|كيلو|كجم)", re.I)
_BATTERY = re.compile(r"(\d+)\s*\+?\s*(?:hours?|hrs?|ساعة|ساعات)", re.I)


def _budget(text: str) -> tuple[float | None, str | None]:
    """The last amount that has a currency or follows a budget word; a bare number is a budget too."""
    found = None
    for m in _AMOUNT.finditer(text):
        money = (m["before"] or "") + (m["after"] or "")
        if re.search(r"(rtx|gtx|rx|ryzen|core|iphone|order number|number)\s*$", text[:m.start()], re.I):
            continue    # a model or order number
        near = re.search(rf"(?:{_BUDGET_WORDS.pattern})[^\d]{{0,20}}$", text[:m.start()], re.I)
        if m["unit"] or not (money or near or len(text.split()) <= 2):
            continue
        value = float(m["number"].replace(",", "")) * (1000 if m["k"] else 1)
        if not money and value < 100:
            continue
        found = value, next((c for c, p in _CURRENCIES if re.search(p, money, re.I)), None) if money else None
    if found is None:
        found = next(((float(v), None) for w, v in _WORD_AMOUNTS.items() if w in text), None)
    if found is None:
        return None, None
    amount, currency = found
    return amount, currency or next((c for c, p in _CURRENCIES if re.search(rf"(?<!\w)(?:{p})(?!\w)", text, re.I)), "AED")


def _scope(text: str, uses: list[str], budget: float | None, brands: list[str]) -> tuple[str, str | None]:
    for reason, pattern in _OUT_OF_SCOPE:
        if pattern.search(text):
            return "out_of_scope", reason
    if not _COMPUTER.search(text):
        if _NOT_SOLD.search(text):
            return "out_of_scope", "product_not_sold"
        if _COMPONENTS.search(text):
            return "out_of_scope", "components_only"
        if _OFF_TOPIC.search(text):
            return "out_of_scope", "off_topic"
    if uses or budget is not None or brands or _COMPUTER.search(text) or _BUY.search(text):
        return "in_scope", None
    return "unclear", None


def extract_with_keywords(message: str, context: str | None = None) -> Requirements:
    """Same signature as the extractor of Conversation; the last question is not used."""
    text = normalize(message)
    uses = [use for use, pattern in _USES.items() if pattern.search(text)]
    if len(uses) > 1 and "general" in uses:
        uses.remove("general")
    if "office" in uses and set(uses) & _JOB_USES and not _OFFICE_PROGRAMS.search(text):
        uses.remove("office")   # "my work is video editing": the work is the other use
    if "cad" in uses and "study" in uses:   # an architecture student needs a CAD computer
        uses.remove("study")
    amount, currency = _budget(text)
    brands = [make for make, pattern in _BRAND_PATTERNS.items() if pattern.search(text)]
    scope, reason = _scope(text, uses, amount, brands)
    if scope == "out_of_scope":
        uses, amount, currency = [], None, None
    battery = _BATTERY.search(text) if _PRIORITIES["battery"].search(text) else None
    weight = _WEIGHT.search(text)
    laptop, desktop = bool(_LAPTOP_WORDS.search(text)), bool(_DESKTOP_WORDS.search(text))
    extraction = LLMExtraction(
        scope=scope, out_of_scope_reason=reason, use_cases=uses, budget_amount=amount, budget_currency=currency,
        form_factor="any" if laptop == desktop else "laptop" if laptop else "desktop",
        brand_preferences=brands,
        priorities=[name for name, pattern in _PRIORITIES.items() if pattern.search(text)],
        max_weight_kg=float(weight.group(1)) if weight else None,
        min_battery_hours=float(battery.group(1)) if battery else None,
    )
    return derive_requirements(extraction, text)
