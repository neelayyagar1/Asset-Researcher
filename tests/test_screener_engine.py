"""The panel: every criterion for every company, and one visitor's
additions kept apart from everyone else's."""

from __future__ import annotations

from datetime import date

import pytest

from asset_screener.engine import SessionPanel, _event_counts, build_panel
from asset_screener.formula import FormulaError
from asset_screener.library import load_library, make_criterion
from asset_screener.store import FilingRow
from tests.screener_factory import growing_company, store_with, year_of_facts

LIBRARY = load_library()


@pytest.fixture(scope="module")
def panel():
    store = store_with({
        "GROW": {"facts": growing_company(0.10), "price": 50.0},
        "FLAT": {"facts": growing_company(0.0), "price": 20.0, "sector": "Industrials"},
        "BANK": {"facts": growing_company(0.05), "price": 30.0,
                 "model": "financial", "sector": "Financials"},
        "NEW": {"facts": year_of_facts(2025), "price": 10.0},
        "DARK": {"facts": growing_company(0.02)},
    })
    return build_panel(store, LIBRARY, as_of="2026-03-01")


def test_ratios_match_the_arithmetic_of_the_filed_figures(panel):
    """The factory's year is 1000 revenue, 600 cost, 200 operating
    income, 152 net income, 220 operating cash flow, 60 capex."""
    v = lambda cid: panel.values[cid]["GROW"]
    assert v("gross_margin") == pytest.approx(0.40)
    assert v("operating_margin") == pytest.approx(0.20)
    assert v("net_margin") == pytest.approx(0.152)
    assert v("fcf_margin") == pytest.approx(0.16)
    assert v("fcf_conversion") == pytest.approx(160 / 152)
    assert v("current_ratio") == pytest.approx(2.0)
    assert v("dso") == pytest.approx(36.5)
    assert v("revenue_cagr_5y") == pytest.approx(0.10)
    assert v("interest_coverage") == pytest.approx(20.0)


def test_market_figures_use_the_quote_and_the_filed_share_count(panel):
    v = lambda cid: panel.values[cid]["GROW"]
    assert v("market_cap") == pytest.approx(5000.0)       # 50 x 100 shares
    assert v("pe") == pytest.approx(5000 / 152)
    assert v("earnings_yield") == pytest.approx(152 / 5000)
    # Debt 300 less cash 100 is net debt of 200.
    assert v("ev_ebitda") == pytest.approx(5200 / 250)
    assert v("net_debt_to_ebitda") == pytest.approx(200 / 250)


def test_no_quote_means_no_valuation_and_everything_else_intact(panel):
    assert panel.values["pe"]["DARK"] is None
    assert panel.values["market_cap"]["DARK"] is None
    assert panel.values["gross_margin"]["DARK"] == pytest.approx(0.40)


def test_not_applicable_is_kept_apart_from_missing(panel):
    """A bank's gross margin is a fact about banks; a new listing's
    five-year growth is a gap in the data. Coverage counts them
    differently."""
    assert "BANK" in panel.not_applicable["gross_margin"]
    assert panel.values["gross_margin"]["BANK"] is None
    assert "NEW" not in panel.not_applicable["revenue_cagr_5y"]
    assert panel.values["revenue_cagr_5y"]["NEW"] is None
    have, applicable = panel.coverage("gross_margin")
    assert (have, applicable) == (4, 4)
    have, applicable = panel.coverage("revenue_cagr_5y")
    assert (have, applicable) == (4, 5)


def test_a_one_year_history_blanks_the_multi_year_criteria_only(panel):
    assert panel.values["roic_5y"]["NEW"] is None
    assert panel.values["gross_margin"]["NEW"] == pytest.approx(0.40)


def test_the_price_implied_growth_is_higher_for_the_dearer_company(panel):
    """Same business at two prices: the dearer one has to grow faster to
    be worth it. And a bank gets no enterprise model at all."""
    assert panel.values["implied_growth"]["GROW"] is not None
    cheap = panel.values["implied_growth"]["FLAT"]
    dear = panel.values["implied_growth"]["GROW"]
    assert cheap is None or dear > cheap
    assert "BANK" in panel.not_applicable["implied_growth"]


def test_piotroski_counts_only_tests_that_pass(panel):
    score = panel.values["piotroski_f"]["GROW"]
    assert score is not None and 0 <= score <= 9 and float(score).is_integer()


