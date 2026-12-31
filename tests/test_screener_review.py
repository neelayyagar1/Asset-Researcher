"""What a panel of the people this is for found wrong, pinned.

Six readers went through the screen as the people it is built for: a
fundamental manager, a systematic one, a quantamental one, an analyst,
a trader and a quant researcher. Each test below is one thing they
found, and holds the correction in place: a figure that was wrong, a
claim that said more than its evidence, or a thing the screen could not
do that a professional does every day.
"""

from __future__ import annotations

import json
import math
import subprocess
from datetime import date, timedelta

import pytest

from asset_screener import flags, history
from asset_screener.engine import _next_report, build_panel
from asset_screener.formula import Scope, parse
from asset_screener.library import load_library
from asset_screener.library import SCALARS
from asset_screener.portfolio import parse_holdings, read_portfolio
from asset_screener.scoring import Pick, Recipe, RecipeError, score
from asset_screener.sectors import FINANCIAL_MODELS, statement_model_for
from asset_screener.store import FilingRow
from asset_screener.ui import workspace
from tests.screener_factory import balance, growing_company, store_with, year_fact, year_of_facts
from tests.test_screener_history import daily, store_with_prices
from tests.test_screener_workspace import NODE, made_up_panel

LIBRARY = load_library()
BY_ID = LIBRARY.by_id()


def evaluate(formula_id: str, data: dict, scalars: dict | None = None):
    """One library criterion over hand-written figures."""
    scope = Scope(
        lambda name, mode, offset: data.get(name, {}).get((mode, offset)),
        set(BY_ID) | {n for n in data} | set(_concepts()),
        # Every scalar is known and blank unless given, as in the panel.
        {**{name: None for name in SCALARS}, **(scalars or {})}, LIBRARY.derived,
    )
    return scope.evaluate(BY_ID[formula_id].tree)


def _concepts():
    from asset_screener.concepts import load_concepts

    return load_concepts()


def flat(value, years: int = 8):
    """The same figure now, a year ago and in every fiscal year."""
    out = {("now", 0): value, ("now", 1): value, ("year", 0): value}
    out.update({("fy", k): value for k in range(years)})
    return out


# ------------------------------------------------------------ the figures

def test_a_business_bought_is_not_a_manipulated_one():
    """Lowe's receivables went from $94m to $1.09bn on $84bn of sales.
    The receivables index read 11 and the Beneish score 7.25, the
    highest in the universe, on a company that had bought another."""
    assert "prev(receivables / pos(revenue)) > 0.01" in " ".join(
        str(v) for v in [parse_text("m_dsri")])
    panel = build_panel(store_with({"DEAL": {"facts": _acquirer(), "price": 50.0}}),
                        LIBRARY, as_of="2026-03-01")
    assert panel.values["beneish_m"]["DEAL"] is None
    steady = build_panel(store_with({"SAME": {"facts": growing_company(0.05), "price": 50.0}}),
                         LIBRARY, as_of="2026-03-01")
    assert steady.values["beneish_m"]["SAME"] is not None


def parse_text(name: str) -> str:
    import yaml
    from pathlib import Path

    raw = yaml.safe_load((Path(flags.__file__).parent / "config" / "criteria.yaml").read_text())
    return " ".join(str(raw["derived"][name]).split())


def _acquirer():
    rows = growing_company(0.05)
    out = []
    for row in rows:
        if row.metric == "receivables":
            year = int(row.end[:4])
            row = balance("receivables", "AccountsReceivableNetCurrent", year,
                          1000 * 0.013 if year == 2025 else 1000 * 0.001)
        out.append(row)
    return out


def test_depreciation_filed_in_two_halves_still_makes_an_ebitda():
    """Microsoft, Alphabet and 73 others file depreciation and the
    amortisation of intangibles apart, and had no EBITDA at all."""
    rows = [r for r in growing_company(0.05) if r.metric != "depreciation_amortization"]
    for year in range(2019, 2026):
        rows.append(year_fact("depreciation", "Depreciation", year, 30.0))
        rows.append(year_fact("amortization_intangibles", "AmortizationOfIntangibleAssets", year, 20.0))
    panel = build_panel(store_with({"SPLT": {"facts": rows, "price": 50.0}}), LIBRARY, as_of="2026-03-01")
    whole = build_panel(store_with({"SPLT": {"facts": growing_company(0.05), "price": 50.0}}),
                        LIBRARY, as_of="2026-03-01")
    assert panel.values["ev_ebitda"]["SPLT"] == pytest.approx(whole.values["ev_ebitda"]["SPLT"])
    assert panel.values["net_debt_to_ebitda"]["SPLT"] is not None


