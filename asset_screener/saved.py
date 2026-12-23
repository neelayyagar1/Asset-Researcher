"""Screens a reader has saved, kept as files beside the data store.

A saved screen is the criteria, weights, filters and any formulas of
the reader's own - the same JSON the download button gives. Keeping
them on disk is what lets the first page list previous work, the way
Asset Researcher lists previous reports.

They are shared by everyone using this copy of the app. That is right
for one desk and wrong for a public deployment, where the download
and upload on the Screen page are the private route.
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

MAX_SAVED = 200
MAX_BYTES = 256 * 1024
_SLUG = re.compile(r"^[a-z0-9][a-z0-9-]{0,79}$")


@dataclass(frozen=True)
class SavedScreen:
    slug: str
    name: str
    criteria: int
    saved_at: str  # ISO, to the minute


def directory(root: Path) -> Path:
    override = os.environ.get("SCREENER_SCREENS")
    return Path(override) if override else root / "data" / "screener" / "screens"


def slug_for(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:80]
    return slug or "screen"


def save(folder: Path, payload: dict, now: datetime | None = None) -> SavedScreen:
    """Write a screen under its name. The same name saves over itself."""
    name = str(payload.get("name") or "Untitled screen")[:120]
    slug = slug_for(name)
    folder.mkdir(parents=True, exist_ok=True)
    existing = {p.stem for p in folder.glob("*.json")}
    if slug not in existing and len(existing) >= MAX_SAVED:
        raise ValueError(
            f"There are already {MAX_SAVED} saved screens. Delete one first."
        )
    stamped = dict(payload)
    stamped["saved_at"] = (now or datetime.now()).isoformat(timespec="minutes")
    text = json.dumps(stamped, indent=2)
    if len(text.encode("utf-8")) > MAX_BYTES:
        raise ValueError("That screen is too large to save.")
    target = folder / f"{slug}.json"
    scratch = folder / f".{slug}.tmp"
    scratch.write_text(text, encoding="utf-8")
    scratch.replace(target)
    return _describe(slug, stamped)


def _describe(slug: str, payload: dict) -> SavedScreen:
    picks = payload.get("picks")
    return SavedScreen(
        slug=slug,
        name=str(payload.get("name") or slug)[:120],
        criteria=len(picks) if isinstance(picks, list) else 0,
        saved_at=str(payload.get("saved_at") or "")[:16],
    )


def listing(folder: Path) -> list[SavedScreen]:
    """Saved screens, newest first. A file that is not one is skipped."""
    out = []
    if not folder.is_dir():
        return out
    for path in folder.glob("*.json"):
        if not _SLUG.match(path.stem):
            continue
        try:
            if path.stat().st_size > MAX_BYTES:
                continue
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(payload, dict):
            out.append(_describe(path.stem, payload))
    out.sort(key=lambda s: (s.saved_at, s.name), reverse=True)
    return out[:MAX_SAVED]


def read(folder: Path, slug: str) -> bytes:
    """The raw file, for the same validation an uploaded screen gets."""
    if not _SLUG.match(slug):
        raise ValueError("That is not a saved screen.")
    return (folder / f"{slug}.json").read_bytes()


def delete(folder: Path, slug: str) -> None:
    if not _SLUG.match(slug):
        raise ValueError("That is not a saved screen.")
    (folder / f"{slug}.json").unlink(missing_ok=True)
