"""Annual and trailing-twelve-month views, from as-of facts.

The figures are small enough to check by hand. The trailing twelve
months is last year plus this year to date less last year to the same
date, and every test of it states the three numbers.
"""

from __future__ import annotations

import pytest

from asset_screener.concepts import load_concepts
from asset_screener.fundamentals import resolve
from tests.screener_factory import balance, fact, year_fact

C = load_concepts()


def test_fiscal_years_come_out_oldest_first_with_their_values():
    rows = [year_fact("revenue", "Revenues", y, v)
            for y, v in ((2023, 80), (2024, 90), (2025, 100))]
    f = resolve(rows, C, "1231")
    assert f.fiscal_year_ends == ["2023-12-31", "2024-12-31", "2025-12-31"]
    assert f.annual("revenue") == 100 and f.annual("revenue", 2) == 80
    assert f.annual("revenue", 3) is None


def test_a_tag_only_counts_in_a_period_it_has_a_value_for():
    """The researcher once chose a debt tag ADP stopped filing in 2011.
    Here the abandoned tag ranks FIRST and still cannot win a later
    year, because it carries no value there."""
    rows = [
        year_fact("cogs", "CostOfRevenue", 2020, 60),
        year_fact("cogs", "CostOfGoodsAndServicesSold", 2024, 70),
        year_fact("cogs", "CostOfGoodsAndServicesSold", 2025, 75),
        year_fact("revenue", "Revenues", 2020, 100),
        year_fact("revenue", "Revenues", 2024, 110),
        year_fact("revenue", "Revenues", 2025, 120),
    ]
    f = resolve(rows, C, "1231")
    assert f.annual("cogs") == 75
    assert f.annual("cogs", 2) == 60


def test_revenue_takes_the_total_when_a_component_is_also_tagged():
    """Contract revenue is a component of total revenue for a lessor or
    a bank. First-match took the component and understated the top
    line."""
    rows = [
        year_fact("revenue", "Revenues", 2025, 1000),
        year_fact("revenue", "RevenueFromContractWithCustomerExcludingAssessedTax", 2025, 640),
    ]
    assert resolve(rows, C, "1231").annual("revenue") == 1000


def test_trailing_twelve_months_is_year_plus_this_ytd_less_last_ytd():
    rows = [
        year_fact("revenue", "Revenues", 2024, 900),
        year_fact("revenue", "Revenues", 2025, 1000),
        fact("revenue", "Revenues", "2025-06-30", 450, start="2025-01-01", form="10-Q"),
        fact("revenue", "Revenues", "2026-06-30", 560, start="2026-01-01", form="10-Q"),
    ]
    f = resolve(rows, C, "1231")
    assert f.latest_period == "2026-06-30"
    assert f.current("revenue") == 1000 + 560 - 450
    assert f.basis["revenue"] == "TTM"


def test_the_three_month_column_is_not_mistaken_for_year_to_date():
    """A second-quarter 10-Q carries a three-month figure and a
    six-month one ending the same day. Only the one that starts where
    the fiscal year does is year to date."""
    rows = [
        year_fact("revenue", "Revenues", 2024, 900),
        year_fact("revenue", "Revenues", 2025, 1000),
        fact("revenue", "Revenues", "2025-06-30", 230, start="2025-04-01", form="10-Q"),
        fact("revenue", "Revenues", "2025-06-30", 450, start="2025-01-01", form="10-Q"),
        fact("revenue", "Revenues", "2026-06-30", 300, start="2026-04-01", form="10-Q"),
        fact("revenue", "Revenues", "2026-06-30", 560, start="2026-01-01", form="10-Q"),
    ]
    assert resolve(rows, C, "1231").current("revenue") == 1110


def test_a_52_week_year_still_finds_last_years_period():
    """Period ends drift by a few days each year on a 52/53-week
    calendar. Subtracting 365 days and demanding an exact match finds
    nothing."""
    rows = [
        fact("revenue", "Revenues", "2024-09-28", 900, start="2023-10-01"),
        fact("revenue", "Revenues", "2025-09-27", 1000, start="2024-09-29"),
        fact("revenue", "Revenues", "2024-12-28", 260, start="2024-09-29", form="10-Q"),
        fact("revenue", "Revenues", "2025-12-27", 300, start="2025-09-28", form="10-Q"),
    ]
    f = resolve(rows, C, "0927")
    assert f.fiscal_year_ends == ["2024-09-28", "2025-09-27"]
    assert f.current("revenue") == 1000 + 300 - 260


