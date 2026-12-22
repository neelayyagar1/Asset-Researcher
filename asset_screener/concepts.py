"""The line items the screen knows, loaded from `config/concepts.yaml`."""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import yaml

_CONFIG = Path(__file__).parent / "config" / "concepts.yaml"

KINDS = ("flow", "stock", "average")


@dataclass(frozen=True)
class Concept:
    name: str
    label: str
    kind: str  # flow | stock | average
    unit: str  # USD | shares | USD/shares
    tags: tuple[str, ...]
    pick: str = "first"  # first | max
    taxonomy: str = "us-gaap"

    @property
    def is_duration(self) -> bool:
        return self.kind in ("flow", "average")


@lru_cache(maxsize=1)
def load_concepts() -> dict[str, Concept]:
    raw = yaml.safe_load(_CONFIG.read_text(encoding="utf-8"))
    out: dict[str, Concept] = {}
    for name, spec in raw["items"].items():
        kind = spec["kind"]
        if kind not in KINDS:
            raise ValueError(f"{name}: unknown kind {kind!r}")
        pick = spec.get("pick", "first")
        if pick not in ("first", "max"):
            raise ValueError(f"{name}: unknown pick {pick!r}")
        out[name] = Concept(
            name=name,
            label=spec["label"],
            kind=kind,
            unit=spec["unit"],
            tags=tuple(spec["tags"]),
            pick=pick,
            taxonomy=spec.get("taxonomy", "us-gaap"),
        )
    return out
