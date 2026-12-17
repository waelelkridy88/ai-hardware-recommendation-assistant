"""Try the conversation logic (Phase 5, step A): 5 scripted chats, or chat yourself.

    uv run scripts/try_conversation.py                  # fast: known requirements per message
    uv run scripts/try_conversation.py --with-llm       # the local LLM reads each message (~25 s each)
    uv run scripts/try_conversation.py --only 2         # one conversation
    uv run scripts/try_conversation.py --interactive    # type your own messages (always uses the LLM)

Each turn shows: what was understood from that message alone, what the assistant does (ask / recommend / no_change / out_of_scope),
the merged requirements so far, and for "recommend" the top products from the catalog.
Each product gets a short "why": from the LLM for the top product (with --with-llm or
--interactive), from rule-based templates otherwise. [llm] or [template] shows which.
"""

import argparse
import sys
import time

from hw_assistant.catalog import connect
from hw_assistant.conversation import Conversation, empty_requirements, llm_extractor
from hw_assistant.explanation import catalog_makes, explain
from hw_assistant.ranking import recommend


def req(**fields):
    return empty_requirements().model_copy(update=fields)


# Each conversation: a title and (customer message, what a perfect extraction returns).
CONVERSATIONS = [
    ("Vague start, answers over two rounds", [
        ("Hi, I need a new computer", req(scope="unclear")),
        ("Mostly programming, around 4000 dirhams",
         req(use_cases=["programming"], budget_amount=4000, budget_currency="AED")),
        ("A laptop please", req(form_factor="laptop")),
    ]),
    ("Arabic, customer does not know the budget", [
        ("ابغى لابتوب للألعاب", req(use_cases=["gaming"], form_factor="laptop")),
        ("والله ما أدري", req()),
    ]),
    ("Customer changes their mind after the recommendations", [
        ("Gaming laptop for 5000 AED",
         req(use_cases=["gaming"], budget_amount=5000, budget_currency="AED", form_factor="laptop")),
        ("Actually my budget is 6000", req(budget_amount=6000, budget_currency="AED")),
        ("I also want to edit videos", req(use_cases=["video_editing"])),
    ]),
    ("Off-topic question in the middle", [
        ("I want a laptop for university", req(use_cases=["study"], form_factor="laptop")),
        ("Where is my order? I ordered last week", req(scope="out_of_scope", out_of_scope_reason="order_support")),
        ("About 2500 AED", req(budget_amount=2500, budget_currency="AED")),
    ]),
    ("Start over", [
        ("Desktop for video editing, 8000 AED",
         req(use_cases=["video_editing"], budget_amount=8000, budget_currency="AED", form_factor="desktop")),
        ("Let's start over", req()),
        ("A laptop for my son, he is a student, 2500 AED",
         req(use_cases=["study"], budget_amount=2500, budget_currency="AED", form_factor="laptop")),
    ]),
]


class ScriptedExtractor:
    """Fast mode: returns the known requirements for each scripted message."""

    def __init__(self, answers):
        self.answers = dict(answers)

    def __call__(self, message, context):
        return self.answers.get(message, req())


def timed_llm_extractor(message, context):
    start = time.perf_counter()
    result = llm_extractor(message, context)
    print(f"  (LLM extraction: {time.perf_counter() - start:.1f} s)")
    return result


def summary(r) -> str:
    budget = f"{r.budget_amount:g} {r.budget_currency or 'AED'}" if r.budget_amount is not None else "-"
    text = (f"use cases: {', '.join(r.use_cases) or '-'} | budget: {budget} | device: {r.form_factor}"
            f" | language: {r.reply_language} | priorities: {', '.join(r.priorities) or '-'}")
    # Optional fields only when set, so a hidden value can never go unnoticed again.
    if r.brand_preferences:
        text += f" | brands: {', '.join(r.brand_preferences)}"
    if r.max_weight_kg is not None:
        text += f" | max weight: {r.max_weight_kg:g} kg"
    if r.min_battery_hours is not None:
        text += f" | min battery: {r.min_battery_hours:g} h"
    return text


def show_turn(conn, conversation: Conversation, message: str, use_llm: bool) -> None:
    print(f"\nCUSTOMER: {message}")
    turn = conversation.handle(message)
    if turn.understood is None:
        print("  understood: (extraction failed)")
    else:
        u = turn.understood
        print(f"  understood: scope: {u.scope} | {summary(u)}"
              + (f" | reason: {u.out_of_scope_reason}" if u.out_of_scope_reason else ""))
    if turn.restarted:
        print("  (start over: everything cleared)")
    print(f"  action: {turn.action} | round {conversation.rounds} of 2"
          + (f" | asked: {', '.join(turn.asked)}" if turn.asked else ""))
    print(f"  state:  {summary(turn.requirements)}")
    if turn.text:
        print("ASSISTANT:")
        for line in turn.text.splitlines():
            print(f"  {line}")
    if turn.action == "recommend":
        result = recommend(conn, turn.requirements)
        if turn.assumptions:
            print(f"  assumed: {', '.join(turn.assumptions)}")
        print(f"  ranking status: {result.status}")
        if result.criteria.budget_converted_from:
            amount, currency = result.criteria.budget_converted_from
            print(f"  budget: {amount:,} {currency} = {result.criteria.max_price_aed:,} AED")
        explained = explain(result, turn.requirements.use_cases, turn.language, catalog_makes(conn),
                            llm_items=1 if use_llm else 0)
        if use_llm and result.items:
            print(f"  (LLM explanation: {explained.seconds:.1f} s"
                  + (f", failed: {explained.error})" if explained.error else ")"))
        for n, x in enumerate(explained.items, 1):
            item, p = x.recommendation, x.recommendation.product
            label = f" OVER BUDGET by {item.over_budget_by_aed:,} AED" if item.over_budget_by_aed else ""
            print(f"  {n}. {p.name} ({p.type}) - {p.price:,} AED - fit {item.fit_score}/4{label}")
            print(f"     [{x.source}] {x.why}")
            if x.rejected_because:
                print(f"     (LLM text rejected: {x.rejected_because})")
        if not result.items:
            print("  no suitable product in stock")


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stdin.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--with-llm", action="store_true", help="extract each message with the local LLM")
    parser.add_argument("--only", type=int, choices=range(1, len(CONVERSATIONS) + 1))
    parser.add_argument("--interactive", action="store_true", help="type your own messages")
    args = parser.parse_args()
    conn = connect()

    if args.interactive:
        print("Type a message (empty line to quit). Each message takes about 25 s on this machine.")
        conversation = Conversation(extractor=timed_llm_extractor)
        while message := input("\n> ").strip():
            show_turn(conn, conversation, message, use_llm=True)
        return

    for number, (title, messages) in enumerate(CONVERSATIONS, 1):
        if args.only and number != args.only:
            continue
        print("=" * 100)
        print(f"Conversation {number}: {title}")
        extractor = timed_llm_extractor if args.with_llm else ScriptedExtractor(messages)
        conversation = Conversation(extractor=extractor)
        for message, _ in messages:
            show_turn(conn, conversation, message, use_llm=args.with_llm)
    print("=" * 100)
    conn.close()


if __name__ == "__main__":
    main()
