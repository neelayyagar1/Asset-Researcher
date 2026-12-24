"""SIC code -> comparison sector. See `config/sectors.yaml` for the table
and for why this is not GICS."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import yaml

_CONFIG = Path(__file__).parent / "config" / "sectors.yaml"


@lru_cache(maxsize=1)
def _table() -> dict:
    return yaml.safe_load(_CONFIG.read_text(encoding="utf-8"))


def sector_for(sic: str, ticker: str = "") -> str:
    table = _table()
    override = table.get("overrides", {}).get(ticker.upper())
    if override:
        return override
    if not sic or not sic.isdigit():
        return table["default"]
    code = int(sic)
    for low, high, name in table["ranges"]:
        if low <= code <= high:
            return name
    return table["default"]


def all_sectors() -> list[str]:
    table = _table()
    names = {name for _, _, name in table["ranges"]}
    names.update(table.get("overrides", {}).values())
    names.add(table["default"])
    return sorted(names)


# The models a `not_for: [financial]` exclusion covers.
FINANCIAL_MODELS = frozenset({"financial", "bank", "insurer"})


def statement_model_for(sic: str, ticker: str, base: str) -> str:
    """Narrow the researcher's "financial" to bank, insurer or ordinary.

    `base` is the researcher's own classification and is returned
    untouched for anything it does not call financial.
    """
    if base != "financial":
        return base
    table = _table().get("financial_models", {})
    override = table.get("tickers", {}).get(ticker.upper())
    if override:
        return override
    if sic and sic.isdigit():
        code = int(sic)
        for model, name in (("bank", "bank"), ("insurer", "insurer"), ("ordinary", "standard")):
            if any(low <= code <= high for low, high in table.get(model, ())):
                return name
    return "financial"
