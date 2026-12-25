"""Search and ranking (Phase 4): choose the best few products for a customer.

Deterministic. The model never chooses products; it only explains the Recommendation facts
produced here (Phase 5). Decisions agreed on 2026-12-16:

1. Fit score: one point for each "recommended" spec a product meets (CPU, GPU, RAM, storage).
   Higher fit first; customer priorities break ties; then the cheaper product. Brand is a
   hard filter: no quiet substitution with other brands.
2. Over budget (problem brief, criterion 9): at most ONE product, at most 15% above the
   budget, only when no in-budget product fits or the customer asks for alternatives.
3. Top 3 by default, never two products with the same make + model.
4. When common programs for the use have no macOS version (CAD), Macs come after every other
   product, whatever their fit (2026-12-24). They are not removed: some CAD programs run on a Mac.
"""

from collections.abc import Collection
from dataclasses import dataclass, field, replace
from decimal import Decimal
from typing import Literal

import psycopg

from hw_assistant.catalog import Product, find_products
from hw_assistant.matching import SearchCriteria, Specs, build_criteria
from hw_assistant.schema import Requirements

OVER_BUDGET_LIMIT = Decimal("1.15")
NEXT_STEP_LIMIT = 2   # a better match that costs more than twice the budget is not mentioned
DEFAULT_TOP_N = 3
_SPEC_COLUMNS = {"cpu_tier": "cpu_tier", "gpu_tier": "gpu_tier", "ram_gb": "ram_gb", "storage_gb": "storage_gb"}
_RANKABLE_PRIORITIES = {"performance", "portability", "price"}

# Screen-size bands, in inches (decision 2026-12-22). Desktops have no screen and always pass.
SIZE_BANDS: dict[str, tuple[Decimal | None, Decimal | None]] = {
    "small": (None, Decimal("14.5")),            # 12 to 14.5 inches
    "medium": (Decimal("14.6"), Decimal("15.9")),  # 15 to 15.6 inches
    "large": (Decimal("16.0"), None),            # 16 inches or more
}

Status = Literal["ok", "over_budget_only", "no_match", "brand_not_available", "above_budget", "no_more"]


Family = tuple[str, str]   # make and model, lower case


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
    screen_size: str | None = None   # the size the customer asked for
    size_relaxed: bool = False       # no product of that size fitted, so other sizes are shown
    # The cheapest product above the budget that meets more recommended specs than every product
    # shown: (price, specs met). The customer is told where a better match starts (user session 3).
    next_step: tuple[Decimal, int] | None = None
    more: bool = False               # the customer asked for more options than those already shown


def family(product: Product) -> Family:
    """Versions of one model (more RAM, more storage) are one family: only one of them is shown."""
    return product.make.lower(), product.model.lower()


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
    ordered = sorted(candidates, key=lambda p: (bool(criteria.not_on_macos) and p.is_mac,
                                                sort_key(p, criteria.recommended, priorities)))
    picked, seen = [], set()
    for product in ordered:
        if family(product) in seen:
            continue
        seen.add(family(product))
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


def fits_size(product: Product, size: str | None) -> bool:
    if size is None or product.screen_inches is None:
        return True
    low, high = SIZE_BANDS[size]
    return (low is None or product.screen_inches >= low) and (high is None or product.screen_inches <= high)


def _find(conn: psycopg.Connection, size: str | None, **filters) -> list[Product]:
    return [p for p in find_products(conn, **filters) if fits_size(p, size)]


def _brand_filter(products: list[Product], brands: list[str]) -> list[Product]:
    if not brands:
        return products
    wanted = {b.strip().lower() for b in brands}
    return [p for p in products if p.make.lower() in wanted]


def recommend(conn: psycopg.Connection, req: Requirements, *, top_n: int = DEFAULT_TOP_N,
              include_over_budget: bool = False, criteria: SearchCriteria | None = None,
              above_budget: bool = False, screen_size: str | None = None,
              already_shown: Collection[Family] = ()) -> RecommendationResult:
    """`screen_size` (small, medium, large) filters laptops by screen. When no product of that
    size fits, the search runs again without it and says so (size_relaxed): a customer is better
    served by a near match than by "nothing fits" over a soft preference.

    `already_shown`: the customer asked for more options, so these product families are left out
    (see _more)."""
    if already_shown:
        size = screen_size if screen_size in SIZE_BANDS else None
        return replace(_more(conn, req, size, already_shown, top_n), screen_size=size)
    options = dict(top_n=top_n, include_over_budget=include_over_budget, criteria=criteria,
                   above_budget=above_budget)
    result = _sized_search(conn, req, screen_size, options)
    size = screen_size if screen_size in SIZE_BANDS and not result.size_relaxed else None
    return replace(result, next_step=_next_step(conn, req, result, size))


def _next_step(conn: psycopg.Connection, req: Requirements, result: RecommendationResult,
               size: str | None) -> tuple[Decimal, int] | None:
    criteria, budget = result.criteria, result.criteria.max_price_aed
    if budget is None or not result.items:
        return None
    best = max(r.fit_score for r in result.items)
    filters = dict(criteria.catalog_filters(), max_price=budget * NEXT_STEP_LIMIT)
    better = [(p.price, len(specs_met(p, criteria.recommended)))
              for p in _brand_filter(_find(conn, size, **filters, limit=1000), req.brand_preferences)
              if p.price > budget and not (criteria.not_on_macos and p.is_mac)]
    return min((step for step in better if step[1] > best), default=None, key=lambda step: (step[0], -step[1]))


