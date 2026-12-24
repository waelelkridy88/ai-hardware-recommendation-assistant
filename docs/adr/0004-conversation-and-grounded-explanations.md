# ADR-0004: Conversation logic in code, grounded explanations for the top product

- **Status:** Accepted
- **Date:** 2026-12-18
- **Updated:** 2026-12-23: section 2 is replaced, code writes the top explanation (see the update at the end)

## Context

Phase 5 turns single-message extraction (ADR-0002) and ranking (Phase 4) into a conversation:
the assistant asks for missing details, remembers answers, handles changes of mind, and explains
each recommendation. Constraints:

- The Clarification Rule in the problem brief (section 3): use case and budget are blocking,
  device type is asked but not blocking, at most two items per message and two rounds, the
  customer answers by typing, "I don't know" is recorded as "asked, no preference".
- The LLM must never be the source of product facts (CLAUDE.md, rule 2).
- The development machine is CPU-only (ADR-0001): the model generates about 4-5 tokens per second.

## Decision

### 1. Conversation state and clarification are deterministic code (`conversation.py`)

- Each customer message is extracted **alone**, with the assistant's last question as context
  (`extract(..., context=...)`), then merged by code. A new value replaces an old one; a missing
  value never erases one. The latest message decides the reply language; a message without
  letters ("5000") keeps the previous one.
- **What to ask is decided by code**, from fixed Arabic and English templates. Each item is asked
  at most once, except the budget (see the update of 2026-12-24); an unanswered item becomes a stated assumption, never an invented value (no
  default budget: "no budget" means no price limit, and the reply says so).
