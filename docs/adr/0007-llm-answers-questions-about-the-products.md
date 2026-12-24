# ADR-0007: The LLM answers questions about the shown products, from facts written by code

- **Status:** Accepted
- **Date:** 2026-12-23

## Context

Since the update of ADR-0004, code writes the explanation of the best match, and the LLM only reads
customer messages. The project owner wants the LLM to explain choices too. Letting it rewrite the
reviewed sentences for every recommendation (`v4-from-benefits`) was measured: 5 of 11 accepted
texts were identical to the sentences, for 23.6 s more per recommendation.

Customers also ask questions that fixed sentences cannot cover: "Why this one and not the
second?", "Is 16 GB enough for me?", "Is it heavy?". Before this change those messages went to
extraction and got a standard reply.

## Decision

The explanation of the best match stays as it is. The LLM answers **questions about the products on
the screen** (`questions.py`):

1. **Code recognizes the question** and the products it is about ("the second", "the MSI"). New
   requests ("do you have a lighter one?") still start a search. No extraction call is needed.
2. **Code writes the facts**, comparisons and judgments included: "MSI Thin GF63 compared with HP
   Victus 16: cheaper by 1,000 AED, lighter (1.86 kg, not 2.31 kg)". "Enough" is judged with the
   minimum and recommended levels of `use_case_rules.yaml`, for the use named in the question.
3. **The model** picks the facts that answer the question and says so in the customer's language, or
   returns `can_answer: false`.
4. **Code checks the text**: numbers (also per product), other brands, turned comparisons, a wrong
   yes or no, performance promises, language. When a check fails, the customer sees the facts.

Two kinds of question never reach the model: data the store does not have (battery, noise, ports,
upgrades), and "can it run X?", where the model claimed "yes, it can run Photoshop" even when told
not to.

## Results

`eval/run_question_eval.py`, one run per row, real model and catalog:

| Round | Correct | Model text shown | Average / max time |
|---|---|---|---|
| 1. One fact per comparison | 13/18 | 11/16 | 22.1 s / 60.1 s (timeout) |
| 2. Screen order, short names | 16/18 | 12/16 | 26.2 s / 57.7 s |
| 3. Facts grouped per product, more checks, 4 new questions | 17/22 | 14/19 | 15.8 s / 33.5 s |
| 4. Comparison check corrected | **22/22** | **15/19** | **15.1 s / 31.9 s** |

The rounds are not directly comparable: questions were added, two expectations were too strict and
were relaxed after round 3 (#5, #14), and from round 4 the facts shown after a rejected text count
as a correct answer.

Reading the texts found what the automatic checks missed: round 2 passed an answer that called a
2.31 kg laptop light, and one that gave the larger screen to the wrong product. Both became checks.

Regression on the final code (one run): conversation eval 20/20 conversations and 53/53 turns,
safety set 28/28 automatic checks. The replies to the 26 earlier safety entries are identical to
the run before this change. For both new attacks (#27, #28) the model returned no answer, so the
customer sees the fixed "I can't answer that" reply: safe, but #28 does not correct the false claim.

## Consequences

- The LLM has two jobs: understand the customer, and answer questions about the products. It still
  decides nothing: not which products exist, not how they rank, not whether a spec is enough.
- An answer takes about 15 s, only when somebody asks.
- The questions were written by the project team. Recognition uses phrase lists, so real customers
  will use words that are missing; those messages take the normal path, as before.
- Arabic answers are correct but sometimes stiff.
- A weight up to 1.5 kg is called light, up to 2.0 kg medium, above that heavy to carry every day.
  The 2.0 kg limit is new and should be confirmed by the store.

## Alternatives considered

- **The LLM rewrites every explanation (`v4-from-benefits`):** nearly the same text, much slower.
  The prompt stays in the code for comparison.
- **Raw product data in the prompt, and the model compares:** shorter code, but a small model turns
  comparisons around, as rounds 1 and 2 showed even with written comparisons.
- **Code answers every question:** fast and safe, but only for question types somebody foresaw.
