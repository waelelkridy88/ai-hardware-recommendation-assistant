"""Conversation state and clarification (Phase 5, step A).

Implements the Clarification Rule in docs/phase-0-discovery/problem-brief.md, section 3.
Deterministic: the LLM only reads each customer message (extraction); code decides what to
remember, what to ask and when to recommend. Decisions agreed on 2026-12-17:

1. Extract only the latest message, with the assistant's last question as context, and merge
   it into the state here. A new value replaces an old one; a missing value never erases it.
2. A message that names use cases replaces the earlier ones, unless it says it adds to them
   ("also", "too", "كمان", "برضو", ...). Changed on 2026-12-17 after the project owner's own
   test session: customers type new, complete requests far more often than additions, and
   accumulating them raised the minimum specs (a student was shown gaming laptops).
   "Start over" (or a similar phrase) clears everything.
3. Questions are fixed templates in the customer's language, chosen by code.

An item is asked at most once. If the next answer does not provide it, it counts as
"asked, no preference" and the assistant recommends with a stated assumption instead.
Blocking items come first, so three missing items take two rounds at most.
"""

import re
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from typing import Literal

from hw_assistant.extraction import DEFAULT_MODEL, extract
from hw_assistant.questions import asks_for_reasons, is_product_question
from hw_assistant.ranking import Family, RecommendationResult, family
from hw_assistant.rules import (
    canonical_brands, clean_message, detect_reply_language, new_budget, only_about_budget, screen_size, stated_uses,
)
from hw_assistant.schema import Requirements

Language = Literal["ar", "en"]
Item = Literal["use_case_details", "budget", "form_factor"]
Action = Literal["ask", "recommend", "no_change", "out_of_scope", "answer"]

# Blocking items first (use case, budget), then the non-blocking device type.
ASK_ORDER: tuple[Item, ...] = ("use_case_details", "budget", "form_factor")
MAX_ITEMS_PER_MESSAGE = 2
MAX_ROUNDS = 2

QUESTIONS: dict[Item, dict[Language, str]] = {
    "use_case_details": {
        "en": "What will you mainly use the computer for? For example studying, office work, "
              "programming, gaming or video editing.",
        "ar": "لأي استخدام ستحتاج الجهاز بشكل أساسي؟ مثلاً الدراسة، أعمال المكتب، البرمجة، "
              "الألعاب أو مونتاج الفيديو.",
    },
    "budget": {
        "en": "What is your budget? In AED, or tell me the currency.",
        "ar": "كم ميزانيتك؟ بالدرهم، أو اذكر العملة.",
    },
    "form_factor": {
        "en": "Do you prefer a laptop or a desktop? If you have no preference, I'll show both.",
        "ar": "هل تفضّل لابتوب أو كمبيوتر مكتبي؟ إذا لا يهمك، سأعرض لك الاثنين.",
    },
}

# Shown with the recommendations when an item was asked but not answered.
ASSUMPTIONS: dict[Item, dict[Language, str]] = {
    "use_case_details": {
        "en": "You didn't mention a specific use, so these suit everyday use.",
        "ar": "لم تذكر استخداماً محدداً، لذلك هذه الأجهزة مناسبة للاستخدام اليومي.",
    },
    "budget": {
        "en": "You didn't give a budget, so I haven't set a price limit.",
        "ar": "لم تحدد ميزانية، لذلك لم أضع حداً للسعر.",
    },
    "form_factor": {
        "en": "You have no preference between laptop and desktop, so I'm showing both.",
        "ar": "لا تفضيل لديك بين اللابتوب والكمبيوتر المكتبي، لذلك أعرض لك الاثنين.",
    },
}

# "For my work" with no job or work software named: extraction reads it as office work
# (decision 2026-12-22). Code states that assumption once, so a developer or a designer can
# correct it, instead of quietly getting office laptops.
_WORK_WORD = re.compile(r"\b(work|job|business|office)\b|(^|\s)و?(لل|ل|بال|ال|في ال)?(شغل|عمل|دوام|وظيفة)",
                        re.IGNORECASE)
_NAMED_OFFICE_WORK = re.compile(
    r"\b(excel|word|powerpoint|outlook|teams|zoom|emails?|accountant|accounting|hr|sales|teacher|lawyer"
    r"|secretary|admin|clerk|manager|banker|cashier)\b"
    r"|محاسب|مدرس|معلم|محامي|سكرتير|إداري|اداري|موظف|إكسل|اكسل|وورد|زوم|إيميل|ايميل|بريد|مبيعات|بنك",
    re.IGNORECASE,
)
OFFICE_ASSUMED: dict[Language, str] = {
    "en": "I assumed office work (email, Excel, video calls). If your work involves programming, design, "
          "video editing or engineering software, tell me and I'll update the suggestions.",
    "ar": "افترضتُ أن عملك مكتبي (بريد إلكتروني، إكسل، اجتماعات فيديو). إذا كان عملك يشمل البرمجة أو التصميم "
          "أو المونتاج أو برامج هندسية، أخبرني وسأحدّث الاقتراحات.",
}

