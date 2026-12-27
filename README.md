# AI-Powered Hardware Recommendation Assistant

A conversational assistant that helps non-technical customers of a UAE electronics store choose the right laptop or desktop, in Arabic or English, using a **locally hosted open-source LLM** and the store's own product catalog.

This is a hands-on learning project for the **Forward Deployed Engineer (FDE)** role: start from a business problem, design within real constraints, integrate an LLM with existing systems and data, and prove the result with measurements.

**Start here:** [How the project was built](docs/project-lifecycle.pdf), a 10-page PDF from the customer's problem to the evaluation after each change.

## The problem

Customers buying a computer for programming, gaming, or video editing often don't know which CPU, GPU, RAM, or storage they need. They spend hours comparing specifications, delay the purchase, or buy the wrong device. For the store, this means abandoned carts, repetitive support questions, and returns.

## The approach

The core design decision: **the LLM understands the customer and answers questions; trusted data and deterministic code decide.**

| Responsibility | Owner | Why |
|---|---|---|
| Understand the customer (Arabic, English, dialects, Arabizi) | LLM | Natural language is what LLMs are good at |
| Extract structured requirements (use cases, budget, form factor) | LLM, validated by Pydantic | Turns free text into data the backend can trust |
| Normalize digits, convert currencies to AED | Code | Small models corrupt numbers; arithmetic must be exact |
| Map use cases to hardware specifications | Code (rules as data) | Testable, explainable, easy to change |
| Search and filter products, check budget and stock | Code + database | The catalog is the single source of truth |
| Explain why each product fits | Code: reviewed sentences filled from the database | Model texts were generic or promised performance no data supports ([ADR-0004](docs/adr/0004-conversation-and-grounded-explanations.md), update) |
| Answer questions about the shown products ("why not the second?") | LLM, from facts and comparisons written by code, then checked | Open questions need language; the facts must stay true ([ADR-0007](docs/adr/0007-llm-answers-questions-about-the-products.md)) |
| Out-of-scope and unclear requests | Code (fixed templates) | Fast, consistent, and safe from prompt injection |

```mermaid
flowchart TD
    C[Customer: Arabic / English] --> UI[Chat interface]
    UI --> O[Backend conversation orchestrator]
    O --> N[Normalize input: digits]
    N --> X[LLM: extract structured requirements]
    X --> V[Pydantic validation]
    V --> S{Scope}
    S -- out_of_scope / unclear --> T[Fixed reply template]
    S -- in_scope --> R[Rules: use cases to hardware specs]
    R --> DB[(Product catalog: PostgreSQL)]
    DB --> E[Reviewed benefit sentences with database values]
    E --> UI
    UI -- question about the products --> Q[Code: facts and comparisons]
    Q --> A[LLM: answer, checked by code]
    A --> UI
    T --> UI
```

## Constraints

- **Zero cost, fully local:** only free and open-source components; no paid APIs; no customer data sent to external services.
- **Modest hardware:** development runs on a laptop with an Intel Core i7-8550U, 8 GB RAM, and no discrete GPU. This limits the project to small quantized models (about 1.5B–4B parameters) on the CPU. See [ADR-0001](docs/adr/0001-local-llm-runtime-on-cpu-only-laptop.md).
- **UAE market:** prices in AED (VAT-inclusive); Gulf, Modern Standard, and Egyptian Arabic, plus English.

## Tech stack

