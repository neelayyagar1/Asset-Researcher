"""What Asset Researcher has already written about a company.

The screen ranks five hundred companies on numbers. Asset Researcher
reads one company's filings and writes a note about it. Where a note
exists for a company the screen has ranked, the note's own finding is
set beside the rank - the one sentence the note says that no other note
does, lifted from the note as written and never rephrased here.

The notes ship sealed (asset_researcher/hosting/samples.py). Without the
key there are none to show, and the screen says nothing about them.
"""

from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _key(st=None) -> str:
    if os.environ.get("SAMPLES_KEY"):
        return os.environ["SAMPLES_KEY"]
    if st is not None:
        try:
            return str(st.secrets["SAMPLES_KEY"])
        except Exception:
            pass
    env = ROOT / ".env"
    if env.exists():
        try:
            from dotenv import dotenv_values

            return str(dotenv_values(env).get("SAMPLES_KEY") or "")
        except Exception:
            return ""
    return ""


def research_notes(tickers: set[str], st=None, key: str | None = None) -> dict[str, dict]:
    """{ticker: {"title", "finding", "metric", "value", "record"}} for
    every sealed note about a company in `tickers`. Empty when the notes
    cannot be opened; that is a normal answer, not an error."""
    key = _key(st) if key is None else key
    if not key:
        return {}
    try:
        from asset_researcher.hosting import samples
        from asset_researcher.ui import note_index

        opened = samples.unpack(samples.SAMPLES_PATH.read_bytes(), key)
    except Exception:
        return {}
    out: dict[str, dict] = {}
    for sample in opened:
        ticker = sample.slug.upper()
        if ticker not in tickers:
            continue
        said = note_index.summarise(sample.html)
        if not said.get("takeaway"):
            continue
        out[ticker] = {
            "title": sample.title,
            "finding": said["takeaway"],
            "metric": said.get("metric", ""),
            "value": said.get("value", ""),
            "record": said.get("record", ""),
            "slug": sample.slug,
        }
    return out