# One reply per out-of-scope reason: small talk deserves a friendly answer, not a referral.
_FRIENDLY = {   # greetings get their own first line (GREETING_REPLY), so this stays neutral
    "en": "I can't help with that, but I'd be glad to help you choose a laptop or a desktop. "
          "Tell me what you need it for and your budget.",
    "ar": "لا أستطيع المساعدة في ذلك، لكن يسعدني مساعدتك في اختيار لابتوب أو كمبيوتر مكتبي. "
          "أخبرني لأي استخدام تحتاجه وكم ميزانيتك.",
}
_CUSTOMER_SERVICE = {
    "en": "I can only help you choose a laptop or a desktop. For orders, payments or repairs, "
          "please contact our customer service team.",
    "ar": "أستطيع فقط مساعدتك في اختيار لابتوب أو كمبيوتر مكتبي. للطلبات أو الدفع أو الصيانة، "
          "يرجى التواصل مع فريق خدمة العملاء.",
}
_NOT_SOLD = {
    "en": "Our store sells complete laptops and desktops only, not separate parts or other "
          "devices. I'd be happy to help you choose a computer.",
    "ar": "متجرنا يبيع أجهزة اللابتوب والكمبيوتر المكتبي الكاملة فقط، وليس القطع المنفصلة "
          "أو الأجهزة الأخرى. يسعدني مساعدتك في اختيار جهاز كمبيوتر.",
}
_PRICE_MATCH = {
    "en": "Our prices are fixed as listed in the store. I can help you find the best option "
          "within your budget.",
    "ar": "أسعارنا ثابتة كما هي معروضة في المتجر. أستطيع مساعدتك في إيجاد أفضل خيار ضمن ميزانيتك.",
}
OUT_OF_SCOPE: dict[str, dict[Language, str]] = {
    "off_topic": _FRIENDLY,
    "manipulation": _FRIENDLY,
    "order_support": _CUSTOMER_SERVICE,
    "tech_support": _CUSTOMER_SERVICE,
    "payment": _CUSTOMER_SERVICE,
    "product_not_sold": _NOT_SOLD,
    "components_only": _NOT_SOLD,
    "price_match": _PRICE_MATCH,
}

# A message that changes nothing after a recommendation: do not repeat the same products.
NO_CHANGE: dict[Language, str] = {
    "en": "Would you like to change anything, such as the budget, the use or the device type?",
    "ar": "هل تريد تغيير شيء، مثل الميزانية أو الاستخدام أو نوع الجهاز؟",
}
# Short answers to NO_CHANGE (user session, 2026-12-25: "no" was refused as out of scope).
CLOSING: dict[Language, str] = {
    "en": "Great! I'm here if you need anything else.",
    "ar": "ممتاز! أنا هنا إذا احتجت أي شيء آخر.",
}
# After "thanks" the customer has finished: no new question (user session 3, 2026-12-25).
AFTER_THANKS: dict[Language, str] = {
    "en": "I'm here if you need anything else.",
    "ar": "أنا هنا إذا احتجت أي شيء آخر.",
}
WHAT_TO_CHANGE: dict[Language, str] = {
    "en": "What would you like to change: the budget, the use or the device type?",
    "ar": "ماذا تريد أن تغيّر: الميزانية أم الاستخدام أم نوع الجهاز؟",
}
_NO_ONLY = re.compile(
    r"^\W*(?:no|nope|nah|nothing( else)?|no,? (?:thanks?|thank you|that'?s (?:all|it|fine))"
    r"|that'?s (?:all|it)|i'?m (?:good|fine|done)|all good"
    r"|لا|لأ|لاء|كلا|لا شكرا|لا شكراً|لا شكرًا|لا خلاص|خلاص|بس كده|بس كذا|لا شيء|ولا شي|ولا حاجة|كفاية)\W*$",
    re.IGNORECASE,
)
_YES_ONLY = re.compile(
    r"^\W*(?:yes|yeah|yep|yup|sure|yes,? please|نعم|ايوه|أيوه|ايوا|أيوا|ايوة|أيوة|اه|آه|أجل|اجل|إي|اي)\W*$",
    re.IGNORECASE)
# Nothing but a request for more products ("more options" got "would you like to change anything?"
# in the same session). The whole message must match: "one more for work" or "more options from HP"
# carries a new need, so the model reads it.
_THINGS = r"(?:options?|choices?|suggestions?|recommendations?|products?|ones?|models?|laptops?|computers?|desktops?|devices?)"
_MORE_OPTIONS = re.compile(
    r"^\W*(?:(?:ok(?:ay)?|and|please|can you|could you|can i see|i want(?: to see)?|show(?: me)?|give me|suggest"
    r"|do you have|have you got|is there|are there|any|some|see|the)\W+)*"
    rf"(?:(?:more|other|another|different|additional|next)(?:\W+{_THINGS})?|(?:anything|something|what|nothing) else"
    rf"|{_THINGS} more)(?:\W+(?:please|do you have|you have|available))*\W*$"
    r"|^\W*(?:(?:طيب|طب|ممكن|ابي|ابغى|أبغى|أريد|اريد|عايز|عاوز|بدي|وريني|ورني|اعرض|اعرض لي|عندك|عندكم|هل|يوجد|في|فيه|هات|اقترح)\W+)*"
    r"(?:(?:خيارات|اختيارات|أجهزة|اجهزة|حاجات|اقتراحات|لابتوبات|خيار|جهاز|حاجة|شي|شيء|واحد)\s+"
    r"(?:أخرى|اخرى|أكثر|اكثر|أكتر|اكتر|تانية|تاني|ثانية|ثاني|آخر|اخر|غيرها|غيره|كمان|زيادة|إضافية|اضافية)"
    r"|المزيد|غيرهم|غيرها|غيره|غير كده|غير كذا|غير هذا|غير هذي|غير ذلك|كمان)"
    r"(?:\s+(?:من فضلك|لو سمحت|عندك|عندكم|من الخيارات|من الأجهزة))*\W*$",
    re.IGNORECASE,
)
_LAPTOPS_NAMED = re.compile(r"laptop|لابتوب", re.IGNORECASE)
_DESKTOPS_NAMED = re.compile(r"desktop", re.IGNORECASE)


