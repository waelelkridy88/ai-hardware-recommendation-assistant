"""Benefit explanations (Phase 7, step C): why the best match suits the customer, without a model.

The sentences live in config/benefits.yaml, reviewed by the store. This module chooses the ones
that are true for the product and fills in the values from the database. Same input, same text.

Why not the model: v2 texts were generic or contradicted the limitation note, and v3 texts
promised performance the catalog cannot support (docs/phase-7-evaluation/explanation-results.md).
"""

import string
from functools import lru_cache
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, TypeAdapter

from hw_assistant.catalog import Product
from hw_assistant.matching import Specs, load_rules

BENEFITS_FILE = Path(__file__).resolve().parents[2] / "config" / "benefits.yaml"
MAX_BENEFITS = 3
LARGE_SCREEN_INCHES = 15

Part = Literal["cpu", "gpu", "ram", "storage", "weight", "screen"]
_SPEC_OF_PART = {"cpu": "cpu_tier", "gpu": "gpu_tier", "ram": "ram_gb", "storage": "storage_gb"}


class Benefit(BaseModel):
    model_config = ConfigDict(extra="forbid")
    part: Part
    en: str
    ar: str


def load_benefits(path: Path = BENEFITS_FILE) -> dict[str, list[Benefit]]:
    """Load and validate the sentences. A missing use or a wrong {value} fails at start-up."""
    benefits = TypeAdapter(dict[str, list[Benefit]]).validate_python(
        yaml.safe_load(path.read_text(encoding="utf-8")))
    uses = set(load_rules().use_cases)
    if set(benefits) != uses:
        raise ValueError(f"benefits.yaml and use_case_rules.yaml differ: {sorted(set(benefits) ^ uses)}")
    for use, items in benefits.items():
        parts = [b.part for b in items]
        if len(parts) != len(set(parts)):
            raise ValueError(f"{use}: a part is listed twice")
        for b in items:
            for text in (b.en, b.ar):
                fields = [name for _, name, _, _ in string.Formatter().parse(text) if name is not None]
                if fields != [b.part]:
                    raise ValueError(f"{use}/{b.part}: the sentence must contain {{{b.part}}} once: {text}")
    return benefits


@lru_cache(maxsize=1)
def default_benefits() -> dict[str, list[Benefit]]:
    return load_benefits()


def storage_text(gb: int) -> str:
    return f"{gb // 1024} TB SSD" if gb >= 1024 and gb % 1024 == 0 else f"{gb} GB SSD"


def true_parts(p: Product, specs_met: tuple[str, ...], recommended: Specs, light_kg) -> dict[str, str]:
    """The parts that are real strengths of this product, with their values from the database."""
    values = {"cpu": p.cpu, "gpu": p.gpu, "ram": str(p.ram_gb), "storage": storage_text(p.storage_gb)}
    found = {part: value for part, value in values.items() if _SPEC_OF_PART[part] in specs_met}
    if recommended.gpu_tier <= 1:       # the job needs no graphics power: not worth telling
        found.pop("gpu", None)
    if p.type == "laptop" and p.weight_kg is not None and p.weight_kg <= light_kg:
        found["weight"] = f"{p.weight_kg:g}"
    if p.screen_inches is not None and p.screen_inches >= LARGE_SCREEN_INCHES:
        found["screen"] = f"{p.screen_inches.normalize():f}"
    return found


def benefit_sentences(uses: list[str], parts: dict[str, str], language: str,
                      benefits: dict[str, list[Benefit]] | None = None) -> list[str]:
    """At most three sentences, each about a different part. With several uses they take turns, so
    "gaming and studying" is not explained by gaming alone."""
    benefits = benefits or default_benefits()
    queues = [[b for b in benefits[use] if b.part in parts] for use in uses]
    chosen: list[str] = []
    told: set[str] = set()
    while len(chosen) < MAX_BENEFITS and any(queues):
        for queue in queues:
            while queue and queue[0].part in told:
                queue.pop(0)
            if queue and len(chosen) < MAX_BENEFITS:
                b = queue.pop(0)
                told.add(b.part)
                chosen.append(getattr(b, language).format(**{b.part: parts[b.part]}))
    return chosen
