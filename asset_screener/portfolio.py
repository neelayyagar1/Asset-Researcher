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
    unpriced: list[str] = field(default_factory=list)  # shares, and no price
    short: list[str] = field(default_factory=list)     # a negative size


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


def parse_holdings(
    text: str, universe: set[str], prices: dict[str, float] | None = None,
) -> Holdings:
    """Read a pasted list of holdings.

    A ticker, optionally followed by its size, as many times as there
    are positions and laid out however the reader has them:

        AAPL 12.5            AAPL 20, MSFT 15, COST 10
        MSFT, 8              AAPL, MSFT, JPM
        JPM                  AAPL,75%

    The text is read as a run of tokens: a ticker starts a position and
    a number straight after it is that position's size. Reading it line
    by line instead took "AAPL 20, MSFT 15, COST 10" for one holding of
    Apple and discarded the rest without a word - found by typing a
    portfolio the way a person types one.

    A weight or a dollar value is the position's relative size as it
    stands, and the set is normalised to 100%. A share count is not:
    twenty shares of a $900 stock and twenty of a $50 one are not equal
    positions. Pass `prices` to say the numbers are share counts; each
    is multiplied by its price first, and a holding with no price is
    left out and named rather than sized by a guess.
    With no numbers, or with numbers on only some positions, they are
    equal: a list that sizes half its names is not a portfolio anyone
    means, and equal weights are the one reading that does not guess.
    """
    out = Holdings()
    sizes: dict[str, float | None] = {}

    def take(ticker: str, size: float | None) -> None:
        if ticker not in universe:
            if ticker not in out.unknown:
                out.unknown.append(ticker)
            return
        if size is not None and size < 0:
            # A short is not a smaller long. Reading -50 as 50 scored a
            # book as owning what it was betting against.
            if ticker not in out.short:
                out.short.append(ticker)
            return
        if size == 0:
            # Written down as nothing held. Not the same as unsized.
            return
        if ticker in sizes:
            # The same name twice is one position.
            if sizes[ticker] is not None and size is not None:
                sizes[ticker] += abs(size)
            return
        sizes[ticker] = abs(size) if size is not None else None

    # "1,250" is one number - but only where the number does not itself
    # follow a comma. In "AAPL,5,340" the commas divide columns, and
    # joining them read five shares at $340 as 5,340 shares.
    joined = re.sub(
        r"(?<![,\d.])\d{1,3}(?:,\d{3})+(?![\d])",
        lambda m: m.group(0).replace(",", ""), text,
    )
    tokens = [t for t in re.split(r'[,;\s"]+', joined) if t]
    pending: str | None = None
    pending_size: float | None = None
    for token in tokens[: MAX_HOLDINGS * 2]:
        number = _as_number(token)
        if number is not None:
            if pending is not None and pending_size is None:
                pending_size = number
            continue
        bare = token.upper().lstrip("$")
        if bare in ("TICKER", "SYMBOL", "WEIGHT", "SHARES", "VALUE", "#"):
            continue
        if (
            pending is not None and pending_size is None
            and pending not in universe and re.fullmatch(r"[A-Z]{1,2}", bare)
            and f"{pending}-{bare}" in universe
        ):
            # "BRK B": a share class written after a space.
            pending = f"{pending}-{bare}"
            continue
        if pending is not None:
            take(pending, pending_size)
            pending, pending_size = None, None
        if not _TICKER.match(bare):
            out.rejected.append(token[:20])
            continue
        pending = normalise_ticker(bare)
    if pending is not None:
        take(pending, pending_size)

    if prices is not None and any(sizes.values()):
        for ticker in [t for t, s in sizes.items() if s]:
            price = prices.get(ticker)
            if price:
                sizes[ticker] *= price
            else:
                out.unpriced.append(ticker)
                del sizes[ticker]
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
    # Flagged only once there are enough holdings for "a fifth" to mean
    # something: with three positions it would name one of them the
    # weakest fifth of itself.
    ranked = sorted(rows.values(), key=lambda r: r.score)
    if len(ranked) >= 5:
        reading.weakest = [r.ticker for r in ranked[: len(ranked) // 5]]
    return reading
