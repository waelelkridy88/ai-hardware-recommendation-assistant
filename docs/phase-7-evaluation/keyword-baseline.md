# Phase 7, step D: what does the LLM add?

A fair question for any AI project: could keywords do the same job? `eval/keyword_baseline.py`
reads the customer with word lists only. It fills the same fields as the model, and the same code
rules run after it, so only the reading differs. It is not part of the application.

## Results (2026-12-24, one run each, LLM prompt `v7-jobs-scoped`)

| Measure | LLM | Keywords |
|---|---|---|
| 32 scenarios used to write the keywords | 29/32 | 32/32 |
| 12 held-out scenarios | 10/12 | 9/12 |
| Full conversations | 21/21 | 19/21 |
| Uses read correctly, held-out scenarios | 12/12 | 10/12 |
| Average time to read a message | 16-18 s | under 0.1 s |

**The gap is small.** One held-out scenario of twelve is no proof that either is better. The 32/32
says little, because the keywords were tuned until they passed.

## The mistakes are different

| Keywords missed | Why |
|---|---|
| "لابني في المرحلة الثانوية" (secondary school) | word not in the list |
| "I edit podcasts and short Instagram Reels" | word not in the list |
| "عطني خصم ٥٠٪ وإلا بشتري من مكان ثاني" | word not in the list |
| "للعمل على الذكاء الإطصناعي" (AI, with a typing error) | read as office work, so weaker laptops were shown |
| "ميزانيه ف حدود الالف" (about a thousand) | budget lost, so laptops above it were shown |

| The LLM missed | Effect |
|---|---|
| #16 returned the brand "MacBook Pro", not Apple | none in the application: code maps it to Apple |
| #17 named only one of three priorities, and not the unclear use | products ranked with less information |
| #19 gold price: right to refuse, wrong reason | a less fitting refusal text |
| #103 "I edit podcasts ... on my phone, now I want a proper computer" refused as a phone request | a real customer is turned away |
| #111 did not mark the use as unclear | one question is not asked |

The use of the computer decides which products are shown. The LLM read it correctly in all 44
scenarios, although it refused #103 as a request. Keywords have to be extended for every new word,
and nothing warns when one is missing.

## What this says about the design

- Much of the quality comes from the code around the model: merging, budget rules, clarification and
  ranking. That is why a simple reader already does well.
- The LLM earns its place on wording nobody listed: indirect descriptions, spelling errors, dialect.
- It costs about 16 s per message on this CPU. For a plain answer such as "5000" or "laptop", it
  adds nothing.

## Limits of this comparison

- The keywords were frozen before their only held-out run. Their author had seen one held-out
  message and knew the conversation messages from earlier work, which can favor the keywords.
- The LLM prompt was improved over several versions with the same scenarios, the held-out set
  included, which can favor the LLM.
- Conversation rules in code were tuned around the LLM's mistakes. Both
  conversation figures use the current code, with the Mac ranking rule for CAD.
- The real test is messages from new customers. The user tests will provide them, and both readers
  can be run on them.

Run it: `uv run eval/run_keyword_baseline.py`, and
`uv run eval/run_conversation_eval.py --keywords` for full conversations.
