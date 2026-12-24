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
    # Signed: a short is negative. Their sizes add to 1, long and short
    # together, unless `stated` - then each is the percentage typed.
    weights: dict[str, float] = field(default_factory=dict)
    unknown: list[str] = field(default_factory=list)   # not in the universe
    rejected: list[str] = field(default_factory=list)  # not a ticker at all
    unpriced: list[str] = field(default_factory=list)  # shares, and no price
    short: list[str] = field(default_factory=list)     # held short
    # The numbers were percentages of a book and add to 100 or less, so
    # they are kept as typed. An 8% position is 8%, not 22.9% of the six
    # names somebody happened to paste.
    stated: bool = False

    @property
    def gross(self) -> float:
        return sum(abs(w) for w in self.weights.values())

    @property
    def net(self) -> float:
        return sum(self.weights.values())

    @property
    def long(self) -> dict[str, float]:
        return {t: w for t, w in self.weights.items() if w > 0}

    @property
    def shorts(self) -> dict[str, float]:
        return {t: -w for t, w in self.weights.items() if w < 0}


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
    percentages: bool = False,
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

    A negative size is a short, kept as one: its weight is negative and
    it is read on the other side of the book. `percentages` says the
    numbers are percentages of a whole book; where they add to 100 or
    less they are kept as typed, because the names pasted are seldom
    the whole of it.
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
        if size == 0:
            # Written down as nothing held. Not the same as unsized.
            return
        if ticker in sizes:
            # The same name twice is one position, and a long and a short
            # of it net off.
            if sizes[ticker] is not None and size is not None:
                sizes[ticker] += size
            return
        sizes[ticker] = size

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
    sizes = {t: s for t, s in sizes.items() if s != 0}
    if not sizes:
        return out
    stated = [s for s in sizes.values() if s]
    if len(stated) == len(sizes):
        total = sum(abs(s) for s in stated)
        if percentages and prices is None and total <= 100.5:
            out.stated = True
            out.weights = {t: s / 100.0 for t, s in sizes.items()}
        else:
            out.weights = {t: s / total for t, s in sizes.items()}
    else:
        # A short has to say how big it is; an unsized list is long.
        out.weights = {t: 1 / len(sizes) for t in sizes}
    # A short is not a smaller long. Reading -50 as 50 scored a book as
    # owning what it was betting against, and leaving it out read a
    # long/short book as a long one.
    out.short = [t for t, w in out.weights.items() if w < 0]
    return out


@dataclass
class PortfolioReading:
    result: Result
    holdings: Holdings
    score: float | None = None                 # the long side's weighted mean score
    short_score: float | None = None           # the short side's, if any
    # share of each side, by weight, that the screen could score
    scored: float = 0.0
    short_scored: float = 0.0
    # criterion -> weighted mean normalised score, over holdings with data
    exposures: dict[str, float] = field(default_factory=dict)
    short_exposures: dict[str, float] = field(default_factory=dict)
    weakest: list[str] = field(default_factory=list)
    # net beta per unit of gross, where the panel has betas
    beta: float | None = None


def _side(rows, weights: dict[str, float], picks) -> tuple[float | None, float, dict[str, float]]:
    """(weighted mean score, share of the side scored, standing per criterion)."""
    held = {t: w for t, w in weights.items() if t in rows}
    weight = sum(held.values())
    total = sum(weights.values())
    mean = sum(rows[t].score * w for t, w in held.items()) / weight if weight > 0 else None
    exposures: dict[str, float] = {}
    for pick in picks:
        acc = covered = 0.0
        for ticker, w in held.items():
            part = rows[ticker].parts.get(pick.criterion)
            if part is None:
                continue
            acc += part * w
            covered += w
        if covered > 0:
            exposures[pick.criterion] = acc / covered
    return mean, (weight / total if total > 0 else 0.0), exposures


def read_portfolio(
    panel: Panel, recipe: Recipe, holdings: Holdings
) -> PortfolioReading:
    result = score(panel, recipe, only=list(holdings.weights))
    reading = PortfolioReading(result=result, holdings=holdings)
    rows = result.by_ticker()
    reading.score, reading.scored, reading.exposures = _side(rows, holdings.long, recipe.picks)
    if holdings.shorts:
        reading.short_score, reading.short_scored, reading.short_exposures = _side(
            rows, holdings.shorts, recipe.picks
        )
    betas = panel.values.get("beta", {})
    known = {t: w for t, w in holdings.weights.items() if betas.get(t) is not None}
    gross = sum(abs(w) for w in known.values())
    if gross > 0 and len(known) == len(holdings.weights):
        reading.beta = sum(betas[t] * w for t, w in known.items()) / gross
    # Flagged only once there are enough holdings for "a fifth" to mean
    # something: with three positions it would name one of them the
    # weakest fifth of itself. Among the longs: a weak short is the point.
    ranked = sorted((rows[t] for t in holdings.long if t in rows), key=lambda r: r.score)
    if len(ranked) >= 5:
        reading.weakest = [r.ticker for r in ranked[: len(ranked) // 5]]
    return reading
