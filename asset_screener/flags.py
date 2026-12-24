"""What reads against one company, whatever screen it is ranked on.

The Analysis view works these out in the browser (ui/workspace/
analysis.js, `TESTS` and `flagger`) for the top of a ranking. The
portfolio and the company page are drawn here, in Python, and need the
same answer for one name or a list of holdings, so the tests are stated
a second time. tests/test_screener_flags.py holds the two lists to each
other.

Two kinds, never added together. Short sellers, insiders and the price
are somebody positioned the other way. The accounts and the filing
record are nobody's bet: they are a reason to read further.
"""

from __future__ import annotations

from dataclasses import dataclass

from asset_screener.scoring import percentile_ranks

BENEISH_LINE = -1.78

# id, kind, then the conditions: `high`/`low` are places in the whole
# universe (0-100), `above`/`below` are values.
TESTS: tuple[dict, ...] = (
    {"id": "short_interest", "kind": "shorts", "high": 95},
    {"id": "return_12m", "kind": "price", "low": 10},
    {"id": "insider_net_buying", "kind": "insiders", "low": 5, "below": 0},
    {"id": "accruals", "kind": "accounts", "high": 95, "above": 0},
    {"id": "receivables_vs_revenue", "kind": "accounts", "high": 95, "above": 0},
    {"id": "beneish_m", "kind": "accounts", "above": BENEISH_LINE},
    {"id": "late_filings", "kind": "filings", "above": 0},
    {"id": "restatement_notices", "kind": "filings", "above": 0},
)
POSITIONED = frozenset({"shorts", "price", "insiders"})
KINDS = {
    "shorts": "Short sellers", "price": "The share price", "insiders": "Insiders",
    "accounts": "The accounts", "filings": "Filings",
}


@dataclass(frozen=True)
class Flag:
    id: str
    kind: str
    value: float
    place: float

    @property
    def positioned(self) -> bool:
        return self.kind in POSITIONED

    def said(self) -> str:
        v = self.value
        if self.id == "short_interest":
            return f"{v:.1%} of the shares are sold short"
        if self.id == "return_12m":
            return f"{v:+.1%} in twelve months".replace("-", "\u2212")
        if self.id == "insider_net_buying":
            digits = 2 if abs(v) < 0.001 else 1
            return f"insiders sold {abs(v) * 100:.{digits}f}% of the company, net"
        if self.id == "accruals":
            return f"profit ahead of cash by {v:.1%} of assets"
        if self.id == "receivables_vs_revenue":
            return f"receivables grew {v * 100:.0f} points faster than revenue"
        if self.id == "beneish_m":
            return f"Beneish M-score {v:.2f}".replace("-", "\u2212")
        if self.id == "late_filings":
            return f"{v:.0f} late-filing notice{'' if v == 1 else 's'}"
        if self.id == "restatement_notices":
            return (f"{v:.0f} notice{'' if v == 1 else 's'} that past accounts "
                    "cannot be relied on")
        return self.id


class Flagger:
    """Places are worked out once, against every company with a figure."""

    def __init__(self, panel) -> None:
        self._panel = panel
        self._tests = [t for t in TESTS if t["id"] in panel.criteria]
        self._places = {
            t["id"]: percentile_ranks({
                k: v for k, v in panel.values[t["id"]].items() if v is not None
            })
            for t in self._tests
        }

    @property
    def tests(self) -> int:
        return len(self._tests)

    def read(self, ticker: str) -> tuple[list[Flag], int]:
        """(what is flagged, how many tests had a figure to read)."""
        out, could = [], 0
        for test in self._tests:
            cid = test["id"]
            value = self._panel.values[cid].get(ticker)
            if value is None or ticker in self._panel.not_applicable.get(cid, set()):
                continue
            could += 1
            place = self._places[cid][ticker]
            if "high" in test and not place >= test["high"]:
                continue
            if "low" in test and not place <= test["low"]:
                continue
            if "above" in test and not value > test["above"]:
                continue
            if "below" in test and not value < test["below"]:
                continue
            out.append(Flag(cid, test["kind"], float(value), float(place)))
        return out, could