def test_a_return_on_almost_no_capital_is_not_reported():
    """Cash nearly equal to debt plus equity leaves invested capital
    near zero, and Live Nation printed a 306% ROIC on exactly that."""
    from asset_screener.store import FactRow

    facts = [
        f for f in growing_company(0.0)
        if f.metric not in ("cash", "debt_long_incl_current")
    ]
    for year in range(2019, 2026):
        facts.append(FactRow("cash", "CashAndCashEquivalentsAtCarryingValue",
                             "", f"{year}-12-31", 1290.0, f"{year + 1}-02-14", f"c{year}"))
        facts.append(FactRow("debt_long_incl_current", "LongTermDebt",
                             "", f"{year}-12-31", 300.0, f"{year + 1}-02-14", f"d{year}"))
    panel = build_panel(store_with({"ZERO": {"facts": facts, "price": 10.0}}),
                        LIBRARY, as_of="2026-03-01")
    assert panel.values["roic"]["ZERO"] is None
    assert panel.values["gross_margin"]["ZERO"] == pytest.approx(0.40)


def test_debt_that_fails_the_interest_rate_check_is_unknown_not_small():
    """Realty Income tags borrowings by instrument. The by-maturity tags
    caught a sliver, and a REIT with $27bn of debt read as levered 0.3
    times. Interest over debt is an interest rate; above 15% the debt
    figure is missing most of the debt."""
    from asset_screener.store import FactRow

    facts = [f for f in growing_company(0.0) if f.metric != "debt_long_incl_current"]
    for year in range(2019, 2026):
        # 10 of interest on 20 of tagged debt is a 50% rate.
        facts.append(FactRow("short_borrowings", "ShortTermBorrowings",
                             "", f"{year}-12-31", 20.0, f"{year + 1}-02-14", f"s{year}"))
    panel = build_panel(store_with({"MISS": {"facts": facts, "price": 10.0}}),
                        LIBRARY, as_of="2026-03-01")
    assert panel.values["net_debt_to_ebitda"]["MISS"] is None
    assert panel.values["debt_to_equity"]["MISS"] is None


def test_debt_reported_by_instrument_is_read_when_it_passes_the_check():
    from asset_screener.store import FactRow

    facts = [f for f in growing_company(0.0) if f.metric != "debt_long_incl_current"]
    for year in range(2019, 2026):
        facts.append(FactRow("debt_notes", "NotesPayable", "", f"{year}-12-31",
                             250.0, f"{year + 1}-02-14", f"n{year}"))
        facts.append(FactRow("debt_credit_lines", "LineOfCredit", "", f"{year}-12-31",
                             50.0, f"{year + 1}-02-14", f"l{year}"))
    panel = build_panel(store_with({"INST": {"facts": facts, "price": 10.0}}),
                        LIBRARY, as_of="2026-03-01")
    assert panel.values["debt_to_equity"]["INST"] == pytest.approx(0.30)


def test_no_debt_tags_and_no_interest_is_no_debt():
    facts = [
        f for f in growing_company(0.0)
        if f.metric not in ("debt_long_incl_current", "interest_expense")
    ]
    panel = build_panel(store_with({"CLEAN": {"facts": facts, "price": 10.0}}),
                        LIBRARY, as_of="2026-03-01")
    assert panel.values["debt_to_equity"]["CLEAN"] == 0.0


# ----------------------------------------------------------------- events

def _filing(form, filed, items=""):
    return FilingRow(f"a-{filed}-{form}", form, filed, items=items)


def test_event_counts_come_from_the_filing_index():
    today = date(2026, 3, 1)
    counts = _event_counts([
        _filing("NT 10-K", "2025-03-20"),
        _filing("NT 10-Q", "2021-01-01"),
        _filing("8-K", "2025-09-01", "4.01,9.01"),
        _filing("8-K", "2025-10-01", "4.02"),
        _filing("8-K", "2025-11-01", "5.02"),
        _filing("8-K", "2024-01-01", "5.02"),
    ], "2015-01-01", today)
    assert counts["late_filings_3y"] == 1
    assert counts["auditor_changes_3y"] == 1
    assert counts["restatement_notices_3y"] == 1
    assert counts["officer_changes_1y"] == 1


