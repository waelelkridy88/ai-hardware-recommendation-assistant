"""Search and ranking (Phase 4): choose the best few products for a customer.

Deterministic. The model never chooses products; it only explains the Recommendation facts
produced here (Phase 5). Decisions agreed on 2026-12-16:

1. Fit score: one point for each "recommended" spec a product meets (CPU, GPU, RAM, storage).
   Higher fit first; customer priorities break ties; then the cheaper product. Brand is a
   hard filter: no quiet substitution with other brands.
2. Over budget (problem brief, criterion 9): at most ONE product, at most 15% above the
   budget, only when no in-budget product fits or the customer asks for alternatives.
3. Top 3 by default, never two products with the same make + model.
"""

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Literal

import psycopg

from hw_assistant.catalog import Product, find_products
from hw_assistant.matching import SearchCriteria, Specs, build_criteria
from hw_assistant.schema import Requirements

OVER_BUDGET_LIMIT = Decimal("1.15")
DEFAULT_TOP_N = 3
_SPEC_COLUMNS = {"cpu_tier": "cpu_tier", "gpu_tier": "gpu_tier", "ram_gb": "ram_gb", "storage_gb": "storage_gb"}
_RANKABLE_PRIORITIES = {"performance", "portability", "price"}

Status = Literal["ok", "over_budget_only", "no_match", "brand_not_available", "above_budget"]


@dataclass(frozen=True)
class Recommendation:
    """One product plus the facts that justify it. Phase 5 explains only these facts."""

    product: Product
    fit_score: int                          # 0-4 recommended specs met
    recommended_specs_met: tuple[str, ...]  # e.g. ("cpu_tier", "ram_gb")
    over_budget_by_aed: Decimal | None      # set only on the one labeled over-budget product
    under_budget_by_aed: Decimal | None


@dataclass(frozen=True)
class RecommendationResult:
    status: Status
    items: list[Recommendation]
    criteria: SearchCriteria
    # Priorities the catalog cannot rank on yet (battery, durability, display quality),
    # so the assistant can say they were not used.
    ignored_priorities: list[str] = field(default_factory=list)
    # With a budget and nothing suitable within it: the lowest price of a suitable product,
    # so the customer is told where suitable products start (user test, 2026-12-22).
    lowest_suitable_price: Decimal | None = None


def specs_met(product: Product, recommended: Specs) -> tuple[str, ...]:
    return tuple(name for name, column in _SPEC_COLUMNS.items()
                 if getattr(product, column) >= getattr(recommended, name))


def sort_key(product: Product, recommended: Specs, priorities: list[str]):
    """Fit first, then the customer's priorities in the order they gave them, then price."""
    key: list = [-len(specs_met(product, recommended))]
    for priority in priorities:
        if priority == "performance":
            # The GPU only counts when the job needs one (its recommended GPU tier is above
            # basic). Otherwise a "fast office laptop" would rank gaming laptops first.
            gpu = product.gpu_tier if recommended.gpu_tier > 1 else 0
            key.append(-(product.cpu_tier + gpu))
        elif priority == "portability":
            key.append(product.weight_kg if product.weight_kg is not None else Decimal("999"))
        elif priority == "price":
            key.append(product.price)
    key += [product.price, product.id]
    return tuple(key)


def rank(candidates: list[Product], criteria: SearchCriteria, priorities: list[str],
         top_n: int = DEFAULT_TOP_N) -> list[Product]:
    """Best-first, with no two products sharing make + model."""
    ordered = sorted(candidates, key=lambda p: sort_key(p, criteria.recommended, priorities))
    picked, seen = [], set()
    for product in ordered:
        family = (product.make.lower(), product.model.lower())
        if family in seen:
            continue
        seen.add(family)
        picked.append(product)
        if len(picked) == top_n:
            break
    return picked


def _recommendation(product: Product, criteria: SearchCriteria) -> Recommendation:
    met = specs_met(product, criteria.recommended)
    budget = criteria.max_price_aed
    over = under = None
    if budget is not None:
        if product.price > budget:
            over = product.price - budget
        else:
            under = budget - product.price
    return Recommendation(product, len(met), met, over, under)


def _brand_filter(products: list[Product], brands: list[str]) -> list[Product]:
    if not brands:
        return products
    wanted = {b.strip().lower() for b in brands}
    return [p for p in products if p.make.lower() in wanted]


def recommend(conn: psycopg.Connection, req: Requirements, *, top_n: int = DEFAULT_TOP_N,
              include_over_budget: bool = False, criteria: SearchCriteria | None = None,
              above_budget: bool = False) -> RecommendationResult:
    """`above_budget`: the customer asked to see products above their budget (decision #12 in the
    problem brief). Then the most affordable suitable products above the budget are shown, each
    labeled with how much it is over; the one-product, 15% limit does not apply."""
    criteria = criteria or build_criteria(req)
    priorities = [p for p in req.priorities if p in _RANKABLE_PRIORITIES]
    ignored = [p for p in req.priorities if p not in _RANKABLE_PRIORITIES]
    filters = criteria.catalog_filters()
    budget = criteria.max_price_aed

    if above_budget and budget is not None:
        above = [p for p in _brand_filter(find_products(conn, **dict(filters, max_price=None), limit=1000),
                                          req.brand_preferences) if p.price > budget]
        # The cheapest product of each family, so the lowest price shown is the one the
        # "start at" note gave.
        cheapest, seen = [], set()
        for product in sorted(above, key=lambda p: (p.price, p.id)):
            family = (product.make.lower(), product.model.lower())
            if family not in seen:
                seen.add(family)
                cheapest.append(product)
            if len(cheapest) == top_n:
                break
        items = [_recommendation(p, criteria) for p in rank(cheapest, criteria, priorities, top_n)]
        return RecommendationResult("above_budget" if items else "no_match", items, criteria, ignored)

    in_budget = _brand_filter(find_products(conn, **filters, limit=1000), req.brand_preferences)
    items = [_recommendation(p, criteria) for p in rank(in_budget, criteria, priorities, top_n)]

    # Over-budget option: only with a known budget, and only when nothing fits or when asked.
    if budget is not None and (not items or include_over_budget):
        stretch = dict(filters, max_price=(budget * OVER_BUDGET_LIMIT).quantize(Decimal("0.01")))
        over = [p for p in _brand_filter(find_products(conn, **stretch, limit=1000), req.brand_preferences)
                if p.price > budget]
        best = rank(over, criteria, priorities, top_n=1)
        if best and (best[0].make.lower(), best[0].model.lower()) not in {
                (r.product.make.lower(), r.product.model.lower()) for r in items}:
            items.append(_recommendation(best[0], criteria))

    if items:
        status: Status = "ok" if any(r.over_budget_by_aed is None for r in items) else "over_budget_only"
    elif req.brand_preferences and find_products(conn, **filters, limit=1):
        status = "brand_not_available"  # products exist, just not in the requested brand
    else:
        status = "no_match"
    lowest = None
    if status == "no_match" and budget is not None:
        suitable = _brand_filter(find_products(conn, **dict(filters, max_price=None), limit=1000),
                                 req.brand_preferences)
        lowest = min((p.price for p in suitable), default=None)
    return RecommendationResult(status, items, criteria, ignored, lowest)
