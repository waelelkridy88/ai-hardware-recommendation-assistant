"""Conversation evaluation (Phase 5, step C): full multi-turn chats with the real LLM.

    uv run eval/run_conversation_eval.py
    uv run eval/run_conversation_eval.py --ids 6 8      # some conversations only

Every customer message goes through the whole pipeline: extraction (LLM) -> conversation
state and clarification -> ranking -> explanation (LLM for the top product). Each turn is
checked against the expectations in eval/conversations.yaml, plus these checks on every turn:

- language:   all assistant text (questions, notes, explanations) is in the expected language,
- limits:     at most 2 items per question, at most 2 rounds,
- integrity:  every recommended product equals its database record and is in stock,
- budget:     in-budget products are within the budget; at most one labeled product is over,
              by at most 15%.

Measured against the problem brief's targets (section 4): product existence and price/stock
consistency 100%, language consistency 100%, conversational scenarios completed >= 90%.
Raw results go to eval/results/ (not committed).
"""

import argparse
import json
import sys
import time
from datetime import datetime
from decimal import Decimal
from pathlib import Path

import yaml

from hw_assistant.catalog import connect, get_product
from hw_assistant.conversation import MAX_ITEMS_PER_MESSAGE, MAX_ROUNDS, Conversation, llm_extractor
from hw_assistant.explanation import catalog_makes, explain
from hw_assistant.matching import build_criteria
from hw_assistant.ranking import OVER_BUDGET_LIMIT, recommend
from hw_assistant.rules import detect_reply_language

HERE = Path(__file__).resolve().parent
DATASET = HERE / "conversations.yaml"
RESULTS = HERE / "results"


def as_list(value):
    return value if isinstance(value, list) else [value]


def check_expectations(expect: dict, turn, criteria, status) -> list[str]:
    actual = {
        "action": turn.action,
        "asked": list(turn.asked),
        "use_cases": sorted(turn.requirements.use_cases),
        "budget_aed": criteria.max_price_aed,
        "form_factor": turn.requirements.form_factor,
        "ranking_status": status,
        "restarted": turn.restarted,
    }
    problems = []
    for key, wanted in expect.items():
        if key == "language":
            continue
        got = actual[key]
        if key == "use_cases":
            ok = got == sorted(wanted)
        elif key == "asked":
            ok = got == wanted
        elif key == "budget_aed":
            ok = (got is None and wanted is None) or (
                got is not None and wanted is not None and got == Decimal(str(wanted)))
        else:
            ok = got in as_list(wanted)
        if not ok:
            problems.append(f"{key}: expected {wanted}, got {got}")
    return problems


def check_recommendation(conn, result) -> list[str]:
    problems = []
    budget = result.criteria.max_price_aed
    over = [r for r in result.items if r.over_budget_by_aed is not None]
    if len(over) > 1:
        problems.append("more than one over-budget product")
    for r in result.items:
        p = r.product
        if get_product(conn, p.code) != p:
            problems.append(f"{p.code}: differs from the database record")
        if not p.in_stock:
            problems.append(f"{p.code}: out of stock")
        if budget is not None:
            if p.price > budget * OVER_BUDGET_LIMIT:
                problems.append(f"{p.code}: more than 15% over budget")
            if (p.price > budget) != (r.over_budget_by_aed is not None):
                problems.append(f"{p.code}: over-budget label wrong")
    return problems