def test_an_index_too_short_to_say_says_nothing():
    """A bank's last thousand filings span four months. "No late
    filings in three years" is not something that index can say, and
    zero would be a clean record invented from an absence."""
    today = date(2026, 3, 1)
    counts = _event_counts([], "2025-11-01", today)
    assert all(value is None for value in counts.values())
    partly = _event_counts([], "2024-12-01", today)
    assert partly["officer_changes_1y"] == 0
    assert partly["late_filings_3y"] is None
    assert _event_counts([], "", today)["late_filings_3y"] is None


# ---------------------------------------------------------- the session

def _mine(session, formula="fcf / pos(revenue)", cid="mine"):
    return make_criterion(
        {"id": cid, "label": "Mine", "formula": formula, "unit": "pct",
         "better": "higher"}, session.known_names() | {cid}, origin="formula",
    )


def test_a_visitors_formula_never_reaches_the_shared_panel(panel):
    """The panel is shared by everyone using the app. A formula one
    visitor writes has no business in another's session."""
    one, two = SessionPanel(panel), SessionPanel(panel)
    one.add_formula(_mine(one))
    assert one.values["mine"]["GROW"] == pytest.approx(0.16)
    assert "mine" not in panel.criteria and "mine" not in panel.values
    assert "mine" not in two.criteria
    assert "gross_margin" in one.criteria, "the library is still there"


def test_an_uploaded_column_stays_in_its_session_and_formulas_can_read_it(panel):
    one, two = SessionPanel(panel), SessionPanel(panel)
    column = make_criterion(
        {"id": "my_score", "label": "My score", "formula": "0",
         "unit": "ratio", "better": "neutral"}, set(), origin="upload",
    )
    one.add_column(column, {"GROW": 8.0, "FLAT": 2.0, "GHOST": 5.0})
    assert one.values["my_score"]["GROW"] == 8.0
    assert one.values["my_score"]["BANK"] is None
    assert "GHOST" not in one.values["my_score"]
    one.add_formula(_mine(one, "my_score * gross_margin", "blend"))
    assert one.values["blend"]["GROW"] == pytest.approx(3.2)
    assert "my_score" not in two.criteria
    assert "my_score" not in panel.views["GROW"].scalars


def test_a_broken_formula_leaves_the_session_as_it_was(panel):
    session = SessionPanel(panel)
    session.add_formula(_mine(session, "revenue * 2", "a"))
    with pytest.raises(FormulaError):
        session.add_formula(_mine(session, "a + a_again", "a_again"))
    assert session.own_ids() == ["a"]
    assert session.values["a"]["GROW"] is not None


def test_a_readers_criterion_cannot_take_a_library_name(panel):
    session = SessionPanel(panel)
    with pytest.raises(FormulaError, match="already"):
        session.add_formula(_mine(session, "revenue", "gross_margin"))
    with pytest.raises(FormulaError, match="already"):
        session.add_formula(_mine(session, "revenue", "fcf"))


def test_removing_a_criterion_removes_all_of_it(panel):
    session = SessionPanel(panel)
    session.add_formula(_mine(session))
    session.remove("mine")
    assert session.own_ids() == []
    assert "mine" not in session.values and "mine" not in session.criteria
    session.add_formula(_mine(session))  # and the name is free again


def test_one_criterion_can_be_built_on_another(panel):
    session = SessionPanel(panel)
    session.add_formula(_mine(session, "fcf / pos(revenue)", "cash_margin"))
    session.add_formula(_mine(session, "cash_margin * 2 + pe * 0", "doubled"))
    assert session.values["doubled"]["GROW"] == pytest.approx(0.32)