def test_long_term_securities_are_cash_for_debt_and_not_for_capital():
    """Apple keeps most of its cash in long-term securities and read as
    a net borrower. They come off the debt - but not out of invested
    capital, which would leave it almost none and a return of 217%."""
    rows = growing_company(0.05)
    plain = build_panel(store_with({"CASH": {"facts": rows, "price": 50.0}}), LIBRARY, as_of="2026-03-01")
    rich = rows + [balance("long_term_securities", "MarketableSecuritiesNoncurrent", y, 400.0)
                   for y in range(2019, 2026)]
    held = build_panel(store_with({"CASH": {"facts": rich, "price": 50.0}}), LIBRARY, as_of="2026-03-01")
    assert plain.values["net_cash_to_market_cap"]["CASH"] < 0 < held.values["net_cash_to_market_cap"]["CASH"]
    assert held.values["roic"]["CASH"] == pytest.approx(plain.values["roic"]["CASH"])


def test_a_price_over_almost_no_equity_is_not_a_valuation():
    """Buybacks took Mettler-Toledo's equity to a sliver: price to book
    428x, debt to equity 26x, and both among its five weakest points."""
    data = {"total_equity": flat(40.0), "total_assets": flat(1000.0), "total_debt": flat(500.0),
            "debt_long_incl_current": flat(500.0), "interest_expense": flat(20.0)}
    scalars = {"price": 100.0, "reference_market_cap": 17000.0}
    assert evaluate("price_to_book", data, scalars) is None
    assert evaluate("debt_to_equity", data, scalars) is None
    data["total_equity"] = flat(400.0)
    assert evaluate("price_to_book", data, scalars) == pytest.approx(17000.0 / 400.0)


def test_growth_delivered_is_between_two_averages_not_two_years():
    """One year's free cash flow is set by working capital and capex. A
    rate between two single years read O'Reilly as shrinking 7.6% a year
    and another company as growing 142%."""
    series = [100, 95, 105, 60, 70, 65, 62]            # fiscal years, newest first
    data = {"operating_cash_flow": {("fy", k): float(v) for k, v in enumerate(series)},
            "capex": {("fy", k): 0.0 for k in range(7)},
            "revenue": {("fy", k): 1000.0 for k in range(7)}}
    scope = Scope(lambda n, m, o: data.get(n, {}).get((m, o)), set(_concepts()), {}, LIBRARY.derived)
    got = scope.value("fcf_growth_smooth")
    now, then = (100 + 95 + 105) / 3, (70 + 65 + 62) / 3
    assert got == pytest.approx((now / then) ** 0.25 - 1)
    # from next to nothing there is no rate to state
    data["operating_cash_flow"].update({("fy", 4): 5.0, ("fy", 5): 4.0, ("fy", 6): 6.0})
    scope = Scope(lambda n, m, o: data.get(n, {}).get((m, o)), set(_concepts()), {}, LIBRARY.derived)
    assert scope.value("fcf_growth_smooth") is None


def test_a_missing_receivable_is_not_a_receivable_of_nothing():
    """Duke stopped tagging its receivables, and its quick ratio read
    0.02x: second lowest of 394, on a figure that was not there."""
    data = {"cash": flat(50.0), "current_liabilities": flat(500.0)}
    assert evaluate("quick_ratio", data) is None
    data["receivables"] = flat(200.0)
    assert evaluate("quick_ratio", data) == pytest.approx(0.5)


