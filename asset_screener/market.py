"""Market data: price history and short interest.

Neither is in a filing, so each has a provider and each provider is one
function at the edge. Everything that turns the data into a criterion
is pure arithmetic on what the store holds and is tested without a
network.

PRICE HISTORY has no clean free source. Tested on 22 December 2026:
Finnhub's free tier refuses candles, Stooq no longer serves CSVs to a
script, and the endpoints that do answer without a key are unofficial.
The provider here is Massive (Polygon.io, renamed), whose free plan
gives two years of daily bars at five calls a minute - which is why a
full build takes about a hundred minutes and why it is resumable.

SHORT INTEREST is published free by FINRA twice a month for every
listed stock. It is not licensed data, whatever the terminal vendors'
packaging suggests.
"""

from __future__ import annotations

import math
import os
import statistics
import time
from datetime import date, datetime, timedelta, timezone

import requests

from asset_screener.store import Store
from asset_screener.universe import load_former_tickers

MASSIVE_BASE = "https://api.massive.com"
MASSIVE_CALLS_PER_MINUTE = 5
FINRA_URL = (
    "https://api.finra.org/data/group/otcMarket/name/consolidatedShortInterest"
)

TRADING_DAYS_YEAR = 252
_MONTH = 21


class MarketDataError(RuntimeError):
    """Never carries a key: the provider authenticates by header."""


# --------------------------------------------------------- price analytics

def _return(closes: list[float], back: int, skip: int = 0) -> float | None:
    """Price return from `back` sessions ago to `skip` sessions ago."""
    if len(closes) <= back or back <= skip:
        return None
    start = closes[-1 - back]
    end = closes[-1 - skip]
    if start <= 0:
        return None
    return end / start - 1


def _log_returns(closes: list[float]) -> list[float]:
    return [
        math.log(b / a)
        for a, b in zip(closes, closes[1:])
        if a > 0 and b > 0
    ]


def _volatility(closes: list[float]) -> float | None:
    window = closes[-(TRADING_DAYS_YEAR + 1):]
    returns = _log_returns(window)
    # Half a year of sessions at least; an annualised figure from a month
    # of data is a different statistic wearing the same label.
    if len(returns) < TRADING_DAYS_YEAR // 2:
        return None
    return statistics.pstdev(returns) * math.sqrt(TRADING_DAYS_YEAR)


def _max_drawdown(closes: list[float]) -> float | None:
    window = closes[-TRADING_DAYS_YEAR:]
    if len(window) < TRADING_DAYS_YEAR // 2:
        return None
    peak = window[0]
    worst = 0.0
    for close in window:
        peak = max(peak, close)
        if peak > 0:
            worst = min(worst, close / peak - 1)
    return worst


def _from_high(closes: list[float]) -> float | None:
    window = closes[-TRADING_DAYS_YEAR:]
    if len(window) < TRADING_DAYS_YEAR // 2:
        return None
    high = max(window)
    return window[-1] / high - 1 if high > 0 else None


def _beta(stock: dict[str, float], market: dict[str, float]) -> float | None:
    """Slope of the stock's daily return on the market's, common dates."""
    dates = sorted(set(stock) & set(market))
    if len(dates) < TRADING_DAYS_YEAR // 2:
        return None
    xs = [market[d] for d in dates]
    ys = [stock[d] for d in dates]
    mean_x = sum(xs) / len(xs)
    mean_y = sum(ys) / len(ys)
    variance = sum((x - mean_x) ** 2 for x in xs)
    if variance == 0:
        return None
    return sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, ys)) / variance


