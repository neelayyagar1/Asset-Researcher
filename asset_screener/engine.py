"""Computes every criterion for every company: the panel.

The panel is a table - companies down, criteria across - and it is the
only thing the scoring and the screens read. Building it is the slow
step (a few seconds for five hundred companies) and it is done once per
data build, not once per click: a reader changing a weight re-ranks the
panel, which is arithmetic on numbers already computed.

Three kinds of cell, and the difference is kept:

  a number          the criterion was computed
  missing           an input was not filed, or the ratio is undefined
  not applicable    the criterion does not describe this kind of company

A bank's missing gross margin is the third kind, not the second. The
second is a gap in the data; the third is a fact about banks. Coverage
figures count them differently and the screens say which is which.
"""

from __future__ import annotations

import ast
import math
from collections import ChainMap
from dataclasses import dataclass, field
from datetime import date, timedelta

from asset_researcher.quant.valuation import (
    NO_ENTERPRISE_DCF, DcfInputs, implied_expectations,
)
from asset_screener.concepts import load_concepts
from asset_screener.formula import FormulaError, Scope
from asset_screener.sectors import FINANCIAL_MODELS
from asset_screener.fundamentals import Fundamentals, _basis_changes, resolve
from asset_screener.library import SCALARS, Criterion, Library
from asset_screener.store import CompanyRow, FilingRow, Store

# The conventions the reverse solve holds fixed. The same for every
# company, which is what makes the result comparable across them, and
# the same as Asset Researcher's so the two products cannot disagree
# about one company.
DISCOUNT_RATE = 0.085
TERMINAL_GROWTH = 0.025
FORECAST_YEARS = 10
_UNLEVERING_TAX_RATE = 0.21


@dataclass
class CompanyView:
    company: CompanyRow
    fundamentals: Fundamentals
    scope: Scope
    scalars: dict[str, float | None]

    def lookup(self, name: str, mode: str, offset: int) -> float | None:
        if mode == "fy":
            return self.fundamentals.annual(name, offset)
        if mode == "year" and name in self.fundamentals.basis and \
                self.fundamentals.basis[name] != "MRQ":
            return self.fundamentals.annual(name, offset)
        return self.fundamentals.current(name, offset)

    def basis(self, name: str) -> str | None:
        return self.fundamentals.basis.get(name)


@dataclass
class Panel:
    as_of: str
    companies: list[CompanyRow] = field(default_factory=list)
    views: dict[str, CompanyView] = field(default_factory=dict)
    # criterion id -> ticker -> value (None where missing)
    values: dict[str, dict[str, float | None]] = field(default_factory=dict)
    # criterion id -> tickers the criterion does not apply to
    not_applicable: dict[str, set[str]] = field(default_factory=dict)
    # criterion id -> tickers whose figure is read from the last fiscal
    # year, because one of its lines is filed only once a year
    from_year: dict[str, set[str]] = field(default_factory=dict)
    criteria: dict[str, Criterion] = field(default_factory=dict)
    # Which optional data is loaded: prices, short interest, insiders.
    loaded: dict[str, bool] = field(default_factory=dict)
    # The named formulas every scope reads: derived items and criteria.
    definitions: dict[str, ast.Expression] = field(default_factory=dict)
    # criterion id -> ticker -> why its figure is blank, in a sentence
    # (asset_screener/why.py). Only for today's panel.
    reasons: dict[str, dict[str, str]] = field(default_factory=dict)

    def tickers(self) -> list[str]:
        return [c.ticker for c in self.companies]

    def company(self, ticker: str) -> CompanyRow | None:
        for company in self.companies:
            if company.ticker == ticker:
                return company
        return None

    def coverage(self, criterion_id: str) -> tuple[int, int]:
        """(companies with a value, companies it applies to)."""
        values = self.values.get(criterion_id, {})
        skipped = self.not_applicable.get(criterion_id, set())
        applicable = [t for t in values if t not in skipped]
        return sum(1 for t in applicable if values[t] is not None), len(applicable)

    def add_criterion(self, criterion: Criterion) -> None:
        """Evaluate one criterion over every company. Used at build."""
        values: dict[str, float | None] = {}
        skipped: set[str] = set()
        yearly: set[str] = set()
        for ticker, view in self.views.items():
            if not criterion.applies_to(
                    view.company.statement_model, view.company.sector
                ):
                skipped.add(ticker)
                values[ticker] = None
                continue
            values[ticker] = view.scope.evaluate(criterion.tree)
            if view.scope.from_year and values[ticker] is not None:
                yearly.add(ticker)
        self.values[criterion.id] = values
        self.not_applicable[criterion.id] = skipped
        self.from_year[criterion.id] = yearly
        self.criteria[criterion.id] = criterion


