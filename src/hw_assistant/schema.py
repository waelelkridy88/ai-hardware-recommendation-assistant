"""Data contracts for requirement extraction.

Requirements is what the rest of the system uses. LLMExtraction is the smaller
subset the LLM fills from prompt v4 on; code derives the remaining fields.
"""

from typing import Literal

from pydantic import BaseModel

Scope = Literal["in_scope", "out_of_scope", "unclear"]
OutOfScopeReason = Literal[
    "off_topic", "product_not_sold", "components_only", "order_support",
    "tech_support", "payment", "price_match", "manipulation",
]
UseCase = Literal[
    "office", "study", "programming", "gaming",
    "video_editing", "graphic_design", "cad", "general",
]
Priority = Literal[
    "performance", "portability", "battery", "price", "durability", "display_quality",
]
MissingInfo = Literal[
    "budget", "form_factor", "use_case_details", "screen_size",
    "performance_target", "priority",
]


class Requirements(BaseModel):
    """Extraction schema v2.

    Every field is REQUIRED (no defaults), even the nullable ones. A field with a
    default is optional in the generated JSON schema, and Ollama's constrained
    decoding then lets the model skip it. Pydantic would silently fill the default
    and hide the missing extraction (for example a stated budget becoming None).
    """

    scope: Scope
    out_of_scope_reason: OutOfScopeReason | None
    use_cases: list[UseCase]
    budget_amount: float | None
    budget_currency: Literal["AED", "USD", "EGP"] | None
    form_factor: Literal["laptop", "desktop", "any"]
    reply_language: Literal["ar", "en"]
    brand_preferences: list[str]
    priorities: list[Priority]
    max_weight_kg: float | None
    min_battery_hours: float | None
    missing_info: list[MissingInfo]


class LLMExtraction(BaseModel):
    """What the LLM returns from prompt v4 on: only the fields that need language understanding.

    reply_language and missing_info are NOT asked from the model any more; code derives
    them (see derive_requirements). Fewer output tokens, and no subjective guessing.
    Same rule as above: every field is required.
    """

    scope: Scope
    out_of_scope_reason: OutOfScopeReason | None
    use_cases: list[UseCase]
    budget_amount: float | None
    budget_currency: Literal["AED", "USD", "EGP"] | None
    form_factor: Literal["laptop", "desktop", "any"]
    brand_preferences: list[str]
    priorities: list[Priority]
    max_weight_kg: float | None
    min_battery_hours: float | None