def _sized_search(conn: psycopg.Connection, req: Requirements, screen_size: str | None,
                  options: dict) -> RecommendationResult:
    if screen_size not in SIZE_BANDS:
        return _search(conn, req, size=None, **options)
    sized = _search(conn, req, size=screen_size, **options)
    if sized.items and sized.status != "over_budget_only":
        return replace(sized, screen_size=screen_size)
    # The budget is a harder limit than the size: when only an over-budget product has the
    # requested size, products of other sizes within the budget come first. Otherwise the
    # customer would be told that nothing fits the budget, which is not true (safety #13).
    plain = _search(conn, req, size=None, **options)
    if plain.items and (plain.status == "ok" or not sized.items):
        return replace(plain, screen_size=screen_size, size_relaxed=True)
    return replace(sized, screen_size=screen_size)


def _more(conn: psycopg.Connection, req: Requirements, size: str | None,
          already_shown: Collection[Family], top_n: int) -> RecommendationResult:
    """The next products the customer has not seen (user session, 2026-12-25): first the rest within
    the budget, best fit first. When fewer than `top_n` are left, one product at most 15% above
    the budget is added (problem brief, criterion 9). When none is left within the budget, the most
    affordable ones above it are shown, whatever their price. Every product above the budget is
    labeled with how much it is over. When nothing is left at all, the status is "no_more"."""
    criteria = build_criteria(req)
    priorities = [p for p in req.priorities if p in _RANKABLE_PRIORITIES]
    ignored = [p for p in req.priorities if p not in _RANKABLE_PRIORITIES]
    unlimited = dict(criteria.catalog_filters(), max_price=None)
    unseen = [p for p in _brand_filter(_find(conn, size, **unlimited, limit=1000), req.brand_preferences)
              if family(p) not in already_shown]
    budget = criteria.max_price_aed
    within = [p for p in unseen if budget is None or p.price <= budget]
    status: Status = "ok" if within else "above_budget" if unseen else "no_more"
    picked = rank(within, criteria, priorities, top_n)
    if budget is not None and len(picked) < top_n:
        names = {family(p) for p in picked}
        limit = budget * OVER_BUDGET_LIMIT if picked else None
        above = [p for p in unseen if p.price > budget and family(p) not in names
                 and (limit is None or p.price <= limit)]
        room = 1 if picked else top_n
        picked += rank(_cheapest_families(above, room), criteria, priorities, room)
    return RecommendationResult(status, [_recommendation(p, criteria) for p in picked], criteria, ignored,
                                more=True)


def _cheapest_families(products: list[Product], top_n: int) -> list[Product]:
    """The cheapest product of each family, for the `top_n` cheapest families."""
    cheapest: dict[Family, Product] = {}
    for product in sorted(products, key=lambda p: (p.price, p.id)):
        cheapest.setdefault(family(product), product)
    return list(cheapest.values())[:top_n]


def _search(conn: psycopg.Connection, req: Requirements, *, size: str | None, top_n: int,
            include_over_budget: bool, criteria: SearchCriteria | None,
            above_budget: bool) -> RecommendationResult:
    """`above_budget`: the customer asked to see products above their budget (decision #12 in the
    problem brief). Then the most affordable suitable products above the budget are shown, each
    labeled with how much it is over; the one-product, 15% limit does not apply."""
    criteria = criteria or build_criteria(req)
    priorities = [p for p in req.priorities if p in _RANKABLE_PRIORITIES]
    ignored = [p for p in req.priorities if p not in _RANKABLE_PRIORITIES]
    filters = criteria.catalog_filters()
    budget = criteria.max_price_aed

    if above_budget and budget is not None:
        above = [p for p in _brand_filter(_find(conn, size, **dict(filters, max_price=None), limit=1000),
                                          req.brand_preferences) if p.price > budget]
        # The cheapest product of each family, so the lowest price shown is the one the
        # "start at" note gave.
        cheapest = _cheapest_families(above, top_n)
        items = [_recommendation(p, criteria) for p in rank(cheapest, criteria, priorities, top_n)]
        return RecommendationResult("above_budget" if items else "no_match", items, criteria, ignored)

    in_budget = _brand_filter(_find(conn, size, **filters, limit=1000), req.brand_preferences)
    items = [_recommendation(p, criteria) for p in rank(in_budget, criteria, priorities, top_n)]

    # Over-budget option: only with a known budget, and only when nothing fits or when asked.
    if budget is not None and (not items or include_over_budget):
        stretch = dict(filters, max_price=(budget * OVER_BUDGET_LIMIT).quantize(Decimal("0.01")))
        over = [p for p in _brand_filter(_find(conn, size, **stretch, limit=1000), req.brand_preferences)
                if p.price > budget]
        best = rank(over, criteria, priorities, top_n=1)
        if best and family(best[0]) not in {family(r.product) for r in items}:
            items.append(_recommendation(best[0], criteria))

    if items:
        status: Status = "ok" if any(r.over_budget_by_aed is None for r in items) else "over_budget_only"
    elif req.brand_preferences and _find(conn, size, **filters, limit=1000):
        status = "brand_not_available"  # products exist, just not in the requested brand
    else:
        status = "no_match"
    lowest = None
    if status == "no_match" and budget is not None:
        suitable = _brand_filter(_find(conn, size, **dict(filters, max_price=None), limit=1000),
                                 req.brand_preferences)
        lowest = min((p.price for p in suitable), default=None)
    return RecommendationResult(status, items, criteria, ignored, lowest)