def analyse_prices(
    history: dict[str, list[tuple[str, float]]],
) -> dict[str, dict[str, float | None]]:
    """Every price criterion for every ticker with history.

    Beta is measured against the equal-weighted daily return of the
    tickers handed in - the universe - rather than against an index, so
    it needs no data beyond what the screen already holds and its
    reference is the thing the reader is actually ranking within.
    """
    daily: dict[str, dict[str, float]] = {}
    for ticker, bars in history.items():
        returns: dict[str, float] = {}
        for (_, before), (day, after) in zip(bars, bars[1:]):
            if before > 0 and after > 0:
                returns[day] = after / before - 1
        daily[ticker] = returns
    by_day: dict[str, list[float]] = {}
    for returns in daily.values():
        for day, value in returns.items():
            by_day.setdefault(day, []).append(value)
    # A day counts once most of the universe traded on it.
    floor = max(2, len(history) // 2)
    market = {
        day: sum(values) / len(values)
        for day, values in by_day.items()
        if len(values) >= floor
    }

    out: dict[str, dict[str, float | None]] = {}
    for ticker, bars in history.items():
        closes = [close for _, close in bars]
        if len(closes) < 2:
            continue
        out[ticker] = {
            "ret_1m": _return(closes, _MONTH),
            "ret_3m": _return(closes, 3 * _MONTH),
            "ret_6m": _return(closes, 6 * _MONTH),
            "ret_12m": _return(closes, TRADING_DAYS_YEAR),
            "mom_12_1": _return(closes, TRADING_DAYS_YEAR, _MONTH),
            "vol_1y": _volatility(closes),
            "max_drawdown_1y": _max_drawdown(closes),
            "pct_from_high": _from_high(closes),
            "beta_universe": _beta(daily[ticker], market),
        }
    return out


def price_scalars(
    store: Store, tickers: list[str]
) -> dict[str, dict[str, float | None]]:
    have = store.tickers_with_prices()
    history = {t: store.prices(t) for t in tickers if t in have}
    out = analyse_prices(history) if history else {}
    for ticker, held in out.items():
        held["dollar_volume_20d"] = store.turnover(ticker)
    return out


def short_scalars(
    store: Store, tickers: list[str]
) -> dict[str, dict[str, float | None]]:
    out: dict[str, dict[str, float | None]] = {}
    for ticker in tickers:
        rows = store.short_interest(ticker)
        if not rows:
            continue
        latest = rows[-1]
        change = None
        if len(rows) >= 2 and rows[-2]["short_shares"] > 0:
            change = latest["short_shares"] / rows[-2]["short_shares"] - 1
        out[ticker] = {
            "short_shares": latest["short_shares"],
            "days_to_cover": latest["days_to_cover"],
            "short_shares_change": change,
        }
    return out


# ---------------------------------------------------------------- providers

# A symbol that stops trading for longer than this and then resumes is
# two securities. The longest ordinary closure is a long weekend; ten
# days leaves room for an exchange shut by a storm or a suspension.
MAX_GAP_DAYS = 10
# A former symbol's history is joined on only where it ends this close to
# where the current one begins, and at a price this close to it. A rename
# takes effect overnight and changes nothing about the share.
MAX_JOIN_DAYS = 5
MAX_JOIN_MOVE = 0.25

Bar = tuple[str, float, float | None]


def unbroken_run(bars: list[Bar]) -> list[Bar]:
    """The bars after the last hole in the series, oldest first.

    A provider files history under a symbol, not a company, and a symbol
    is reused. What sits before a hole of months is another security.
    """
    start = 0
    for index in range(1, len(bars)):
        gap = date.fromisoformat(bars[index][0]) - date.fromisoformat(bars[index - 1][0])
        if gap.days > MAX_GAP_DAYS:
            start = index
    return bars[start:]


def join_former(current: list[Bar], former: list[Bar]) -> tuple[list[Bar], str | None]:
    """Put a former symbol's history in front of the current one's.

    Returns the joined series and, where the two do not meet, the reason
    and the current series alone.
    """
    if not current:
        return current, "no history under the current symbol"
    first_day = current[0][0]
    earlier = unbroken_run([bar for bar in former if bar[0] < first_day])
    if not earlier:
        return current, "the former symbol has nothing before the current one begins"
    gap = date.fromisoformat(first_day) - date.fromisoformat(earlier[-1][0])
    if gap.days > MAX_JOIN_DAYS:
        return current, (
            f"the former symbol stops on {earlier[-1][0]}, "
            f"{gap.days} days before the current one begins"
        )
    last, first = earlier[-1][1], current[0][1]
    if last <= 0 or abs(first / last - 1) > MAX_JOIN_MOVE:
        return current, (
            f"the former symbol ends at {last:.2f} and the current one "
            f"begins at {first:.2f}"
        )
    return earlier + current, None


def _exchange_symbol(ticker: str) -> str:
    """The store writes a share class the SEC's way, with a dash."""
    return ticker.replace("-", ".")


def fetch_daily_bars(
    ticker: str, start: date, end: date, api_key: str
) -> list[tuple[str, float, float | None]]:
    """Daily split-adjusted closes from Massive, oldest first."""
    url = (
        f"{MASSIVE_BASE}/v2/aggs/ticker/{_exchange_symbol(ticker)}"
        f"/range/1/day/{start.isoformat()}/{end.isoformat()}"
    )
    try:
        response = requests.get(
            url,
            params={"adjusted": "true", "sort": "asc", "limit": 50000},
            # A header, not a query parameter: a key in a URL reaches
            # every log and exception message that records one.
            headers={"Authorization": f"Bearer {api_key}"},
            timeout=30,
        )
    except requests.RequestException as problem:
        raise MarketDataError(
            f"Price request for {ticker} failed: {type(problem).__name__}"
        ) from None
    if response.status_code == 429:
        raise MarketDataError("rate limit")
    if response.status_code in (401, 403):
        raise MarketDataError(
            "Massive rejected the API key. Check MASSIVE_API_KEY in .env."
        )
    if not response.ok:
        raise MarketDataError(
            f"Massive returned {response.status_code} for {ticker}."
        )
    bars = []
    for bar in response.json().get("results") or []:
        stamp, close = bar.get("t"), bar.get("c")
        if stamp is None or close is None:
            continue
        # The UTC date, on purpose. A daily bar is stamped at the start
        # of its session in UTC, so the UTC date IS the trading day;
        # converting to the machine's own zone moved every bar to the
        # day before on a laptop west of Greenwich, and put Monday's
        # close on a Sunday.
        day = datetime.fromtimestamp(stamp / 1000, tz=timezone.utc).date().isoformat()
        bars.append((day, float(close), bar.get("v")))
    return bars


def _massive(path: str, params: dict, api_key: str, what: str) -> list[dict]:
    try:
        response = requests.get(
            f"{MASSIVE_BASE}{path}", params=params,
            headers={"Authorization": f"Bearer {api_key}"}, timeout=30,
        )
    except requests.RequestException as problem:
        raise MarketDataError(f"{what} failed: {type(problem).__name__}") from None
    if response.status_code == 429:
        raise MarketDataError("rate limit")
    if response.status_code in (401, 403):
        raise MarketDataError(
            "Massive rejected the API key. Check MASSIVE_API_KEY in .env."
        )
    if not response.ok:
        raise MarketDataError(f"Massive returned {response.status_code} for {what}.")
    return response.json().get("results") or []


# Cash paid on a common share: regular and special. The provider's other
# kinds are a fund's capital-gain distributions.
_CASH_DIVIDENDS = ("CD", "SC")


def fetch_dividends(ticker: str, since: date, api_key: str) -> list[tuple[str, str, float, str]]:
    """(ex date, pay date, amount, kind) for each cash dividend, as paid
    at the time - not adjusted for any later split."""
    found = _massive(
        "/v3/reference/dividends",
        {"ticker": _exchange_symbol(ticker), "ex_dividend_date.gte": since.isoformat(),
         "limit": 1000, "order": "asc", "sort": "ex_dividend_date"},
        api_key, f"dividends for {ticker}",
    )
    return [
        (row["ex_dividend_date"], row.get("pay_date") or "", float(row["cash_amount"]),
         row.get("dividend_type") or "")
        for row in found
        if row.get("ex_dividend_date") and row.get("cash_amount")
        and (row.get("dividend_type") or "CD") in _CASH_DIVIDENDS
        and (row.get("currency") or "USD") == "USD"
    ]


def fetch_splits(ticker: str, since: date, api_key: str) -> list[tuple[str, float]]:
    """(day, new shares per old share)."""
    found = _massive(
        "/v3/reference/splits",
        {"ticker": _exchange_symbol(ticker), "execution_date.gte": since.isoformat(),
         "limit": 1000},
        api_key, f"splits for {ticker}",
    )
    return [
        (row["execution_date"], float(row["split_to"]) / float(row["split_from"]))
        for row in found
        if row.get("execution_date") and row.get("split_from") and row.get("split_to")
    ]


DIVIDEND_YEARS = 7


def build_dividends(
    store: Store, universe: list[tuple[str, int]], force: bool = False,
    split_since=None,
) -> int:
    """The exchange's record of dividends and splits, for each company.

    Dividends were read from the filings alone, and a filing says what a
    company paid in total, to every class of holder, under whatever sign
    and unit the filer chose. Boeing's preferred dividend read as a yield
    on its common stock; Crown Castle's came out a quarter too large;
    Mosaic's was filed as 440,000 dollars a share. The exchange's record
    is what one common share was paid, by date, and has none of those
    faults. Where it is on file it is what the screen reads.

    `split_since(ticker)` says whether the company's own filings show a
    split in the years asked about. Only those are asked for their
    splits: at five calls a minute, asking all five hundred doubles a
    two-hour build to learn that most have had none.
    """
    api_key = os.environ.get("MASSIVE_API_KEY", "").strip()
    if not api_key:
        from dotenv import load_dotenv
        from pathlib import Path

        load_dotenv(Path(__file__).resolve().parents[1] / ".env")
        api_key = os.environ.get("MASSIVE_API_KEY", "").strip()
    if not api_key:
        print("MASSIVE_API_KEY is not set; the dividend record stays empty.", flush=True)
        return 1
    today = date.today()
    since = today - timedelta(days=DIVIDEND_YEARS * 366)
    pause = 60.0 / MASSIVE_CALLS_PER_MINUTE + 0.5
    failures = 0

    def ask(fetch, ticker):
        for attempt in range(3):
            try:
                return fetch(ticker, since, api_key)
            except MarketDataError as problem:
                if str(problem) == "rate limit" and attempt < 2:
                    time.sleep(pause * 2)
                    continue
                print(f"{ticker}: {problem}", flush=True)
                return None
        return None

    for index, (ticker, _) in enumerate(universe, 1):
        # Asked within the week is asked: a dividend is declared weeks
        # ahead of its ex date, and at this rate the whole universe is
        # hours of calls. A build that is stopped picks up where it was.
        asked = store.get_meta(f"dividends_asked:{ticker}")
        if asked and asked >= (today - timedelta(days=6)).isoformat() and not force:
            continue
        paid = ask(fetch_dividends, ticker)
        time.sleep(pause)
        if paid is not None and (split_since is None or split_since(ticker)):
            splits = ask(fetch_splits, ticker)
            time.sleep(pause)
        else:
            splits = [] if paid is not None else None
        if paid is None or splits is None:
            failures += 1
            if failures >= 5 and index <= 10:
                print("Stopping: the first requests all failed.", flush=True)
                return 1
        else:
            store.replace_dividends(ticker, paid, splits, today.isoformat())
        if index % 25 == 0 or index == len(universe):
            print(f"[{index}/{len(universe)}] dividends", flush=True)
    store.set_meta("dividends_built", today.isoformat())
    print(f"dividends: done, {failures} failures", flush=True)
    return 1 if failures else 0


def build_price_history(
    store: Store, universe: list[tuple[str, int]], force: bool = False
) -> int:
    api_key = os.environ.get("MASSIVE_API_KEY", "").strip()
    if not api_key:
        from dotenv import load_dotenv
        from pathlib import Path

        load_dotenv(Path(__file__).resolve().parents[1] / ".env")
        api_key = os.environ.get("MASSIVE_API_KEY", "").strip()
    if not api_key:
        print(
            "MASSIVE_API_KEY is not set. Sign up for the free plan at "
            "massive.com and add the key to .env; price criteria stay "
            "empty until then.",
            flush=True,
        )
        return 1
    today = date.today()
    start = today - timedelta(days=2 * 366)
    fresh_after = (today - timedelta(days=4)).isoformat()
    pause = 60.0 / MASSIVE_CALLS_PER_MINUTE + 0.5
    failures = 0
    former = load_former_tickers()
    for index, (ticker, _) in enumerate(universe, 1):
        held = store.prices(ticker)
        if held and held[-1][0] >= fresh_after and not force:
            continue
        for attempt in range(3):
            try:
                bars = fetch_daily_bars(ticker, start, today, api_key)
                break
            except MarketDataError as problem:
                if str(problem) == "rate limit" and attempt < 2:
                    time.sleep(pause * 2)
                    continue
                print(f"{ticker}: {problem}", flush=True)
                bars = None
                break
        if bars is None:
            failures += 1
            if failures >= 5 and index <= 10:
                print("Stopping: the first requests all failed.", flush=True)
                return 1
        elif bars:
            bars = unbroken_run(bars)
            was = former.get(ticker)
            if was:
                time.sleep(pause)
                try:
                    bars, problem = join_former(
                        bars, fetch_daily_bars(was, start, today, api_key)
                    )
                except MarketDataError as error:
                    problem = str(error)
                if problem:
                    print(f"{ticker}: history under {was} not joined: {problem}", flush=True)
                else:
                    print(f"{ticker}: joined to its history as {was}", flush=True)
            store.replace_prices(ticker, bars)
        if index % 25 == 0 or index == len(universe):
            print(f"[{index}/{len(universe)}] prices", flush=True)
        time.sleep(pause)
    store.set_meta("prices_built", today.isoformat())
    print(f"prices: done, {failures} failures", flush=True)
    return 0


def _finra(body: dict) -> list[dict]:
    try:
        response = requests.post(
            FINRA_URL,
            json=body,
            headers={"Accept": "application/json"},
            timeout=60,
        )
    except requests.RequestException as problem:
        raise MarketDataError(
            f"FINRA request failed: {type(problem).__name__}"
        ) from None
    if not response.ok:
        raise MarketDataError(f"FINRA returned {response.status_code}.")
    data = response.json()
    return data if isinstance(data, list) else []


def recent_settlement_dates(today: date, wanted: int = 2) -> list[str]:
    """The latest settlement dates FINRA has published, newest last.

    Asked through one widely held symbol, because the dataset is
    partitioned by settlement date and cannot be sorted without one.
    """
    rows = _finra({
        "limit": 50,
        "compareFilters": [{
            "compareType": "EQUAL", "fieldName": "symbolCode",
            "fieldValue": "AAPL",
        }],
        "dateRangeFilters": [{
            "fieldName": "settlementDate",
            "startDate": (today - timedelta(days=75)).isoformat(),
            "endDate": today.isoformat(),
        }],
    })
    dates = sorted({row["settlementDate"] for row in rows if row.get("settlementDate")})
    return dates[-wanted:]


def build_short_interest(store: Store, universe: list[tuple[str, int]]) -> int:
    today = date.today()
    wanted = {_exchange_symbol(t): t for t, _ in universe}
    # FINRA writes a share class with a slash or a space on some venues.
    for ticker, _ in universe:
        if "-" in ticker:
            wanted[ticker.replace("-", "/")] = ticker
            wanted[ticker.replace("-", " ")] = ticker
    try:
        dates = recent_settlement_dates(today)
    except MarketDataError as problem:
        print(f"short interest: {problem}", flush=True)
        return 1
    if not dates:
        print("short interest: FINRA returned no recent settlement date.", flush=True)
        return 1
    total = 0
    for settlement in dates:
        offset = 0
        while True:
            try:
                rows = _finra({
                    "limit": 5000,
                    "offset": offset,
                    "compareFilters": [{
                        "compareType": "EQUAL",
                        "fieldName": "settlementDate",
                        "fieldValue": settlement,
                    }],
                })
            except MarketDataError as problem:
                print(f"short interest {settlement}: {problem}", flush=True)
                return 1
            batch = []
            for row in rows:
                ticker = wanted.get(row.get("symbolCode") or "")
                short = row.get("currentShortPositionQuantity")
                if ticker is None or short is None:
                    continue
                volume = row.get("averageDailyVolumeQuantity")
                cover = (short / volume) if volume else None
                batch.append((ticker, settlement, float(short), volume, cover))
            total += store.upsert_short_interest(batch)
            if len(rows) < 5000:
                break
            offset += 5000
        print(f"short interest {settlement}: loaded", flush=True)
    store.set_meta("short_interest_built", dates[-1])
    print(f"short interest: done, {total} rows", flush=True)
    return 0
