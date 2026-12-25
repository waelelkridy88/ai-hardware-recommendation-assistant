# ADR-0002: Hybrid requirement extraction (LLM fields plus deterministic rules)

- **Status:** Accepted
- **Date:** 2026-12-14

## Context

Prompt v3 asked the LLM (`qwen3:4b-instruct-2507-q4_K_M`, see ADR-0001) to fill all 12 fields of
`Requirements`. Evaluation showed that the remaining errors were mostly in fields that need no
language understanding:

- `reply_language`: an English message got an Arabic reply after Arabic words were added to the prompt.
- `missing_info`: the model listed only `budget`; the expectations themselves were subjective.
- `form_factor`: the model guessed "laptop" when the customer said "computer" or "جهاز".
- Mixed requests ("a laptop and a printer") were rejected as `product_not_sold`, losing a sale.
- Schema invariants were broken: a reason on an `unclear` message, or a budget of 0 for "something cheap".

Adding more prompt rules fixed one case and broke another, and each rule makes the prompt longer.

## Decision

Split extraction into two layers (`src/hw_assistant/`):

1. **LLM (`schema.LLMExtraction`, prompt `v4-hybrid`)** fills only the fields that need language
   understanding: scope, reason, use cases, budget, currency, form factor, brands, priorities, weight, battery.
2. **Code (`rules.py`)** derives or corrects the rest, with unit tests (`tests/test_rules.py`):
   - `detect_reply_language`: Arabic letters vs Latin letters, plus Arabizi detection.
   - `guard_form_factor`: keep "laptop"/"desktop" only if the message names that device type.
   - `resolve_scope`: a `product_not_sold` request that names a laptop or desktop is in scope.
   - `clean_budget`: a non-positive amount is no budget.
   - `check_budget` (added 2026-12-25): the budget must be a number the customer wrote, after a real
     user's "3ayz laptop gaming 4000" was read as 3,000.
   - Invariant: `out_of_scope_reason` is null unless the scope is `out_of_scope`.
   - `derive_missing_info`: computed from the fields, so it is consistent and testable.

The `missing_info` expectations in `eval/scenarios.yaml` and `eval/holdout.yaml` were changed to this
definition.

## Results

Same model and settings as ADR-0001. "v4 + invariants" re-applies the final rules to the stored v4 model
outputs (`raw_output` in `eval/results/`), so no model call changed.

| Set | Metric | v2-baseline | v3-glossary | v4-hybrid | v4 + invariants |
|---|---|---|---|---|---|
| Main (32) | Scenarios fully correct | 15 | 17 | 26 | **29** |
| Main (32) | Fields correct, excluding `missing_info` | — | 92.9% | 96.2% | — |
| Main (32) | Fields correct, all | 88% | 90% | — | **97.6%** |
| Hold-out (12) | Scenarios fully correct | 5 | 7 | 11 | **11** |
| Hold-out (12) | Fields correct, all | 89% | 93% | — | **96.3%** |
| Main (32) | Average output tokens | 113 | 109 | 90 | 90 |
| Main (32) | Average / maximum time | 31.4 s / 72.9 s | 26.0 s / 44.5 s | 23.8 s / 32.2 s | same |

The v2 and v3 "all fields" numbers were scored with the old `missing_info` expectations, so they are
not strictly comparable with v4; the "excluding `missing_info`" row is the fair comparison.

## Consequences

- The LLM's job is smaller and easier to check; rules cost no model time and run in tests in under a second.
- Rules are explicit, so their limits are explicit too. Known remaining errors:
  - Messages with a use case but no device word can still be labelled `product_not_sold`
    (#21 architecture student, hold-out #103 podcasts). A code override is not safe here,
    because "Do you sell PlayStation 5?" has the same shape.
  - #19 reason confusion (`product_not_sold` instead of `off_topic`), #17 a missed `battery` priority.
- The Arabizi detector uses a small word list and a digit-in-word pattern; it will need more cases
  as real Arabizi messages are collected.
- The hold-out set has now informed one design decision (the invariants were found on the main set,
  but checked on both). Retire it into the main set after one or two more uses.

## Alternatives considered

- **More prompt rules:** tried in v3; gains in one field caused losses in others, and prompt length grew.
- **Few-shot examples:** likely helpful for scope, but each example costs prompt tokens and risks
  copying the test set. Kept as an option for the remaining scope errors.
- **A second LLM call to verify the first:** doubles latency (about 25 s more) on this CPU. Rejected.
- **Fine-tuning:** not justified; the remaining errors are few and specific (CLAUDE.md rule 1).
