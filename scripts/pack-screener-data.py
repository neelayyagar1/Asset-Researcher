#!/usr/bin/env python3
"""Seal the screen's data store into the blob the deployed site ships.

    python scripts/pack-screener-data.py

Reads SAMPLES_KEY from the environment or .env, and writes
asset_screener/sealed/screener.enc, which is committed. Run it after a
data refresh, once the app has been opened locally so the year-ago and
quarterly panels are on disk beside the store.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from asset_screener.bundle import BUNDLE_PATH, pack, unpack  # noqa: E402

STORE = ROOT / "data" / "screener" / "screener.db"


def main() -> int:
    key = os.environ.get("SAMPLES_KEY", "")
    if not key and (ROOT / ".env").exists():
        from dotenv import dotenv_values

        key = str(dotenv_values(ROOT / ".env").get("SAMPLES_KEY") or "")
    if not key:
        print("Set SAMPLES_KEY: the key the research notes are sealed under.")
        return 1
    if not STORE.exists():
        print(f"No store at {STORE}. Build one with scripts/build-screener-data.py.")
        return 1
    cache = STORE.parent / "cache"
    blob = pack(STORE, cache, key)
    BUNDLE_PATH.parent.mkdir(parents=True, exist_ok=True)
    BUNDLE_PATH.write_bytes(blob)
    # Opened again before anyone relies on it.
    import tempfile

    with tempfile.TemporaryDirectory() as scratch:
        opened = unpack(blob, key, Path(scratch))
        same = opened.stat().st_size == STORE.stat().st_size
        panels = sorted(p.name for p in (Path(scratch) / "cache").glob("*.json"))
    print(f"{BUNDLE_PATH.relative_to(ROOT)}: {len(blob) / 1e6:.1f} MB, "
          f"store {'intact' if same else 'DIFFERS'}, panels: {', '.join(panels) or 'none'}")
    return 0 if same else 1


if __name__ == "__main__":
    raise SystemExit(main())
