"""Annual and trailing-twelve-month views, from as-of facts.

The figures are small enough to check by hand. The trailing twelve
months is last year plus this year to date less last year to the same
date, and every test of it states the three numbers.
"""

from __future__ import annotations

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
