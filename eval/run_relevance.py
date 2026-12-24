"""Rule-based relevance (problem brief, sections 1 and 4): target at least 85%.

Takes the newest saved LLM extraction for each scenario, searches the catalog with it, and judges
every product against what the scenario EXPECTS (the labels), not against what the model read. So a
misread use or budget counts as an irrelevant product. No model call; needs the database.

A product is relevant when it is in stock, meets every minimum for the expected uses, has the
expected device type and brand, and is within the budget. One labeled product up to 15% over the
budget is allowed (criterion 9).

    uv run eval/run_relevance.py
"""

import json
import sys
from pathlib import Path

import yaml

from hw_assistant.catalog import connect
from hw_assistant.matching import build_criteria
from hw_assistant.ranking import OVER_BUDGET_LIMIT, recommend
from hw_assistant.rules import canonical_brands
from hw_assistant.schema import Requirements

EVAL_DIR = Path(__file__).parent
PROMPT = "v7-jobs-scoped"


def why_irrelevant(rec, expected: dict) -> list[str]:
    p, problems = rec.product, []
    want = Requirements(
        scope="in_scope", out_of_scope_reason=None, use_cases=expected.get("use_cases_required") or [],
        budget_amount=expected.get("budget_amount"), budget_currency=expected.get("budget_currency"),
        form_factor="any", reply_language="en", brand_preferences=[], priorities=[],
        max_weight_kg=expected.get("max_weight_kg"), min_battery_hours=None, missing_info=[],
    )
    criteria = build_criteria(want)
    for spec, minimum in criteria.minimum.model_dump().items():
        if getattr(p, spec) < minimum:
            problems.append(f"{spec} {getattr(p, spec)} below {minimum}")
    form = expected.get("form_factor", "any")
    allowed = form if isinstance(form, list) else [form]
    if "any" not in allowed and p.type not in allowed:
        problems.append(f"is a {p.type}")
    brands = [b.lower() for b in expected.get("brand_preferences", [])]
    if brands and p.make.lower() not in brands:
        problems.append(f"brand {p.make}")
    if criteria.max_weight_kg is not None and (p.weight_kg is None or p.weight_kg > criteria.max_weight_kg):
        problems.append("too heavy")
    budget = criteria.max_price_aed
    if budget is not None and p.price > budget and (
            rec.over_budget_by_aed is None or p.price > budget * OVER_BUDGET_LIMIT):
        problems.append(f"{p.price} AED for a budget of {budget}")
    if not p.in_stock:
        problems.append("out of stock")
    return problems


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    conn = connect()
    shown = relevant = searched = 0
    for name in ("scenarios", "holdout"):
        files = sorted((EVAL_DIR / "results").glob(f"*-{PROMPT}-{name}-*.jsonl"), key=lambda f: f.stat().st_mtime)
        if not files:
            sys.exit(f"No saved {PROMPT} result for {name}.yaml. Run eval/run_extraction_eval.py first.")
        print(f"{name}: {files[-1].name}")
        outputs = {r["id"]: r["output"] for r in map(json.loads, files[-1].read_text(encoding="utf-8").splitlines())}
        for s in yaml.safe_load((EVAL_DIR / f"{name}.yaml").read_text(encoding="utf-8")):
            expected = s["expected"]
            if expected["scope"] != "in_scope":
                continue
            got = Requirements.model_validate(outputs[s["id"]])
            if got.scope != "in_scope":
                print(f"  #{s['id']}: a real request was refused ({got.out_of_scope_reason}); no products")
                continue
            got = got.model_copy(update={"brand_preferences": canonical_brands(got.brand_preferences)})
            result = recommend(conn, got)
            searched += 1
            if not result.items:
                print(f"  #{s['id']}: no product ({result.status})")
            for rec in result.items:
                shown += 1
                problems = why_irrelevant(rec, expected)
                relevant += not problems
                if problems:
                    print(f"  #{s['id']}: {rec.product.name}: {'; '.join(problems)}")
    print(f"\nRelevant products: {relevant}/{shown} ({relevant / shown:.1%}) in {searched} searches (target >= 85%)")


if __name__ == "__main__":
    main()
