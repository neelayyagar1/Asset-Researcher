"""The universe: which companies the screen covers.

A CSV of tickers and CIKs. That it is a file and not a query is
deliberate - a reader who wants a different universe edits it, and what
the screen covers is never a matter of interpretation.
"""

from __future__ import annotations

import csv
from pathlib import Path

_DEFAULT = Path(__file__).parent / "config" / "universe.csv"


def load_universe(path: str | Path | None = None) -> list[tuple[str, int]]:
    """(ticker, cik) pairs, in file order, duplicates dropped."""
    source = Path(path) if path else _DEFAULT
    seen: set[str] = set()
    out: list[tuple[str, int]] = []
    with source.open(encoding="utf-8") as handle:
        lines = [line for line in handle if not line.lstrip().startswith("#")]
    for row in csv.DictReader(lines):
        ticker = (row.get("ticker") or "").strip().upper()
        cik = (row.get("cik") or "").strip()
        if not ticker or not cik.isdigit() or ticker in seen:
            continue
        seen.add(ticker)
        out.append((ticker, int(cik)))
    return out


def load_predecessors(path: str | Path | None = None) -> dict[str, list[int]]:
    """Ticker -> earlier CIKs whose facts belong to the same company."""
    import yaml

    source = Path(path) if path else _DEFAULT.parent / "predecessors.yaml"
    if not source.exists():
        return {}
    raw = yaml.safe_load(source.read_text(encoding="utf-8")) or {}
    return {
        str(ticker).upper(): [int(cik) for cik in ciks]
        for ticker, ciks in raw.items()
    }


def load_former_tickers(path: str | Path | None = None) -> dict[str, str]:
    """Ticker -> the symbol the same company traded under before."""
    import yaml

    source = Path(path) if path else _DEFAULT.parent / "former_tickers.yaml"
    if not source.exists():
        return {}
    raw = yaml.safe_load(source.read_text(encoding="utf-8")) or {}
    return {str(now).upper(): str(was).upper() for now, was in raw.items()}
