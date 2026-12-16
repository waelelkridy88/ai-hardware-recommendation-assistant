"""Try the recommendation pipeline on 5 customer scenarios and see every step.

    uv run scripts/try_recommendations.py              # fast: uses the known requirements
    uv run scripts/try_recommendations.py --with-llm   # full: the local LLM reads each message (~25 s each)
    uv run scripts/try_recommendations.py --only 2     # one scenario

Pipeline shown for each scenario:
    customer message -> requirements (Phase 1) -> search criteria (Phase 3)
                     -> ranked recommendations from the catalog (Phases 2 and 4)

Try changing a budget, a use case or a priority below, run again, and see what changes.
"""

import argparse
import sys

from hw_assistant.catalog import connect
from hw_assistant.extraction import extract
from hw_assistant.ranking import recommend
from hw_assistant.schema import Requirements

MODEL = "qwen3:4b-instruct-2507-q4_K_M"


def requirements(**fields) -> Requirements:
    base = dict(
        scope="in_scope", out_of_scope_reason=None, use_cases=[], budget_amount=None,
        budget_currency=None, form_factor="any", reply_language="en", brand_preferences=[],
        priorities=[], max_weight_kg=None, min_battery_hours=None, missing_info=[],
    )
    base.update(fields)
    return Requirements(**base)


SCENARIOS = [
    {
        "title": "Student, Gulf Arabic, budget in AED",
        "message": "ابغى لابتوب للجامعة، ميزانيتي ٢٥٠٠ درهم",
        "known": requirements(use_cases=["study"], budget_amount=2500, budget_currency="AED",
                              form_factor="laptop", reply_language="ar"),
    },
    {
        "title": "Video editor, budget in US dollars (converted to AED)",
        "message": "I edit 4K YouTube videos. My budget is $2000, laptop or desktop is fine.",
        "known": requirements(use_cases=["video_editing"], budget_amount=2000, budget_currency="USD"),
    },
    {
        "title": "Frequent traveller: light laptop first",
        "message": "I travel a lot for work. I need a light laptop, max 1.3 kg, for office apps. Budget 6000 AED.",
        "known": requirements(use_cases=["office"], budget_amount=6000, budget_currency="AED",
                              form_factor="laptop", max_weight_kg=1.3, priorities=["portability"]),
    },
    {
        "title": "Budget just below the cheapest product (over-budget rule)",
        "message": "I'm a school student, I need a computer for homework. I only have 1500 dirhams.",
        "known": requirements(use_cases=["study"], budget_amount=1500, budget_currency="AED"),
    },
    {
        "title": "Budget too low for the request (no suitable product)",
        "message": "I want a gaming laptop to play new games, budget 2000 AED.",
        "known": requirements(use_cases=["gaming"], budget_amount=2000, budget_currency="AED",
                              form_factor="laptop"),
    },
]


def show_requirements(r: Requirements) -> None:
    budget = f"{r.budget_amount:g} {r.budget_currency or 'AED'}" if r.budget_amount is not None else "not given"
    print(f"  use cases: {', '.join(r.use_cases) or '(none)'} | budget: {budget} | device: {r.form_factor}"
          f" | priorities: {', '.join(r.priorities) or '-'} | max weight: {r.max_weight_kg or '-'}")


def show_result(result) -> None:
    c = result.criteria
    m, rec = c.minimum, c.recommended
    print(f"  minimum:     CPU tier {m.cpu_tier}, GPU tier {m.gpu_tier}, {m.ram_gb} GB RAM, {m.storage_gb} GB storage")
    print(f"  recommended: CPU tier {rec.cpu_tier}, GPU tier {rec.gpu_tier}, {rec.ram_gb} GB RAM, {rec.storage_gb} GB storage")
    if c.budget_converted_from:
        amount, currency = c.budget_converted_from
        print(f"  budget: {amount:,} {currency} = {c.max_price_aed:,} AED (tell the customer)")
    elif c.max_price_aed is not None:
        print(f"  budget: {c.max_price_aed:,} AED")
    if c.unsupported or result.ignored_priorities:
        print(f"  not checked (no catalog data): {', '.join(c.unsupported + result.ignored_priorities)}")

    print(f"\n  STATUS: {result.status}")
    if not result.items:
        print("  -> no suitable product: the assistant must say so, not invent one (criterion 10).")
    for n, item in enumerate(result.items, 1):
        p = item.product
        if item.over_budget_by_aed is not None:
            note = f"OVER BUDGET by {item.over_budget_by_aed:,} AED (labeled)"
        elif item.under_budget_by_aed is not None:
            note = f"{item.under_budget_by_aed:,} AED under budget"
        else:
            note = "no budget given"
        weight = f", {p.weight_kg} kg" if p.weight_kg is not None else ""
        print(f"  {n}. {p.name} ({p.type}) - {p.price:,} AED - {note}")
        print(f"     {p.specs}{weight}")
        print(f"     fit {item.fit_score}/4 recommended specs: {', '.join(item.recommended_specs_met) or 'none'}"
              f" | stock {p.stock} | code {p.code}")


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")  # Arabic text in the Windows console
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--with-llm", action="store_true", help="extract requirements with the local LLM")
    parser.add_argument("--only", type=int, choices=range(1, len(SCENARIOS) + 1), help="run one scenario")
    args = parser.parse_args()

    conn = connect()
    for number, scenario in enumerate(SCENARIOS, 1):
        if args.only and number != args.only:
            continue
        print("=" * 100)
        print(f"Scenario {number}: {scenario['title']}")
        print(f"  customer: {scenario['message']}")

        if args.with_llm:
            result = extract(MODEL, scenario["message"])
            if result.requirements is None:
                print(f"  LLM output could not be parsed: {result.error}")
                continue
            req = result.requirements
            print(f"\n[Phase 1] requirements extracted by the LLM in {result.seconds:.1f} s:")
        else:
            req = scenario["known"]
            print("\n[Phase 1] requirements (known answer; add --with-llm to extract them live):")
        show_requirements(req)
        if req.scope != "in_scope":
            print(f"  scope is {req.scope}: no product search.")
            continue

        print("\n[Phases 3-4] search criteria and recommendations:")
        show_result(recommend(conn, req))
    print("=" * 100)
    conn.close()


if __name__ == "__main__":
    main()