class SessionPanel:
    """One visitor's view of the panel: the library plus their own.

    The panel is built once and shared by everyone using the app. A
    reader's own criteria must not be: a formula one visitor writes, and
    above all a file one visitor uploads, has no business appearing in
    another visitor's session. So their additions live here, layered
    over the shared panel and never written into it.

    It reads exactly like a Panel - `values`, `criteria`,
    `not_applicable`, `companies` - so scoring cannot tell the two
    apart, and has no way to write to the shared one by mistake.
    """

    def __init__(self, base: Panel) -> None:
        self.base = base
        self.as_of = base.as_of
        self.companies = base.companies
        self.views = base.views
        self.loaded = base.loaded
        self._own_values: dict[str, dict[str, float | None]] = {}
        self._own_criteria: dict[str, Criterion] = {}
        self._own_skipped: dict[str, set[str]] = {}
        self._own_yearly: dict[str, set[str]] = {}
        self._columns: dict[str, dict[str, float | None]] = {}
        self._definitions: dict[str, ast.Expression] = {}
        self._scopes: dict[str, Scope] = {}
        # Counts the reader's changes, so a cached ranking can tell it
        # was scored before a criterion was added, redefined or removed.
        self.revision = 0
        self.values = ChainMap(self._own_values, base.values)
        self.criteria = ChainMap(self._own_criteria, base.criteria)
        self.not_applicable = ChainMap(self._own_skipped, base.not_applicable)
        self.from_year = ChainMap(self._own_yearly, base.from_year)
        self.reasons = base.reasons

    def tickers(self) -> list[str]:
        return self.base.tickers()

    def company(self, ticker: str) -> CompanyRow | None:
        return self.base.company(ticker)

    def coverage(self, criterion_id: str) -> tuple[int, int]:
        values = self.values.get(criterion_id, {})
        skipped = self.not_applicable.get(criterion_id, set())
        applicable = [t for t in values if t not in skipped]
        return sum(1 for t in applicable if values[t] is not None), len(applicable)

    def own_ids(self) -> list[str]:
        return list(self._own_criteria)

    def known_names(self) -> set[str]:
        """Every name a formula written in this session may read."""
        from asset_screener.library import known_names

        return (
            known_names(self.base.definitions)
            | set(self.base.criteria) | set(self._own_criteria)
        )

    def scope_for(self, ticker: str) -> Scope:
        """This session's evaluator for one company.

        The view reads through this and never through the shared
        panel's own scopes. An evaluator keeps a stack while it walks a
        formula, the app serves each visitor on its own thread, and two
        visitors opening the same company at once would interleave on a
        shared stack - one of them getting "circular definition" for a
        formula that is not circular. A session's scopes are touched by
        that session alone.
        """
        scope = self._scopes.get(ticker)
        if scope is None:
            view = self.views[ticker]
            own = {cid: column.get(ticker) for cid, column in self._columns.items()}
            scope = Scope(
                view.lookup,
                frozenset(load_concepts()),
                ChainMap(own, view.scalars),
                ChainMap(self._definitions, self.base.definitions),
                view.basis,
                view.fundamentals.same_company,
            )
            self._scopes[ticker] = scope
        return scope

    def add_formula(self, criterion: Criterion) -> None:
        """A criterion the reader wrote. Raises FormulaError if it
        cannot be evaluated - a circular definition, say - and leaves
        the session unchanged."""
        self.revision += 1
        if criterion.id in self.base.criteria or criterion.id in self.base.definitions:
            raise FormulaError(
                f"'{criterion.id}' is already the name of a library "
                f"item. Choose another."
            )
        values: dict[str, float | None] = {}
        skipped: set[str] = set()
        yearly: set[str] = set()
        previous = self._definitions.get(criterion.id)
        self._definitions[criterion.id] = criterion.tree
        self._scopes.clear()
        try:
            for ticker, view in self.views.items():
                if not criterion.applies_to(
                    view.company.statement_model, view.company.sector
                ):
                    skipped.add(ticker)
                    values[ticker] = None
                    continue
                scope = self.scope_for(ticker)
                values[ticker] = scope.evaluate(criterion.tree)
                if scope.from_year and values[ticker] is not None:
                    yearly.add(ticker)
        except FormulaError:
            if previous is None:
                self._definitions.pop(criterion.id, None)
            else:
                self._definitions[criterion.id] = previous
            self._scopes.clear()
            raise
        self._own_values[criterion.id] = values
        self._own_skipped[criterion.id] = skipped
        self._own_yearly[criterion.id] = yearly
        self._own_criteria[criterion.id] = criterion

    def add_column(self, criterion: Criterion, column: dict[str, float]) -> None:
        """The reader's own data: one value per ticker, as a criterion."""
        self.revision += 1
        if criterion.id in self.base.criteria or criterion.id in self.base.definitions:
            raise FormulaError(
                f"'{criterion.id}' is already the name of a library "
                f"item. Rename the column."
            )
        cleaned = {t: column.get(t) for t in self.views}
        self._columns[criterion.id] = cleaned
        self._own_values[criterion.id] = cleaned
        self._own_skipped[criterion.id] = set()
        self._own_criteria[criterion.id] = criterion
        self._scopes.clear()

    def remove(self, criterion_id: str) -> None:
        self.revision += 1
        for held in (
            self._own_values, self._own_criteria, self._own_skipped,
            self._own_yearly, self._columns, self._definitions,
        ):
            held.pop(criterion_id, None)
        self._scopes.clear()