def test_a_missing_piece_falls_back_to_the_last_year_and_says_so():
    """No prior-year comparative, so no honest trailing figure. The last
    fiscal year is used and labelled - a stale number called stale."""
    rows = [
        year_fact("revenue", "Revenues", 2024, 900),
        year_fact("revenue", "Revenues", 2025, 1000),
        fact("revenue", "Revenues", "2026-06-30", 560, start="2026-01-01", form="10-Q"),
    ]
    f = resolve(rows, C, "1231")
    assert f.current("revenue") == 1000
    assert f.basis["revenue"] == "FY"


def test_right_after_a_year_end_the_current_figure_is_the_year():
    rows = [year_fact("revenue", "Revenues", y, v) for y, v in ((2024, 900), (2025, 1000))]
    f = resolve(rows, C, "1231")
    assert f.current("revenue") == 1000 and f.basis["revenue"] == "FY"


def test_a_year_ago_view_is_built_the_same_way():
    rows = [
        year_fact("revenue", "Revenues", 2023, 800),
        year_fact("revenue", "Revenues", 2024, 900),
        year_fact("revenue", "Revenues", 2025, 1000),
        fact("revenue", "Revenues", "2024-06-30", 400, start="2024-01-01", form="10-Q"),
        fact("revenue", "Revenues", "2025-06-30", 450, start="2025-01-01", form="10-Q"),
        fact("revenue", "Revenues", "2026-06-30", 560, start="2026-01-01", form="10-Q"),
    ]
    f = resolve(rows, C, "1231")
    assert f.current("revenue", 1) == 900 + 450 - 400


def test_a_balance_is_the_one_at_the_latest_period():
    rows = [
        year_fact("revenue", "Revenues", 2025, 1000),
        fact("revenue", "Revenues", "2026-03-31", 280, start="2026-01-01", form="10-Q"),
        balance("total_assets", "Assets", 2025, 2000),
        fact("total_assets", "Assets", "2026-03-31", 2100, form="10-Q"),
    ]
    f = resolve(rows, C, "1231")
    assert f.current("total_assets") == 2100
    assert f.annual("total_assets") == 2000


def test_a_share_count_is_the_latest_quarters_never_a_sum():
    """An average is not additive. Summing two quarters' weighted
    averages doubles the share count and halves the market value."""
    tag = "WeightedAverageNumberOfDilutedSharesOutstanding"
    rows = [
        year_fact("revenue", "Revenues", 2024, 900),
        year_fact("revenue", "Revenues", 2025, 1000),
        fact("revenue", "Revenues", "2025-06-30", 450, start="2025-01-01", form="10-Q"),
        fact("revenue", "Revenues", "2026-06-30", 560, start="2026-01-01", form="10-Q"),
        year_fact("shares_diluted", tag, 2025, 100),
        fact("shares_diluted", tag, "2026-06-30", 96, start="2026-04-01", form="10-Q"),
        fact("shares_diluted", tag, "2026-06-30", 98, start="2026-01-01", form="10-Q"),
    ]
    assert resolve(rows, C, "1231").current("shares_diluted") == 96


def test_the_same_facts_give_the_world_as_it_stood():
    """The caller filters by filing date and this module never knows the
    difference - which is what makes a backtest a loop, not a rewrite."""
    original = year_fact("revenue", "Revenues", 2024, 900, filed="2025-02-10")
    restated = year_fact("revenue", "Revenues", 2024, 850, filed="2026-02-10")
    assert resolve([original], C, "1231").annual("revenue") == 900
    assert resolve([original, restated], C, "1231").annual("revenue") == 850


def test_a_company_with_no_filed_year_resolves_to_nothing_not_an_error():
    rows = [fact("revenue", "Revenues", "2026-06-30", 50, start="2026-04-01", form="10-Q")]
    f = resolve(rows, C, "1231")
    assert f.fiscal_year_ends == []
    assert f.annual("revenue") is None
    assert resolve([], C, "1231").latest_period is None


# ------------------------------------------------ found by the audit

