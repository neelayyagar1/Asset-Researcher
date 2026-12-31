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
    # Groups of tags that add up to the item where no single tag states
    # it. Read only under `pick: max`, as one more candidate each, and
    # only for a period in which every tag of the group has a value.
    sums: tuple[tuple[str, ...], ...] = ()
    # A payment. The tags are defined as outflows and so as positive
    # numbers, and a handful of filers sign them the other way: Crown
    # Castle's dividends are filed negative, which gave it a dividend
    # yield of minus six percent. Read as its size.
    magnitude: bool = False

    # Tags read, in order, only for a period in which nothing above has
    # a value: a broader or rougher statement of the same line.
    fallbacks: tuple[str, ...] = ()

    # Tags that state one part of the line. They are read like any
    # other - a landlord's rent is its revenue - but a part being filed
    # is no reason to pass over a fallback that states the whole.
    parts: tuple[str, ...] = ()

    # The tag that states the whole of the line for every class of
    # holder. A tag ahead of it that comes to under half of it is read
    # as one class's share, and the whole is used (fundamentals._pick_main).
    whole: str = ""

    @property
    def stored_tags(self) -> tuple[str, ...]:
        """Every tag the item can be read from, alone or as part of a sum."""
        extra = [t for group in self.sums for t in group] + list(self.fallbacks)
        return self.tags + tuple(t for t in dict.fromkeys(extra) if t not in self.tags)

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
        sums = tuple(tuple(group) for group in spec.get("sums", ()))
        if sums and pick != "max":
            raise ValueError(f"{name}: sums are read only under pick: max")
        if any(len(group) < 2 for group in sums):
            raise ValueError(f"{name}: a sum needs at least two tags")
        out[name] = Concept(
            name=name,
            label=spec["label"],
            kind=kind,
            unit=spec["unit"],
            tags=tuple(spec["tags"]),
            pick=pick,
            taxonomy=spec.get("taxonomy", "us-gaap"),
            sums=sums,
            fallbacks=tuple(spec.get("fallbacks", ())),
            parts=tuple(spec.get("parts", ())),
            whole=str(spec.get("whole", "")),
            magnitude=bool(spec.get("magnitude", False)),
        )
    return out
