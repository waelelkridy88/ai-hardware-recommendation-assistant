# ADR-0001: Local LLM runtime on a CPU-only laptop

- **Status:** Proposed
- **Date:** 2026-12-11

## Context

The whole project must run locally at zero cost (CLAUDE.md §6). The development machine is:

| Resource | Value | Impact |
|---|---|---|
| CPU | Intel Core i7-8550U, 4 cores / 8 threads | Inference runs on CPU only. Expect roughly 5–15 tokens/s for a 3–4B model. |
| RAM | 8 GB | Shared by Windows, Docker Desktop (WSL2 VM), PostgreSQL, the backend, the browser and the model. |
| GPU | Intel UHD 620 (integrated) | No CUDA. No useful GPU acceleration. |
| Disk | ~36 GB free on C: (after cleanup on 2026-12-12; was ~6 GB) | Enough for 2–4 small models plus Docker images. |

## Decision (proposed)

1. Run **Ollama natively on Windows**, not inside Docker. A container gives no GPU benefit here, and running natively avoids reserving model memory inside the WSL2 VM.
2. Run **PostgreSQL, the backend and the mock store in Docker Compose**. The backend reaches Ollama at `http://host.docker.internal:11434`.
3. Target **small models (1.5B–4B parameters, 4-bit quantized)**. Bake-off candidates:

   | Model | License | License type | Role |
   |---|---|---|---|
   | `qwen3:4b` | Apache 2.0 | OSI open source | Primary candidate: strong multilingual and Arabic support, tool calling |
   | `qwen2.5:1.5b` | Apache 2.0 | OSI open source | Fallback if memory is too tight |
   | `qwen2.5:3b` | Qwen Research License | Source-available, non-commercial only | Comparison baseline only |
   | `gemma3:4b` | Gemma Terms of Use | Open weights, custom terms (not OSI) | Comparison baseline only |

   Only OSI open-source models (Apache 2.0, MIT) may become the selected model, per CLAUDE.md §6.1.
   Source-available models may appear in the bake-off for learning and comparison, because non-commercial
   educational use is permitted by their terms. Verify each license on the model card before download,
   since terms can change between versions.
4. Cap the Docker Desktop WSL2 VM memory (for example 3 GB in `%UserProfile%\.wslconfig`) so the model keeps enough RAM.

## Consequences

- Small models make more mistakes in requirement extraction and Arabic nuance. The architecture compensates: the LLM only extracts and explains, while deterministic code handles spec mapping and product search.
- Responses will be slow (several seconds). This is acceptable for a learning project. Streaming output improves perceived speed.
- The LLM sits behind a single adapter interface, so a larger model or another machine can replace it later without code changes.
- **Prerequisite (done):** at least 25–30 GB free on C: before Phase 1.
- Only about 1–2 GB RAM is free during normal use. Close heavy applications before running models, and aim for at least 4 GB free.

## Alternatives considered

- **Ollama in Docker:** more uniform setup, but no benefit without a GPU and extra memory overhead. Rejected for this machine.
- **7B–8B models:** better quality, but about 5 GB RAM at 4-bit. Too tight with 8 GB total. Revisit on better hardware.
- **Free hosted GPU notebooks (for example Kaggle):** useful for a one-off comparison of larger models, but this is a proprietary platform with quotas that can change. Optional, never a runtime dependency.
- **Paid LLM APIs:** excluded by project constraints.
- **Llama 3.2 3B:** good quality at this size, but the Llama Community License is not OSI open source and its Arabic support is weaker than Qwen's. Not shortlisted.
