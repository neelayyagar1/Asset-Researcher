"""An audit of the screen's figures against a second provider's.

The screen computes every figure itself from filings and prices, so
each one can be traced. That says where a number came from; it does not
say the number is right. A tag list can pick the wrong line, a share
count can be in the wrong unit, a price series can belong to another
security - all three have happened here, and each was found by looking
at an extreme by hand.

This is the systematic version of that. For every criterion a second
provider also publishes, compare the two across the whole universe and
list the companies where they part. The provider is not the truth: its
definitions differ in small ways and it is sometimes wrong itself. But
a figure both arrive at independently is very unlikely to be wrong in
the same way, and a figure only one arrives at is worth a look.

Pure arithmetic on two dictionaries. The fetch is in the build script.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Comparison:
    criterion: str
    theirs: str
    # What their figure is multiplied by to be in our units.
    scale: float = 1.0
    # "ratio": agree when within `tolerance` of each other, relatively.
    # "points": agree when within `tolerance` in absolute terms.
    kind: str = "ratio"
    tolerance: float = 0.15
    # Where the two definitions knowingly differ, how.
    note: str = ""


# Chosen to be the same quantity on both sides. Where the definitions
# knowingly differ the note says how, and the tolerance is wider.
COMPARISONS: tuple[Comparison, ...] = (
    Comparison("market_cap", "marketCapitalization", scale=1e6, tolerance=0.10),
    Comparison("return_3m", "13WeekPriceReturnDaily", 0.01, "points", 0.04,
               note="Their window is in calendar weeks and runs a day or two behind ours."),
    Comparison("return_6m", "26WeekPriceReturnDaily", 0.01, "points", 0.05,
               note="Their window is in calendar weeks and runs a day or two behind ours."),
    Comparison("return_12m", "52WeekPriceReturnDaily", 0.01, "points", 0.06),
    Comparison("pe", "peTTM", tolerance=0.15),
    Comparison("price_to_sales", "psTTM", tolerance=0.12,
               note="A bank's revenue here is net of interest expense; theirs is gross."),
    Comparison("price_to_book", "pb", tolerance=0.15),
    Comparison("ev_sales", "evRevenueTTM", tolerance=0.15),
    Comparison("ev_ebitda", "evEbitdaTTM", tolerance=0.20,
               note="EBITDA is not a filed line; each side builds its own."),
    Comparison("gross_margin", "grossMarginTTM", 0.01, "points", 0.03),
    Comparison("operating_margin", "operatingMarginTTM", 0.01, "points", 0.03),
    Comparison("net_margin", "netProfitMarginTTM", 0.01, "points", 0.02,
               note="A bank's revenue here is net of interest expense; theirs is gross."),
    Comparison("roe", "roeTTM", 0.01, "points", 0.04,
               note="We divide by average equity; they may use the closing figure."),
    Comparison("roa", "roaTTM", 0.01, "points", 0.02),
    Comparison("asset_turnover", "assetTurnoverTTM", tolerance=0.12),
    Comparison("current_ratio", "currentRatioQuarterly", tolerance=0.10),
    Comparison("debt_to_equity", "totalDebt/totalEquityQuarterly", tolerance=0.20,
               note="Whether leases count as debt differs by provider."),
    Comparison("revenue_growth", "revenueGrowthTTMYoy", 0.01, "points", 0.03,
               note="A bank's revenue here is net of interest expense; theirs is gross."),
    Comparison("revenue_cagr_3y", "revenueGrowth3Y", 0.01, "points", 0.03),
    Comparison("revenue_cagr_5y", "revenueGrowth5Y", 0.01, "points", 0.03),
    Comparison("dividend_yield", "currentDividendYieldTTM", 0.01, "points", 0.005),
    Comparison("payout_ratio", "payoutRatioTTM", 0.01, "points", 0.08),
    Comparison("beta", "beta", 1.0, "points", 0.35,
               note="Ours is two years of daily returns against this universe; "
                    "theirs is against the S&P 500 over a window they do not state."),
)


@dataclass
class Finding:
    comparison: Comparison
    compared: int = 0
    agree: int = 0
    rank_correlation: float | None = None
    # (ticker, ours, theirs), furthest apart first.
    apart: list[tuple[str, float, float]] = field(default_factory=list)

    @property
    def share(self) -> float | None:
        return self.agree / self.compared if self.compared else None


def _number(value) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value) if math.isfinite(value) else None


def _distance(c: Comparison, ours: float, theirs: float) -> float:
    if c.kind == "points":
        return abs(ours - theirs)
    if ours == theirs:
        return 0.0
    if ours * theirs <= 0:
        return math.inf
    return abs(ours / theirs - 1)


def _ranks(values: list[float]) -> list[float]:
    order = sorted(range(len(values)), key=values.__getitem__)
    ranks = [0.0] * len(values)
    start = 0
    while start < len(order):
        end = start
        while end + 1 < len(order) and values[order[end + 1]] == values[order[start]]:
            end += 1
        for position in range(start, end + 1):
            ranks[order[position]] = (start + end) / 2
        start = end + 1
    return ranks


def rank_correlation(pairs: list[tuple[float, float]]) -> float | None:
    """Spearman's: do the two sources put the companies in the same order?"""
    if len(pairs) < 10:
        return None
    a, b = _ranks([p[0] for p in pairs]), _ranks([p[1] for p in pairs])
    mean = (len(pairs) - 1) / 2
    top = sum((x - mean) * (y - mean) for x, y in zip(a, b))
    spread = math.sqrt(sum((x - mean) ** 2 for x in a) * sum((y - mean) ** 2 for y in b))
    return top / spread if spread else None


def compare(
    values: dict[str, dict[str, float | None]],
    references: dict[str, dict],
    comparisons: tuple[Comparison, ...] = COMPARISONS,
) -> list[Finding]:
    """One finding per comparison, over every company both sides cover."""
    findings = []
    for c in comparisons:
        finding = Finding(c)
        pairs = []
        for ticker, ours in (values.get(c.criterion) or {}).items():
            ours = _number(ours)
            theirs = _number((references.get(ticker) or {}).get(c.theirs))
            if ours is None or theirs is None:
                continue
            theirs *= c.scale
            finding.compared += 1
            pairs.append((ours, theirs))
            if _distance(c, ours, theirs) <= c.tolerance:
                finding.agree += 1
            else:
                finding.apart.append((ticker, ours, theirs))
        finding.apart.sort(key=lambda row: -_distance(c, row[1], row[2]))
        finding.rank_correlation = rank_correlation(pairs)
        findings.append(finding)
    return findings