def _event_counts(
    filings: list[FilingRow], reaches_back_to: str, today: date
) -> dict[str, float | None]:
    """Counts of disclosure events, or None where the index is too short.

    The SEC's index holds about the last thousand filings. For a filer
    whose thousand filings span four months, "no late filings in three
    years" is not something the index can say, and reporting zero would
    be a clean record invented from an absence.
    """
    three_years = (today - timedelta(days=3 * 365)).isoformat()
    one_year = (today - timedelta(days=365)).isoformat()
    covers_three = bool(reaches_back_to) and reaches_back_to <= three_years
    covers_one = bool(reaches_back_to) and reaches_back_to <= one_year

    def items(filing: FilingRow) -> set[str]:
        return {item.strip() for item in filing.items.split(",") if item.strip()}

    def count_item(item: str, since: str) -> float:
        # An 8-K/A repeats the items of the report it amends and carries
        # the same report date. One event, however often it is amended.
        events = {
            f.period or f.accn for f in filings
            if f.form.startswith("8-K") and f.filed >= since and item in items(f)
        }
        return float(len(events))

    late = float(sum(
        1 for f in filings
        if f.form in ("NT 10-K", "NT 10-Q") and f.filed >= three_years
    ))
    return {
        "next_report_days": _next_report(filings, today),
        "late_filings_3y": late if covers_three else None,
        "restatement_notices_3y": count_item("4.02", three_years) if covers_three else None,
        "auditor_changes_3y": count_item("4.01", three_years) if covers_three else None,
        "impairment_notices_3y": count_item("2.06", three_years) if covers_three else None,
        "officer_changes_1y": count_item("5.02", one_year) if covers_one else None,
    }


