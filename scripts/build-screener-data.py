"""Build or refresh the screen's data store.

    python scripts/build-screener-data.py facts      # SEC filings, ~15 min
    python scripts/build-screener-data.py quotes     # today's prices, ~9 min
    python scripts/build-screener-data.py prices     # 2y history, ~100 min
    python scripts/build-screener-data.py short      # FINRA short interest
    python scripts/build-screener-data.py insiders   # Form 4s, a few hours
    python scripts/build-screener-data.py verify     # check market values
    python scripts/build-screener-data.py audit      # 23 figures vs a second provider
    python scripts/build-screener-data.py crosscheck # against the researcher

Each stage is independent and resumable: a company already ingested
today is skipped, so an interrupted run picks up where it stopped. Add
`--only AAPL,MSFT` to work on a few names and `--force` to redo them.

Everything this writes is public data and re-derivable, which is why the
store lives under `data/` and is not committed.
"""

from __future__ import annotations

import argparse
import sys
import time
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from asset_researcher.config import get_settings  # noqa: E402
from asset_researcher.quant.sectors import classify_sic  # noqa: E402
from asset_researcher.sources.edgar.client import EdgarClient, EdgarError  # noqa: E402
from asset_researcher.sources.edgar.resolve import cik_to_padded  # noqa: E402
from asset_screener.concepts import load_concepts  # noqa: E402
from asset_screener.ingest import (  # noqa: E402
    extract_facts, extract_filings, extract_identity,
)
from asset_screener.filing_facts import supplement  # noqa: E402
from asset_screener.sectors import sector_for, statement_model_for  # noqa: E402
from asset_screener.store import CompanyRow, Store  # noqa: E402
from asset_screener.universe import load_predecessors, load_universe  # noqa: E402

DEFAULT_DB = ROOT / "data" / "screener" / "screener.db"


def _selected(args) -> list[tuple[str, int]]:
    universe = load_universe()
    if args.only:
        wanted = {t.strip().upper() for t in args.only.split(",")}
        universe = [(t, c) for t, c in universe if t in wanted]
    return universe


def stage_facts(store: Store, args) -> int:
    settings = get_settings()
    client = EdgarClient(settings)
    concepts = load_concepts()
    wanted = {
        (concept.taxonomy, tag)
        for concept in concepts.values() for tag in concept.stored_tags
    }
    today = date.today()
    done = {c.cik: c for c in store.companies()}
    universe = _selected(args)
    predecessors = load_predecessors()
    failures = 0
    started = time.monotonic()
    for index, (ticker, cik) in enumerate(universe, 1):
        existing = done.get(cik)
        if existing and existing.ingested == today.isoformat() and not args.force:
            continue
        padded = cik_to_padded(cik)
        try:
            submissions = client.fetch_json(
                f"https://data.sec.gov/submissions/{padded}.json"
            )
            payload = client.fetch_json(
                f"https://data.sec.gov/api/xbrl/companyfacts/{padded}.json"
            )
        except EdgarError as problem:
            failures += 1
            print(f"[{index}/{len(universe)}] {ticker}: {problem}", flush=True)
            continue
        identity = extract_identity(submissions)
        filings, earliest = extract_filings(submissions)
        for line in supplement(
            payload, filings, cik, wanted, today,
            client.fetch_json, client.fetch_bytes,
        ):
            print(f"{ticker}: {line}", flush=True)
        extracted = extract_facts(payload, concepts, today)
        for former in predecessors.get(ticker, []):
            former_padded = cik_to_padded(former)
            try:
                former_name = client.fetch_json(
                    f"https://data.sec.gov/submissions/{former_padded}.json"
                ).get("name", "?")
                earlier = extract_facts(
                    client.fetch_json(
                        "https://data.sec.gov/api/xbrl/companyfacts/"
                        f"{former_padded}.json"
                    ),
                    concepts, today,
                )
            except EdgarError as problem:
                failures += 1
                print(f"{ticker}: predecessor {former}: {problem}", flush=True)
                continue
            # Printed so a wrong CIK in predecessors.yaml is seen.
            print(
                f"{ticker}: merging {len(earlier.facts)} facts from "
                f"predecessor {former} ({former_name}) into "
                f"{identity.name}",
                flush=True,
            )
            extracted.facts.extend(earlier.facts)
        store.upsert_company(CompanyRow(
            cik=cik, ticker=ticker,
            name=identity.name or payload.get("entityName", ticker),
            sic=identity.sic, sic_description=identity.sic_description,
            statement_model=statement_model_for(
                identity.sic, ticker, classify_sic(identity.sic, settings)
            ),
            sector=sector_for(identity.sic, ticker),
            exchange=identity.exchange,
            fiscal_year_end=identity.fiscal_year_end,
            foreign_currency=extracted.foreign_currency,
            ingested=today.isoformat(),
        ))
        store.replace_facts(cik, extracted.facts)
        store.replace_filings(cik, filings)
        store.set_meta(f"filings_from:{cik}", earliest)
        if index % 25 == 0 or index == len(universe):
            elapsed = time.monotonic() - started
            print(
                f"[{index}/{len(universe)}] {ticker}: "
                f"{len(extracted.facts)} facts, {store.fact_count()} total, "
                f"{elapsed:.0f}s",
                flush=True,
            )
    store.set_meta("facts_built", today.isoformat())
    print(f"facts: done, {failures} failures", flush=True)
    return 1 if failures else 0


