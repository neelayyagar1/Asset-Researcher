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
  * The return is the change in price plus the dividends per share
    filed for the trailing twelve months. The quarterly slices are the
    change in price alone.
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
# Closes a twelve-month return needs behind it: 252 sessions and the day.
SESSIONS_FOR_A_YEAR = 252
MAX_LATE_DAYS = 14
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
    first, last, measurable = None, None, None
    for ticker in tickers:
        bars = store.prices(ticker)
        if not bars:
            continue
        first = bars[0][0] if first is None else min(first, bars[0][0])
        last = bars[-1][0] if last is None else max(last, bars[-1][0])
        if len(bars) > SESSIONS_FOR_A_YEAR:
            day = bars[SESSIONS_FOR_A_YEAR][0]
            measurable = day if measurable is None else min(measurable, day)
    if last is None:
        return None
    start = (date.fromisoformat(last) - timedelta(days=HORIZON_DAYS)).isoformat()
    if first > start:
        return None
    # The provider keeps two years of prices to the day, so a year before
    # the last close there are a few sessions too few behind it for a
    # twelve-month return, and momentum had no reading a year ago for any
    # company. Where the first day that HAS one is within a fortnight,
    # the screen is rebuilt as of that day instead, and the page gives the
    # date. The test is a few sessions under a year, and says so.
    if measurable and start < measurable:
        late = (date.fromisoformat(measurable) - date.fromisoformat(start)).days
        if late <= MAX_LATE_DAYS:
            start = measurable
    return start, last


# A year's dividends past this share of the starting price are not
# believed: a special payout, or a per-share figure on another share basis.
MAX_DIVIDEND_YIELD = 0.15


def _dividend_yield(panel: Panel, ticker: str, price_then: float) -> float | None:
    """The dividends per share filed for the trailing twelve months, over
    the price at the start: what the year paid on top of the price."""
    view = panel.views.get(ticker)
    if view is None or not price_then:
        return None
    try:
        paid = view.scope.value("dps", "now", 0)
    except Exception:
        return None
    if not paid or paid <= 0:
        return None
    share = paid / price_then
    return share if share <= MAX_DIVIDEND_YIELD else None


def year_ago(store: Store, library: Library, panel: Panel) -> dict | None:
    """Every criterion for every company as of a year ago, and each
    company's price change since. None where there is no year of prices.

    {"as_of", "end", "values": {criterion: {ticker: value}},
     "returns": {ticker: fraction}, "dividends": {ticker: fraction}}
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
    dividends: dict[str, float] = {}
    record = store.dividend_record() if store.get_meta("dividends_built") else {}
    for ticker in tickers:
        bars = store.prices(ticker)
        before, after = _close_on(bars, start), _close_on(bars, end)
        if before and after:
            returns[ticker] = after / before - 1
            if ticker in record and panel.views[ticker].scalars.get("div_ps_12m") is not None:
                # What was actually paid on a share between the two days,
                # from the exchange's record, where the panel found that
                # record whole. Both it and the stored close are on
                # today's share basis.
                paid = sum(a for ex, a, _ in record[ticker] if start < ex <= end) / before
            else:
                paid = _dividend_yield(panel, ticker, before)
            if paid:
                # A screen that favours companies paying out their cash
                # was marked down for every dollar of it they paid.
                dividends[ticker] = paid
                returns[ticker] += paid
    values = {
        cid: {
            t: v for t, v in held.items()
            if isinstance(v, (int, float)) and math.isfinite(v)
        }
        for cid, held in then.values.items()
    }
    return {"as_of": start, "end": end, "values": values, "returns": returns,
            "dividends": dividends}


def _slice(store: Store, library: Library, panel: Panel, start: str, end: str) -> dict:
    """The panel as of `start` and each company's price change to `end`."""
    then = build_panel(
        store, library, as_of=start, historical=True, distrust=count_is_short(panel)
    )
    returns: dict[str, float] = {}
    for ticker in panel.tickers():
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


QUARTER_DAYS = 91


def quarters(store: Store, library: Library, panel: Panel, count: int = 4) -> list[dict]:
    """The same test over each of the last `count` quarters: the screen
    rebuilt on what had been filed by the start of the quarter, and the
    price change over that quarter alone.

    One year is one draw. Four quarters that do not overlap are four,
    and a screen that led in three of them has said more than one that
    led by a lot in a single year. Oldest first; empty where there is no
    year of prices. A quarter whose start has too little history behind
    it for a criterion simply has no figure for that criterion.
    """
    span = window(store, panel.tickers())
    if span is None:
        return []
    end = date.fromisoformat(span[1])
    out = []
    for back in range(count, 0, -1):
        start = (end - timedelta(days=QUARTER_DAYS * back)).isoformat()
        stop = (end - timedelta(days=QUARTER_DAYS * (back - 1))).isoformat()
        out.append(_slice(store, library, panel, start, stop))
    return out


def weekly_closes(store: Store, tickers: list[str], weeks: int = 52) -> dict[str, list[float]]:
    """The last close of each of the last `weeks` weeks, by ticker: a
    year of price in few enough points to draw in a table cell."""
    out: dict[str, list[float]] = {}
    for ticker in tickers:
        bars = store.prices(ticker)
        if len(bars) < 10:
            continue
        by_week: dict[tuple[int, int], float] = {}
        for when, close in bars:
            by_week[date.fromisoformat(when).isocalendar()[:2]] = close
        closes = list(by_week.values())[-weeks:]
        out[ticker] = [float(f"{c:.5g}") for c in closes]
    return out