def test_the_larger_reading_of_debt_wins_without_needing_an_interest_figure():
    """Realty Income, the second time. Its by-maturity tags catch only
    commercial paper; the notes are tagged by instrument. A rule that
    preferred the by-maturity reading "if it passes the interest check"
    took the sliver again, because the filer had changed its interest
    tag and there was nothing to check against."""
    from asset_screener.store import FactRow

    facts = [
        f for f in growing_company(0.0)
        if f.metric not in ("debt_long_incl_current", "interest_expense")
    ]
    for year in range(2019, 2026):
        facts.append(FactRow("short_borrowings", "CommercialPaper", "",
                             f"{year}-12-31", 15.0, f"{year + 1}-02-14", f"cp{year}"))
        facts.append(FactRow("debt_notes", "NotesPayable", "",
                             f"{year}-12-31", 265.0, f"{year + 1}-02-14", f"np{year}"))
        facts.append(FactRow("debt_loans", "LoansPayable", "",
                             f"{year}-12-31", 20.0, f"{year + 1}-02-14", f"lp{year}"))
    panel = build_panel(store_with({"REIT": {"facts": facts, "price": 10.0}}),
                        LIBRARY, as_of="2026-03-01")
    # 265 + 20 + 15 = 300 of debt against 1000 of equity.
    assert panel.values["debt_to_equity"]["REIT"] == pytest.approx(0.30)


def test_a_filer_with_only_a_basic_share_count_still_has_a_market_value():
    """Exxon tags no diluted count: it has nothing dilutive, so basic
    and diluted are one number. Without the fallback it had no shares,
    and so no market capitalisation."""
    from asset_screener.store import FactRow

    facts = [f for f in growing_company(0.0) if f.metric != "shares_diluted"]
    for year in range(2019, 2026):
        facts.append(FactRow(
            "shares_diluted", "WeightedAverageNumberOfSharesOutstandingBasic",
            f"{year}-01-01", f"{year}-12-31", 100.0, f"{year + 1}-02-14", f"sb{year}",
        ))
    panel = build_panel(store_with({"BASIC": {"facts": facts, "price": 10.0}}),
                        LIBRARY, as_of="2026-03-01")
    assert panel.values["market_cap"]["BASIC"] == pytest.approx(1000.0)


def test_two_visitors_on_one_company_do_not_share_an_evaluator(panel):
    """An evaluator keeps a stack while it walks a formula. Shared
    across two threads, one visitor gets "circular definition" for a
    formula that is not circular."""
    one, two = SessionPanel(panel), SessionPanel(panel)
    assert one.scope_for("GROW") is not two.scope_for("GROW")
    assert one.scope_for("GROW") is not panel.views["GROW"].scope
    assert one.scope_for("GROW") is one.scope_for("GROW")
    assert one.scope_for("GROW").value("gross_margin", "fy", 0) == pytest.approx(0.40)


# --------------------------------------------------------- market value

def _priced(facts, price=10.0, reference=None):
    store = store_with({"CO": {"facts": facts, "price": price}})
    if reference is not None:
        store.set_reference_cap("CO", reference, "2026-02-27", "test")
    return build_panel(store, LIBRARY, as_of="2026-03-01")


def test_a_share_count_tagged_in_millions_is_caught_by_the_filed_eps():
    """McDonald's tags its weighted average as 711.0 beside a cover
    count of 705,784,744. Price times 711 was a market value of
    $216,000. Net income over EPS is a share count that cannot be in
    the wrong units."""
    from asset_screener.store import FactRow

    facts = [f for f in growing_company(0.0, shares=100.0)
             if f.metric not in ("shares_diluted",)]
    for year in range(2019, 2026):
        facts.append(FactRow(
            "shares_diluted", "WeightedAverageNumberOfDilutedSharesOutstanding",
            f"{year}-01-01", f"{year}-12-31", 0.0001, f"{year + 1}-02-14", f"m{year}",
        ))
    facts.append(FactRow("cover_shares", "EntityCommonStockSharesOutstanding",
                         "", "2026-01-31", 99.0, "2026-02-14", "cov"))
    panel = _priced(facts)
    assert panel.values["market_cap"]["CO"] == pytest.approx(990.0)


def test_a_recent_stock_split_does_not_send_the_share_count_back_in_time():
    """The second version made net income over EPS the judge of every
    other count. After a split, trailing EPS mixes figures from before
    and after it, the implied count is the PRE-split one, and Arista's
    market value came out 74% short. The cover count agrees with the
    latest weighted average and that is enough."""
    from asset_screener.store import FactRow

    facts = [f for f in growing_company(0.0, shares=100.0)
             if f.metric not in ("eps_diluted",)]
    for year in range(2019, 2026):
        # EPS as filed before a four-for-one split: four times too high,
        # so net income over EPS implies a quarter of the shares.
        facts.append(FactRow("eps_diluted", "EarningsPerShareDiluted",
                             f"{year}-01-01", f"{year}-12-31", 6.08,
                             f"{year + 1}-02-14", f"e{year}"))
    facts.append(FactRow("cover_shares", "EntityCommonStockSharesOutstanding",
                         "", "2026-01-31", 101.0, "2026-02-14", "cov"))
    panel = _priced(facts)
    assert panel.values["market_cap"]["CO"] == pytest.approx(1010.0)