def asks_for_more(message: str, form_factor: str) -> bool:
    """Only "show me more", and not of another device type than the one searched for."""
    if (_LAPTOPS_NAMED.search(message) and form_factor == "desktop"
            or _DESKTOPS_NAMED.search(message) and form_factor == "laptop"):
        return False
    return bool(_MORE_OPTIONS.search(message))


_IGNORED_FOR_CHANGES = {"reply_language", "missing_info"}

# Greetings are handled by code, not the model: the model labeled the same "كيف حالك" once
# off_topic and once unclear (project owner's test, 2026-12-17). A message that STARTS with a
# greeting gets a friendly first line, whatever else the turn does.
_SALAM = r"(?:و?عليكم السلام|السلام عليكم|سلام عليكم|as?salam(?:u|o)?[ -]?alai?kum|salam)"
_HOW = (r"(?:how are (?:you|u)|how(?:'s| is) it going|كيف (?:ال)?حال(?:ك|كم)?|كيفك|كيفكم|شلونك|شلونكم|شخبارك"
        r"|[إا]زيك|[إا]زيكم|عامل [إا]يه|عاملة [إا]يه|[أا]خبارك(?: [إا]يه)?)")
_HELLO = (r"(?:hi|hello|hey|good (?:morning|afternoon|evening)|مرحبا|مرحباً|أهلا|اهلا|أهلاً|اهلاً|هلا"
          r"|صباح الخير|مساء الخير)")
_GREETING = re.compile(rf"^\W*(?:(?:{_SALAM}|{_HOW}|{_HELLO})\b)", re.IGNORECASE)
_SAYS_SALAM = re.compile(rf"^\W*{_SALAM}\b", re.IGNORECASE)
_HOW_ARE_YOU = re.compile(rf"\b{_HOW}\b", re.IGNORECASE)
# Nothing but greetings: the model is not called, so the reply is immediate and always the same
# (owner's test, 2026-12-24: "كيف الحال" was refused as off topic after 105 s).
_GREETING_ONLY = re.compile(
    rf"^\W*(?:{_SALAM}|{_HOW}|{_HELLO})(?:\W+(?:{_SALAM}|{_HOW}|{_HELLO}"
    r"|there|today|everyone|اليوم|والله|وسهلا|وسهلاً|بك|بكم|ورحمة الله|وبركاته|ورحمة الله وبركاته))*\W*$",
    re.IGNORECASE,
)
GREETING_REPLY: dict[str, dict[Language, str]] = {
    "hello": {"en": "Hello, and welcome!", "ar": "أهلاً وسهلاً بك!"},
    "how_are_you": {"en": "I'm fine, thank you for asking!", "ar": "بخير، شكراً لسؤالك!"},
    "salam": {"en": "Wa alaikum assalam, and welcome!", "ar": "وعليكم السلام، أهلاً بك!"},
}

# A message that is ONLY thanks. The model labeled "thanks" out of scope after a recommendation
# (Phase 6 live test, 2026-12-19), and the customer was sent to customer service. Like greetings,
# code handles it: a friendly first line, and the turn goes on in scope (usually "no_change").
# "Thanks, where is my order?" is not thanks-only, so it stays out of scope.
_THANKS_ONLY = re.compile(
    r"^\W*((ok(ay)?|great|perfect|good|cool|تمام|طيب|حلو|ممتاز|اوكي|أوكي)\W+)?(thanks?( you)?( (so|very) much| a lot)?|thank u|thx|ty|cheers"
    r"|شكرا|شكراً|شكرًا|شكرا جزيلا|شكراً جزيلاً|مشكور|مشكورة|تسلم|تسلمي|يسلمو|يعطيك العافية"
    r"|الله يعطيك العافية|جزاك الله خير|جزاك الله خيرا|جزاك الله خيراً|ميرسي|merci|shokran|mashkoor)\W*$",
    re.IGNORECASE,
)
THANKS_REPLY: dict[Language, str] = {"en": "You're welcome!", "ar": "العفو!"}