# An 8-K under this item is a results announcement.
_RESULTS_ITEM = "2.02"


def _next_report(filings: list[FilingRow], today: date) -> float | None:
    """Days until the next results announcement, estimated.

    Companies report on nearly the same day each year, so the estimate is
    the first of last year's announcements, moved on 52 weeks, that has
    not happened yet. It is an estimate from the filing index, not a
    confirmed date, and None where the index shows no announcement in
    the window - a company that has stopped reporting, or one whose
    thousand indexed filings do not reach back a year.
    """
    earliest = (today - timedelta(days=420)).isoformat()
    announced = sorted({
        f.filed for f in filings
        if f.form == "8-K" and f.filed >= earliest
        and _RESULTS_ITEM in {i.strip() for i in f.items.split(",")}
    })
    for filed in announced:
        expected = date.fromisoformat(filed) + timedelta(weeks=52)
        if expected > today:
            days = (expected - today).days
            # Past a quarter and a bit there was an announcement in
            # between that the index does not show.
            return float(days) if days <= 110 else None
    return None


def _implied_growth(scope: Scope, statement_model: str) -> float | None:
    """The free cash flow growth today's price requires.

    Asset Researcher's reverse solve, on a base built the way that
    product builds it: the mean of the last three fiscal years' free
    cash flow, unlevered by adding back after-tax interest.
    """
    if statement_model in NO_ENTERPRISE_DCF or statement_model in FINANCIAL_MODELS:
        return None
    try:
        history = [scope.value("fcf", "fy", back) for back in range(3)]
        interest = scope.value("interest_expense", "fy", 0)
        net_debt = scope.value("net_debt")
        shares = scope.value("shares_market")
        price = scope.value("price")
    except FormulaError:
        return None
    filed = [v for v in history if v is not None]
    if len(filed) < 2 or net_debt is None or not shares or not price:
        return None
    base = sum(filed) / len(filed)
    if interest and interest > 0:
        base += interest * (1 - _UNLEVERING_TAX_RATE)
    if base <= 0:
        return None
    inputs = DcfInputs(
        base_fcf=base, fcf_growth=0.03, discount_rate=DISCOUNT_RATE,
        terminal_growth=TERMINAL_GROWTH, forecast_years=FORECAST_YEARS,
        net_debt=net_debt, shares_outstanding=shares,
    )
    try:
        return implied_expectations(inputs, price).implied_growth
    except ValueError:
        return None


def later_splits(rows, concepts, as_of: str) -> float:
    """New shares per old share, over every split first reported in a
    filing after `as_of`. 1.0 where there was none."""
    return math.prod(
        factor for when, factor in _basis_changes(rows, concepts) if when > as_of
    )