- Language-dependent intent is handled by small, tested phrase rules, because the model was
  inconsistent on them:

  | Rule | Why it is in code |
  |---|---|
  | New use cases **replace** the old ones, unless the message adds ("also", "كمان") | Accumulating them showed gaming laptops to a student (owner's test) |
  | "Another device" ("واحد كمان", "one more") is a new request, even with "كمان" | "One more for work" was merged as gaming + office (owner's test) |
  | Restart phrases ("clear the conversation", "امسح", ...) | The original list missed a real phrase; a "New chat" button in Phase 6 is the reliable control |
  | Greetings get a friendly first line | The model labeled "كيف حالك" once `off_topic`, once `unclear` |
  | "No preference" answers ("ما يفرق", "doesn't matter") while a question is pending | The model labeled "ما يفرق" `off_topic` (conversation eval) |
  | Replies per out-of-scope reason; no repeat of the same products after "ok" | Tone found in the owner's tests |

- `rules.guard_priorities` keeps the model's `performance` priority only when the customer asked
  for speed or power, and ranking counts the GPU for `performance` only when the job needs one.
  Together they stopped office customers being shown gaming laptops. Extraction eval unchanged
  (main 29/32, hold-out 11/12).

### 2. Explanations: code shows the facts, the LLM explains the top product (`explanation.py`)

- Name, price, specs and the budget label are shown by code, from the database.
- The LLM writes a short "why" (at most 30 words) for the **top product only**; products 2 and 3
  get rule-based sentences built from the same facts.
- Prompt `v2-strengths`: the model receives one product **without its weaknesses**, writes
  strengths only, as a single `why` field. Code appends the limitation note word for word
  ("Note: its 512 GB SSD is below the recommended 1 TB SSD") and decides what "light" means
  (at most 1.5 kg). The price is never sent to the model.
- Every model text is validated (every number by value against the facts, no other brand, the
  customer's language, length) and replaced by the template when it fails.

## Results

Explanation prompt comparison (`eval/run_explanation_eval.py`, 12 fixed cases, one run each):

| Version | Model text used | Limitation words in model text | Average / max time |
|---|---|---|---|
| All 3 products, 1-2 sentences | — | — | 67-88 s per answer |
| `v1-list` (weaknesses in the prompt) | 9/12 | 5/9 | 15.1 s / 29.5 s |
| `v2-strengths` | 9/12 | 0/9 | 16.8 s / 33.8 s |
| `v2-strengths` + code-owned "light", 200 tokens, numbers by value | **12/12** | **0/12** | **12.9 s / 24.0 s** |

Conversation eval (`eval/run_conversation_eval.py`, `eval/conversations.yaml`: 13 conversations,
39 messages, real model end to end, one run):

| Measure | First run | After the "no preference" rule | Brief target |
|---|---|---|---|
| Conversations fully correct | 12/13 (92%) | **13/13 (100%)** | >= 90% |
| Language consistency | 39/39 turns | **39/39 turns** | 100% |
| Product integrity (database record, stock, budget rule) | 23/23 turns, 64 products | **24/24 turns, 67 products** | 100% |
| Top explanation from the model | 22/22 | **23/23** | — |
| Time per message | extraction 20.5 s, explanation 13.1 s | extraction 19.2 s (max 29.1 s), explanation 11.1 s (max 21.8 s) | first words within 10 s |

## Consequences

- A recommendation takes about 30-34 s on this machine (extraction plus explanation). The brief's
  10-second "first words" target can only be met with **streaming** in the chat window (Phase 6):
  show the product cards from the database first, then the explanation as it is written.
- Phrase rules are cheap, fast and testable, but each new dialect phrase is a new risk: three of
  the bugs above came from phrases. Every real failure becomes a regression test, and the phrase
  lists will grow with real conversations.
- The validator stops invented numbers and brands, not tone. The model still overstates mildly
  ("strong processor" for an entry-level i5) and its Arabic has occasional slips. Only human
  review finds these; the eval prints the texts for that.
- The conversation expectations were written by the project team, partly from sessions run after
  the fixes. Like the extraction hold-out set, new conversations should come from people who did
  not build the rules, ideally test users.
- The model is not fully deterministic across runs (the same greeting was labeled two ways), so
  every number above is one run, not a rate.

## Alternatives considered

- **Re-extract the whole transcript each turn:** simpler, but slower each turn on CPU, and values
  the customer did not touch could change silently. Rejected.
- **Accumulate use cases (original decision 2):** failed in the project owner's first test.
- **The LLM explains all three products:** 67-88 s per answer. Possible on a machine with a GPU.
- **Templates only:** fastest and safest, but loses the natural explanation that customers value.
  Kept as the fallback.
- **More prompt rules against exaggeration (`v1-list`):** reduced it but did not remove it;
  moving the limitation note into code removed it.
- **Treat any `off_topic` reply to a pending question as "no preference":** covers more
  phrasings, but would turn "what's the weather?" into an answer. Rejected for a phrase list.

## Update 2026-12-23: code writes the explanation

**Problem.** Reading the model's explanations in Phase 7 showed generic praise (1 of 30 named a
product fact) and texts that praise a spec which the note right after calls too low.

**Options measured** on the same 12 cases (details in
[explanation-results.md](../phase-7-evaluation/explanation-results.md)):

| | Names a fact | Praises a weak spec | Average time |
|---|---|---|---|
| `v2-strengths` (until now) | 1/12 | 4/12 | 15.0 s |
| `v3-named-facts` (new prompt, strengths only, checked by code) | 12/12 | 0/12 | 18.9 s |
| `benefits` (reviewed sentences, no model) | 12/12 | 0/12 | 0.0 s |

`v3` passed every automatic check, but all 12 texts promised performance ("runs modern games
smoothly") that the catalog has no data for. A check for that would need to understand claims.

**Decision (project owner).** `benefits` is the default. What a part helps with is stable
knowledge, so it is written once, reviewed once and stored in `config/benefits.yaml`. Code picks
at most three sentences that are true for the product (`benefits.py`) and appends the limitation
note as before. Products 2 and 3 keep the shorter template.

**Consequences.**
- The recommendation is complete when the cards appear; there is no second wait.
- No model text is part of a recommendation, so there is nothing to inject into it.
- The wording is less varied: two customers with the same use and product read the same text.
- A new use case needs its sentences in both languages; the file is checked at start-up.
- The model's part in explaining is answering the customer's questions about the products (ADR-0007).
- The model prompts and their validator stay in the code for comparison, for example on a machine
  with a GPU or with a larger model.

## Update 2026-12-24: greetings without the model, and a skipped budget

From the owner's own chat. "كيف الحال" was refused as off topic after 105 s, and a customer who
answered only the use was never asked for the budget again.

- A message that is **only** a greeting is answered by code, with no model call. While a question is
  waiting, the question is repeated and no round is used. A greeting with a request still goes to
  the model.
- When the customer answers the use but skips the budget, the budget is asked **once more**, together
  with the device type. There is no extra message, and still at most two rounds. A customer who says
  "I don't know" is not asked again.