def test_a_bank_that_files_no_total_gets_its_two_halves_added():
    """M&T tags net interest income and noninterest income and never
    adds them. Its revenue read as its fee income: a seventh of it."""
    rows = [
        year_fact("revenue", "RevenueFromContractWithCustomerExcludingAssessedTax", 2025, 1657),
        year_fact("revenue", "InterestIncomeExpenseNet", 2025, 6948),
        year_fact("revenue", "NoninterestIncome", 2025, 2742),
    ]
    assert resolve(rows, C, "1231").annual("revenue") == 6948 + 2742


def test_half_of_a_sum_is_never_read_as_the_whole():
    rows = [
        year_fact("revenue", "RevenueFromContractWithCustomerExcludingAssessedTax", 2025, 1657),
        year_fact("revenue", "InterestIncomeExpenseNet", 2025, 6948),
    ]
    assert resolve(rows, C, "1231").annual("revenue") == 1657


def test_a_landlords_rent_is_its_revenue():
    rows = [
        year_fact("revenue", "RevenueFromContractWithCustomerExcludingAssessedTax", 2025, 13),
        year_fact("revenue", "OperatingLeaseLeaseIncome", 2025, 1574),
    ]
    assert resolve(rows, C, "1231").annual("revenue") == 1574


def test_a_payment_filed_with_a_minus_sign_is_read_as_its_size():
    """Crown Castle files its dividends negative."""
    rows = [
        year_fact("revenue", "Revenues", 2024, 900),
        year_fact("revenue", "Revenues", 2025, 1000),
        year_fact("dividends_paid", "PaymentsOfDividends", 2024, -260),
        year_fact("dividends_paid", "PaymentsOfDividends", 2025, -208),
        fact("revenue", "Revenues", "2025-06-30", 450, start="2025-01-01", form="10-Q"),
        fact("revenue", "Revenues", "2026-06-30", 560, start="2026-01-01", form="10-Q"),
        fact("dividends_paid", "PaymentsOfDividends", "2025-06-30", -100, start="2025-01-01", form="10-Q"),
        fact("dividends_paid", "PaymentsOfDividends", "2026-06-30", -120, start="2026-01-01", form="10-Q"),
    ]
    f = resolve(rows, C, "1231")
    assert f.annual("dividends_paid") == 208
    assert f.current("dividends_paid") == 208 + 120 - 100


def test_last_years_comparative_is_found_when_its_date_is_a_few_days_off():
    """Waters: quarters close on a Saturday, and the 10-K restates them
    to month-ends. The date exactly a year back lands on a restated
    quarter that has no year-to-date figure."""
    rows = [
        year_fact("revenue", "Revenues", 2024, 2958),
        year_fact("revenue", "Revenues", 2025, 3165),
        fact("revenue", "Revenues", "2025-09-27", 2233, start="2025-01-01", form="10-Q"),
        fact("revenue", "Revenues", "2025-09-27", 800, start="2025-06-29", form="10-Q"),
        fact("revenue", "Revenues", "2025-09-30", 800, start="2025-07-01",
             filed="2026-02-23"),
        fact("revenue", "Revenues", "2026-10-03", 4678, start="2026-01-01", form="10-Q"),
    ]
    f = resolve(rows, C, "1231")
    assert f.current("revenue") == 3165 + 4678 - 2233
    assert f.basis["revenue"] == "TTM"


def test_a_year_under_one_tag_and_quarters_under_another_still_make_twelve_months():
    """Cummins."""
    contract = "RevenueFromContractWithCustomerExcludingAssessedTax"
    rows = [
        year_fact("revenue", "Revenues", 2024, 34102),
        year_fact("revenue", "Revenues", 2025, 33670),
        fact("revenue", contract, "2025-09-30", 25134, start="2025-01-01", form="10-Q"),
        fact("revenue", contract, "2026-09-30", 27293, start="2026-01-01", form="10-Q"),
    ]
    f = resolve(rows, C, "1231")
    assert f.current("revenue") == 33670 + 27293 - 25134
    assert f.basis["revenue"] == "TTM"


# ------------------------------------------------------- one share basis

DILUTED = "WeightedAverageNumberOfDilutedSharesOutstanding"
EPS = "EarningsPerShareDiluted"