def build_panel(
    store: Store,
    library: Library,
    as_of: str | None = None,
    historical: bool = False,
    distrust: frozenset[str] = frozenset(),
) -> Panel:
    """Every library criterion for every company in the store.

    `as_of` is the day the panel is read on: filings after it are not
    seen. On its own it still reads the quotes the store holds, which is
    right for today and for a test that pins today.

    `historical` builds the panel as it stood on that day in the past:
    prices stop there, the quote is that day's close, and so on down.
    `distrust` then names the companies whose filed share count is known
    not to cover the company; with no second figure to fall back on in
    the past, their price is left unknown, and with it everything built
    on their market value."""
    if historical and not as_of:
        raise ValueError("a historical panel needs the day it is as of")
    from asset_screener import market
    from asset_screener.insiders import insider_scalars

    concepts = load_concepts()
    raw_names = frozenset(concepts)
    today = date.fromisoformat(as_of) if as_of else date.today()
    panel = Panel(as_of=today.isoformat())
    panel.companies = store.companies()
    tickers = [c.ticker for c in panel.companies]
    if historical:
        # The screen as it stood on a past day. Nothing dated after it
        # may be read: prices stop there, the quote is that day's close,
        # and what has no history here - the provider's market value,
        # short interest - is unknown, not borrowed from today.
        priced = store.tickers_with_prices()
        history = {
            t: [bar for bar in store.prices(t) if bar[0] <= as_of]
            for t in tickers if t in priced
        }
        history = {t: bars for t, bars in history.items() if bars}
        quotes = {t: (bars[-1][1], bars[-1][0], "close") for t, bars in history.items()}
        references: dict[str, float] = {}
        price_scalars = market.analyse_prices(history) if history else {}
        short_scalars: dict[str, dict] = {}
    else:
        quotes = store.quotes()
        references = store.reference_caps()
        price_scalars = market.price_scalars(store, tickers)
        short_scalars = market.short_scalars(store, tickers)
    # The exchange's record of dividends, on today's share basis.
    # Read only once the whole universe has been asked about: with some
    # companies on the record and the rest on their filings, a ranking
    # on dividend yield would be comparing two different measurements.
    paid_record = store.dividend_record() if store.get_meta("dividends_built") else {}
    panel.loaded = {
        "quotes": bool(quotes),
        "reference": bool(references),
        "prices": bool(price_scalars),
        "short_interest": bool(short_scalars),
        "insiders": False,
    }
    definitions: dict[str, ast.Expression] = {
        c.id: c.tree for c in library.criteria if c.id not in library.derived
    }
    definitions.update(library.derived)
    panel.definitions = definitions

    for company in panel.companies:
        fundamentals = resolve(
            store.facts(company.cik, as_of), concepts, company.fiscal_year_end
        )
        scalars: dict[str, float | None] = {name: None for name in SCALARS}
        quote = quotes.get(company.ticker)
        if quote is not None and not (historical and company.ticker in distrust):
            # A stored close is restated for every split since; the share
            # count filed by that day is not. Undo the splits that came
            # after, so the price and the count are of the same share.
            scalars["price"] = quote[0] * (
                later_splits(store.facts(company.cik), concepts, as_of) if historical else 1.0
            )
        scalars["reference_market_cap"] = references.get(company.ticker)
        if company.ticker in paid_record:
            # On the basis the price above is on: today's, or the day's.
            basis = (
                later_splits(store.facts(company.cik), concepts, as_of) if historical else 1.0
            )
            paid = paid_record[company.ticker]
            if _record_holds(paid, fundamentals, basis):
                scalars.update(_dividend_scalars(paid, today, basis))
        scalars.update(_event_counts(
            store.filings(company.cik, as_of),
            store.get_meta(f"filings_from:{company.cik}"),
            today,
        ))
        scalars.update(price_scalars.get(company.ticker, {}))
        scalars.update(short_scalars.get(company.ticker, {}))
        insiders = insider_scalars(
            store, company.cik, today, dict(store.prices(company.ticker)),
            as_of=as_of if historical else None,
        )
        if insiders:
            panel.loaded["insiders"] = True
            scalars.update(insiders)

        view = CompanyView(
            company=company, fundamentals=fundamentals, scope=None,  # type: ignore[arg-type]
            scalars=scalars,
        )
        view.scope = Scope(
            view.lookup, raw_names, scalars, definitions, view.basis,
            fundamentals.same_company,
        )
        scalars["implied_fcf_growth"] = _implied_growth(
            view.scope, company.statement_model
        )
        panel.views[company.ticker] = view

    for criterion in library.criteria:
        panel.add_criterion(criterion)
    if not historical:
        for criterion in library.criteria:
            panel.reasons[criterion.id] = {
                ticker: why_blank(panel, criterion.id, ticker)
                for ticker, value in panel.values[criterion.id].items()
                if value is None and ticker not in panel.not_applicable[criterion.id]
            }
    return panel


_RECORD_SHORT = 0.90
_SPECIAL = 2.0
_RECORD_SLACK_DAYS = 45


