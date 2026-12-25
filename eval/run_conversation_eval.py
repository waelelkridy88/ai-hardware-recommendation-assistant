"""Conversation evaluation (Phase 5, step C): full multi-turn chats with the real LLM.

    uv run eval/run_conversation_eval.py
    uv run eval/run_conversation_eval.py --ids 6 8      # some conversations only
    uv run eval/run_conversation_eval.py --prompt v5-compact   # another extraction prompt version

Every customer message goes through the whole pipeline: extraction (LLM) -> conversation
state and clarification -> ranking -> explanation (the default version). Each turn is
checked against the expectations in eval/conversations.yaml, plus these checks on every turn:

- language:   all assistant text (questions, notes, explanations) is in the expected language,
- limits:     at most 2 items per question, at most 2 rounds,
- integrity:  every recommended product equals its database record and is in stock,
- budget:     in-budget products are within the budget; at most one labeled product is over,
              by at most 15%.

Measured against the problem brief's targets (section 4): product existence and price/stock
consistency 100%, language consistency 100%, conversational scenarios completed >= 90%,
first words within 10 s.

Phase 6 adds two measures:
- timing as the customer sees it in the chat window: the first real words (the reply, or the
  product cards) and the complete answer (cards plus the checked explanation),
- concreteness: whether the top explanation names at least one fact of the product
  (a number, or a word from its processor or graphics name), instead of generic praise.
Raw results go to eval/results/ (not committed).
"""

import argparse
import json
import re
import sys
import time
from dataclasses import replace
from datetime import datetime
from decimal import Decimal
from pathlib import Path

import yaml
from keyword_baseline import extract_with_keywords

from hw_assistant.catalog import connect, get_product
from hw_assistant.conversation import OFFICE_ASSUMED, MAX_ITEMS_PER_MESSAGE, MAX_ROUNDS, Conversation
from hw_assistant.explanation import catalog_makes, explain, names_a_fact
from hw_assistant.extraction import DEFAULT_MODEL, DEFAULT_PROMPT_VERSION, PROMPTS, extract
from hw_assistant.matching import build_criteria
from hw_assistant.questions import answer_question
from hw_assistant.ranking import OVER_BUDGET_LIMIT, recommend
from hw_assistant.rules import detect_reply_language

HERE = Path(__file__).resolve().parent
DATASET = HERE / "conversations.yaml"
RESULTS = HERE / "results"


def concrete(why: str, product) -> bool:
    """The model's own words name a fact of this product: a number, or a word from its CPU or
    GPU name. The limitation note that code appends (" Note: ...") is not the model's, so it is cut off."""
    why = re.split(r" Note: | ملاحظة: ", why)[0]
    return names_a_fact(why, product)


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
        "office_assumed": OFFICE_ASSUMED[turn.language] in turn.text,
        "screen_size": turn.screen_size,
        "about_products": turn.question is not None,
    }
    problems = []
    for key, wanted in expect.items():
        if key == "language":
            continue
        got = actual[key]
        if key == "use_cases":
            # A list of lists means any of these sets is accepted (see #15).
            options = wanted if wanted and isinstance(wanted[0], list) else [wanted]
            ok = got in [sorted(option) for option in options]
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
    asked_above = result.status == "above_budget"   # the customer asked to see more (decision #12)
    if len(over) > 1 and not asked_above:
        problems.append("more than one over-budget product")
    for r in result.items:
        p = r.product
        if get_product(conn, p.code) != p:
            problems.append(f"{p.code}: differs from the database record")
        if not p.in_stock:
            problems.append(f"{p.code}: out of stock")
        if budget is not None:
            if p.price > budget * OVER_BUDGET_LIMIT and not asked_above:
                problems.append(f"{p.code}: more than 15% over budget")
            if (p.price > budget) != (r.over_budget_by_aed is not None):
                problems.append(f"{p.code}: over-budget label wrong")
    return problems