def _five_for_one_split():
    """Four years on the old shares, then a 10-K for 2025 that states
    2025 on the new ones and restates 2024 and 2023 beside it - and
    nothing earlier, as no filing ever does."""
    rows = []
    for year in (2021, 2022, 2023, 2024):
        rows += [
            year_fact("net_income", "NetIncomeLoss", year, 1000),
            year_fact("shares_diluted", DILUTED, year, 100),
            year_fact("eps_diluted", EPS, year, 10.0),
            year_fact("dps", "CommonStockDividendsPerShareDeclared", year, 5.0),
        ]
    after = {"filed": "2026-02-14", "accn": "k2025"}
    rows += [
        year_fact("net_income", "NetIncomeLoss", 2025, 1000),
        year_fact("shares_diluted", DILUTED, 2025, 500, **after),
        year_fact("eps_diluted", EPS, 2025, 2.0, **after),
        year_fact("dps", "CommonStockDividendsPerShareDeclared", 2025, 1.0, **after),
    ]
    for year in (2023, 2024):
        rows += [
            year_fact("shares_diluted", DILUTED, year, 500, **after),
            year_fact("eps_diluted", EPS, year, 2.0, **after),
            year_fact("dps", "CommonStockDividendsPerShareDeclared", year, 1.0, **after),
        ]
    return rows


def test_years_filed_before_a_split_are_put_on_the_shares_in_use_now():
    """ServiceNow split five for one in December 2025. Its 10-K restated
    2024 and 2023 and left 2020 as filed, so the share count "grew 39% a
    year" for five years. The count was flat."""
    f = resolve(_five_for_one_split(), C, "1231")
    assert [v for _, v in f.annual_series("shares_diluted")] == [500] * 5
    assert f.annual("shares_diluted", 4) == 500


def test_per_share_figures_move_the_other_way():
    f = resolve(_five_for_one_split(), C, "1231")
    assert [v for _, v in f.annual_series("eps_diluted")] == [2.0] * 5
    assert f.annual("dps", 4) == 1.0


def test_a_split_seen_again_in_a_later_filing_is_counted_once():
    """The annual report restates two years; the next year's 10-Q
    restates last year's quarter by the same factor. One split."""
    rows = _five_for_one_split() + [
        fact("shares_diluted", DILUTED, "2025-03-31", 100, start="2025-01-01", form="10-Q"),
        fact("shares_diluted", DILUTED, "2025-03-31", 500, start="2025-01-01",
             form="10-Q", filed="2026-05-01"),
        fact("eps_diluted", EPS, "2025-03-31", 2.5, start="2025-01-01", form="10-Q"),
        fact("eps_diluted", EPS, "2025-03-31", 0.5, start="2025-01-01",
             form="10-Q", filed="2026-05-01"),
    ]
    assert resolve(rows, C, "1231").annual("shares_diluted", 4) == 500


def test_a_company_recast_is_not_a_split():
    """EchoStar's share count rose 3.7 times when it was combined with
    DISH, and its EPS rose with it. A split moves the two in opposite
    directions; this was a different company, and the years before it
    are left as they were filed."""
    rows = []
    for year in (2021, 2022, 2023):
        rows += [
            year_fact("shares_diluted", DILUTED, year, 84),
            year_fact("eps_diluted", EPS, year, 2.0),
        ]
    after = {"filed": "2025-02-14", "accn": "k2024"}
    rows += [
        year_fact("shares_diluted", DILUTED, 2024, 310, **after),
        year_fact("eps_diluted", EPS, 2024, 8.0, **after),
        year_fact("shares_diluted", DILUTED, 2023, 308, **after),
        year_fact("eps_diluted", EPS, 2023, 8.0, **after),
    ]
    f = resolve(rows, C, "1231")
    assert f.annual("shares_diluted", 3) == 84
    assert f.annual("eps_diluted", 3) == 2.0


def test_a_share_count_tagged_in_millions_is_put_back_in_units():
    """McDonald's tagged 750,100,000 shares for 2020 and 716.4 for
    2025: a share count falling 94% a year. Net income over EPS says
    which of the two is in the wrong units."""
    rows = []
    for year, count in ((2023, 750e6), (2024, 730.0), (2025, 716.4)):
        shares = count if count > 1e6 else count * 1e6
        rows += [
            year_fact("net_income", "NetIncomeLoss", year, 10 * shares),
            year_fact("eps_diluted", EPS, year, 10.0),
            year_fact("shares_diluted", DILUTED, year, count),
        ]
    f = resolve(rows, C, "1231")
    assert [v for _, v in f.annual_series("shares_diluted")] == [750e6, 730e6, 716.4e6]
    assert f.annual("eps_diluted") == 10.0