def test_with_no_usable_tag_the_count_implied_by_eps_is_used():
    facts = [f for f in growing_company(0.0, shares=100.0) if f.metric != "shares_diluted"]
    panel = _priced(facts)
    assert panel.values["market_cap"]["CO"] == pytest.approx(1000.0)


def test_the_screens_own_market_value_stands_where_the_second_opinion_agrees():
    panel = _priced(growing_company(0.0), reference=1100.0)
    assert panel.values["market_cap"]["CO"] == pytest.approx(1000.0)


def test_a_market_value_that_leaves_out_half_the_company_is_not_used():
    """Visa, Berkshire, Blackstone: share classes the filed count does
    not cover. The screen's own figure was short by 20% to 90%, which
    makes every multiple wrong in the flattering direction."""
    panel = _priced(growing_company(0.0), reference=2400.0)
    assert panel.values["market_cap"]["CO"] == pytest.approx(2400.0)
    assert panel.values["pe"]["CO"] == pytest.approx(2400 / 152)


def test_a_market_value_short_by_a_fifth_is_a_missing_share_class_not_noise():
    """Fox: 80% of the provider's figure, and inside the band when the
    band was a third."""
    panel = _priced(growing_company(0.0), reference=1250.0)
    assert panel.values["market_cap"]["CO"] == pytest.approx(1250.0)


def test_a_company_with_no_filed_share_count_takes_the_second_opinion():
    facts = [f for f in growing_company(0.0)
             if f.metric not in ("shares_diluted", "eps_diluted")]
    assert _priced(facts).values["market_cap"]["CO"] is None
    assert _priced(facts, reference=750.0).values["market_cap"]["CO"] == 750.0


def test_short_interest_is_against_the_whole_companys_shares():
    store = store_with({"CO": {"facts": growing_company(0.0), "price": 10.0}})
    store.set_reference_cap("CO", 2400.0, "2026-02-27", "test")
    store.upsert_short_interest([("CO", "2026-02-13", 24.0, 12.0, 2.0)])
    panel = build_panel(store, LIBRARY, as_of="2026-03-01")
    # 240 shares implied by a 2400 market value at 10, not the 100 filed.
    assert panel.values["short_interest"]["CO"] == pytest.approx(0.10)


# ------------------------------------------------ found by the audit

def _without_debt(growth=0.0):
    return [f for f in growing_company(growth) if f.metric != "debt_long_incl_current"]


def _value(facts, criterion, price=10.0):
    panel = build_panel(store_with({"T": {"facts": facts, "price": price}}),
                        LIBRARY, as_of="2026-12-01")
    return panel.values[criterion]["T"]


def _quarter(metric, tag, value, end="2026-09-30"):
    from asset_screener.store import FactRow

    return FactRow(metric, tag, "", end, float(value), "2026-11-01", "q3", "10-Q")


def _ytd(metric, tag, year, value):
    from asset_screener.store import FactRow

    return FactRow(metric, tag, f"{year}-01-01", f"{year}-09-30", float(value),
                   f"{year}-11-01", f"q3-{year}", "10-Q")


def _nine_months():
    """Three quarters of 2026, the same size as 2025's, so trailing
    figures equal the year's and every expected value stays readable."""
    return [
        _ytd("revenue", "Revenues", 2025, 750), _ytd("revenue", "Revenues", 2026, 750),
        _quarter("total_equity", "StockholdersEquity", 1000),
        _quarter("total_assets", "Assets", 2000),
    ]


def test_debt_stated_only_at_the_year_end_is_not_read_as_none():
    """Caterpillar: $36bn in every 10-K, split by segment in every 10-Q."""
    assert _value(growing_company(0.0) + _nine_months(), "debt_to_equity") == pytest.approx(0.30)


