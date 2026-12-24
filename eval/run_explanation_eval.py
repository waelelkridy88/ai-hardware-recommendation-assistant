"""Compare explanation prompt versions on a fixed set of cases (Phase 5, step B).

    uv run eval/run_explanation_eval.py                          # all versions
    uv run eval/run_explanation_eval.py --versions v2-strengths

Each case explains one chosen product (the one with a known weakness where there is one), in
English and Arabic, with the real catalog and the local LLM. Automatic measures:

- llm used:  the model's text passed the validator (otherwise the template was shown),
- rejected:  why the validator replaced it,
- latency,
- limit words: words about weaknesses or consequences in the MODEL's own text. In v2 the model
  must not write about limits at all (code adds the note), so any hit is a rule break. In v1 a
  hit is where exaggeration can happen ("only enough for small files"),
- names a fact:  the shown text names a real value or part name (Phase 7, step C),
- weak spec praised:  the shown text talks about a spec that is below the recommended level,
  which the note right after it contradicts.

"template" and "benefits" are written by code without the model: what a prompt must beat to be
worth its time.

The texts are printed for human review: the validator cannot judge tone or vague claims.
Raw results go to eval/results/ (not committed).
"""

import argparse
import json
import re
import sys
from dataclasses import replace
from datetime import datetime
from pathlib import Path

from hw_assistant.catalog import connect
from hw_assistant.conversation import empty_requirements
from hw_assistant.explanation import (
    BENEFITS_VERSION, PROMPTS, catalog_makes, explain, limitation_note, names_a_fact, praises_a_weak_spec, promises,
)
from hw_assistant.ranking import recommend

RESULTS = Path(__file__).resolve().parent / "results"

# (title, requirements, make of the product to explain, or None for the top product)
CASES = [
    ("gaming 5000, storage below recommended",
     dict(use_cases=["gaming"], budget_amount=5000, form_factor="laptop"), "MSI"),
    ("study 2500, RAM below recommended",
     dict(use_cases=["study"], budget_amount=2500, form_factor="laptop"), "HP"),
    ("office 4000, full fit", dict(use_cases=["office"], budget_amount=4000, form_factor="laptop"), None),
    ("video editing desktop 8000, full fit",
     dict(use_cases=["video_editing"], budget_amount=8000, form_factor="desktop"), None),
    ("programming 4000, two specs below",
     dict(use_cases=["programming"], budget_amount=4000, form_factor="laptop"), None),
    ("light office laptop, max 1.3 kg",
     dict(use_cases=["office"], budget_amount=6000, form_factor="laptop", max_weight_kg=1.3,
          priorities=["portability"]), None),
]

_LIMIT_WORDS = re.compile(
    r"\b(below|only|limited|not enough|slow|small files|large files|however|but|lack)\b"
    r"|أقل|محدود|فقط|لا يكفي|بطيء|قليلة|صغيرة|لكن|ولكن",
    re.IGNORECASE,
)


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser()
    parser.add_argument("--versions", nargs="+", default=["template", BENEFITS_VERSION, *PROMPTS],
                        choices=["template", BENEFITS_VERSION, *PROMPTS])
    args = parser.parse_args()
    conn = connect()
    makes = catalog_makes(conn)
    rows = []

    for version in args.versions:
        print(f"\n=== {version} ===")
        for title, fields, make in CASES:
            for language in ("en", "ar"):
                req = empty_requirements(language).model_copy(update=dict(fields, budget_currency="AED"))
                result = recommend(conn, req)
                items = sorted(result.items, key=lambda i: i.product.make != make) if make else result.items
                explained = explain(replace(result, items=items[:1]), req.use_cases, language, makes,
                                    **({"llm_items": 0, "version": "v2-strengths"} if version == "template"
                                       else {"version": version}))
                x = explained.items[0]
                note = limitation_note(x.recommendation, language, result.criteria.recommended)
                model_text = x.why[: len(x.why) - len(note)] if version != "v1-list" and note else x.why
                limit_hits = _LIMIT_WORDS.findall(model_text) if x.source == "llm" else []
                rows.append({
                    "version": version, "case": title, "language": language,
                    "product": x.recommendation.product.name, "source": x.source,
                    "rejected_because": x.rejected_because, "error": explained.error,
                    "seconds": round(explained.seconds, 1), "limit_words": bool(limit_hits), "why": x.why,
                    "names_fact": names_a_fact(model_text, x.recommendation.product),
                    "promise": promises(model_text),
                    "weak_praised": praises_a_weak_spec(model_text, x.recommendation),
                })
                flag = (" LIMIT-WORDS" if limit_hits else "") + (
                    f" WEAK:{rows[-1]['weak_praised']}" if rows[-1]["weak_praised"] else "") + (
                    f" PROMISE:{rows[-1]['promise']}" if rows[-1]["promise"] else "")
                print(f"[{language}] {title} | {x.recommendation.product.name} | {explained.seconds:.1f}s "
                      f"| {x.source}{': ' + x.rejected_because if x.rejected_because else ''}{flag}\n     {x.why}")

    print("\n=== Summary ===")
    for version in args.versions:
        mine = [r for r in rows if r["version"] == version]
        used = sum(r["source"] == "llm" for r in mine)
        limits = sum(r["limit_words"] for r in mine)
        times = [r["seconds"] for r in mine]
        print(f"{version}: model text used {used}/{len(mine)} | limit words in model text {limits}/{used} "
              f"| names a fact {sum(r['names_fact'] for r in mine)}/{len(mine)} "
              f"| weak spec praised {sum(bool(r['weak_praised']) for r in mine)}/{len(mine)} "
              f"| unsupported promise {sum(bool(r['promise']) for r in mine)}/{len(mine)} "
              f"| avg {sum(times) / len(times):.1f}s, max {max(times):.1f}s")

    RESULTS.mkdir(exist_ok=True)
    out = RESULTS / f"explanation-{datetime.now():%Y%m%d-%H%M%S}.json"
    out.write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Raw results: {out}")


if __name__ == "__main__":
    main()