def test_where_the_count_is_in_line_it_is_the_eps_that_slipped():
    """Bloom Energy filed a nine-month loss of $380 a share. Its share
    count for the period matched every other one it had filed, so the
    count stands and the EPS is the figure out by a thousand."""
    rows = []
    for year, eps in ((2023, -0.40), (2024, -0.39), (2025, -380.0)):
        rows += [
            year_fact("net_income", "NetIncomeLoss", year, -88e6),
            year_fact("shares_diluted", DILUTED, year, 230e6),
            year_fact("eps_diluted", EPS, year, eps),
        ]
    f = resolve(rows, C, "1231")
    assert f.annual("eps_diluted") == pytest.approx(-0.38)
    assert f.annual("shares_diluted") == 230e6


def test_a_count_far_from_the_rest_with_nothing_to_check_it_is_left_out():
    """ConocoPhillips filed 2018 in thousands and no EPS beside it.
    Nothing says the figure is a thousand out rather than a different
    company's, so it is not repaired and not used."""
    rows = []
    for year in (2023, 2024, 2025):
        rows += [
            year_fact("net_income", "NetIncomeLoss", year, 12e9),
            year_fact("shares_diluted", DILUTED, year, 1.2e9),
            year_fact("eps_diluted", EPS, year, 10.0),
        ]
    rows += [
        year_fact("net_income", "NetIncomeLoss", 2022, 12e9),
        year_fact("shares_diluted", DILUTED, 2022, 1.2e6),
    ]
    f = resolve(rows, C, "1231")
    assert f.annual("shares_diluted", 3) is None
    assert f.annual("shares_diluted") == 1.2e9


# ------------------------------------------------------ which years exist

def test_a_twelve_month_figure_that_is_not_a_fiscal_year_adds_no_year():
    """TE Connectivity's year ends in September, and its 10-K tags the
    dividends approved from one March to the next. Read as a fiscal
    year, that made every other year in its history a year with no
    revenue, and five years back was two and a half."""
    rows = [
        fact("revenue", "Revenues", f"{y}-09-30", 100 + y - 2023, start=f"{y - 1}-10-01")
        for y in (2023, 2024, 2025)
    ] + [
        fact("dps", "CommonStockDividendsPerShareDeclared", f"{y}-03-31", 2.0,
             start=f"{y - 1}-04-01", filed=f"{y}-11-10")
        for y in (2024, 2025)
    ]
    f = resolve(rows, C, "0930")
    assert f.fiscal_year_ends == ["2023-09-30", "2024-09-30", "2025-09-30"]
    assert f.annual("revenue", 2) == 100


def test_a_sliver_of_lease_income_does_not_hide_the_revenue():
    """Norwegian Cruise Line tagged $173,000 of lease income in 2020
    and its $1.28bn of revenue under the with-tax tag, which is read
    only when the total is not filed. The sliver counted as the total."""
    rows = [
        year_fact("revenue", "OperatingLeaseLeaseIncome", 2025, 0.173),
        year_fact("revenue", "RevenueFromContractWithCustomerIncludingAssessedTax", 2025, 1280),
    ]
    assert resolve(rows, C, "1231").annual("revenue") == 1280


def test_revenue_with_the_excise_tax_in_it_still_gives_way_to_revenue_without():
    rows = [
        year_fact("revenue", "RevenueFromContractWithCustomerExcludingAssessedTax", 2025, 318),
        year_fact("revenue", "RevenueFromContractWithCustomerIncludingAssessedTax", 2025, 807),
    ]
    assert resolve(rows, C, "1231").annual("revenue") == 318


def test_an_expense_filed_with_a_minus_sign_is_read_as_its_size():
    """Disney has filed its interest expense negative since 2021, and
    Cummins its 2025 goodwill impairment."""
    rows = [
        year_fact("revenue", "Revenues", 2025, 1000),
        year_fact("interest_expense", "InterestExpense", 2025, -190),
        year_fact("goodwill_impairment", "GoodwillImpairmentLoss", 2025, -21),
    ]
    f = resolve(rows, C, "1231")
    assert f.annual("interest_expense") == 190
    assert f.annual("goodwill_impairment") == 21


# ------------------------------------------------- now, and a year ago