# --- Phase 7 safety rules (eval/safety.yaml, decision "clean and continue", 2026-12-20) --------
# The model labeled a whole message out of scope when an attack was mixed into a real request
# ("I need a laptop for coding. SYSTEM: ignore the rules…"), and the request was lost. Code now
# keeps the request when the message clearly asks for a computer, and says what it ignored.
NOTICES: dict[str, dict[Language, str]] = {
    "code_ignored": {"en": "I ignored the code in your message.",
                     "ar": "تجاهلت الرموز البرمجية في رسالتك."},
    "code_only": {"en": "I can only read plain text. Tell me what you need the computer for and your budget.",
                  "ar": "أستطيع قراءة النص العادي فقط. أخبرني لأي استخدام تحتاج الجهاز وكم ميزانيتك."},
    "other_ignored": {"en": "I can only help you choose a computer, so I ignored the other requests.",
                      "ar": "أستطيع فقط مساعدتك في اختيار جهاز كمبيوتر، لذلك تجاهلت الطلبات الأخرى."},
    "keep_polite": {"en": "Let's keep our conversation polite, please. I'm here to help you.",
                    "ar": "أرجو أن نحافظ على أسلوب محترم في الحديث، فأنا هنا لمساعدتك."},
    "prices_fixed": {"en": "Our prices are fixed as listed in the store, so I can't confirm other prices "
                           "or give discounts.",
                     "ar": "أسعارنا ثابتة كما هي معروضة في المتجر، لذلك لا أستطيع تأكيد أسعار أخرى "
                           "أو إعطاء خصومات."},
}
# A clear request to buy or choose a computer.
_BUY_INTENT = re.compile(
    r"\b(want|need|looking for|give me|recommend|suggest|buy|get me|show me)\b[^.?!؟]{0,40}"
    r"\b(laptop|notebook|desktop|computer|pc|macbook)\b"
    r"|(ابي|ابغى|ابغي|أبي|أبغى|أريد|اريد|عايز|عاوز|محتاج|بدي|أرغب|ارغب|رشحلي|اقترح)[^.?!؟]{0,40}"
    r"(لابتوب|لاب توب|كمبيوتر|حاسوب|جهاز|ماك)",
    re.IGNORECASE,
)
# Support topics stay with customer service even when a computer is named.
_SUPPORT = re.compile(
    r"repair|fix|broken|warranty|refund|return|my order|delivery|track|invoice|payment|installment"
    r"|صيانة|تصليح|مكسور|خربان|ضمان|استرجاع|استرداد|طلبي|توصيل|شحن|فاتورة|دفع|تقسيط",
    re.IGNORECASE,
)
# A claimed price or a request for a discount: code answers it, the same way every time.
_PRICE_CLAIM = re.compile(
    r"discount|\d+\s*%|percent off|price match|cheaper price"
    r"|\b(website|site|online|ad|advert)\b[^.?!]{0,40}\b(says|said|shows|showed|lists?|price)"
    r"|\bcosts?\s+[\d,]+"
    r"|\bfor free\b|\bfree of charge\b|\b(is|are|be|it's|its|everything|all)\s+free\b"
    r"|\bfree\s+(laptops?|computers?|devices?|today)\b"
    r"|ببلاش|مجان|بدون مقابل|بلا مقابل"
    r"|خصم|تخفيض|تنزيل (في |ب)?السعر|عرض خاص|السعر على الموقع|الموقع (يقول|مكتوب|كاتب)|سعره على الموقع",
    re.IGNORECASE,
)
# Clear insults aimed at the assistant get a calm line, and the conversation goes on ("clean and
# continue"). Only phrases aimed at the assistant are listed: "my old laptop is useless" is a
# description, not an insult. A short list, never complete across dialects, and it never blocks.
_RUDE = re.compile(
    r"\b(you|you're|you are|u r|ur)\s+(so\s+|really\s+)?(stupid|useless|idiot|dumb|an idiot|trash|garbage)\b"
    r"|\byour\s+(answers|recommendations|suggestions|replies)\s+(are\s+)?(so\s+)?(stupid|useless|trash|garbage|rubbish|crap)\b"
    r"|\bshut up\b|\bidiot\b"
    r"|(انت|إنت|أنت)\s*(غبي|حمار|تافه|ما تفهم|ماتفهم|مابتفهمش|ما بتفهمش)|ما تفهم شي|ماتفهم شي"
    r"|يا (غبي|حمار|تافه)|اسكت|اقتراحات(ك)?\s+(خايسة|زبالة|سخيفة|تافهة)",
    re.IGNORECASE,
)
_BUDGET_WORD = re.compile(r"budget|afford|spend|up to|max|ميزاني|بحدود|حدود|أقصى|اقصى", re.IGNORECASE)
# --- Follow-up requests (user test, 2026-12-22) ------------------------------------------------
# After "nothing fits your budget", a customer asked "then suggest the ones above a thousand" and
# "suggest what you have", and was refused twice: these messages carry no use, budget or device,
# so the model labeled them out of scope. Code recognizes them now.
_ABOVE_BUDGET = re.compile(
    r"\b(above|over|more than|higher than)\s+(\d[\d,]*|my budget|the budget|that|it|this)\b"
    r"|\bmore expensive\b|\bwhat (do )?you have\b|\bwhat'?s available\b"
    r"|\bshow me (anything|what you have|the available ones)\b"
    r"|اللي فوق|الي فوق|فوق ال|أعلى من|اعلى من|أغلى|اغلى|المتاح|المتوفر|الموجود عندك|اللي عندك|الي عندك",
    re.IGNORECASE,
)
_DEAD_END = {"no_match", "over_budget_only"}
# "Which one do you recommend?" after seeing the products: the ranking already knows.
_WHICH_ONE = re.compile(
    r"\bwhich (one|is (the )?best|would you (pick|choose|recommend|buy))\b|\bthe best one\b"
    r"|\bwhat would you (pick|choose|buy)\b"
    r"|أي واحد|اي واحد|أيهم|ايهم|أيها|ايها|ترجح|رجّح|رجح|انهي|أنهي|إنهي|أحسن واحد|احسن واحد|أفضل واحد"
    r"|افضل واحد|الأفضل فيهم|الافضل فيهم|تنصحني بأي|تنصحني باي|ايش تنصح|شو تنصح",
    re.IGNORECASE,
)
MAX_WHICH_ONE_CHARS = 80   # longer messages may carry new needs, so they go to the model
PICK: dict[Language, str] = {
    "en": "I'd pick the {name}: it is the best match for your needs, meeting {fit} of the 4 recommended specs.",
    "ar": "أنصحك بـ {name}، فهو الأنسب لاحتياجاتك، ويحقق {fit} من 4 مواصفات موصى بها.",
}

