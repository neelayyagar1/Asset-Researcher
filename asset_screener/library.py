"""The criteria library, loaded and checked.

Every formula in `config/criteria.yaml` is parsed when the library
loads and every name in it is resolved against what exists, so a typo
in the library is a failure at start-up rather than a column of blanks
a reader has to notice.
"""

from __future__ import annotations

import ast
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

import yaml

from asset_screener.concepts import load_concepts
from asset_screener.formula import FormulaError, names_in, parse
from asset_screener.sectors import FINANCIAL_MODELS

_CONFIG = Path(__file__).parent / "config" / "criteria.yaml"

UNITS = ("pct", "x", "usd", "days", "score", "count", "ratio")
DIRECTIONS = ("higher", "lower", "neutral")

# Values that exist only "now" and come from outside the filed line items.
# Each maps to where it comes from, which the library screen prints.
SCALARS: dict[str, str] = {
    "price": "Quote",
    "reference_market_cap": "Quote",
    "implied_fcf_growth": "SEC filings and Quote",
    "late_filings_3y": "SEC filing index",
    "restatement_notices_3y": "SEC filing index",
    "auditor_changes_3y": "SEC filing index",
    "officer_changes_1y": "SEC filing index",
    "impairment_notices_3y": "SEC filing index",
    "mom_12_1": "Price history",
    "ret_1m": "Price history",
    "ret_3m": "Price history",
    "ret_6m": "Price history",
    "ret_12m": "Price history",
    "vol_1y": "Price history",
    "beta_universe": "Price history",
    "pct_from_high": "Price history",
    "max_drawdown_1y": "Price history",
    "dollar_volume_20d": "Price history",
    "next_report_days": "SEC filing index",
    "short_shares": "FINRA short interest",
    "days_to_cover": "FINRA short interest",
    "short_shares_change": "FINRA short interest",
    "insider_net_value_12m": "SEC Form 4",
    "insider_buyers_12m": "SEC Form 4",
    "insider_buyers_3m": "SEC Form 4",
    "insider_conviction": "SEC Form 4",
    # What one common share was paid, from the exchange's own record.
    "div_ps_12m": "Dividend record",
    "div_ps_growth_5y": "Dividend record",
}

# Lines and derived items that say nothing of a bank or an insurer: its
# operating cash flow is the movement of its loan book, and its debt is
# its raw material.
_NOT_A_BANKS = frozenset({
    "fcf", "capex", "operating_cash_flow", "ebit", "ebitda", "nopat", "ev", "net_debt",
    "total_debt", "invested_capital", "avg_invested_capital", "roic", "cogs", "gross_profit",
    "gross_margin", "operating_margin", "fcf_margin", "inventory", "working_capital",
    "current_assets", "current_liabilities", "current_ratio", "dso", "dio", "dpo",
    "cash_conversion_cycle", "fcf_smooth", "fcf_growth_smooth", "depreciation_amortization",
})

FAMILIES = (
    "Valuation", "Quality", "Growth", "Capital returns", "Balance sheet",
    "Financials and property", "Accounting flags", "Market", "Insiders",
    "Custom",
)


@dataclass(frozen=True)
class Criterion:
    id: str
    label: str
    family: str
    formula: str
    unit: str
    better: str
    description: str = ""
    not_for: tuple[str, ...] = ()
    # Statement models the criterion exists for. Empty means all of them.
    only_for: tuple[str, ...] = ()
    origin: str = "library"  # library | formula | upload
    tree: ast.Expression | None = field(default=None, compare=False, repr=False)

    def applies_to(self, statement_model: str, sector: str = "") -> bool:
        if self.only_for and statement_model not in self.only_for:
            return False
        if statement_model in FINANCIAL_MODELS and "financial" in self.not_for:
            return False
        return (
            statement_model not in self.not_for
            and sector.lower() not in self.not_for
        )


@dataclass(frozen=True)
class Library:
    derived: dict[str, ast.Expression]
    criteria: tuple[Criterion, ...]

    def by_id(self) -> dict[str, Criterion]:
        return {c.id: c for c in self.criteria}

    def families(self) -> list[str]:
        present = {c.family for c in self.criteria}
        return [f for f in FAMILIES if f in present]