def stage_quotes(store: Store, args) -> int:
    from asset_researcher.sources.finnhub import FinnhubClient, FinnhubError

    client = FinnhubClient(get_settings())
    universe = _selected(args)
    missing = 0
    for index, (ticker, _) in enumerate(universe, 1):
        # The exchange writes a share class with a dot; the SEC, and so
        # this store, with a dash.
        symbol = ticker.replace("-", ".")
        try:
            quote = client.get_quote(symbol)
        except FinnhubError as problem:
            missing += 1
            print(f"{ticker}: {problem}", flush=True)
            continue
        if quote is None:
            missing += 1
            print(f"{ticker}: no quote", flush=True)
            continue
        store.set_quote(ticker, quote.price, quote.as_of, "Finnhub")
        if index % 50 == 0 or index == len(universe):
            print(f"[{index}/{len(universe)}] quotes", flush=True)
    store.set_meta("quotes_built", date.today().isoformat())
    print(f"quotes: done, {missing} missing", flush=True)
    return 0


def stage_prices(store: Store, args) -> int:
    from asset_screener.market import build_price_history

    return build_price_history(store, _selected(args), force=args.force)


def stage_dividends(store: Store, args) -> int:
    from asset_screener.market import build_dividends

    from asset_screener.fundamentals import _basis_changes
    from asset_screener.market import DIVIDEND_YEARS

    concepts = load_concepts()
    ciks = {c.ticker: c.cik for c in store.companies()}
    since = date.today().replace(year=date.today().year - DIVIDEND_YEARS - 1).isoformat()

    def split_since(ticker: str) -> bool:
        cik = ciks.get(ticker)
        if cik is None:
            return True
        return any(when > since for when, _ in _basis_changes(store.facts(cik), concepts))

    return build_dividends(store, _selected(args), force=args.force, split_since=split_since)


def stage_short(store: Store, args) -> int:
    from asset_screener.market import build_short_interest

    return build_short_interest(store, _selected(args))


def stage_insiders(store: Store, args) -> int:
    from asset_screener.insiders import build_insider_transactions

    return build_insider_transactions(
        store, EdgarClient(get_settings()), _selected(args), force=args.force
    )