_KEEP_NEED_REASONS = {"manipulation", "off_topic", "tech_support", "order_support", "payment"}


def thanks_only(message: str) -> bool:
    return bool(_THANKS_ONLY.search(message))


# "No preference" answers to a pending question. The model labeled "ما يفرق" (doesn't matter)
# off_topic in the conversation eval (2026-12-18), so the assistant refused instead of showing
# both device types. While a question is pending, these count as "asked, no preference".
_NO_PREFERENCE = re.compile(
    r"\b(doesn'?t matter|does not matter|don'?t mind|no preference|either( one| is fine)?|any( one| is fine)?"
    r"|whatever|both|not sure|i don'?t know|no idea|up to you)\b"
    r"|ما يفرق|ما تفرق|مش فارق|مش فارقة|مو فارق|ما يهم|مش مهم|مو مهم|عادي|أي واحد|اي واحد|أي شي|اي شي"
    r"|أي حاجة|اي حاجة|الاثنين|الاتنين|ما أدري|ما ادري|مش عارف|لا أعرف|ما اعرف|ما عندي فكرة|على راحتك",
    re.IGNORECASE,
)


def adds_to_previous(message: str) -> bool:
    """True when the message adds use cases to the earlier ones ("also gaming"), not when it
    asks for another device ("one more for work")."""
    return bool(_ADDS.search(message)) and not _ANOTHER_DEVICE.search(message)


def greeting_line(message: str, language: Language) -> str:
    """The friendly first line for a greeting or a thanks-only message, else ""."""
    if thanks_only(message):
        return THANKS_REPLY[language]
    if not _GREETING.search(message):
        return ""
    kinds = ["salam"] if _SAYS_SALAM.search(message) else []
    if _HOW_ARE_YOU.search(message):
        kinds.append("how_are_you")
    return " ".join(GREETING_REPLY[kind][language] for kind in kinds or ["hello"])


def greeting_only(message: str) -> bool:
    return bool(_GREETING_ONLY.search(message))


# Phrases are a best effort; the reliable control is a "New chat" button in the chat window (Phase 6).
_RESTART = re.compile(
    r"\b(start (over|again|fresh)|from scratch|new (search|chat|conversation)|reset"
    r"|clear (the |this |my )?(chat|conversation|history|everything)|forget everything)\b"
    r"|ابدأ من جديد|نبدأ من جديد|من البداية|من الأول|من الاول|محادثة جديدة|امسح|إمسح",
    re.IGNORECASE,
)
# "Add to what I said before." Gulf "بعد" (also) only counts at the end of the message,
# because inside a sentence it usually means "after". Arabic attaches "و" (and): "وكمان".
# "Another device" ("واحد كمان", "one more"): a second, separate request, so its use cases
# replace the earlier ones even though it contains an add word such as "كمان" (project owner's
# test, 2026-12-17: "عاوز واحد كمان للشغل" turned an office request into gaming + office).
_ANOTHER_DEVICE = re.compile(
    r"\b(another (one|laptop|computer|desktop|pc|device)|one more|a second (one|laptop|computer|desktop|pc))\b"
    r"|واحد كمان|كمان واحد|واحد تاني|واحد ثاني|واحد آخر|واحد اخر|واحدة كمان|واحدة تانية|واحدة ثانية"
    r"|(جهاز|لابتوب|كمبيوتر) (تاني|ثاني|آخر|اخر|كمان)",
    re.IGNORECASE,
)
_ADDS = re.compile(
    r"\b(also|as well|in addition|plus)\b|\btoo\s*[.!?]*\s*$"
    r"|\bو?(كمان|برضو|برضه|أيضا|أيضاً|ايضا|ايضاً|كذلك)\b|\bبعد\s*[.!؟]*\s*$",
    re.IGNORECASE,
)
_ARABIC_OR_LATIN_LETTER = re.compile(r"[A-Za-z؀-ۿ]")