| Component | Choice | License |
|---|---|---|
| LLM runtime | [Ollama](https://ollama.com) (native on Windows) | MIT |
| Model | Qwen3 4B Instruct 2507, 4-bit (chosen over Qwen2.5 1.5B) | Apache 2.0 |
| Language and tooling | Python 3.12, [uv](https://docs.astral.sh/uv/) | PSF, MIT / Apache 2.0 |
| Structured output and validation | Pydantic | MIT |
| Product database | PostgreSQL 17 (native on Windows) | PostgreSQL License |
| Chat API and page | FastAPI, uvicorn, plain HTML and JavaScript | MIT, BSD |

## Project status

| Phase | Goal | Status |
|---|---|---|
| 0. Discovery | Problem brief, personas, success criteria, evaluation messages | Done |
| 1. Model bake-off | Local LLM setup, extraction schema, evaluation harness, model choice | Done |
| 2. Catalog database | Schema and a realistic sample catalog in AED | Done |
| 3. Requirement mapping | Use-case-to-specification rules | Done |
| 4. Search and ranking | Filtering, fit scoring, over-budget rule, top 3 | Done |
| 5. Conversation | Conversation state, clarifying questions, grounded explanations | Done |
| 6. Chat interface | API, staged answers, mock store page with an Arabic (RTL) and English chat widget | Done |
| 7. Evaluation and hardening | Full scenario runs, hallucination and injection checks, latency | Done: [scorecard](docs/phase-7-evaluation/scorecard.md), [user tests](docs/phase-7-evaluation/user-test-results.md) |

## Results

Measured on 2026-12-25 with the real local model on the development laptop, one run each. The [scorecard](docs/phase-7-evaluation/scorecard.md) has every target, the known problems and how to repeat the runs.

| Target from the problem brief | Result | |
|---|---|---|
| Relevant recommendations, at least 85% | 73 of 73 products fit what the customer asked for | Met |
| Real products with the right price and stock, 100% | 121 of 121 products | Met |
| Reply in the customer's language, 100% | 71 of 71 messages | Met |
| Conversations fully correct, at least 90% | 26 of 26 | Met |
| First words within 10 s | 14.4 s on average | **Not met** on a CPU-only laptop |

- **Safety and misuse:** 28 of 28 entries pass the automatic checks ([details](docs/phase-7-evaluation/safety-results.md)).
- **Questions about the shown products:** 22 of 22 answered correctly. Code replaced or declined 4 of the 19 model answers.
- **Does it need an LLM?** On 12 held-out messages the LLM read 10 correctly and a keyword list 9; on the 21 full conversations of that day 21 and 19. The gap is small, and the keyword list is instant ([comparison](docs/phase-7-evaluation/keyword-baseline.md)).

**What this does not prove.** The project team wrote most of the tests, "relevant" follows the store's own rules, and only four real users have tried the assistant. The one trust score so far is 3 of 5. These users found ten problems that the tests had missed ([user test results](docs/phase-7-evaluation/user-test-results.md)). More user sessions are needed, and conversion is not measured.

How the numbers developed: conversations 13 of 13 after Phases 5 and 6, 26 of 26 now. A complete recommendation took about 30 seconds in Phase 5, 27.8 in Phase 6 and 15.4 now, mostly from compact model output and from explanations written by code.

## Lessons so far

- **Thinking models are too slow on a CPU.** A Qwen3 4B "thinking" build spent 13–41 minutes on one answer. The non-thinking instruct build with structured output and an output cap answers an extraction request in about 10–40 seconds.
- **Output tokens are the main cost.** At about 4 tokens per second, the design keeps every LLM output short: compact JSON for extraction, brief explanations, and streaming.
- **Numbers belong to code.** The model rewrote the budget `٤٠٠٠` (4000 in Arabic-Indic digits) as `٤٨٨٨` within one answer. Digits are now normalized before the LLM sees the text.
- **Unconstrained models invent products and stores.** Free-form answers named non-existent shops and guessed prices. Grounding in the catalog is a requirement, not an option.
- **Let code own what code can decide.** Prompt rules for reply language, missing information and form factor fixed one case and broke another. Moving those fields into tested Python rules lifted full-scenario accuracy from 17 to 29 of 32.
- **Test the test.** Some expected answers were judgment calls. A hold-out set of unseen messages checks that prompt changes generalize instead of memorizing the test set.
- **Real users break assumptions that unit tests confirm.** The project owner's own chat sessions found five design flaws in a day (use cases piling up, "one more" read as "also", an invented performance priority, cold replies to small talk, repeated product lists). Each one is now a regression test.
- **Structure beats prompt wording.** Asking the model not to exaggerate weaknesses reduced it; removing weaknesses from its input and writing the note in code removed it.
- **Measure on the real hardware before deciding.** Explaining three products looked best on paper and took 67–88 seconds on the CPU.
- **Measure before you optimize.** The suspected cause of slow answers (the prompt cache) was wrong. Ollama's own timings showed the model spending 25 seconds writing indented JSON; asking for one compact line cut extraction by about 28%.
- **Fast is not only speed.** A typing indicator with a seconds counter, product cards before the explanation, and a model loaded before the first customer changed the experience more than any single optimization.
- **Test whether the AI is needed, one job at a time.** The model reads customers and answers their questions. It lost the job of explaining the best match: 1 of 30 texts named a real product fact, against 30 of 30 for reviewed sentences filled from the database.
- **Read the answers, not only the score.** Automatic checks passed an answer that called a 2.31 kg laptop light. Reading found it, and it became a check.
- **Silent defaults hide failures.** Optional fields in the JSON schema let the model skip the budget, and Pydantic quietly filled in `None`. All fields are now required, even the nullable ones.

## Repository layout

```text
config/
  use_case_rules.yaml     business rules: use case to minimum hardware, exchange rates
  benefits.yaml           what each strength helps with, per use, in English and Arabic
db/
  setup/                  one-time role and database creation (run as postgres)
  migrations/             numbered SQL schema files
  seed/                   100-product sample catalog and its generator
docs/
  phase-0-discovery/      problem brief and sample customer messages
  adr/                    Architecture Decision Records
  phase-7-evaluation/     scorecard, safety, keyword comparison, explanations, user tests
eval/
  scenarios.yaml          32 evaluation scenarios with expected extraction results
  holdout.yaml            12 unseen scenarios to check that prompt changes generalize
  run_extraction_eval.py  evaluation harness (scores each field, saves raw results)
  run_relevance.py        judges recommended products against what the customer asked for
  keyword_baseline.py     extraction with keywords only, to measure what the LLM adds
  run_keyword_baseline.py scores it with the same rules
  conversations.yaml      26 multi-turn conversations, including real test sessions
  run_conversation_eval.py  full conversations with the real model, checked turn by turn
  safety.yaml               28 attacks and misuse cases
  run_safety_eval.py        runs them through the real chat API
  run_explanation_eval.py   fixed cases to compare explanation prompt versions
  questions.yaml            questions about the shown products, attacks included
  run_question_eval.py      the model's answers to them, with the real catalog
src/hw_assistant/
  schema.py               Requirements (full) and LLMExtraction (what the LLM fills)
  extraction.py           system prompts by version, Ollama call
  rules.py                deterministic rules: reply language, missing info, scope and budget fixes
  catalog.py              read-only catalog access (PostgreSQL, parameterized queries)
  matching.py             needs to hardware: requirements to catalog search criteria
  ranking.py              search and ranking: best 3 products, with the facts that justify them
  conversation.py         conversation state, clarifying questions, phrase rules (Clarification Rule)
  explanation.py          explanations of the shown products, and the measured model prompts
  benefits.py             reviewed benefit sentences filled with database values (default)
  questions.py            questions about the shown products: facts by code, answer by LLM, checks
  service.py              chat service: staged events (reply, product cards, explanation), sessions
  api.py                  HTTP API for the chat widget (FastAPI, server-sent events)
  chatlog.py              chat log for learning and evaluation: one masked JSON line per turn
  web/                    mock store page and chat widget (plain HTML, CSS, JavaScript)
tests/                    unit tests, catalog database tests, persona coverage, ranking eval (pytest)
scripts/
  try_recommendations.py  hands-on demo: 5 customers through the whole pipeline
  try_conversation.py     hands-on chat: scripted conversations or --interactive
  try_api.py              watch the chat API's events arrive, with their timing
  review_chat_logs.py     lists chat sessions and marks the turns worth reading
experiments/              early proofs of concept
fde_project_recommendations.md   guiding principles for the project
```

## Set up the catalog database

Prerequisite: PostgreSQL 17 running locally (see [ADR-0003](docs/adr/0003-catalog-database-native-postgresql.md)). From the project folder in `cmd`:

```cmd
"C:\Program Files\PostgreSQL\17\bin\psql.exe" -U postgres -f db/setup/create_role_and_database.sql
"C:\Program Files\PostgreSQL\17\bin\psql.exe" -U postgres -c "\password hw_app"
copy .env.example .env
"C:\Program Files\PostgreSQL\17\bin\psql.exe" -U hw_app -d hw_store -v ON_ERROR_STOP=1 -f db/migrations/001_products.sql
"C:\Program Files\PostgreSQL\17\bin\psql.exe" -U hw_app -d hw_store -v ON_ERROR_STOP=1 -f db/seed/products_seed.sql
```

Put the `hw_app` password in `.env` (git ignores it), percent-encoding special characters such as `@` (`%40`). `uv run pytest` then also runs the catalog database tests; without a database they are skipped. Product prices in the seed are illustrative mock-store prices.

## Run the extraction evaluation

Prerequisites: [Ollama](https://ollama.com/download) and [uv](https://docs.astral.sh/uv/getting-started/installation/).

```powershell
ollama pull qwen3:4b-instruct-2507-q4_K_M
ollama pull qwen2.5:1.5b
uv sync
uv run pytest
uv run eval/run_extraction_eval.py --model qwen3:4b-instruct-2507-q4_K_M
uv run eval/run_extraction_eval.py --model qwen3:4b-instruct-2507-q4_K_M --scenarios eval/holdout.yaml
```

Run a subset of scenarios with `--ids`, for example `--ids 11 14 31`. Compare prompt versions with `--prompt v2-baseline`, `v3-glossary`, `v4-hybrid`, `v5-compact`, `v6-jobs` or `v7-jobs-scoped` (default). Raw results are written to `eval/results/` (not committed).

See the recommendations for 5 sample customers (add `--with-llm` to extract the requirements with the local model):

```powershell
uv run scripts/try_recommendations.py
```

Chat with the assistant in the terminal (each message takes about 16 seconds):

```powershell
uv run scripts/try_conversation.py --interactive
```

Run the store page with the chat widget (Phase 6), then open http://127.0.0.1:8000/ in a browser. API documentation: http://127.0.0.1:8000/docs. To watch the raw events instead, run `try_api.py` in a second terminal.

```powershell
uv run uvicorn hw_assistant.api:app --host 127.0.0.1 --port 8000
```

```powershell
uv run scripts/try_api.py --interactive
```

Each chat turn is saved to `logs/chats/chats-YYYY-MM-DD.jsonl` (not committed): the masked message, what was understood and shown, and the stage timings. Emails and long numbers are masked, and files older than 30 days are deleted. Set `CHAT_LOG_ENABLED=0` to turn it off; `CHAT_LOG_DIR` and `CHAT_LOG_RETENTION_DAYS` change the folder and the period. See [ADR-0006](docs/adr/0006-chat-logging-for-learning-and-evaluation.md).

On Windows, `run_checks.bat` runs every check in order (about 45 minutes) and writes a summary.

Evaluate full conversations, safety and product questions (about 15, 10 and 5 minutes; run them one after another, because they share one model):

```powershell
uv run eval/run_conversation_eval.py
uv run eval/run_safety_eval.py
uv run eval/run_question_eval.py
```

## Documents

- [Problem brief](docs/phase-0-discovery/problem-brief.md): customer, personas, scope, success criteria
- [Sample customer messages](docs/phase-0-discovery/sample-messages.md): the source of the evaluation set
- [ADR-0001](docs/adr/0001-local-llm-runtime-on-cpu-only-laptop.md): local LLM runtime on a CPU-only laptop
- [ADR-0002](docs/adr/0002-hybrid-extraction-llm-plus-rules.md): hybrid extraction, LLM fields plus deterministic rules
- [ADR-0003](docs/adr/0003-catalog-database-native-postgresql.md): catalog database on native PostgreSQL 17
- [ADR-0004](docs/adr/0004-conversation-and-grounded-explanations.md): conversation logic in code, explanations from reviewed sentences
- [ADR-0005](docs/adr/0005-chat-api-staged-events-and-store-widget.md): chat API with staged events, store-page chat widget, compact extraction output
- [ADR-0006](docs/adr/0006-chat-logging-for-learning-and-evaluation.md): chat logging for learning and evaluation, with masking and 30-day retention
- [ADR-0007](docs/adr/0007-llm-answers-questions-about-the-products.md): the LLM answers questions about the products, from facts written by code
- [Scorecard](docs/phase-7-evaluation/scorecard.md): every target of the brief against measured results
- [Project recommendations](fde_project_recommendations.md): architecture principles and constraints

## Copyright

Copyright (c) 2026 Wael Elkridy. All rights reserved.

This repository is public so that people can read and review the work. No license is granted to copy, modify, or redistribute the code or documents. This is a personal learning project, and outside contributions are not accepted.