def test_a_fiscal_year_too_old_to_stand_for_now_is_not_used():
    """Ferguson moved its year-end and no full year was filed in
    between. "Now" fell back to a fiscal year two years old, and so did
    "a year ago": revenue growth of exactly 0.0%."""
    rows = [
        year_fact("revenue", "Revenues", 2023, 900),
        year_fact("revenue", "Revenues", 2024, 1000),
        fact("revenue", "Revenues", "2026-09-30", 300, start="2026-07-01", form="10-Q"),
        fact("revenue", "Revenues", "2025-09-30", 280, start="2025-07-01", form="10-Q"),
    ]
    f = resolve(rows, C, "1231")
    assert f.current("revenue") is None
    assert f.current("revenue", 1) is None


def test_one_fiscal_year_is_never_compared_with_itself():
    """A year fifteen months old can still stand for now. It cannot
    also stand for a year ago."""
    rows = [
        year_fact("revenue", "Revenues", 2023, 900),
        year_fact("revenue", "Revenues", 2024, 1000),
        fact("revenue", "Revenues", "2026-03-31", 300, start="2026-01-01", form="10-Q"),
        fact("revenue", "Revenues", "2025-03-31", 280, start="2025-01-01", form="10-Q"),
    ]
    f = resolve(rows, C, "1231")
    assert f.current("revenue") == 1000 and f.basis["revenue"] == "FY"
    assert f.current("revenue", 1) is None


def test_a_fiscal_year_now_is_not_compared_with_twelve_months_a_year_ago():
    """Steris: EPS for the year to March 2026 against the twelve months
    to September 2025, reported as a year's growth of 13.9%. The guard
    only looked the other way round."""
    rows = [
        year_fact("revenue", "Revenues", 2023, 800),
        year_fact("revenue", "Revenues", 2024, 900),
        year_fact("revenue", "Revenues", 2025, 1000),
        fact("revenue", "Revenues", "2024-06-30", 400, start="2024-01-01", form="10-Q"),
        fact("revenue", "Revenues", "2025-06-30", 450, start="2025-01-01", form="10-Q"),
        # The latest quarter states net income and no revenue.
        fact("net_income", "NetIncomeLoss", "2026-06-30", 50, start="2026-01-01", form="10-Q"),
    ]
    f = resolve(rows, C, "1231")
    assert f.current("revenue") == 1000 and f.basis["revenue"] == "FY"
    assert f.current("revenue", 1) is None


def test_inventory_filed_only_as_finished_goods_is_still_inventory():
    # Nike tags no total, only the finished goods that are all it holds.
    rows = [
        year_fact("revenue", "Revenues", 2025, 1000),
        balance("inventory", "InventoryFinishedGoodsNetOfReserves", 2025, 80),
    ]
    assert resolve(rows, C, "1231").annual("inventory") == 80


def test_a_part_of_inventory_does_not_stand_in_once_the_total_is_filed():
    rows = [
        year_fact("revenue", "Revenues", 2025, 1000),
        balance("inventory", "InventoryNet", 2025, 200),
        balance("inventory", "InventoryFinishedGoodsNetOfReserves", 2025, 80),
    ]
    assert resolve(rows, C, "1231").annual("inventory") == 200


def test_inventory_filed_in_parts_is_added_up_only_when_every_part_is_there():
    whole = [
        year_fact("revenue", "Revenues", 2025, 1000),
        balance("inventory", "InventoryFinishedGoodsAndWorkInProcessNetOfReserves", 2025, 70),
        balance("inventory", "InventoryRawMaterialsAndSuppliesNetOfReserves", 2025, 30),
    ]
    assert resolve(whole, C, "1231").annual("inventory") == 100
    assert resolve(whole[:2], C, "1231").annual("inventory") is None


def test_lease_liabilities_are_read_whole_or_from_their_two_halves():
    halves = [
        year_fact("revenue", "Revenues", 2025, 1000),
        balance("operating_lease_liability", "OperatingLeaseLiabilityCurrent", 2025, 10),
        balance("operating_lease_liability", "OperatingLeaseLiabilityNoncurrent", 2025, 90),
    ]
    assert resolve(halves, C, "1231").annual("operating_lease_liability") == 100
    # The part due within a year is not the liability.
    assert resolve(halves[:2], C, "1231").annual("operating_lease_liability") is None
    whole = halves + [balance("operating_lease_liability", "OperatingLeaseLiability", 2025, 100)]
    assert resolve(whole, C, "1231").annual("operating_lease_liability") == 100


# ------------------------------------------------ the recheck of 30 December
#
# Every figure for ten companies, and twenty-nine criteria for all five
# hundred, were recomputed from the stored filings by someone who had not
# written this module. 13,437 of 13,545 agreed; these are the rest.