def stage_verify(store: Store, args) -> int:
    """Fetch an independent market value for every company, and compare.

    The screen computes market capitalisation itself, from a quoted
    price and a FILED share count, because that is the only version
    whose inputs can each be traced. This stage asks the quote provider
    for its own figure, stores it, and lists every company where the two
    differ by more than 15%.

    The stored figure is what the screen falls back on for exactly those
    companies (see `market_cap` in criteria.yaml): they are almost all
    filers with share classes the filed count does not cover, and a
    market value that leaves out half the company is worse than a
    vendor's.
    """
    from asset_researcher.sources.finnhub import FinnhubClient, FinnhubError
    from asset_screener.engine import build_panel
    from asset_screener.library import load_library

    client = FinnhubClient(get_settings())
    today = date.today().isoformat()
    universe = _selected(args)
    for index, (ticker, _) in enumerate(universe, 1):
        try:
            profile = client.get_profile(ticker.replace("-", "."))
        except FinnhubError as problem:
            print(f"{ticker}: {problem}", flush=True)
            continue
        if profile and profile.market_cap:
            store.set_reference_cap(ticker, profile.market_cap, today, "Finnhub")
        if index % 100 == 0:
            print(f"[{index}/{len(universe)}] verify", flush=True)

    panel = build_panel(store, load_library())
    references = store.reference_caps()
    agree = 0
    apart = []
    alone = []
    for ticker, view in panel.views.items():
        theirs = references.get(ticker)
        try:
            ours = view.scope.value("own_market_cap")
        except Exception:
            ours = None
        if theirs is None:
            continue
        if ours is None:
            alone.append(ticker)
        elif 0.85 < ours / theirs < 1.18:
            agree += 1
        else:
            apart.append((ticker, ours / theirs - 1, ours, theirs))
    apart.sort(key=lambda row: -abs(row[1]))
    compared = agree + len(apart) + len(alone)
    print(
        f"verify: {compared} compared; {agree} agree within 15%, "
        f"{len(apart)} differ, {len(alone)} have no filed share count",
        flush=True,
    )
    for ticker, gap, ours, theirs in apart:
        print(
            f"  {ticker:6s} filed-count ${ours / 1e9:,.1f}B  provider "
            f"${theirs / 1e9:,.1f}B  ({gap:+.0%})",
            flush=True,
        )
    if alone:
        print(f"  no filed share count: {', '.join(sorted(alone))}", flush=True)
    store.set_meta("reference_built", today)
    store.set_meta(
        "market_cap_check",
        f"{agree} of {compared} agree; {len(apart) + len(alone)} use the "
        f"provider's figure",
    )
    return 0


def stage_audit(store: Store, args) -> int:
    """Compare every figure a second provider also publishes, universe-wide.

    `verify` checks one number, market value. This checks twenty-three:
    multiples, margins, returns on capital, growth, leverage, dividends
    and the price criteria, each against the quote provider's own
    computation of the same quantity. It prints, for each, how many
    companies agree and the ones furthest apart. Those lists are the
    point: every defect this turned up was a name at the top of one.
    """
    from asset_researcher.sources.finnhub import FinnhubClient, FinnhubError
    from asset_screener.audit import compare
    from asset_screener.engine import build_panel
    from asset_screener.library import load_library

    client = FinnhubClient(get_settings())
    today = date.today().isoformat()
    universe = _selected(args)
    for index, (ticker, _) in enumerate(universe, 1):
        for attempt in range(2):
            try:
                metrics = client.get_metrics(ticker.replace("-", "."))
                break
            except FinnhubError as problem:
                if "429" in str(problem) and attempt == 0:
                    time.sleep(30)
                    continue
                print(f"{ticker}: {problem}", flush=True)
                metrics = {}
                break
        if metrics:
            store.set_reference_metrics(ticker, metrics, today, "Finnhub")
        if index % 100 == 0:
            print(f"[{index}/{len(universe)}] audit", flush=True)

    panel = build_panel(store, load_library())
    findings = compare(panel.values, store.reference_metrics())
    for finding in findings:
        c = finding.comparison
        rank = (
            f"{finding.rank_correlation:.3f}"
            if finding.rank_correlation is not None else "n/a"
        )
        share = f"{finding.share:.0%}" if finding.share is not None else "n/a"
        print(
            f"{c.criterion:18s} {finding.agree:3d} of {finding.compared:3d} "
            f"agree ({share}), rank correlation {rank}",
            flush=True,
        )
        for ticker, ours, theirs in finding.apart[:8]:
            print(f"    {ticker:6s} ours {ours:12.4g}   theirs {theirs:12.4g}", flush=True)
    store.set_meta("audit_built", today)
    return 0