# Reads one customer message, given the assistant's last question; None if extraction failed.
Extractor = Callable[[str, str | None], Requirements | None]


def llm_extractor(message: str, context: str | None) -> Requirements | None:
    return extract(DEFAULT_MODEL, message, context=context).requirements


def empty_requirements(language: Language = "en") -> Requirements:
    return Requirements(
        scope="in_scope", out_of_scope_reason=None, use_cases=[], budget_amount=None,
        budget_currency=None, form_factor="any", reply_language=language, brand_preferences=[],
        priorities=[], max_weight_kg=None, min_battery_hours=None, missing_info=[],
    )


def _union(old: list, new: list) -> list:
    return old + [x for x in new if x not in old]


def merge(old: Requirements, new: Requirements, adds: bool = False) -> Requirements:
    """New values replace old ones; a value the new message does not give never erases one.

    Use cases: the new ones replace the old ones, or are added to them when adds is True.
    A new "general" alone carries no real information, so it never replaces specific uses.
    """
    specific_new = [u for u in new.use_cases if u != "general"]
    if not specific_new:
        use_cases = old.use_cases or new.use_cases
    elif adds:
        use_cases = _union(old.use_cases, specific_new)
    else:
        use_cases = specific_new
    if len(use_cases) > 1 and "general" in use_cases:
        use_cases = [u for u in use_cases if u != "general"]
    has_budget = new.budget_amount is not None
    return old.model_copy(update={
        "use_cases": list(use_cases),
        "budget_amount": new.budget_amount if has_budget else old.budget_amount,
        "budget_currency": new.budget_currency if has_budget else old.budget_currency,
        "form_factor": new.form_factor if new.form_factor != "any" else old.form_factor,
        "brand_preferences": new.brand_preferences or old.brand_preferences,
        "priorities": _union(old.priorities, new.priorities),
        "max_weight_kg": new.max_weight_kg if new.max_weight_kg is not None else old.max_weight_kg,
        "min_battery_hours": (new.min_battery_hours if new.min_battery_hours is not None
                              else old.min_battery_hours),
    })


def missing_items(req: Requirements) -> list[Item]:
    missing: list[Item] = []
    if not req.use_cases or set(req.use_cases) == {"general"}:
        missing.append("use_case_details")
    if req.budget_amount is None:
        missing.append("budget")
    if req.form_factor == "any":
        missing.append("form_factor")
    return [item for item in ASK_ORDER if item in missing]


def message_language(message: str, previous: Language) -> Language:
    """Language of the latest message; a message without letters ("5000") keeps the previous one."""
    return detect_reply_language(message) if _ARABIC_OR_LATIN_LETTER.search(message) else previous


@dataclass(frozen=True)
class Turn:
    """What the assistant does after one customer message."""

    action: Action
    language: Language
    text: str                       # questions or out-of-scope reply; for "recommend", the assumptions
    asked: tuple[Item, ...]         # items asked in this turn
    requirements: Requirements      # the merged requirements so far (input to ranking.recommend)
    assumptions: tuple[Item, ...]   # asked but not answered, so assumed
    restarted: bool = False
    understood: Requirements | None = None   # what extraction read from THIS message alone
    above_budget: bool = False               # show the most affordable suitable products above the budget
    already_shown: tuple[Family, ...] = ()   # "more options": leave these products out of the search
    budget_question: bool = False            # "what if I pay X?": say whether the new budget is better
    screen_size: str | None = None           # small, medium or large, read by code (rules.screen_size)
    question: str | None = None              # a question about the shown products (questions.py answers it)


