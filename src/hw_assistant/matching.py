"""Needs to hardware (Phase 3): Requirements -> SearchCriteria for the catalog.

Fully deterministic. The business numbers live in config/use_case_rules.yaml; this module only
loads them, validates them and applies them. Same input, same output, no model involved.
"""

from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal
from functools import lru_cache
from pathlib import Path

import yaml
from pydantic import BaseModel, Field

from hw_assistant.schema import Requirements

RULES_FILE = Path(__file__).resolve().parents[2] / "config" / "use_case_rules.yaml"


class Specs(BaseModel):
    cpu_tier: int = Field(ge=1, le=5)
    gpu_tier: int = Field(ge=1, le=5)
    ram_gb: int = Field(gt=0)
    storage_gb: int = Field(gt=0)


class UseCaseRule(BaseModel):
    minimum: Specs
    recommended: Specs
    not_on_macos: list[str] = []    # common programs for this use that have no macOS version


class Rules(BaseModel):
    use_cases: dict[str, UseCaseRule]
    currency_to_aed: dict[str, Decimal | None]


@lru_cache
def load_rules(path: Path = RULES_FILE) -> Rules:
    """Load and validate the rules file. A typo or a missing value fails loudly here, at start-up."""
    rules = Rules.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
    for name, rule in rules.use_cases.items():
        for spec in Specs.model_fields:
            if getattr(rule.recommended, spec) < getattr(rule.minimum, spec):
                raise ValueError(f"{name}: recommended {spec} is below the minimum")
    return rules


@dataclass(frozen=True)
class SearchCriteria:
    product_type: str | None            # None = laptops and desktops
    max_price_aed: Decimal | None       # None = no budget known (or not convertible)
    minimum: Specs
    recommended: Specs                  # for Phase 4 ranking only
    max_weight_kg: Decimal | None      # Decimal, not float: 1.2 as a float is 1.19999...
    # What the assistant must tell or ask the customer about the budget.
    budget_converted_from: tuple[Decimal, str] | None = None   # (amount, currency) shown to customer
    budget_unconverted_currency: str | None = None             # rate missing: ask for AED
    # Customer constraints the catalog cannot check yet. Never silently dropped: Phase 5
    # tells the customer they were not applied.
    unsupported: list[str] = field(default_factory=list)
    not_on_macos: tuple[str, ...] = ()   # programs for these uses that a Mac cannot run

    def catalog_filters(self) -> dict:
        """Keyword arguments for catalog.find_products."""
        return dict(
            product_type=self.product_type,
            max_price=self.max_price_aed,
            min_cpu_tier=self.minimum.cpu_tier,
            min_gpu_tier=self.minimum.gpu_tier,
            min_ram_gb=self.minimum.ram_gb,
            min_storage_gb=self.minimum.storage_gb,
            max_weight_kg=self.max_weight_kg,
        )


def combine(specs: list[Specs]) -> Specs:
    """Several use cases: each spec takes the highest value, so the hardest task is covered."""
    return Specs(**{name: max(getattr(s, name) for s in specs) for name in Specs.model_fields})


def convert_budget(amount: float, currency: str, rules: Rules) -> Decimal | None:
    """Budget in AED, rounded to fils; None when no rate is configured for the currency."""
    rate = rules.currency_to_aed.get(currency)
    if rate is None:
        return None
    return (Decimal(str(amount)) * rate).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def build_criteria(req: Requirements, rules: Rules | None = None) -> SearchCriteria:
    rules = rules or load_rules()
    names = [u for u in req.use_cases if u in rules.use_cases] or ["general"]
    picked = [rules.use_cases[n] for n in names]

    max_price, converted_from, unconverted = None, None, None
    if req.budget_amount is not None:
        currency = req.budget_currency or "AED"
        max_price = convert_budget(req.budget_amount, currency, rules)
        if max_price is None:
            unconverted = currency
        elif currency != "AED":
            converted_from = (Decimal(str(req.budget_amount)), currency)

    unsupported = []
    if req.min_battery_hours is not None:
        unsupported.append("min_battery_hours")  # the catalog has no battery data yet

    return SearchCriteria(
        product_type=None if req.form_factor == "any" else req.form_factor,
        max_price_aed=max_price,
        minimum=combine([r.minimum for r in picked]),
        recommended=combine([r.recommended for r in picked]),
        max_weight_kg=None if req.max_weight_kg is None else Decimal(str(req.max_weight_kg)),
        budget_converted_from=converted_from,
        budget_unconverted_currency=unconverted,
        unsupported=unsupported,
        not_on_macos=tuple(dict.fromkeys(name for r in picked for name in r.not_on_macos)),
    )
