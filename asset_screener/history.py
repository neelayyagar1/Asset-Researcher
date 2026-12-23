"""The screen as it stood a year ago, and what prices did since.

A ranking is a claim about companies. The only test of it that does not
come from the person who made it is what happened afterwards, so the
panel is built a second time as of a year before the last price on
record - from what had been FILED by that day, at that day's close - and
set beside the price change from that day to this.

What this is not, said here so it is said once:

  * It is one year, which is one draw. A screen can be right for a year
    by luck and wrong for a year without being wrong.
  * The companies are today's list. One that was delisted, bought or
    dropped during the year is not here to count against the screen.
  * The return is the change in price. Dividends are left out.
  * Short interest has no history in the store and the provider's market
    value is today's, so neither exists a year ago. A company whose
    filed share count is known to leave out a class of share has no
    market value a year ago, where today it borrows the provider's.
"""

from __future__ import annotations

import math
from datetime import date, timedelta

from asset_screener.engine import Panel, build_panel
from asset_screener.library import Library
from asset_screener.store import Store

# How long before the day a close may be and still be that day's price.
MAX_STALE_DAYS = 7
HORIZON_DAYS = 365
# The band inside which the screen's own market value is believed; the
# same one `market_cap` uses in config/criteria.yaml.
_BAND = (0.85, 1.18)


def count_is_short(panel: Panel) -> frozenset[str]:
    """Companies whose filed share count does not cover the company:
    the ones whose market value today is the provider's, not the
    screen's own."""
    tree = panel.definitions.get("own_market_cap")
    out = set()
    for ticker, view in panel.views.items():
        reference = view.scalars.get("reference_market_cap")
        if not reference or tree is None:
            continue
        own = view.scope.evaluate(tree)
        if own is None or not _BAND[0] < own / reference < _BAND[1]:
            out.add(ticker)
    return frozenset(out)


def _close_on(bars: list[tuple[str, float]], day: str) -> float | None:
    """The last close on or before `day`, if it is recent enough."""
    held = None
    for when, close in bars:
        if when > day:
            break
        held = (when, close)
    if held is None:
        return None
    stale = (date.fromisoformat(day) - date.fromisoformat(held[0])).days
    return held[1] if stale <= MAX_STALE_DAYS and held[1] > 0 else None


def window(store: Store, tickers: list[str]) -> tuple[str, str] | None:
    """(the day the screen is rebuilt as of, the last day with prices),
    or None where the price history does not reach back a year."""
    first, last = None, None
    for ticker in tickers:
        bars = store.prices(ticker)
        if not bars:
            continue
        first = bars[0][0] if first is None else min(first, bars[0][0])
        last = bars[-1][0] if last is None else max(last, bars[-1][0])
    if last is None:
        return None
    start = (date.fromisoformat(last) - timedelta(days=HORIZON_DAYS)).isoformat()
    return (start, last) if first <= start else None


def year_ago(store: Store, library: Library, panel: Panel) -> dict | None:
    """Every criterion for every company as of a year ago, and each
    company's price change since. None where there is no year of prices.

    {"as_of", "end", "values": {criterion: {ticker: value}},
     "returns": {ticker: fraction}}
    """
    tickers = panel.tickers()
    span = window(store, tickers)
    if span is None:
        return None
    start, end = span
    then = build_panel(
        store, library, as_of=start, historical=True, distrust=count_is_short(panel)
    )
    returns: dict[str, float] = {}
    for ticker in tickers:
        bars = store.prices(ticker)
        before, after = _close_on(bars, start), _close_on(bars, end)
        if before and after:
            returns[ticker] = after / before - 1
    values = {
        cid: {
            t: v for t, v in held.items()
            if isinstance(v, (int, float)) and math.isfinite(v)
        }
        for cid, held in then.values.items()
    }
    return {"as_of": start, "end": end, "values": values, "returns": returns}