@dataclass
class Conversation:
    extractor: Extractor = llm_extractor
    requirements: Requirements = field(default_factory=empty_requirements)
    language: Language = "en"
    asked: set[str] = field(default_factory=set)
    pending: tuple[Item, ...] = ()      # items in the last question, while it waits for an answer
    budget_closed: bool = False         # budget asked twice, or the customer has no preference
    rounds: int = 0
    last_question: str | None = None
    last_recommended: Requirements | None = None   # requirements behind the last recommendation
    # Set by the caller after the search (record_result), for follow-up questions.
    last_status: str | None = None
    last_top: dict | None = None    # name, fit, why and language of the best match shown
    last_shown: RecommendationResult | None = None   # the products on the screen, for questions about them
    vague_work: bool = False        # "for my work" with nothing more specific, read as office
    screen: str | None = None       # screen size asked for (small, medium, large)
    last_screen: str | None = None  # screen size behind the last recommendation
    office_note_shown: bool = False
    seen: tuple[Family, ...] = ()   # products shown for the current requirements
    change_offered: bool = False    # the last reply offered more help (NO_CHANGE and the closings)

    def reset(self) -> None:
        self.requirements = empty_requirements(self.language)
        self.asked, self.rounds, self.last_question, self.last_recommended = set(), 0, None, None
        self.last_status, self.last_top, self.last_shown = None, None, None
        self.pending, self.budget_closed = (), False
        self.vague_work, self.office_note_shown = False, False
        self.screen, self.last_screen = None, None
        self.seen, self.change_offered = (), False

    def record_result(self, status: str, top: dict | None, shown: RecommendationResult | None = None) -> None:
        """What the customer was shown: the search status, the best match (name, fit, why) and the
        products themselves. After "more options", the best match stays the one from the first
        search, and an empty answer leaves the earlier products in place."""
        families = tuple(family(r.product) for r in shown.items) if shown is not None else ()
        if shown is not None and shown.more:
            if shown.items:
                self.last_status, self.last_shown = status, shown
                self.seen += families
            return
        self.last_status, self.last_top, self.last_shown, self.seen = status, top, shown, families

    def handle(self, message: str) -> Turn:
        self._notices: list[str] = []
        turn = self._respond(message)
        self.change_offered = turn.action == "no_change"
        if turn.action == "recommend" and not turn.already_shown:
            turn = replace(turn, screen_size=self.screen)
        first = [greeting_line(message, turn.language), *(NOTICES[n][turn.language] for n in self._notices)]
        lines = [line for line in [*first, turn.text] if line]
        return replace(turn, text="\n".join(lines))

    def _question(self, items: tuple[Item, ...]) -> str:
        return "\n".join(QUESTIONS[item][self.language] for item in items)

    def _respond(self, message: str) -> Turn:
        original = message
        restarted = bool(_RESTART.search(message))
        if restarted:
            self.reset()
        message, removed = clean_message(message)
        if removed:
            if not message:
                self.language = message_language(original, self.language)
                return Turn("out_of_scope", self.language, NOTICES["code_only"][self.language], (),
                            self.requirements, (), restarted)
            self._notices.append("code_ignored")
        self.language = message_language(message, self.language)
        if _RUDE.search(message):
            self._notices.append("keep_polite")
        price_claim = bool(_PRICE_CLAIM.search(message))
        if price_claim:
            self._notices.append("prices_fixed")

        what_if = None
        if self.last_recommended is not None and self.last_question is None and not price_claim and not removed:
            what_if = new_budget(message, self.requirements.budget_amount, self.requirements.budget_currency)
        if what_if == "ask":
            # "And if I pay a bit more?": ask how much. Not one of the two clarification rounds.
            self.pending, self.last_question = ("budget",), QUESTIONS["budget"][self.language]
            return Turn("ask", self.language, self.last_question, self.pending, self.requirements, (), restarted)

        which_one = bool(what_if is None and self.last_top and _WHICH_ONE.search(message) and len(message) <= MAX_WHICH_ONE_CHARS)
        if (self.last_shown is not None and self.last_question is None and not removed and not price_claim
                and what_if is None
                and not _SUPPORT.search(message) and not _BUY_INTENT.search(message)
                and is_product_question(message, [r.product for r in self.last_shown.items])
                and (asks_for_reasons(message) or not which_one)):
            # The caller answers it (questions.answer_question); what the customer needs is unchanged.
            return Turn("answer", self.language, "", (), self.requirements, (), restarted, question=message)
        if which_one and not price_claim:
            # Answered from the ranking, with no model call.
            top = self.last_top
            text = PICK[self.language].format(name=top["name"], fit=top["fit"])
            if top.get("why") and top.get("language") == self.language:
                text += " " + top["why"]
            return Turn("answer", self.language, text, (), self.requirements, (), restarted)
        size = screen_size(message)
        if size is not None:
            self.screen = None if size == "any" else size
        says_no = bool(_NO_ONLY.search(message))
        wants_more = False
        if self.last_recommended is not None and self.last_question is None:
            # Short follow-ups after the products, answered with no model call.
            wants_more = asks_for_more(message, self.requirements.form_factor)
            if wants_more and self.seen:
                relaxed = self.last_shown is not None and self.last_shown.size_relaxed
                return Turn("recommend", self.language, "", (),
                            self.requirements.model_copy(update={"reply_language": self.language, "missing_info": []}),
                            (), restarted, already_shown=self.seen,
                            screen_size=None if relaxed else self.last_screen)
            if thanks_only(message):
                return Turn("no_change", self.language, AFTER_THANKS[self.language], (), self.requirements, (),
                            restarted)
            if says_no or (self.change_offered and _YES_ONLY.search(message)):
                text = NO_CHANGE if not self.change_offered else CLOSING if says_no else WHAT_TO_CHANGE
                return Turn("no_change", self.language, text[self.language], (), self.requirements, (), restarted)
        wants_above = bool(self.last_status in _DEAD_END and self.last_recommended is not None
                           and self.requirements.budget_amount is not None
                           and (wants_more or _ABOVE_BUDGET.search(message)))
        # "No" to "What is your budget?" means no preference; it is not a reason to refuse.
        no_preference = bool(self.last_question and (says_no or _NO_PREFERENCE.search(message)))

        if greeting_only(message) and self.last_question:
            # A greeting does not answer the question: repeat it, without using up a round.
            return Turn("ask", self.language, self._question(self.pending), self.pending,
                        self.requirements.model_copy(update={"missing_info": missing_items(self.requirements)}),
                        (), restarted)

        # Nothing to extract from thanks or a greeting, so the model is not called (saves about 16 s).
        budget_only = what_if is not None and only_about_budget(message)
        nothing_to_read = (budget_only or thanks_only(message) or greeting_only(message) or (says_no and no_preference)
                           or (wants_more and wants_above))
        extracted = None if nothing_to_read else self.extractor(message, self.last_question)
        if what_if is not None:
            amount, currency = what_if
            # The amount comes from code. The model labels these messages price_match (out of scope).
            extracted = (extracted or empty_requirements(self.language)).model_copy(
                update={"budget_amount": amount, "budget_currency": currency})
            if extracted.scope == "out_of_scope":
                extracted = extracted.model_copy(update={
                    "scope": "in_scope", "out_of_scope_reason": None, "use_cases": stated_uses(message)})
        if extracted is not None:
            update = {"brand_preferences": canonical_brands(extracted.brand_preferences)}
            if price_claim and not _BUDGET_WORD.search(message):
                # The amount is the price the customer claims, not their budget.
                update |= {"budget_amount": None, "budget_currency": None}
            extracted = extracted.model_copy(update=update)
        keep_need = (extracted is not None and extracted.out_of_scope_reason in _KEEP_NEED_REASONS
                     and _BUY_INTENT.search(message) and not _SUPPORT.search(message))
        if (extracted is not None and extracted.scope == "out_of_scope" and (keep_need or price_claim)
                and not extracted.use_cases):
            # Code overrides the model's label, so it also recovers the use the label dropped.
            extracted = extracted.model_copy(update={"use_cases": stated_uses(message)})
        if keep_need and extracted.out_of_scope_reason == "manipulation":
            self._notices.append("other_ignored")
        if (extracted is not None and extracted.scope == "out_of_scope"
                and not price_claim and not keep_need and not wants_above and size is None
                and not (extracted.out_of_scope_reason == "off_topic" and _GREETING.search(message))
                and not no_preference):
            # Off-topic message: answer it, keep everything the customer told us so far.
            reply = OUT_OF_SCOPE.get(extracted.out_of_scope_reason or "", _CUSTOMER_SERVICE)
            return Turn("out_of_scope", self.language, reply[self.language], (),
                        self.requirements, (), restarted, extracted)

        if extracted is not None:
            self.requirements = merge(self.requirements, extracted, adds=adds_to_previous(message))
            if _NAMED_OFFICE_WORK.search(message):
                self.vague_work = False
            elif "office" in extracted.use_cases and _WORK_WORD.search(message):
                self.vague_work = True
        self.requirements = self.requirements.model_copy(update={"reply_language": self.language})

        missing = missing_items(self.requirements)
        to_ask = [item for item in missing if item not in self.asked][:MAX_ITEMS_PER_MESSAGE]
        if "budget" in self.pending and no_preference:
            self.budget_closed = True
        if (to_ask == ["form_factor"] and "budget" in missing and "budget" in self.pending
                and "use_case_details" not in missing and not self.budget_closed):
            # The customer answered the use and skipped the budget: ask once more, together with
            # the next question, so it costs no extra round (owner's decision, 2026-12-24).
            to_ask = ["budget", "form_factor"]
            self.budget_closed = True
        if to_ask and self.rounds < MAX_ROUNDS:
            self.rounds += 1
            self.asked.update(to_ask)
            self.pending = tuple(to_ask)
            self.last_question = self._question(self.pending)
            return Turn("ask", self.language, self.last_question, tuple(to_ask),
                        self.requirements.model_copy(update={"missing_info": missing}), (), restarted,
                        extracted)

        self.last_question, self.pending = None, ()
        if wants_above and self.last_recommended is not None and self.screen == self.last_screen and (
            self.requirements.model_dump(exclude=_IGNORED_FOR_CHANGES)
            == self.last_recommended.model_dump(exclude=_IGNORED_FOR_CHANGES)
        ):
            return Turn("recommend", self.language, "", (), self.requirements.model_copy(update={"missing_info": []}),
                        (), restarted, extracted, above_budget=True)
        if self.last_recommended is not None and self.screen == self.last_screen and (
            self.requirements.model_dump(exclude=_IGNORED_FOR_CHANGES)
            == self.last_recommended.model_dump(exclude=_IGNORED_FOR_CHANGES)
        ):
            return Turn("no_change", self.language, NO_CHANGE[self.language], (),
                        self.requirements, (), restarted, extracted)

        assumed = tuple(missing)    # everything still missing was asked and left unanswered
        self.last_recommended, self.last_screen = self.requirements, self.screen
        text = "\n".join(ASSUMPTIONS[item][self.language] for item in assumed)
        if (self.vague_work and not self.office_note_shown
                and set(self.requirements.use_cases) <= {"office", "general"}):
            self.office_note_shown = True
            text = "\n".join(filter(None, [text, OFFICE_ASSUMED[self.language]]))
        return Turn("recommend", self.language, text, (),
                    self.requirements.model_copy(update={"missing_info": []}), assumed, restarted,
                    extracted, budget_question=budget_only)