def test_a_test_that_cannot_be_made_is_not_a_test_failed():
    """Piotroski's nine points used to count an unknown comparison as a
    point lost, against the screen's own rule about missing figures."""
    full = build_panel(store_with({"FULL": {"facts": growing_company(0.10), "price": 50.0}}),
                       LIBRARY, as_of="2026-03-01")
    assert full.values["piotroski_f"]["FULL"] is not None
    one = build_panel(store_with({"ONE": {"facts": year_of_facts(2025), "price": 50.0}}),
                      LIBRARY, as_of="2026-03-01")
    assert one.values["piotroski_f"]["ONE"] is None, "one year on file: too few tests can be made"
    # one test unknown: the other eight are scored, out of nine
    rows = [r for r in growing_company(0.10) if r.metric != "cogs"]
    gappy = build_panel(store_with({"GAP": {"facts": rows, "price": 50.0}}), LIBRARY, as_of="2026-03-01")
    scope = gappy.views["GAP"].scope
    assert scope.value("f_8") is None and scope.value("f_known") == 8
    assert gappy.values["piotroski_f"]["GAP"] == pytest.approx(scope.value("f_passed") / 8 * 9)


def test_a_lessee_owes_its_rent():
    """Leases were in invested capital and nowhere in leverage, so TJX
    read as holding net cash."""
    rows = growing_company(0.05)
    for year in range(2019, 2026):
        rows.append(balance("operating_lease_liability", "OperatingLeaseLiability", year, 600.0))
        rows.append(year_fact("operating_lease_cost", "OperatingLeaseCost", year, 100.0))
    panel = build_panel(store_with({"SHOP": {"facts": rows, "price": 50.0}}), LIBRARY, as_of="2026-03-01")
    plain, adjusted = panel.values["net_debt_to_ebitda"]["SHOP"], panel.values["lease_adjusted_leverage"]["SHOP"]
    assert adjusted > plain
    assert adjusted == pytest.approx((300 - 100 + 600) / (200 + 50 + 100))


def test_formulas_that_depart_from_the_paper_say_so():
    assert "cash-flow form" in BY_ID["accruals"].description
    assert "1999" in BY_ID["beneish_m"].description and "Accruals here" in BY_ID["beneish_m"].description
    presets = (flags.__file__.rsplit("/", 1)[0] + "/config/presets.yaml")
    assert "this uses ROIC" in open(presets, encoding="utf-8").read()


# ------------------------------------------------------- kinds of company

@pytest.mark.parametrize("sic, ticker, wanted", [
    ("6021", "JPM", "bank"), ("6022", "MTB", "bank"), ("6199", "AXP", "bank"),
    ("6331", "PGR", "insurer"), ("6311", "MET", "insurer"), ("6324", "UNH", "insurer"),
    ("6211", "BLK", "standard"), ("6282", "TROW", "standard"), ("6200", "CME", "standard"),
    ("6411", "AON", "standard"), ("6211", "GS", "financial"), ("6282", "KKR", "financial"),
])
def test_a_financial_company_is_a_bank_an_insurer_or_an_ordinary_business(sic, ticker, wanted):
    """BlackRock, CME and Aon have revenue, operating profit and ordinary
    debt, and were blank on most of the screen for being "financial"."""
    assert statement_model_for(sic, ticker, "financial") == wanted


def test_other_kinds_are_left_as_the_researcher_has_them():
    assert statement_model_for("6798", "O", "reit") == "reit"
    assert statement_model_for("7372", "MSFT", "standard") == "standard"


def test_an_exclusion_for_financials_covers_banks_and_insurers():
    margin, rotce = BY_ID["operating_margin"], BY_ID["rotce"]
    for model in FINANCIAL_MODELS:
        assert not margin.applies_to(model)
    assert margin.applies_to("standard")
    assert rotce.applies_to("bank") and not rotce.applies_to("standard")
    assert BY_ID["price_to_ffo"].applies_to("reit") and not BY_ID["price_to_ffo"].applies_to("bank")
    assert BY_ID["efficiency_ratio"].only_for == ("bank",)


def test_a_bank_and_a_landlord_have_measures_of_their_own():
    bank = {"noninterest_expense": flat(55.0), "net_interest_income": flat(60.0),
            "noninterest_income": flat(40.0), "credit_provision": flat(9.0),
            "loans": flat(700.0), "deposits": flat(1000.0)}
    assert evaluate("efficiency_ratio", bank) == pytest.approx(0.55)
    assert evaluate("fee_income_share", bank) == pytest.approx(0.40)
    assert evaluate("provision_burden", bank) == pytest.approx(9 / 45)
    assert evaluate("loans_to_deposits", bank) == pytest.approx(0.70)
    reit = {"net_income": flat(100.0), "depreciation_amortization": flat(150.0),
            "property_sale_gains": flat(30.0), "dividends_paid": flat(165.0)}
    assert evaluate("ffo_payout", reit) == pytest.approx(165 / 220)
    assert evaluate("price_to_ffo", reit, {"price": 10.0, "reference_market_cap": 3300.0}) == pytest.approx(15.0)