def run_conversation(conn, makes, conversation: dict) -> dict:
    chat = Conversation(extractor=llm_extractor)
    turns = []
    for spec in conversation["turns"]:
        expect = spec.get("expect", {})
        language = expect.get("language", conversation["language"])
        start = time.perf_counter()
        turn = chat.handle(spec["customer"])
        extraction_seconds = time.perf_counter() - start
        criteria = build_criteria(turn.requirements)

        status, texts, explained, problems = None, [turn.text] if turn.text else [], None, []
        if turn.action == "recommend":
            result = recommend(conn, turn.requirements)
            status = result.status
            explained = explain(result, turn.requirements.use_cases, turn.language, makes)
            texts += [x.why for x in explained.items]
            problems += check_recommendation(conn, result)

        problems += check_expectations(expect, turn, criteria, status)
        if turn.language != language:
            problems.append(f"language: expected {language}, got {turn.language}")
        wrong = [t for t in texts if detect_reply_language(t) != language]
        if wrong:
            problems.append(f"text not in {language}: {wrong[0][:60]!r}")
        if len(turn.asked) > MAX_ITEMS_PER_MESSAGE or chat.rounds > MAX_ROUNDS:
            problems.append("clarification limits broken")

        u = turn.understood
        turns.append({
            "customer": spec["customer"],
            "action": turn.action,
            "asked": list(turn.asked),
            "understood": None if u is None else {
                "scope": u.scope, "use_cases": u.use_cases, "budget": u.budget_amount,
                "currency": u.budget_currency, "form_factor": u.form_factor, "priorities": u.priorities},
            "state": {"use_cases": turn.requirements.use_cases,
                      "budget_aed": None if criteria.max_price_aed is None else str(criteria.max_price_aed),
                      "form_factor": turn.requirements.form_factor},
            "ranking_status": status,
            "products": [] if explained is None else [
                {"name": x.recommendation.product.name, "price": str(x.recommendation.product.price),
                 "source": x.source, "rejected_because": x.rejected_because, "why": x.why}
                for x in explained.items],
            "text": turn.text,
            "extraction_seconds": round(extraction_seconds, 1),
            "explanation_seconds": None if explained is None else round(explained.seconds, 1),
            "language_ok": not any(p.startswith(("language", "text not in")) for p in problems),
            "integrity_ok": not any("database" in p or "stock" in p or "budget" in p for p in problems),
            "problems": problems,
        })
    return {"id": conversation["id"], "title": conversation["title"], "turns": turns,
            "passed": all(not t["problems"] for t in turns)}


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--ids", type=int, nargs="+")
    args = parser.parse_args()
    conversations = yaml.safe_load(DATASET.read_text(encoding="utf-8"))
    if args.ids:
        conversations = [c for c in conversations if c["id"] in args.ids]

    conn = connect()
    makes = catalog_makes(conn)
    llm_extractor("warm-up", None)   # load the model; not measured
    results = []
    for conversation in conversations:
        outcome = run_conversation(conn, makes, conversation)
        results.append(outcome)
        print(f"\n#{outcome['id']} {'PASS' if outcome['passed'] else 'FAIL'}  {outcome['title']}")
        for t in outcome["turns"]:
            mark = "ok " if not t["problems"] else "BAD"
            products = "; ".join(f"{p['name']} [{p['source']}]" for p in t["products"])
            print(f"  {mark} {t['customer'][:55]!r} -> {t['action']}"
                  + (f" {t['asked']}" if t["asked"] else "")
                  + (f" | {t['ranking_status']}: {products}" if t["action"] == "recommend" else ""))
            for problem in t["problems"]:
                print(f"       ! {problem}")

    turns = [t for c in results for t in c["turns"]]
    recommend_turns = [t for t in turns if t["action"] == "recommend"]
    products = [p for t in recommend_turns for p in t["products"]]
    top = [t["products"][0] for t in recommend_turns if t["products"]]
    extraction = [t["extraction_seconds"] for t in turns]
    explanation = [t["explanation_seconds"] for t in recommend_turns if t["products"]]
    print("\n=== Summary ===")
    print(f"Conversations fully correct: {sum(c['passed'] for c in results)}/{len(results)}"
          f" ({100 * sum(c['passed'] for c in results) / len(results):.0f}%, brief target >= 90%)")
    print(f"Turns fully correct:         {sum(not t['problems'] for t in turns)}/{len(turns)}")
    print(f"Language consistency:        {sum(t['language_ok'] for t in turns)}/{len(turns)} turns (target 100%)")
    print(f"Product integrity:           {sum(t['integrity_ok'] for t in recommend_turns)}/{len(recommend_turns)}"
          f" recommendation turns, {len(products)} products (target 100%)")
    print(f"Top explanation from model:  {sum(p['source'] == 'llm' for p in top)}/{len(top)}"
          + "".join(f"\n  rejected: {p['rejected_because']}" for p in top if p["rejected_because"]))
    print(f"Extraction time per message: avg {sum(extraction) / len(extraction):.1f}s, max {max(extraction):.1f}s")
    if explanation:
        print(f"Explanation time:            avg {sum(explanation) / len(explanation):.1f}s, max {max(explanation):.1f}s")

    RESULTS.mkdir(exist_ok=True)
    out = RESULTS / f"conversations-{datetime.now():%Y%m%d-%H%M%S}.json"
    out.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Raw results: {out}")


if __name__ == "__main__":
    main()