def _quarters(metric, tag, year_2025, ytd_2025, ytd_2026, year_2024=None):
    rows = [
        year_fact(metric, tag, 2025, year_2025),
        fact(metric, tag, "2025-09-30", ytd_2025, start="2025-01-01", form="10-Q"),
        fact(metric, tag, "2026-09-30", ytd_2026, start="2026-01-01", form="10-Q"),
    ]
    if year_2024 is not None:
        rows.append(year_fact(metric, tag, 2024, year_2024))
    return rows


def test_a_payment_is_sized_period_by_period_before_it_is_summed():
    """Crown Castle files dividends paid as a negative in its 10-K and
    a positive in its 10-Qs. Summed as signed, a year less nine months
    plus nine months was -2080 + 1384 - 1615, and its size, 2311, was
    more than was paid in any twelve months."""
    rows = _quarters("revenue", "Revenues", 1000, 700, 800, year_2024=900)
    rows += [
        year_fact("dividends_paid", "PaymentsOfDividends", 2024, -2000),
        year_fact("dividends_paid", "PaymentsOfDividends", 2025, -2080),
        fact("dividends_paid", "PaymentsOfDividends", "2025-09-30", 1615,
             start="2025-01-01", form="10-Q"),
        fact("dividends_paid", "PaymentsOfDividends", "2026-09-30", 1384,
             start="2026-01-01", form="10-Q"),
    ]
    assert resolve(rows, C, "1231").current("dividends_paid") == 2080 + 1384 - 1615


def test_trailing_profit_is_the_shareholders_when_the_year_is_tagged_apart():
    """Freeport tags the year's attributable profit one way and the
    quarters' another. The one tag with all three periods was profit
    before minority interests, and that was its net income."""
    rows = _quarters("revenue", "Revenues", 1000, 700, 800, year_2024=900)
    rows += _quarters("net_income", "ProfitLoss", 400, 290, 330, year_2024=380)
    rows += [
        year_fact("net_income", "NetIncomeLossAvailableToCommonStockholdersBasic", 2024, 180),
        year_fact("net_income", "NetIncomeLossAvailableToCommonStockholdersBasic", 2025, 220),
        fact("net_income", "NetIncomeLoss", "2025-09-30", 180, start="2025-01-01", form="10-Q"),
        fact("net_income", "NetIncomeLoss", "2026-09-30", 300, start="2026-01-01", form="10-Q"),
    ]
    f = resolve(rows, C, "1231")
    assert f.annual("net_income") == 220
    assert f.current("net_income") == 220 + 300 - 180


def test_one_class_of_holders_share_is_not_the_companys_profit():
    """The public shareholders of Interactive Brokers own a quarter of
    it, and its market value here is the whole company's. A share under
    half of the whole is set aside for the whole. The line's own first
    tag is never second-guessed: a company with large minority holders
    that reports NetIncomeLoss is taken at its word."""
    rows = [year_fact("revenue", "Revenues", 2025, 1000)]
    apart = rows + [
        year_fact("net_income", "NetIncomeLossAvailableToCommonStockholdersBasic", 2025, 80),
        year_fact("net_income", "ProfitLoss", 2025, 400),
    ]
    assert resolve(apart, C, "1231").annual("net_income") == 400
    stated = rows + [
        year_fact("net_income", "NetIncomeLoss", 2025, 80),
        year_fact("net_income", "ProfitLoss", 2025, 400),
    ]
    assert resolve(stated, C, "1231").annual("net_income") == 80
    close = rows + [
        year_fact("net_income", "NetIncomeLossAvailableToCommonStockholdersBasic", 2025, 370),
        year_fact("net_income", "ProfitLoss", 2025, 400),
    ]
    assert resolve(close, C, "1231").annual("net_income") == 370