def test_a_quarter_carrying_a_fragment_of_the_debt_gives_way_to_the_year_end():
    """T-Mobile: $6bn of short-term borrowings in the 10-Q, $86bn in the 10-K."""
    facts = growing_company(0.0) + _nine_months() + [
        _quarter("short_borrowings", "ShortTermBorrowings", 20),
    ]
    assert _value(facts, "debt_to_equity") == pytest.approx(0.30)


def test_a_quarter_that_states_the_debt_is_believed_over_the_year_end():
    facts = growing_company(0.0) + _nine_months() + [
        _quarter("debt_long_incl_current", "LongTermDebt", 200),
    ]
    assert _value(facts, "debt_to_equity") == pytest.approx(0.20)


def test_interest_paid_in_cash_means_the_debt_is_untagged_not_absent():
    """General Motors tags neither its debt nor its interest expense
    outside its segments, and pays $6.6bn a year in interest."""
    from tests.screener_factory import year_fact

    facts = [f for f in _without_debt() if f.metric != "interest_expense"]
    assert _value(list(facts), "debt_to_equity") == 0.0
    facts.append(year_fact("interest_paid", "InterestPaidNet", 2025, 66))
    assert _value(facts, "debt_to_equity") is None


def test_convertible_notes_split_between_current_and_long_term_are_added():
    from asset_screener.store import FactRow

    facts = [f for f in _without_debt() if f.metric != "interest_expense"]
    for tag, value in (("ConvertibleDebtCurrent", 150), ("ConvertibleDebtNoncurrent", 50)):
        facts.append(FactRow("debt_convertible", tag, "", "2025-12-31", float(value),
                             "2026-02-14", "k"))
    assert _value(facts, "debt_to_equity") == pytest.approx(0.20)


def test_dividends_declared_stand_in_where_the_cash_line_is_not_tagged():
    """Simon Property and Public Storage were reported as paying nothing."""
    from tests.screener_factory import year_fact

    facts = growing_company(0.0)
    assert _value(list(facts), "dividend_yield") == 0.0
    facts.append(year_fact("dividends_declared", "DividendsCommonStockCash", 2025, 40))
    # 100 shares at 10 is a market value of 1,000.
    assert _value(facts, "dividend_yield") == pytest.approx(0.04)


def test_a_per_share_dividend_is_the_last_resort():
    from tests.screener_factory import year_fact

    facts = growing_company(0.0) + [
        year_fact("dps", "CommonStockDividendsPerShareDeclared", 2025, 0.30),
    ]
    assert _value(facts, "dividend_yield") == pytest.approx(0.03)


def test_gross_margin_is_not_reported_for_a_utility():
    panel = build_panel(store_with({
        "UTIL": {"facts": growing_company(0.0), "price": 10.0, "sector": "Utilities"},
        "TECH": {"facts": growing_company(0.0), "price": 10.0, "sector": "Technology"},
    }), LIBRARY, as_of="2026-03-01")
    assert panel.values["gross_margin"]["TECH"] == pytest.approx(0.40)
    assert panel.values["gross_margin"]["UTIL"] is None
    assert "UTIL" in panel.not_applicable["gross_margin"]
    assert panel.values["operating_margin"]["UTIL"] == pytest.approx(0.20)


# ------------------------------------------------- figures that mean nothing

def _with(facts, replaced: dict):
    """The company, with some line items restated year by year.
    `replaced`: metric -> (tag, {year: value}); a balance if the metric
    is one in the factory, a year's flow otherwise."""
    from tests.screener_factory import balance, year_fact

    stocks = {"total_equity", "total_assets", "cash"}
    kept = [f for f in facts if f.metric not in replaced]
    for metric, (tag, by_year) in replaced.items():
        make = balance if metric in stocks else year_fact
        kept += [make(metric, tag, year, value) for year, value in by_year.items()]
    return kept


def test_a_return_on_equity_that_has_just_turned_positive_is_not_reported():
    """HP's equity went from -$346m to $527m. The average of the two
    was $90m and the return on it 2,680%."""
    years = range(2019, 2026)
    facts = _with(growing_company(0.0), {
        "total_equity": ("StockholdersEquity",
                         {y: (527 if y == 2025 else -346) for y in years}),
    })
    assert _value(facts, "roe", ) is None