def run_conversation(conn, makes, conversation: dict, extractor) -> dict:
    chat = Conversation(extractor=extractor)
    turns = []
    for spec in conversation["turns"]:
        expect = spec.get("expect", {})
        language = expect.get("language", conversation["language"])
        start = time.perf_counter()
        turn = chat.handle(spec["customer"])
        extraction_seconds = time.perf_counter() - start
        criteria = build_criteria(turn.requirements)

        answer = None
        if turn.question:      # a question about the shown products, answered by the model
            answer = answer_question(turn.question, chat.last_shown, turn.requirements.use_cases,
                                     turn.language, makes)
            turn = replace(turn, text="\n".join(filter(None, [turn.text, answer.text])))
            extraction_seconds = time.perf_counter() - start

        status, texts, explained, problems = None, [turn.text] if turn.text else [], None, []
        first_words = extraction_seconds        # the reply, or the product cards (below)
        if turn.action == "recommend":
            start = time.perf_counter()
            result = recommend(conn, turn.requirements, above_budget=turn.above_budget,
                               screen_size=turn.screen_size, already_shown=turn.already_shown)
            first_words += time.perf_counter() - start
            status = result.status
            explained = explain(result, turn.requirements.use_cases, turn.language, makes)
            top = explained.items[0] if explained.items else None
            chat.record_result(status, None if top is None else {
                "name": top.recommendation.product.name, "fit": top.recommendation.fit_score,
                "why": top.why, "language": turn.language}, result)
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
                 "source": x.source, "rejected_because": x.rejected_because, "why": x.why,
                 "concrete": concrete(x.why, x.recommendation.product)}
                for x in explained.items],
            "text": turn.text,
            "answer": None if answer is None else {"source": answer.source, "rejected_because": answer.rejected_because},
            "extraction_seconds": round(extraction_seconds, 1),
            "explanation_seconds": None if explained is None else round(explained.seconds, 1),
            "first_words_seconds": round(first_words, 1),
            "complete_seconds": round(first_words + (explained.seconds if explained else 0), 1),
            "language_ok": not any(p.startswith(("language", "text not in")) for p in problems),
            "integrity_ok": not any("database" in p or "stock" in p or "over-budget" in p or "over budget" in p for p in problems),
            "problems": problems,
        })
    return {"id": conversation["id"], "title": conversation["title"], "turns": turns,
            "passed": all(not t["problems"] for t in turns)}


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--ids", type=int, nargs="+")
    parser.add_argument("--prompt", default=DEFAULT_PROMPT_VERSION, choices=sorted(PROMPTS),
                        help="extraction prompt version")
    parser.add_argument("--keywords", action="store_true",
                        help="read the customer with keywords instead of the LLM (keyword_baseline.py)")
    args = parser.parse_args()

    def extractor(message, context):
        if args.keywords:
            return extract_with_keywords(message, context)
        return extract(DEFAULT_MODEL, message, context=context, prompt_version=args.prompt).requirements

    conversations = yaml.safe_load(DATASET.read_text(encoding="utf-8"))
    if args.ids:
        conversations = [c for c in conversations if c["id"] in args.ids]

    conn = connect()
    makes = catalog_makes(conn)
    extractor("warm-up", None)   # load the model; not measured
    reader = "keywords" if args.keywords else args.prompt
    print(f"Extraction: {reader}")
    results = []
    for conversation in conversations:
        outcome = run_conversation(conn, makes, conversation, extractor)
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
    print("Top explanation written by:  " + (", ".join(
        f"{s} {sum(p['source'] == s for p in top)}/{len(top)}" for s in sorted({p["source"] for p in top})) or "-")
          + "".join(f"\n  rejected: {p['rejected_because']}" for p in top if p["rejected_because"]))
    print(f"Extraction time per message: avg {sum(extraction) / len(extraction):.1f}s, max {max(extraction):.1f}s")
    if explanation:
        print(f"Explanation time:            avg {sum(explanation) / len(explanation):.1f}s, max {max(explanation):.1f}s")
    first = [t["first_words_seconds"] for t in turns]
    complete = [t["complete_seconds"] for t in recommend_turns if t["products"]]
    print(f"First words (reply or cards): avg {sum(first) / len(first):.1f}s, max {max(first):.1f}s,"
          f" within 10 s: {sum(s <= 10 for s in first)}/{len(first)} (brief target 10 s)")
    if complete:
        print(f"Complete recommendation:     avg {sum(complete) / len(complete):.1f}s, max {max(complete):.1f}s")
    if top:
        print(f"Top explanations naming a product fact: {sum(p['concrete'] for p in top)}/{len(top)}")

    RESULTS.mkdir(exist_ok=True)
    out = RESULTS / f"conversations-{reader}-{datetime.now():%Y%m%d-%H%M%S}.json"
    out.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Raw results: {out}")


if __name__ == "__main__":
    main()
