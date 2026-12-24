"""Score the keyword-only extraction (keyword_baseline.py) with the same rules as the LLM.

    uv run eval/run_keyword_baseline.py                                  the 32 tuning scenarios
    uv run eval/run_keyword_baseline.py --scenarios eval/holdout.yaml    the 12 held-out scenarios

It needs no model and no database, and takes about a second.
"""

import argparse
import json
import sys
import time
from datetime import datetime
from pathlib import Path

import yaml
from keyword_baseline import extract_with_keywords
from run_extraction_eval import EVAL_DIR, print_summary, score


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--scenarios", type=Path, default=EVAL_DIR / "scenarios.yaml")
    args = parser.parse_args()

    records = []
    for s in yaml.safe_load(args.scenarios.read_text(encoding="utf-8")):
        start = time.perf_counter()
        got = extract_with_keywords("\n".join(s["turns"]))
        seconds = time.perf_counter() - start
        fields = score(s["expected"], got)
        records.append({
            "id": s["id"], "category": s.get("category", "in_scope"), "lang": s.get("lang"),
            "dialect": s.get("dialect"), "model": "keywords", "passed": all(ok for ok, _, _ in fields.values()),
            "error": None, "seconds": seconds, "output_tokens": 0, "output": got.model_dump(),
            "fields": {k: {"passed": ok, "expected": e, "actual": a} for k, (ok, e, a) in fields.items()},
        })
    print_summary("keywords", records)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    out = EVAL_DIR / "results" / f"keywords-{args.scenarios.stem}-{stamp}.jsonl"
    out.parent.mkdir(exist_ok=True)
    out.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in records), encoding="utf-8")
    print(f"\nRaw results: {out.relative_to(EVAL_DIR.parent)}")


if __name__ == "__main__":
    main()