def test_profit_that_did_not_come_from_operations_is_measured():
    """Simon Property's 73% net margin and Boeing's 36% return on
    capital both stood on a year that was not a usual one."""
    usual = {"net_income": flat(70.0), "operating_income": flat(100.0),
             "pretax_income": flat(95.0), "income_tax": flat(20.0)}
    assert evaluate("profit_above_operations", usual) < 1
    gain = dict(usual, net_income=flat(160.0))
    assert evaluate("profit_above_operations", gain) > 1.5
    jump = {"operating_income": {("now", 0): 300.0, ("fy", 0): 110.0, ("fy", 1): 100.0, ("fy", 2): 90.0}}
    assert evaluate("operating_profit_vs_history", jump) == pytest.approx(3.0)


# --------------------------------------------------------- the year-ago test

# Days the exchange is shut, near enough: without them 252 weekdays are
# a fortnight short of a year and the fixture is not a market.
_SHUT = {(1, 1), (1, 20), (2, 17), (4, 18), (5, 26), (6, 19), (7, 4), (9, 1), (11, 27), (12, 25)}


def sessions(first: str, count: int, start: float = 20.0, step: float = 0.0):
    """One close for each of `count` trading days from `first`."""
    day, bars, close = date.fromisoformat(first), [], start
    while len(bars) < count:
        if day.weekday() < 5 and (day.month, day.day) not in _SHUT:
            bars.append((day.isoformat(), close, 1000.0))
            close += step
        day += timedelta(days=1)
    return bars


def test_the_screen_is_rebuilt_on_the_first_day_momentum_can_be_measured():
    """The provider keeps two years of prices to the day. A year before
    the last close there were four sessions too few behind it for a
    twelve-month return, and momentum had no reading a year ago for any
    of the 500. The test now starts a few days later, on the first day
    that has one, and says which day."""
    bars = sessions("2024-12-23", 501)
    store = store_with_prices({"MOVE": {"facts": growing_company(0.1), "price": 30.0, "bars": bars}})
    last = date.fromisoformat(bars[-1][0])
    plain = (last - timedelta(days=365)).isoformat()
    start, end = history.window(store, ["MOVE"])
    assert end == bars[-1][0]
    assert start == bars[history.SESSIONS_FOR_A_YEAR][0] > plain
    assert (date.fromisoformat(start) - date.fromisoformat(plain)).days <= history.MAX_LATE_DAYS
    then = build_panel(store, LIBRARY, as_of=start, historical=True)
    assert then.values["return_12m"]["MOVE"] is not None
    assert build_panel(store, LIBRARY, as_of=plain, historical=True).values["return_12m"]["MOVE"] is None


def test_a_history_far_too_short_for_momentum_keeps_the_plain_year():
    store = store_with_prices({"FLAT": {
        "facts": growing_company(0.02), "price": 40.0, "bars": daily("2025-01-01", "2026-02-27", 40.0)}})
    assert history.window(store, ["FLAT"]) == ("2025-02-27", "2026-02-27")


def test_the_test_is_run_again_on_each_quarter():
    """One year is one draw. Four quarters that do not overlap are four."""
    store = store_with_prices({
        "RISE": {"facts": growing_company(0.10), "price": 30.0, "bars": daily("2024-06-01", "2026-02-27", 20.0, 0.1)},
        "FLAT": {"facts": growing_company(0.02), "price": 40.0, "bars": daily("2024-06-01", "2026-02-27", 40.0)},
    })
    panel = build_panel(store, LIBRARY)
    slices = history.quarters(store, LIBRARY, panel)
    assert len(slices) == 4
    for earlier, later in zip(slices, slices[1:]):
        assert earlier["end"] == later["as_of"], "the quarters meet and do not overlap"
    assert slices[-1]["end"] == "2026-02-27"
    for piece in slices:
        days = (date.fromisoformat(piece["end"]) - date.fromisoformat(piece["as_of"])).days
        assert days == history.QUARTER_DAYS
        assert piece["returns"]["FLAT"] == pytest.approx(0.0)
        assert piece["returns"]["RISE"] > 0
        assert piece["values"]["market_cap"]["RISE"] > 0
    bare = store_with({"NONE": {"facts": growing_company(0.10), "price": 30.0}})
    assert history.quarters(bare, LIBRARY, build_panel(bare, LIBRARY)) == []


