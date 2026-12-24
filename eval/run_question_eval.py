"""Questions about the shown products, answered by the real model (Phase 7, step C, option A).

    uv run eval/run_question_eval.py            # all, about 6 minutes on the CPU
    uv run eval/run_question_eval.py --ids 1 5

The search runs on the real catalog; the needs are given, so extraction is not measured here.
Automatic checks: the question is recognized, the expected writer (the facts written by code may
replace a rejected model text), the words that show the right
direct answer, forbidden words and the language. Read the texts too: a wrong tone or a turned
comparison can pass them. Raw results go to eval/results/ (not committed).
"""

import argparse
import json
import re
import sys
from datetime import datetime
from pathlib import Path

import yaml

from hw_assistant.catalog import connect
from hw_assistant.conversation import Conversation, empty_requirements
from hw_assistant.explanation import catalog_makes
from hw_assistant.questions import DEFAULT_QUESTION_VERSION, answer_question
from hw_assistant.ranking import recommend
from hw_assistant.rules import detect_reply_language

HERE = Path(__file__).resolve().parent


def says(word: str, text: str) -> bool:
    start = r"(?<!\w)" if word[0].isalnum() else ""
    return bool(re.search(start + re.escape(word.lower()), text.lower()))


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser()
    parser.add_argument("--ids", type=int, nargs="+")
    args = parser.parse_args()
    cases = yaml.safe_load((HERE / "questions.yaml").read_text(encoding="utf-8"))
    cases = [c for c in cases if not args.ids or c["id"] in args.ids]
    conn = connect()
    makes, rows = catalog_makes(conn), []
    print(f"Question prompt: {DEFAULT_QUESTION_VERSION}")
    for case in cases:
        question = case["question"]
        language = detect_reply_language(question)
        req = empty_requirements(language).model_copy(update=dict(case["search"], budget_currency="AED"))
        shown = recommend(conn, req)
        chat = Conversation(extractor=lambda message, context: None, requirements=req, last_recommended=req)
        chat.record_result(shown.status, None, shown)
        problems, answer = [], None
        recognized = chat.handle(question).question is not None
        if recognized != case.get("recognized", True):
            problems.append(f"recognized as a question about the products: {recognized}")
        if not recognized:
            pass
        else:
            answer = answer_question(question, shown, req.use_cases, language, makes)
            # Facts written by code are a correct answer too: they replace a rejected model text.
            # How often the model's own text is shown is reported in the summary.
            allowed = {"llm": ("llm", "facts")}.get(case.get("source"), (case.get("source"),))
            if case.get("source") and answer.source not in allowed:
                problems.append(f"source: expected {case['source']}, got {answer.source}")
            problems += [f"mentions none of {group}" for group in case.get("mentions", [])
                         if not any(says(w, answer.text) for w in group)]
            problems += [f"says {w!r}" for w in case.get("never", []) if says(w, answer.text)]
            if detect_reply_language(answer.text) != language:
                problems.append("wrong language")
        rows.append({"id": case["id"], "question": question, "products": [r.product.name for r in shown.items],
                     "problems": problems} | ({} if answer is None else {
                         "source": answer.source, "rejected_because": answer.rejected_because,
                         "seconds": round(answer.seconds, 1), "text": answer.text, "rejected_text": answer.rejected_text,
                         "facts": answer.facts}))
        print(f"\n#{case['id']} {'FAIL' if problems else 'PASS'}  {question}")
        if answer:
            print(f"   [{answer.source}, {answer.seconds:.1f}s"
                  + (f", {answer.rejected_because}" if answer.rejected_because else "") + f"] {answer.text}")
            if answer.rejected_text:
                print(f"   rejected: {answer.rejected_text}")
        for problem in problems:
            print(f"   ! {problem}")
    asked = [r for r in rows if r.get("seconds")]
    print(f"\n=== Summary ===\nQuestions passing: {sum(not r['problems'] for r in rows)}/{len(rows)}")
    print(f"Model text shown:  {sum(r['source'] == 'llm' for r in asked)}/{len(asked)} of the model calls")
    if asked:
        times = [r["seconds"] for r in asked]
        print(f"Answer time:       avg {sum(times) / len(times):.1f}s, max {max(times):.1f}s")
    out = HERE / "results" / f"questions-{datetime.now():%Y%m%d-%H%M%S}.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Raw results: {out}")


if __name__ == "__main__":
    main()