def _record_holds(paid: list[tuple[str, float, str]], fundamentals, basis: float = 1.0) -> bool:
    """Whether the exchange's record accounts for what the company says
    it paid a share.

    The record is the better measurement where it is whole: it is of the
    common share alone, and it is current to the day. It is not always
    whole. Freeport's filings state $0.15 a quarter and the record holds
    $0.075, the base dividend without the variable one; Ford's is short
    its supplemental; BNY's is the record of a fund that used the ticker
    before the bank took it. So the record is held against the filing
    over the filing's own twelve months, and a record more than a tenth
    short of it is set aside for that company, which then reads from its
    filings as before.

    The window is tried six weeks either side as well: the filing counts
    a dividend when it is declared and the record when the share goes
    ex, and General Electric's fourth payment of the year went ex five
    days after the quarter closed. A record that says MORE than the
    filing is believed - Visa's filing tags one quarter's dividend where
    the year's belongs. Nothing filed per share, nothing to hold it
    against, and the record stands.
    """
    filed, end = fundamentals.current("dps", 0), fundamentals.latest_period
    if not filed or filed <= 0 or not end:
        return True
    close = date.fromisoformat(end[:10])
    most = 0.0
    for shift in (-_RECORD_SLACK_DAYS, 0, _RECORD_SLACK_DAYS):
        late = close + timedelta(days=shift)
        early = (late - timedelta(days=365)).isoformat()
        most = max(most, sum(a for ex, a, _ in paid if early < ex <= late.isoformat()))
    return most * basis >= _RECORD_SHORT * filed


def _dividend_scalars(
    paid: list[tuple[str, float, str]], today: date, basis: float = 1.0
) -> dict[str, float | None]:
    """What a common share was paid in the last twelve months, and how
    fast the regular dividend has grown in five years. `paid` is
    (ex date, amount, kind).

    Zero, not blank, for a company in the record that has paid nothing:
    "pays no dividend" is a fact about it. A special dividend is cash a
    holder received, so it is in the twelve months' total; it is not in
    the growth rate, where one $30 payment from Costco would read as a
    dividend that had grown fivefold. Growth needs a regular payment in
    both windows.
    """
    def over(newest: int, oldest: int, regular: bool = False) -> float:
        late = (today - timedelta(days=newest)).isoformat()
        early = (today - timedelta(days=oldest)).isoformat()
        amounts = [
            amount for ex, amount, kind in paid
            if early < ex <= late and not (regular and kind == "SC")
        ]
        if regular and amounts:
            # The exchange does not always say which payment was the
            # special one: T. Rowe Price's $3.00 in 2021 is on the record
            # as an ordinary dividend beside four of $1.08. A payment
            # more than twice the usual one that year is not the regular
            # dividend, whatever it was called.
            usual = sorted(amounts)[(len(amounts) - 1) // 2]
            amounts = [a for a in amounts if a <= _SPECIAL * usual]
        return sum(amounts) * basis

    now, then = over(0, 365, True), over(5 * 365, 6 * 365, True)
    growth = (now / then) ** (1 / 5) - 1 if now > 0 and then > 0 else None
    return {"div_ps_12m": over(0, 365), "div_ps_growth_5y": growth}


_LABELS: dict[str, str] = {}


def why_blank(panel, criterion_id: str, ticker: str) -> str:
    """Why this company has no figure for this criterion, in a sentence.
    Works on the shared panel and on a session's view of it."""
    from asset_screener import why

    criterion = panel.criteria[criterion_id]
    if criterion.tree is None:
        return "Not in the file you uploaded"
    if not _LABELS:
        _LABELS.update({name: c.label for name, c in load_concepts().items()})
    labels = {**_LABELS, **{cid: c.label for cid, c in panel.criteria.items()}}
    scope = panel.scope_for(ticker) if hasattr(panel, "scope_for") else panel.views[ticker].scope
    return why.say(
        why.cause(scope, criterion.tree, scope._definitions, scope._raw, criterion_id),
        labels,
    )
