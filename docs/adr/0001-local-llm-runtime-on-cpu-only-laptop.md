# ADR-0001: Local LLM runtime on a CPU-only laptop

- **Status:** Accepted
- **Date:** 2026-12-11 (proposed), 2026-12-13 (accepted after the Phase 1 bake-off)

## Selected model

**`qwen3:4b-instruct-2507-q4_K_M`** (Qwen3 4B Instruct 2507, 4-bit, Apache 2.0), run natively by Ollama.
The evidence is in the "Bake-off results" section below.

## Context

The whole project must run locally at zero cost (CLAUDE.md §6). The development machine is:

| Resource | Value | Impact |
|---|---|---|
| CPU | Intel Core i7-8550U, 4 cores / 8 threads | Inference runs on CPU only. Measured: about 4–5 output tokens/s and about 30 prompt tokens/s for a 4B model (the original estimate of 5–15 tokens/s was too optimistic). |
| RAM | 8 GB | Shared by Windows, Docker Desktop (WSL2 VM), PostgreSQL, the backend, the browser and the model. |
| GPU | Intel UHD 620 (integrated) | No CUDA. No useful GPU acceleration. |
| Disk | ~36 GB free on C: (after cleanup on 2026-12-12; was ~6 GB) | Enough for 2–4 small models plus Docker images. |

## Decision

1. Run **Ollama natively on Windows**, not inside Docker. A container gives no GPU benefit here, and running natively avoids reserving model memory inside the WSL2 VM.
2. Run **PostgreSQL, the backend and the mock store in Docker Compose**. The backend reaches Ollama at `http://host.docker.internal:11434`.
   *Amended by [ADR-0003](0003-catalog-database-native-postgresql.md):* during development PostgreSQL runs as the native Windows service; Docker Compose returns in Phase 7 for packaging.
3. Target **small models (1.5B–4B parameters, 4-bit quantized)**. Bake-off candidates:

   | Model | License | License type | Role |
   |---|---|---|---|
   | `qwen3:4b` | Apache 2.0 | OSI open source | Rejected: this tag is the **Thinking-2507** build, which always reasons before answering (13–41 min per free-form answer on this CPU) |
   | `qwen3:4b-instruct-2507-q4_K_M` | Apache 2.0 | OSI open source | **Selected**: the non-thinking Instruct build of the same model |
   | `qwen2.5:1.5b` | Apache 2.0 | OSI open source | Fallback if memory is too tight |
   | `qwen2.5:3b` | Qwen Research License | Source-available, non-commercial only | Comparison baseline only |
   | `gemma3:4b` | Gemma Terms of Use | Open weights, custom terms (not OSI) | Comparison baseline only |

   Only OSI open-source models (Apache 2.0, MIT) may become the selected model, per CLAUDE.md §6.1.
   Source-available models may appear in the bake-off for learning and comparison, because non-commercial
   educational use is permitted by their terms. Verify each license on the model card before download,
   since terms can change between versions.
4. Cap the Docker Desktop WSL2 VM memory (for example 3 GB in `%UserProfile%\.wslconfig`) so the model keeps enough RAM.

## Bake-off results

Task: requirement extraction with structured output (JSON schema enforced by Ollama, validated by Pydantic),
`temperature 0`, `num_ctx 4096`, `num_predict 300`, measured on this laptop with `eval/run_extraction_eval.py`
against the 32 scenarios in `eval/scenarios.yaml`. Prompt: `v2-baseline`.

| Metric | `qwen2.5:1.5b` | `qwen3:4b-instruct-2507-q4_K_M` |
|---|---|---|
| Scenarios fully correct | 1/32 (3%) | 15/32 (47%) |
| Fields correct | 134/205 (65%) | 181/205 (88%) |
| Scope correct | 21/32 | 29/32 |
| Out-of-scope requests detected | 0/6 | 5/6 |
| Budget amount / currency | 24/26, 22/23 | 25/26, 23/23 |
| Reply language | 26/30 | 30/30 |
| Use cases | 9/32 | 24/32 |
| Invalid JSON | 0 | 0 |
| Average / maximum time per extraction | 8.5 s / 10.4 s | 31.4 s / 72.9 s |
| Average output tokens | 103 | 113 |

Why `qwen3:4b-instruct`: it is about 3.7 times slower, but the 1.5B model misses most out-of-scope requests
and most use cases, which would make the recommendations wrong. Correctness of the business-critical fields
(scope, budget, currency, language) decides; speed is handled with short outputs and streaming.

Earlier manual tests (same laptop, Arabic message, no schema):

| Setup | Output tokens | Time |
|---|---|---|
| `qwen3:4b` (thinking build) | 2,961 and 6,956 | 13 min and 41 min |
| `qwen3:4b-instruct`, free-form answer | 1,672 | 6 min |
| `qwen3:4b-instruct`, structured extraction | 67 | 38 s (including model load) |

Lessons recorded here because they shaped the decision:
- Output tokens dominate latency on this CPU. Every LLM call must ask for a short, structured answer.
- Thinking-only builds are unusable on this hardware; check `ollama show <model>` for the `thinking` capability and the sampling defaults before using a tag.
- Free-form answers invented stores, models and prices; the model must never be the source of product facts.

## Consequences

- Small models make more mistakes in requirement extraction and Arabic nuance. The architecture compensates: the LLM only extracts and explains, while deterministic code handles spec mapping and product search.
- Responses are slow: about 30 s for one extraction, and a full turn (extraction plus explanation) will take longer. This is acceptable for a learning project. Streaming output and a visible "working" indicator improve perceived speed. Revisit if a GPU machine becomes available.
- The LLM sits behind a single adapter interface, so a larger model or another machine can replace it later without code changes.
- **Prerequisite (done):** at least 25–30 GB free on C: before Phase 1.
- Only about 1–2 GB RAM is free during normal use. Close heavy applications before running models, and aim for at least 4 GB free.

## Alternatives considered

- **Ollama in Docker:** more uniform setup, but no benefit without a GPU and extra memory overhead. Rejected for this machine.
- **7B–8B models:** better quality, but about 5 GB RAM at 4-bit. Too tight with 8 GB total. Revisit on better hardware.
- **Free hosted GPU notebooks (for example Kaggle):** useful for a one-off comparison of larger models, but this is a proprietary platform with quotas that can change. Optional, never a runtime dependency.
- **Paid LLM APIs:** excluded by project constraints.
- **Llama 3.2 3B:** good quality at this size, but the Llama Community License is not OSI open source and its Arabic support is weaker than Qwen's. Not shortlisted.
