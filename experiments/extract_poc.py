import sys
import time
from typing import Literal

import ollama
from pydantic import BaseModel, Field

# Arabic-Indic (٠-٩) and Persian (۰-۹) digits -> Western digits.
# Deterministic code owns numbers, not the LLM.
DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")


class Requirements(BaseModel):
    use_cases: list[Literal[
        "office", "study", "programming", "gaming",
        "video_editing", "graphic_design", "general",
    ]]
    budget_amount: float | None = None
    budget_currency: Literal["AED", "USD", "EGP"] | None = None
    form_factor: Literal["laptop", "desktop", "any"] = "any"
    reply_language: Literal["ar", "en"]
    missing_info: list[str] = Field(default_factory=list)


SYSTEM_PROMPT = """You extract computer-purchase requirements from a customer message.
Return only JSON that matches the schema.
- use_cases: activities the customer mentions.
- budget_amount / budget_currency: only if the customer states them; never guess.
  "درهم" means AED.
- reply_language: "ar" if the message is mainly Arabic script or Arabizi, otherwise "en".
- missing_info: short English names of important information that is missing,
  for example "budget", "form_factor", "games".
Do not recommend products."""


def extract(model: str, message: str) -> None:
    normalized = message.translate(DIGITS)
    start = time.perf_counter()
    response = ollama.chat(
        model=model,
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": normalized},
        ],
        format=Requirements.model_json_schema(),
        options={"temperature": 0, "num_ctx": 4096, "num_predict": 200},
    )
    elapsed = time.perf_counter() - start

    requirements = Requirements.model_validate_json(response.message.content)
    print(requirements.model_dump_json(indent=2))
    print(f"time={elapsed:.1f}s  output_tokens={response.eval_count}")


if __name__ == "__main__":
    extract(model=sys.argv[1], message=sys.argv[2])
