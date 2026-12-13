# AI-Powered Hardware Recommendation Assistant

A conversational assistant that helps non-technical customers of a UAE electronics store choose the right laptop or desktop, in Arabic or English, using a **locally hosted open-source LLM** and the store's own product catalog.

This is a hands-on learning project for the **Forward Deployed Engineer (FDE)** role: start from a business problem, design within real constraints, integrate an LLM with existing systems and data, and prove the result with measurements.

## The problem

Customers buying a computer for programming, gaming, or video editing often don't know which CPU, GPU, RAM, or storage they need. They spend hours comparing specifications, delay the purchase, or buy the wrong device. For the store, this means abandoned carts, repetitive support questions, and returns.

## The approach

The core design decision: **the LLM understands and explains; trusted data and deterministic code decide.**

| Responsibility | Owner | Why |
|---|---|---|
| Understand the customer (Arabic, English, dialects, Arabizi) | LLM | Natural language is what LLMs are good at |
| Extract structured requirements (use cases, budget, form factor) | LLM, validated by Pydantic | Turns free text into data the backend can trust |
| Normalize digits, convert currencies to AED | Code | Small models corrupt numbers; arithmetic must be exact |
| Map use cases to hardware specifications | Code (rules as data) | Testable, explainable, easy to change |
| Search and filter products, check budget and stock | Code + database | The catalog is the single source of truth |
| Explain why each product fits | LLM, using only database records | Grounded explanations, no invented products or prices |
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
    DB --> E[LLM: explain the matched products]
    E --> UI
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
| Candidate models | Qwen3 4B Instruct 2507, Qwen2.5 1.5B | Apache 2.0 |
| Language and tooling | Python 3.12, [uv](https://docs.astral.sh/uv/) | PSF, MIT / Apache 2.0 |
| Structured output and validation | Pydantic | MIT |
| Product database (planned) | PostgreSQL in Docker Compose | PostgreSQL License |

## Project status

| Phase | Goal | Status |
|---|---|---|
| 0. Discovery | Problem brief, personas, success criteria, evaluation messages | Done |
| 1. Model bake-off | Local LLM setup, extraction schema, evaluation harness, model choice | In progress |
| 2. Catalog database | Schema and a realistic sample catalog in AED | Planned |
| 3. Requirement mapping | Use-case-to-specification rules | Planned |
| 4. Search and ranking | Filtering, scoring, near-miss alternatives | Planned |
| 5. Orchestration and API | Conversation state, clarifying questions, explanations | Planned |
| 6. Chat interface | Mock store page with an Arabic (RTL) and English chat widget | Planned |
| 7. Evaluation and hardening | Full scenario runs, hallucination and injection checks, latency | Planned |

No quality numbers are claimed until they are measured against the evaluation set.

## Lessons so far

- **Thinking models are too slow on a CPU.** A Qwen3 4B "thinking" build spent 13–41 minutes on one answer. The non-thinking instruct build with structured output and an output cap answers an extraction request in about 10–40 seconds.
- **Output tokens are the main cost.** At about 4 tokens per second, the design keeps every LLM output short: compact JSON for extraction, brief explanations, and streaming.
- **Numbers belong to code.** The model rewrote the budget `٤٠٠٠` (4000 in Arabic-Indic digits) as `٤٨٨٨` within one answer. Digits are now normalized before the LLM sees the text.
- **Unconstrained models invent products and stores.** Free-form answers named non-existent shops and guessed prices. Grounding in the catalog is a requirement, not an option.
- **Silent defaults hide failures.** Optional fields in the JSON schema let the model skip the budget, and Pydantic quietly filled in `None`. All fields are now required, even the nullable ones.

## Repository layout

```text
docs/
  phase-0-discovery/      problem brief and sample customer messages
  adr/                    Architecture Decision Records
eval/
  scenarios.yaml          32 evaluation scenarios with expected extraction results
  run_extraction_eval.py  evaluation harness (scores each field, saves raw results)
src/hw_assistant/
  extraction.py           extraction schema v2, system prompt, Ollama call
experiments/              early proofs of concept
fde_project_recommendations.md   guiding principles for the project
```

## Run the extraction evaluation

Prerequisites: [Ollama](https://ollama.com/download) and [uv](https://docs.astral.sh/uv/getting-started/installation/).

```powershell
ollama pull qwen3:4b-instruct-2507-q4_K_M
ollama pull qwen2.5:1.5b
uv sync
uv run eval/run_extraction_eval.py --model qwen2.5:1.5b --model qwen3:4b-instruct-2507-q4_K_M
```

Run a subset of scenarios with `--ids`, for example `--ids 11 14 31`. Raw results are written to `eval/results/` (not committed).

## Documents

- [Problem brief](docs/phase-0-discovery/problem-brief.md): customer, personas, scope, success criteria
- [Sample customer messages](docs/phase-0-discovery/sample-messages.md): the source of the evaluation set
- [ADR-0001](docs/adr/0001-local-llm-runtime-on-cpu-only-laptop.md): local LLM runtime on a CPU-only laptop
- [Project recommendations](fde_project_recommendations.md): architecture principles and constraints

## Copyright

Copyright (c) 2026 Wael Elkridy. All rights reserved.

This repository is public so that people can read and review the work. No license is granted to copy, modify, or redistribute the code or documents. This is a personal learning project, and outside contributions are not accepted.
