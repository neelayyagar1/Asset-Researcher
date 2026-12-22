"""A reader's own holdings, read against a recipe.

The same scoring as a screen, pointed at a list the reader supplies.
What it adds is the portfolio's own reading: on each criterion, where
the holdings sit in the universe on average, weighted by position.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from asset_screener.engine import Panel
from asset_screener.scoring import Recipe, Result, score

MAX_HOLDINGS = 2000
_TICKER = re.compile(r"^[A-Z][A-Z0-9]{0,5}([.\-/ ][A-Z]{1,2})?$")


@dataclass
class Holdings:
    weights: dict[str, float] = field(default_factory=dict)  # sums to 1
    unknown: list[str] = field(default_factory=list)   # not in the universe
    rejected: list[str] = field(default_factory=list)  # not a ticker at all


def normalise_ticker(raw: str) -> str:
    """BRK.B, BRK/B and "BRK B" are the SEC's BRK-B."""
    cleaned = raw.strip().upper().lstrip("$")
    return re.sub(r"[.\-/ ]", "-", cleaned)


def _as_number(token: str) -> float | None:
    cleaned = token.replace("%", "").replace(",", "").replace("$", "")
    try:
        value = float(cleaned)
    except ValueError:
        return None
    return value if value == value and abs(value) != float("inf") else None


def parse_holdings(text: str, universe: set[str]) -> Holdings:
    """Read a pasted list of holdings.

    One position per line, a ticker optionally followed by its size:

        AAPL 12.5
        MSFT, 8
        JPM

    or simply a run of tickers, `AAPL, MSFT, JPM`. Whatever the number
    is - a weight, a share count, a value - it is that position's
    relative size and the set is normalised to 100%. With no numbers,
    or with numbers on only some lines, the positions are equal: a
    list that sizes half its lines is not a portfolio anyone means, and
    equal weights are the one reading that does not guess.
    """
    out = Holdings()
    sizes: dict[str, float | None] = {}

    def take(symbol: str, size: float | None) -> None:
        if len(sizes) + len(out.unknown) >= MAX_HOLDINGS:
            return
        bare = symbol.strip().upper().lstrip("$")
        if not _TICKER.match(bare):
            if symbol.strip():
                out.rejected.append(symbol.strip()[:20])
            return
        ticker = normalise_ticker(bare)
        if ticker not in universe:
            if ticker not in out.unknown:
                out.unknown.append(ticker)
            return
        if ticker in sizes:
            # The same name on two lines is one position.
            if sizes[ticker] is not None and size is not None:
                sizes[ticker] += abs(size)
            return
        sizes[ticker] = abs(size) if size is not None else None

    for line in re.split(r"[\n;]", text):
        tokens = [t for t in re.split(r"[,\t ]+", line.strip()) if t]
        if not tokens or tokens[0].lower() in ("ticker", "symbol", "#"):
            continue
        numbers = [_as_number(t) for t in tokens[1:]]
        if any(n is not None for n in numbers):
            take(tokens[0], next(n for n in numbers if n is not None))
        else:
            for token in tokens:
                take(token, None)

    if not sizes:
        return out
    stated = [s for s in sizes.values() if s]
    if len(stated) == len(sizes):
        total = sum(stated)
        out.weights = {t: s / total for t, s in sizes.items()}
    else:
        out.weights = {t: 1 / len(sizes) for t in sizes}
    return out


@dataclass
class PortfolioReading:
    result: Result
    holdings: Holdings
    score: float | None = None                 # weighted mean score
    # criterion -> weighted mean normalised score, over holdings with data
    exposures: dict[str, float] = field(default_factory=dict)
    weakest: list[str] = field(default_factory=list)


def read_portfolio(
    panel: Panel, recipe: Recipe, holdings: Holdings
) -> PortfolioReading:
    result = score(panel, recipe, only=list(holdings.weights))
    reading = PortfolioReading(result=result, holdings=holdings)
    rows = result.by_ticker()
    held = {t: w for t, w in holdings.weights.items() if t in rows}
    weight = sum(held.values())
    if weight > 0:
        reading.score = sum(rows[t].score * w for t, w in held.items()) / weight
    for pick in recipe.picks:
        total = 0.0
        covered = 0.0
        for ticker, w in held.items():
            part = rows[ticker].parts.get(pick.criterion)
            if part is None:
                continue
            total += part * w
            covered += w
        if covered > 0:
            reading.exposures[pick.criterion] = total / covered
    ranked = sorted(rows.values(), key=lambda r: r.score)
    reading.weakest = [r.ticker for r in ranked[: max(1, len(ranked) // 5)]]
    return reading