def test_a_return_on_a_sliver_of_equity_is_not_reported_either():
    facts = _with(growing_company(0.0), {
        "total_equity": ("StockholdersEquity", {y: 40 for y in range(2019, 2026)}),
    })
    # 40 of equity under 2,000 of assets: two percent.
    assert _value(facts, "roe") is None
    assert _value(growing_company(0.0), "roe") == pytest.approx(0.152)


def test_an_acquisition_that_brought_cash_in_deployed_none():
    """Capital One bought Discover for shares and the cash that came
    with it made the line -$16.5bn: an acquisition share of -69%. A
    share of the cash deployed is never below zero."""
    tag = "PaymentsToAcquireBusinessesNetOfCashAcquired"
    quiet = _with(growing_company(0.0), {
        "acquisitions": (tag, {y: 0 for y in range(2019, 2026)}),
    })
    bought_for_shares = _with(growing_company(0.0), {
        "acquisitions": (tag, {y: (-500 if y == 2025 else 0) for y in range(2019, 2026)}),
    })
    assert _value(quiet, "acquisition_share") == 0
    assert _value(bought_for_shares, "acquisition_share") == 0
    paid = _with(growing_company(0.0), {
        "acquisitions": (tag, {y: (300 if y == 2025 else 0) for y in range(2019, 2026)}),
    })
    # 300 of acquisitions beside five years of 60 of capex.
    assert _value(paid, "acquisition_share") == pytest.approx(0.5)


def test_days_of_inventory_and_payables_are_not_reported_for_a_utility():
    """What a utility tags as cost of revenue is its fuel. CenterPoint's
    fell to $2m after it sold its gas business, and its payables were
    220,460 days of it."""
    panel = build_panel(store_with({
        "UTIL": {"facts": growing_company(0.0), "price": 10.0, "sector": "Utilities"},
        "OIL": {"facts": growing_company(0.0), "price": 10.0, "sector": "Energy"},
        "TECH": {"facts": growing_company(0.0), "price": 10.0, "sector": "Technology"},
    }), LIBRARY, as_of="2026-03-01")
    for criterion in ("dio", "dio_change", "inventory_vs_cogs", "dpo_change",
                      "cash_conversion_cycle", "ccc_change"):
        assert panel.values[criterion]["TECH"] is not None, criterion
        assert "UTIL" in panel.not_applicable[criterion], criterion
        assert "OIL" in panel.not_applicable[criterion], criterion
    assert panel.values["dso"]["UTIL"] is not None


def test_an_amended_8k_is_the_same_event_as_the_report_it_amends():
    """Apple's 8-K/A of September 2026 repeats item 5.02 of the April
    report it amends. One officer change, counted twice."""
    today = date(2026, 12, 1)
    counts = _event_counts([
        FilingRow("a1", "8-K", "2026-04-20", period="2026-04-17", items="5.02"),
        FilingRow("a2", "8-K/A", "2026-09-01", period="2026-04-17", items="5.02"),
        FilingRow("a3", "8-K", "2026-10-05", period="2026-10-01", items="5.02,9.01"),
    ], "2015-01-01", today)
    assert counts["officer_changes_1y"] == 2


def test_five_year_share_growth_reads_through_a_split():
    """The suspect that started it: a five-for-one split in the last
    year, a count that is flat, and a "change" of 38% a year."""
    from tests.screener_factory import year_fact

    tag = "WeightedAverageNumberOfDilutedSharesOutstanding"
    facts = [f for f in growing_company(0.0)
             if f.metric not in ("shares_diluted", "eps_diluted")]
    for year in range(2019, 2025):
        facts += [year_fact("shares_diluted", tag, year, 100),
                  year_fact("eps_diluted", "EarningsPerShareDiluted", year, 1.52)]
    after = {"filed": "2026-02-14", "accn": "k2025"}
    for year in (2023, 2024, 2025):
        facts += [year_fact("shares_diluted", tag, year, 500, **after),
                  year_fact("eps_diluted", "EarningsPerShareDiluted", year, 0.304, **after)]
    panel = build_panel(store_with({"T": {"facts": facts, "price": 10.0}}),
                        LIBRARY, as_of="2026-03-01")
    assert panel.values["share_count_cagr_5y"]["T"] == pytest.approx(0.0)
    assert panel.values["eps_cagr_5y"]["T"] == pytest.approx(0.0)
    assert panel.values["book_value_growth_5y"]["T"] == pytest.approx(0.0)