def test_the_years_return_includes_the_dividend_it_paid():
    """Price alone marked a dividend payer down for every dollar it paid out."""
    payer = growing_company(0.02)
    payer += [year_fact("dps", "CommonStockDividendsPerShareDeclared", y, 1.2) for y in range(2019, 2026)]
    store = store_with_prices({
        "PAYS": {"facts": payer, "price": 40.0, "bars": daily("2025-01-01", "2026-02-27", 40.0)},
        "KEEP": {"facts": growing_company(0.02), "price": 40.0, "bars": daily("2025-01-01", "2026-02-27", 40.0)},
    })
    then = history.year_ago(store, LIBRARY, build_panel(store, LIBRARY))
    assert then["returns"]["KEEP"] == pytest.approx(0.0)
    assert then["returns"]["PAYS"] == pytest.approx(1.2 / 40.0)
    assert then["dividends"] == {"PAYS": pytest.approx(0.03)}
    # a "dividend" bigger than a seventh of the price is a figure on another footing
    assert history._dividend_yield(build_panel(store, LIBRARY), "PAYS", 2.0) is None


def test_a_year_of_price_is_drawn_from_weekly_closes():
    store = store_with_prices({"RISE": {
        "facts": growing_company(0.10), "price": 30.0, "bars": daily("2025-01-01", "2026-02-27", 20.0, 0.1)}})
    closes = history.weekly_closes(store, ["RISE", "NONE"])
    assert set(closes) == {"RISE"} and len(closes["RISE"]) == 52
    assert closes["RISE"] == sorted(closes["RISE"]) and closes["RISE"][-1] == pytest.approx(62.2, abs=0.05)


# ------------------------------------------------------------ what is next

def _results(filed: str) -> FilingRow:
    return FilingRow(f"a-{filed}", "8-K", filed, items="2.02,9.01")


def test_the_next_results_are_last_years_date_moved_on_a_year():
    today = date(2026, 3, 1)
    filings = [_results("2025-01-28"), _results("2025-04-29"), _results("2025-07-29"),
               _results("2025-10-28"), _results("2026-01-27"),
               FilingRow("x", "8-K", "2025-03-10", items="5.02")]
    expected = date(2025, 4, 29) + timedelta(weeks=52)
    assert _next_report(filings, today) == (expected - today).days
    assert _next_report([], today) is None
    # nothing announced for a year and a half: not a company with a next date
    assert _next_report([_results("2024-06-01")], today) is None


# -------------------------------------------------------------- the screen

def test_a_screen_carries_its_side_what_it_does_about_gaps_and_its_columns():
    recipe = Recipe(picks=[Pick("roic", 10.0)], side="short", missing="worst",
                    columns=["market_cap", "price_chart"])
    back = Recipe.from_dict(json.loads(json.dumps(recipe.to_dict())))
    assert (back.side, back.missing, back.columns) == ("short", "worst", ["market_cap", "price_chart"])
    plain = Recipe.from_dict({"picks": [{"criterion": "roic"}]})
    assert (plain.side, plain.missing, plain.columns) == ("long", "skip", [])
    for bad in ({"side": "sideways"}, {"missing": "imputed"}):
        with pytest.raises(RecipeError):
            Recipe.from_dict({"picks": [], **bad})


def test_a_missing_figure_can_be_read_as_the_middle_or_the_worst():
    """190 of 347 names on the flagship screen were scored with a
    criterion absent and its weight spread over the rest - in effect
    their own average. A loss-maker has no P/E and passed a value screen
    untouched."""
    panel = made_up_panel()
    ids = list(panel.criteria)[:6]
    picks = [Pick(c, 10.0) for c in ids]
    skip = score(panel, Recipe(picks=picks, min_coverage=0.2)).by_ticker()
    middle = score(panel, Recipe(picks=picks, min_coverage=0.2, missing="middle")).by_ticker()
    worst = score(panel, Recipe(picks=picks, min_coverage=0.2, missing="worst")).by_ticker()
    assert set(skip) == set(middle) == set(worst), "it changes scores, never who is ranked"
    gappy = [t for t, row in skip.items()
             if any(row.parts[c] is None and t not in panel.not_applicable.get(c, set()) for c in ids)]
    whole = [t for t in skip if t not in gappy]
    assert gappy and whole
    for ticker in whole:
        assert skip[ticker].score == pytest.approx(middle[ticker].score) == pytest.approx(worst[ticker].score)
    for ticker in gappy:
        assert worst[ticker].score < skip[ticker].score
        assert worst[ticker].score < middle[ticker].score
        assert skip[ticker].coverage == middle[ticker].coverage, "coverage counts what was filed"