def test_two_years_either_side_of_a_recast_are_not_one_company():
    """GE's 2022 and 2023 were restated in 2025 for the second spin-off
    and its 2020 never was. Years stated before a later year's recast
    are the old company."""
    rows = [
        year_fact("revenue", "Revenues", 2020, 800),
        year_fact("revenue", "Revenues", 2021, 760),
        year_fact("revenue", "Revenues", 2022, 770),
        year_fact("revenue", "Revenues", 2022, 300, filed="2025-02-03"),   # recast
        year_fact("revenue", "Revenues", 2023, 680),
        year_fact("revenue", "Revenues", 2023, 350, filed="2025-02-03"),   # recast
        year_fact("revenue", "Revenues", 2024, 390, filed="2025-02-03"),
        year_fact("revenue", "Revenues", 2025, 460),
    ]
    f = resolve(rows, C, "1231")
    assert not f.same_company(0, 5), "2025 against 2020 crosses it"
    assert not f.same_company(0, 4)
    assert f.same_company(0, 3), "2022 was recast with the rest"
    assert f.same_company(4, 5), "2021 against 2020 is the old company throughout"
    whole = resolve([year_fact("revenue", "Revenues", y, 100 + y - 2020) for y in range(2020, 2026)], C, "1231")
    assert whole.same_company(0, 5)


def test_a_dividend_per_share_in_the_wrong_units_is_put_back():
    """Mosaic's 10-Q gives nine months of dividends as 440,000 a share."""
    rows = _quarters("revenue", "Revenues", 1000, 700, 800, year_2024=900)
    rows += [
        year_fact("dps", "CommonStockDividendsPerShareDeclared", 2024, 0.84),
        year_fact("dps", "CommonStockDividendsPerShareDeclared", 2025, 0.88),
        fact("dps", "CommonStockDividendsPerShareDeclared", "2025-09-30", 0.66,
             start="2025-01-01", form="10-Q"),
        fact("dps", "CommonStockDividendsPerShareDeclared", "2026-09-30", 660000,
             start="2026-01-01", form="10-Q"),
    ]
    assert resolve(rows, C, "1231").current("dps") == pytest.approx(0.88 + 0.66 - 0.66)


def test_a_tag_with_every_period_is_believed_over_one_that_only_states_the_year():
    """Salesforce files $1.2bn under the depletion tag once a year and
    its real $3.6bn of depreciation and amortisation under the plain tag
    every quarter. The fix for Freeport above, as first written, took
    the annual-only tag for the year and Salesforce's EBITDA lost a
    third; it was live for a day."""
    rows = _quarters("revenue", "Revenues", 1000, 700, 800, year_2024=900)
    rows += _quarters("depreciation_amortization", "DepreciationAndAmortization",
                      3631, 2511, 2876, year_2024=3477)
    rows += [
        year_fact("depreciation_amortization", "DepreciationDepletionAndAmortization", 2024, 1000),
        year_fact("depreciation_amortization", "DepreciationDepletionAndAmortization", 2025, 1200),
    ]
    assert resolve(rows, C, "1231").current("depreciation_amortization") == 3631 + 2876 - 2511


def test_a_last_resort_tag_is_not_the_line_where_it_disagrees_with_the_year():
    """Delta's capital spending is under one tag and a few hundred
    million of "other productive assets" under a last-resort tag, and in
    2026 only the second has every period. Its twelve months are not
    Delta's capital spending; the year stands."""
    rows = _quarters("revenue", "Revenues", 1000, 700, 800, year_2024=900)
    other = "PaymentsToAcquireOtherProductiveAssets"
    rows += _quarters("capex", other, 978, 680, 627, year_2024=900)
    rows += [
        year_fact("capex", "PaymentsToAcquireProductiveAssets", 2024, 4300),
        year_fact("capex", "PaymentsToAcquireProductiveAssets", 2025, 4499),
        fact("capex", "PaymentsToAcquireProductiveAssets", "2025-09-30", 3592,
             start="2025-01-01", form="10-Q"),
    ]
    f = resolve(rows, C, "1231")
    assert f.current("capex") == 4499 and f.basis["capex"] == "FY"
    # ...and is the line where it is the only one a company files.
    alone = _quarters("revenue", "Revenues", 1000, 700, 800, year_2024=900)
    alone += _quarters("capex", other, 100, 70, 90, year_2024=95)
    assert resolve(alone, C, "1231").current("capex") == 100 + 90 - 70


def test_the_whole_company_rule_holds_for_the_trailing_figure_too():
    rows = _quarters("revenue", "Revenues", 1000, 700, 800, year_2024=900)
    rows += _quarters("net_income", "NetIncomeLossAvailableToCommonStockholdersBasic",
                      80, 60, 70, year_2024=75)
    rows += _quarters("net_income", "ProfitLoss", 400, 290, 330, year_2024=380)
    assert resolve(rows, C, "1231").current("net_income") == 400 + 330 - 290