# The researcher's name for a line item, and the screen's.
_SHARED_ITEMS = {
    "revenue": "revenue", "net_income": "net_income",
    "operating_income": "operating_income", "gross_profit": "gross_profit",
    "operating_cash_flow": "operating_cash_flow",
    "capital_expenditures": "capex", "total_assets": "total_assets",
    "total_equity": "total_equity", "cash_and_equivalents": "cash",
    "eps_diluted": "eps_diluted", "shares_diluted": "shares_diluted",
    "depreciation_amortization": "depreciation_amortization",
    "interest_expense": "interest_expense",
    "accounts_receivable": "receivables",
    "income_tax_expense": "income_tax", "pretax_income": "pretax_income",
}


class _NoModel:
    """Stands in for the model provider and refuses to be one."""

    def __getattr__(self, name):
        raise LookupError("not resolved yet")


def stage_crosscheck(store: Store, args) -> int:
    """Compare annual figures with Asset Researcher's, where it has them.

    Two independent readings of the same filings. The researcher maps a
    company's XBRL tags with a model call and caches the answer; the
    screen maps them with fixed lists. For every company the researcher
    has already resolved, this builds its series and counts how many
    annual figures the two agree on. It spends nothing: a provider that
    refuses is passed in, so a company without a cached mapping is
    skipped rather than resolved.

    A disagreement is not automatically the screen's error - the two
    sometimes differ on purpose - but each one is worth a look, and a
    figure the screen is MISSING is usually a tag its lists lack.
    """
    from asset_researcher.quant.metrics_config import line_items_for_sector
    from asset_researcher.quant.resolve import resolve_concepts
    from asset_researcher.quant.series import build_metric_series
    from asset_researcher.sources.edgar.facts import get_raw_facts
    from asset_screener.fundamentals import resolve

    settings = get_settings()
    client = EdgarClient(settings)
    concepts = load_concepts()
    since = str(date.today().year - 6)
    total = agreed = companies = 0
    for company in store.companies():
        if args.only and company.ticker not in args.only.upper().split(","):
            continue
        cache_dir = settings.resolved_cache_dir(settings.quant.resolution_cache_dir)
        if not list(cache_dir.glob(f"cik-{company.cik}-*.body")):
            continue
        try:
            raw = get_raw_facts(client, company.cik)
            mapping = resolve_concepts(
                _NoModel(), settings, company.cik, company.statement_model, raw
            )
        except (LookupError, EdgarError):
            continue
        names = [item.name for item in line_items_for_sector(company.statement_model)]
        theirs = build_metric_series(raw, mapping, company.statement_model, names, years=6)
        ours = resolve(store.facts(company.cik), concepts, company.fiscal_year_end)
        companies += 1
        count = same = 0
        for their_name, our_name in _SHARED_ITEMS.items():
            for period in theirs.series.get(their_name, []):
                if period.end < since:
                    continue  # outside what both keep
                count += 1
                held = dict(ours.annual_series(our_name)).get(period.end)
                if held is not None and abs(held - period.value) <= 0.005 * max(
                    abs(period.value), 1.0
                ):
                    same += 1
                    continue
                shown = "missing" if held is None else f"{held:,.0f}"
                print(
                    f"  {company.ticker} {their_name} {period.end}: "
                    f"researcher {period.value:,.0f}, screen {shown}",
                    flush=True,
                )
        total += count
        agreed += same
        print(f"{company.ticker}: {same} of {count} agree", flush=True)
    print(
        f"crosscheck: {agreed} of {total} annual figures agree across "
        f"{companies} companies",
        flush=True,
    )
    store.set_meta("crosscheck", f"{agreed} of {total} across {companies} companies")
    return 0


STAGES = {
    "audit": stage_audit,
    "crosscheck": stage_crosscheck,
    "verify": stage_verify,
    "facts": stage_facts,
    "quotes": stage_quotes,
    "prices": stage_prices,
    "dividends": stage_dividends,
    "short": stage_short,
    "insiders": stage_insiders,
}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("stage", choices=sorted(STAGES))
    parser.add_argument("--db", default=str(DEFAULT_DB))
    parser.add_argument("--only", default="")
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()
    store = Store(args.db)
    try:
        return STAGES[args.stage](store, args)
    finally:
        store.close()


if __name__ == "__main__":
    sys.exit(main())