def known_names(derived: dict[str, ast.Expression]) -> set[str]:
    return set(load_concepts()) | set(derived) | set(SCALARS)


def sources_of(criterion: Criterion, derived: dict[str, ast.Expression]) -> list[str]:
    """Where a criterion's inputs come from, followed through the
    derived items it reads."""
    concepts = load_concepts()
    seen: set[str] = set()
    sources: set[str] = set()
    pending = list(names_in(criterion.tree)) if criterion.tree else []
    while pending:
        name = pending.pop()
        if name in seen:
            continue
        seen.add(name)
        if name in derived:
            pending.extend(names_in(derived[name]))
            # A derived item that names itself reads the filed line.
            if name in concepts:
                sources.add("SEC filings")
        elif name in concepts:
            sources.add("SEC filings")
        elif name in SCALARS:
            # One scalar is built from two sources; named as both, so a
            # criterion reading it does not list "SEC filings" twice.
            sources.update(SCALARS[name].split(" and "))
    order = [
        "SEC filings", "Quote", "SEC filing index",
        "SEC Form 4", "Price history", "FINRA short interest",
        "Dividend record",
    ]
    return [s for s in order if s in sources]


def make_criterion(spec: dict, known: set[str], origin: str = "library") -> Criterion:
    """Build and validate one criterion. Raises FormulaError."""
    cid = str(spec.get("id", "")).strip()
    if not cid.isidentifier():
        raise FormulaError(
            f"'{cid}' is not usable as a criterion id: letters, digits and "
            f"underscores, not starting with a digit."
        )
    unit = spec.get("unit", "ratio")
    better = spec.get("better", "neutral")
    if unit not in UNITS:
        raise FormulaError(f"{cid}: unit must be one of {', '.join(UNITS)}.")
    if better not in DIRECTIONS:
        raise FormulaError(
            f"{cid}: better must be one of {', '.join(DIRECTIONS)}."
        )
    tree = parse(str(spec.get("formula", "")))
    unknown = sorted(names_in(tree) - known)
    if unknown:
        raise FormulaError(
            f"{cid}: '{unknown[0]}' is not a line item or a criterion."
        )
    not_for = tuple(spec.get("not_for") or ())
    if origin == "formula" and not not_for and names_in(tree) & _NOT_A_BANKS:
        # A reader's formula on free cash flow ranked Capital One first.
        # Built on a line that does not describe a bank, it is not for
        # banks - the same rule the library's own criteria follow.
        not_for = ("financial",)
    return Criterion(
        id=cid,
        label=str(spec.get("label") or cid),
        family=str(spec.get("family") or "Custom"),
        formula=" ".join(str(spec["formula"]).split()),
        unit=unit,
        better=better,
        description=str(spec.get("description") or ""),
        not_for=not_for,
        only_for=tuple(spec.get("only_for") or ()),
        origin=origin,
        tree=tree,
    )


@lru_cache(maxsize=1)
def load_library() -> Library:
    raw = yaml.safe_load(_CONFIG.read_text(encoding="utf-8"))
    derived = {
        name: parse(str(text)) for name, text in raw["derived"].items()
    }
    known = known_names(derived)
    for name, tree in derived.items():
        unknown = sorted(names_in(tree) - known)
        if unknown:
            raise FormulaError(
                f"derived item {name}: '{unknown[0]}' is not defined."
            )
    criteria: list[Criterion] = []
    seen: set[str] = set()
    for spec in raw["criteria"]:
        criterion = make_criterion(spec, known)
        if criterion.id in seen:
            raise FormulaError(f"criterion {criterion.id} is defined twice.")
        if criterion.family not in FAMILIES:
            raise FormulaError(
                f"{criterion.id}: unknown family {criterion.family!r}."
            )
        seen.add(criterion.id)
        criteria.append(criterion)
    return Library(derived=derived, criteria=tuple(criteria))
