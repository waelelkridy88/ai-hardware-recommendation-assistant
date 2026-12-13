"""Evaluation harness for requirement extraction.

Runs every scenario in eval/scenarios.yaml through one or more models,
scores each expected field (rules are documented in the scenarios.yaml header),
prints a summary, and saves raw results to eval/results/ as JSON Lines.

Usage:
    uv run eval/run_extraction_eval.py --model qwen2.5:1.5b
    uv run eval/run_extraction_eval.py --model qwen2.5:1.5b --model qwen3:4b-instruct-2507-q4_K_M
    uv run eval/run_extraction_eval.py --model qwen2.5:1.5b --ids 11 14 31
    uv run eval/run_extraction_eval.py --model qwen2.5:1.5b --prompt v2-baseline --scenarios eval/holdout.yaml
"""

import argparse
import json
import sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path

import yaml

from hw_assistant.extraction import DEFAULT_PROMPT_VERSION, PROMPTS, Requirements, extract

EVAL_DIR = Path(__file__).parent
SCALAR_FIELDS = ("scope", "out_of_scope_reason", "budget_currency", "form_factor", "reply_language")
NUMBER_FIELDS = ("budget_amount", "max_weight_kg", "min_battery_hours")
MUST_INCLUDE_FIELDS = {
    "missing_info_must_include": "missing_info",
    "priorities_must_include": "priorities",
}


def score(expected: dict, got: Requirements) -> dict[str, tuple[bool, object, object]]:
    """Return {field: (passed, expected_value, actual_value)} for every scored field."""
    results: dict[str, tuple[bool, object, object]] = {}

    for field in SCALAR_FIELDS:
        if field in expected:
            want, actual = expected[field], getattr(got, field)
            options = want if isinstance(want, list) else [want]
            results[field] = (actual in options, want, actual)

    for field in NUMBER_FIELDS:
        if field in expected:
            want, actual = expected[field], getattr(got, field)
            passed = (want is None and actual is None) or (
                want is not None and actual is not None and float(want) == float(actual)
            )
            results[field] = (passed, want, actual)

    if "use_cases_required" in expected:
        required = set(expected["use_cases_required"])
        allowed = required | set(expected.get("use_cases_optional", []))
        actual = set(got.use_cases)
        results["use_cases"] = (required <= actual <= allowed, sorted(required), sorted(actual))

    for key, field in MUST_INCLUDE_FIELDS.items():
        if key in expected:
            want, actual = set(expected[key]), set(getattr(got, field))
            results[field] = (want <= actual, sorted(want), sorted(actual))

    if "brand_preferences" in expected:
        want = {b.lower() for b in expected["brand_preferences"]}
        actual = {b.lower() for b in got.brand_preferences}
        results["brand_preferences"] = (want == actual, sorted(want), sorted(actual))

    return results


def run_model(model: str, scenarios: list[dict], num_predict: int, prompt_version: str) -> list[dict]:
    print(f"\n=== {model} (prompt {prompt_version}) ===")
    print("Warm-up call (loads the model; not measured)...", flush=True)
    extract(model, "hello", num_predict=20, prompt_version=prompt_version)

    records = []
    for scenario in scenarios:
        message = "\n".join(scenario["turns"])
        result = extract(model, message, num_predict=num_predict, prompt_version=prompt_version)
        fields = score(scenario["expected"], result.requirements) if result.requirements else {}
        passed = result.requirements is not None and all(ok for ok, _, _ in fields.values())

        status = "PASS" if passed else ("INVALID" if result.error else "FAIL")
        print(f"  #{scenario['id']:>2} {status:<7} {result.seconds:5.1f}s {result.output_tokens:>4} tok", flush=True)

        records.append({
            "id": scenario["id"],
            "category": scenario.get("category", "in_scope"),
            "lang": scenario.get("lang"),
            "dialect": scenario.get("dialect"),
            "model": model,
            "prompt_version": prompt_version,
            "passed": passed,
            "error": result.error,
            "fields": {k: {"passed": ok, "expected": e, "actual": a} for k, (ok, e, a) in fields.items()},
            "output": result.requirements.model_dump() if result.requirements else None,
            "raw_output": result.raw_output,
            "seconds": round(result.seconds, 2),
            "prompt_tokens": result.prompt_tokens,
            "output_tokens": result.output_tokens,
            "load_seconds": round(result.load_seconds, 2),
        })
    return records