# ------------------------------------------------------------------- flags

@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_the_tests_against_a_company_are_the_same_in_both_languages(tmp_path):
    runner = tmp_path / "tests.js"
    runner.write_text(
        "const A = require(process.argv[2] + '/analysis.js');"
        "process.stdout.write(JSON.stringify({tests: A.TESTS, line: A.BENEISH}));"
    )
    done = subprocess.run([NODE, str(runner), str(workspace.FOLDER)], capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr
    theirs = json.loads(done.stdout)
    assert theirs["tests"] == list(flags.TESTS)
    assert theirs["line"] == flags.BENEISH_LINE


def panel_with_flags():
    panel = made_up_panel()
    tickers = [c.ticker for c in panel.companies]
    for position, test in enumerate(flags.TESTS):
        values = {t: (k + position * 7) % 100 / 100 - 0.5 for k, t in enumerate(tickers)}
        values[tickers[3]] = None
        panel.values[test["id"]] = values
        panel.not_applicable[test["id"]] = set()
        panel.criteria[test["id"]] = BY_ID[test["id"]]
    return panel, tickers


def test_what_stands_against_a_company_is_read_off_the_panel():
    panel, tickers = panel_with_flags()
    reader = flags.Flagger(panel)
    assert reader.tests == len(flags.TESTS)
    found, could = reader.read(tickers[3])
    assert (found, could) == ([], 0), "no figure is not a clean reading: nothing was read"
    seen = {}
    for ticker in tickers:
        found, could = reader.read(ticker)
        for flag in found:
            seen.setdefault(flag.id, []).append(flag)
            assert flag.said() and flag.kind in flags.KINDS
            assert flag.positioned == (flag.kind in flags.POSITIONED)
    for flag in seen["short_interest"]:
        assert flag.place >= 95
    for flag in seen["return_12m"]:
        assert flag.place <= 10
    for flag in seen["beneish_m"]:
        assert flag.value > flags.BENEISH_LINE
    for flag in seen["insider_net_buying"]:
        assert flag.place <= 5 and flag.value < 0


# --------------------------------------------------------------- portfolio

def test_a_long_short_book_is_read_on_both_sides():
    panel = made_up_panel()
    ids = [c for c in panel.criteria if panel.criteria[c].better in ("higher", "lower")][:4]
    recipe = Recipe(picks=[Pick(c, 10.0) for c in ids], min_coverage=0.2)
    ranked = score(panel, recipe).rows
    best, worst = [r.ticker for r in ranked[:4]], [r.ticker for r in ranked[-3:]]
    text = "\n".join(f"{t} 10" for t in best) + "\n" + "\n".join(f"{t} -5" for t in worst)
    holdings = parse_holdings(text, {c.ticker for c in panel.companies}, percentages=True)
    assert holdings.stated and sorted(holdings.short) == sorted(worst)
    assert holdings.gross == pytest.approx(0.55) and holdings.net == pytest.approx(0.25)
    reading = read_portfolio(panel, recipe, holdings)
    rows = reading.result.by_ticker()
    assert reading.score == pytest.approx(sum(rows[t].score for t in best) / 4)
    assert reading.short_score == pytest.approx(sum(rows[t].score for t in worst) / 3)
    assert reading.score > reading.short_score, "long the top of the screen, short the bottom"
    assert reading.scored == pytest.approx(1.0) and reading.short_scored == pytest.approx(1.0)
    assert set(reading.short_exposures) <= set(ids)
    assert not set(reading.weakest) & set(worst), "the weakest fifth is of the longs"
    long_only = read_portfolio(panel, recipe, parse_holdings("\n".join(best), {c.ticker for c in panel.companies}))
    assert long_only.short_score is None and long_only.score == pytest.approx(reading.score)


# ------------------------------------------------------------ the workspace

def source(name: str) -> str:
    return (workspace.FOLDER / name).read_text(encoding="utf-8")


def test_the_table_sorts_keeps_its_names_and_finds_a_company():
    script, sheet, page = source("workspace.js"), source("workspace.css"), source("index.html")
    # "why can a screener not sort?"
    assert 'data-sort="' in script and "function sortOn(" in script and "function display(" in script
    # scrolled right, the rows were anonymous numbers
    assert "#rank.slid td.rk, #rank.slid td.dl, #rank.slid td.st, #rank.slid td.nm { position: sticky;" in sheet
    assert "#rank th.rk, #rank th.dl, #rank th.st, #rank th.nm," in sheet
    assert 'id="find"' in page and 'id="cols"' in page and 'id="copy"' in page
    # the company panel lies over the table instead of pushing every column out
    assert "@media (min-width: 1500px) {\n  .main.open .scroll { margin-right: 400px;" in sheet
    assert ".main.open .acts, .main.open .key { display: none; }" not in sheet, \
        "Save and Export were hidden while a company was open"
    # a button holding the focus is not a text field
    assert 'if (e.target.closest("input, select, textarea")) return;' in script


def test_the_finding_under_the_summary_is_never_cut_short():
    """It ended "has made +6.8..." and lost the +10.9% the list made."""
    sheet = source("workspace.css")
    rule = sheet[sheet.index(".tease {"):]
    rule = rule[:rule.index("}")]
    assert "nowrap" not in rule and "ellipsis" not in rule


def test_a_change_of_method_is_reported_like_any_other_edit():
    """Z-score was set on the screen and gone on the next view: the
    three method controls redrew the ranking and never told the app."""
    script = source("workspace.js")
    for control in ('seg("#within"', 'seg("#combine"', 'seg("#method"', 'seg("#missing"', 'seg("#side"'):
        line = script[script.index(control):]
        assert "changed();" in line[:line.index("\n  seg(") if "\n  seg(" in line[1:] else 400], control


def test_a_criterion_with_no_direction_is_shown_and_not_counted():
    """Adding short interest replaced the whole ranking with "Not ranked
    yet" until a direction was chosen."""
    script = source("workspace.js")
    assert "weight: ranked ? 10 : 0" in script
    assert "weight: has ? Math.min(MAX_WEIGHT, +p.weight || 0) : 0" in script


def test_the_page_sends_what_the_new_columns_and_tests_need():
    panel = made_up_panel()
    then = {"as_of": "2025-03-01", "end": "2026-03-01", "values": {}, "returns": {}}
    out = workspace.payload(
        panel, periods=[then, then], charts={"T000": [1.0, 2.0, 3.0]},
        dates={"short": "30 Nov 2026", "prices": ""},
    )
    assert len(out["periods"]) == 2 and out["periods"][0]["as_of"] == "2025-03-01"
    assert out["spark"][0] == [1.0, 2.0, 3.0] and out["spark"][1] is None
    assert out["dates"] == {"short": "30 Nov 2026"}
    assert all("g" in c for c in out["companies"])


def test_a_readers_formula_on_cash_flow_is_not_for_banks():
    """`(fcf - sbc) / market_cap` covered 441 companies and put Capital
    One first, where the library's own free cash flow yield leaves banks
    out. A reader's formula follows the same rule."""
    from asset_screener.library import known_names, make_criterion

    known = known_names(LIBRARY.derived)
    mine = make_criterion({"id": "mine", "formula": "(fcf - nz(sbc)) / pos(market_cap)", "unit": "pct"},
                          known | {"mine"}, origin="formula")
    assert not mine.applies_to("bank") and not mine.applies_to("insurer")
    assert mine.applies_to("standard") and mine.applies_to("reit")
    plain = make_criterion({"id": "plain", "formula": "net_income / pos(total_assets)", "unit": "pct"},
                           known | {"plain"}, origin="formula")
    assert plain.applies_to("bank"), "nothing in it is foreign to a bank"


def test_the_shortlist_can_be_the_only_names_shown():
    script, page = source("workspace.js"), source("index.html")
    assert 'id="only"' in page
    assert "if (only) out = out.filter(function (r) { return !!list[r.t]; });" in script
    assert 'localStorage.setItem("screener.shortlist"' in script
