"""Where does the model's time go? (Phase 6, step C)

Ollama reports, for each request, how many prompt tokens it processed (prompt_eval_count) and
how long that took, and how many tokens it generated (eval_count) and how long that took.
Prompt tokens already in Ollama's cache from the previous request are not processed again.

This runs the same sequence a real conversation does (extraction, extraction, explanation,
extraction) and prints the breakdown, to test one hypothesis: the extraction and explanation
prompts are different, so each call may push the other's prompt out of the cache.

    uv run experiments/latency_breakdown.py
"""

import json
import sys

import ollama

from hw_assistant.explanation import LLMWhy, PROMPTS as EXPLAIN_PROMPTS
from hw_assistant.extraction import DEFAULT_MODEL, DEFAULT_PROMPT_VERSION, KEEP_ALIVE, PROMPTS, _LLM_SCHEMAS, normalize

EXPLAIN_REQUEST = {
    "customer_uses": ["gaming"],
    "product": {"product": 1, "name": "HP Victus 16 s1000ne", "cpu": "AMD Ryzen 7 8845HS",
                "gpu": "NVIDIA GeForce RTX 4060 Laptop", "ram": "16 GB", "storage": "1 TB SSD",
                "screen": "16.1-inch"},
}


def extraction(message: str):
    return ollama.chat(
        model=DEFAULT_MODEL, keep_alive=KEEP_ALIVE,
        messages=[{"role": "system", "content": PROMPTS[DEFAULT_PROMPT_VERSION]},
                  {"role": "user", "content": normalize(message)}],
        format=_LLM_SCHEMAS[DEFAULT_PROMPT_VERSION].model_json_schema(),
        options={"temperature": 0, "num_ctx": 4096, "num_predict": 300},
    )


def explanation():
    return ollama.chat(
        model=DEFAULT_MODEL, keep_alive=KEEP_ALIVE,
        messages=[{"role": "system", "content": EXPLAIN_PROMPTS["v2-strengths"].format(language="English")},
                  {"role": "user", "content": json.dumps(EXPLAIN_REQUEST)}],
        format=LLMWhy.model_json_schema(),
        options={"temperature": 0, "num_ctx": 4096, "num_predict": 200},
    )


def show(label: str, r) -> dict:
    row = {
        "step": label,
        "prompt_tokens": r.prompt_eval_count or 0,
        "prompt_s": round((r.prompt_eval_duration or 0) / 1e9, 1),
        "output_tokens": r.eval_count or 0,
        "output_s": round((r.eval_duration or 0) / 1e9, 1),
        "total_s": round((r.total_duration or 0) / 1e9, 1),
    }
    print(f"{label:<34} prompt {row['prompt_tokens']:>5} tok in {row['prompt_s']:>5} s | "
          f"output {row['output_tokens']:>4} tok in {row['output_s']:>5} s | total {row['total_s']:>5} s")
    return row


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    show("0. warm-up extraction", extraction("hello"))
    show("1. extraction (cache warm)", extraction("I want a gaming laptop for 5000 AED"))
    show("2. extraction again (cache warm)", extraction("ابغى لابتوب للبرمجة بحدود 4000 درهم"))
    show("3. explanation (other prompt)", explanation())
    show("4. extraction after explanation", extraction("I want a gaming laptop for 5000 AED"))
    show("5. explanation after extraction", explanation())


if __name__ == "__main__":
    main()