def print_summary(model: str, records: list[dict]) -> None:
    total = len(records)
    passed = sum(r["passed"] for r in records)
    invalid = sum(r["error"] is not None for r in records)
    seconds = sorted(r["seconds"] for r in records)

    print(f"\n--- Summary: {model} ---")
    print(f"Scenarios fully passed: {passed}/{total} ({passed / total:.0%})   invalid JSON: {invalid}")
    print(f"Latency: avg {sum(seconds) / total:.1f}s   max {seconds[-1]:.1f}s   "
          f"avg output tokens {sum(r['output_tokens'] for r in records) / total:.0f}")

    field_stats: dict[str, list[bool]] = defaultdict(list)
    group_stats: dict[str, list[bool]] = defaultdict(list)
    for r in records:
        for field, f in r["fields"].items():
            field_stats[field].append(f["passed"])
        group_stats[f"category={r['category']}"].append(r["passed"])
        group_stats[f"lang={r['lang']}" + (f"/{r['dialect']}" if r["dialect"] else "")].append(r["passed"])

    print("\nPer field:")
    for field, oks in sorted(field_stats.items()):
        print(f"  {field:<20} {sum(oks):>2}/{len(oks):<2} {sum(oks) / len(oks):>5.0%}")
    print("\nPer group:")
    for group, oks in sorted(group_stats.items()):
        print(f"  {group:<28} {sum(oks):>2}/{len(oks):<2} {sum(oks) / len(oks):>5.0%}")

    failures = [r for r in records if not r["passed"]]
    if failures:
        print("\nFailures:")
        for r in failures:
            if r["error"]:
                print(f"  #{r['id']}: {r['error']}")
                continue
            for field, f in r["fields"].items():
                if not f["passed"]:
                    print(f"  #{r['id']} {field}: expected {f['expected']}  got {f['actual']}")


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")  # Arabic text in a Windows console or redirected file

    parser = argparse.ArgumentParser(description="Evaluate requirement extraction on eval/scenarios.yaml")
    parser.add_argument("--model", action="append", required=True, help="Ollama model name; repeat for several")
    parser.add_argument("--ids", type=int, nargs="*", help="Run only these scenario ids")
    parser.add_argument("--num-predict", type=int, default=300, help="Maximum output tokens per call")
    parser.add_argument("--prompt", default=DEFAULT_PROMPT_VERSION, choices=sorted(PROMPTS), help="System prompt version")
    parser.add_argument("--scenarios", type=Path, default=EVAL_DIR / "scenarios.yaml", help="Scenario file (YAML)")
    args = parser.parse_args()

    scenarios = yaml.safe_load(args.scenarios.read_text(encoding="utf-8"))
    if args.ids:
        scenarios = [s for s in scenarios if s["id"] in set(args.ids)]

    results_dir = EVAL_DIR / "results"
    results_dir.mkdir(exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")

    for model in args.model:
        records = run_model(model, scenarios, args.num_predict, args.prompt)
        model_name = model.replace(':', '_').replace('/', '_')
        out_file = results_dir / f"{model_name}-{args.prompt}-{args.scenarios.stem}-{stamp}.jsonl"
        with out_file.open("w", encoding="utf-8") as f:
            for record in records:
                f.write(json.dumps(record, ensure_ascii=False) + "\n")
        print_summary(model, records)
        print(f"\nRaw results: {out_file.relative_to(EVAL_DIR.parent)}")


if __name__ == "__main__":
    main()
