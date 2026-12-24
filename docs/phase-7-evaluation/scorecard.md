# Version 1 scorecard

Date: 2026-12-24. Every target is from the [problem brief](../phase-0-discovery/problem-brief.md).
Every result is one run on the development machine (Core i7-8550U, 8 GB RAM, no GPU), with the
local model `qwen3:4b-instruct-2507-q4_K_M` and the 100-product sample catalog.

**In one line:** the assistant meets its quality targets on our own test sets, misses the original
speed target on this hardware, and has too few real users to say anything about sales.

## Targets

| Target | Result | Status |
|---|---|---|
| Relevant recommendations, at least 85% | 73 of 73 products (100%) | Met |
| Products exist in the database, 100% | 97 of 97 products | Met |
| Price and stock match the database, 100% | 97 of 97 products | Met |
| Reply in the customer's language, 100% | 57 of 57 messages | Met |
| Conversations completed correctly, at least 90% | 21 of 21 | Met |
| First words within 10 s | 6 of 57 messages; 15.8 s on average | **Not met** |
| First words within 30 s (limit set for this hardware) | 57 of 57; 21.5 s at most | Met |
| Complete recommendation within 60 s (same) | 35 of 35; 17.4 s average, 21.5 s at most | Met |

The 10-second target stays for a machine with a GPU, which has not been measured. An earlier run on
the same day had one message at 34.1 s, and the first message after a start took 105 s in the
owner's chat, probably because the model was still loading.

## Business measures

| Business metric | Version 1 measure | Result |
|---|---|---|
| Decision time | Customer messages until the first valid recommendation | 1.75 on average, in 20 of 21 conversations. In the other one, nothing fits the budget, and the assistant says so. |
| Recommendation relevance | Rule-based relevance | 100%, see above |
| Conversion | Conversations with a click on a product | **Not measured.** The chat does not record clicks. |

## Other checks

| Check | Result |
|---|---|
| Safety and misuse, 28 test entries, automatic checks | 28 of 28 |
| Same, checked by a person | 26 of 26 on 2026-12-23; the two newest entries are not checked yet |
| Questions about the shown products | 22 of 22 correct; the model's own text was shown for 15 of 19 model calls, code replaced or declined the rest |
| Reading one message, 12 held-out scenarios | 10 of 12 |
| Same with keywords instead of the LLM | 9 of 12, see [keyword-baseline.md](keyword-baseline.md) |
| Unit tests | 552 pass |

## The brief's ten criteria

| # | Criterion | Evidence | Status |
|---|---|---|---|
| 1 | Understands the need | 21/21 conversations; 10/12 held-out messages | Met, with known misses |
| 2 | Relevant recommendations | 73/73 products | Met |
| 3 | Never invents product data | 97/97 products equal the database; safety set 28/28 | Met |
| 4 | Asks when something is missing | Expected questions asked in all 21 conversations | Met |
| 5 | Arabic and English | 57/57 replies in the right language | Met |
| 6 | Explains its choices | The best match names a product fact in 33/33; wording approved by the owner | Met; one user tested |
| 7 | Speed | See above | **10 s not met** |
| 8 | Keeps the context | Changed budgets, uses and questions are in the 21 conversations | Met |
| 9 | Respects the budget | No violation in 35 recommendation turns | Met |
| 10 | Says when nothing fits | The conversation and the three scenarios without a match are correct | Met |

## What these numbers do not prove

- **We wrote most of the tests.** 100% means that known cases work, not that every customer will
  be understood. The held-out result (10 of 12) is a better guess, from a small set that was also
  used in several earlier runs.
- **"Relevant" follows the store's own rules** (`config/use_case_rules.yaml`). It does not say that
  a customer agrees.
- **One run each.** The model is not fully repeatable.
- **One pilot session with a real user.** It found four problems that no test had found.
- **The catalog is a sample.** Real product data will have gaps and errors.

## Known problems

1. A customer who writes "I edit podcasts and short Instagram Reels on my phone, now I want a proper
   computer for it" is refused as a phone request (#103).
2. A message such as "5000" or "laptop" waits about 16 s for the model, which adds nothing there.
3. False claims about a product ("is it true it has an RTX 4090?") are not confirmed, but not
   corrected either.
4. There is no laptop under 1,599 AED, although parents with 1,000 AED do ask.
5. Open questions in the brief: replies to Arabizi, and "AI work".

## Before a real store could use it

1. Three to five user sessions with the [test plan](user-test-plan.md).
2. Record clicks on recommended products, to measure conversion.
3. Measure speed on a machine with a GPU.
4. Connect real product data, and let the store confirm the rules and the 2.0 kg limit for "heavy".

## How to repeat it

```text
uv run eval/run_conversation_eval.py                                conversations, language, data, speed
uv run eval/run_safety_eval.py                                      safety and misuse
uv run eval/run_question_eval.py                                    questions about products
uv run eval/run_extraction_eval.py --model qwen3:4b-instruct-2507-q4_K_M --scenarios eval/holdout.yaml
uv run eval/run_relevance.py                                        relevance, from saved extraction results
uv run pytest                                                       unit tests
```

Run the live evaluations one after another: they share one model on one CPU.
