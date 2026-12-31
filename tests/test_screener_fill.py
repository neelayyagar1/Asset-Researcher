"""Blanks that were filled, 30 December.

Every blank figure for every company was traced to its cause. Some were
a tag the screen did not read, some a figure that could be worked out
from two that were on file, and dividends were being read from the
wrong place altogether.
"""

from __future__ import annotations

from datetime import date

import pytest

from asset_screener.concepts import load_concepts
from asset_screener.engine import _dividend_scalars, _record_holds, build_panel
from asset_screener.fundamentals import resolve
from asset_screener.library import load_library
from asset_screener.store import Store
from asset_screener.ui import workspace
from tests.screener_factory import balance, growing_company, store_with, year_fact

C = load_concepts()


def _panel(facts, price: float = 50.0):
    store = store_with({"AAA": {"facts": facts, "price": price}})
    return store, build_panel(store, load_library(), as_of="2026-03-01")


def _without(rows, metric):
    return [row for row in rows if row.metric != metric]


def test_eps_is_worked_out_where_no_eps_is_filed():
    """Berkshire, Baker Hughes and Hershey tag no diluted EPS and do tag
    the profit and the share count it is the quotient of."""
    rows = _without(growing_company(), "eps_diluted")
    _, panel = _panel(rows)
    scope = panel.views["AAA"].scope
    income, shares = scope.value("net_income"), scope.value("shares_diluted")
    assert income and shares
    assert scope.value("eps_diluted") == pytest.approx(income / shares)
    assert panel.values["eps_cagr_5y"]["AAA"] is not None


def test_pretax_income_is_its_two_halves_where_the_line_is_absent():
    rows = _without(growing_company(), "pretax_income") + [
        year_fact("pretax_domestic", "IncomeLossFromContinuingOperationsBeforeIncomeTaxesDomestic", 2025, 120),
        year_fact("pretax_foreign", "IncomeLossFromContinuingOperationsBeforeIncomeTaxesForeign", 2025, 70),
    ]
    _, panel = _panel(rows)
    assert panel.views["AAA"].scope.value("pretax_income") == 190


def test_interest_paid_stands_in_where_no_interest_expense_is_filed():
    rows = _without(growing_company(), "interest_expense") + [
        year_fact("interest_paid", "InterestPaidNet", 2025, 8),
    ]
    _, panel = _panel(rows)
    scope = panel.views["AAA"].scope
    assert scope.value("interest_cost") == 8
    assert panel.values["interest_coverage"]["AAA"] == pytest.approx(scope.value("ebit") / 8)


def test_receivables_are_read_from_an_unclassified_balance_sheet():
    rows = [balance("receivables", "AccountsReceivableNet", 2025, 77)]
    rows.append(year_fact("revenue", "Revenues", 2025, 1000))
    assert resolve(rows, C, "1231").annual("receivables") == 77


def test_cost_before_depreciation_is_read_only_where_it_is_the_only_cost():
    tag = "CostOfGoodsAndServiceExcludingDepreciationDepletionAndAmortization"
    base = [year_fact("revenue", "Revenues", 2025, 1000)]
    assert resolve(base + [year_fact("cogs", tag, 2025, 550)], C, "1231").annual("cogs") == 550
    both = base + [year_fact("cogs", tag, 2025, 550), year_fact("cogs", "CostOfRevenue", 2025, 600)]
    assert resolve(both, C, "1231").annual("cogs") == 600


# ------------------------------------------------------ the dividend record

def test_the_record_is_on_todays_share_basis_and_knows_who_pays_nothing(tmp_path):
    store = Store(str(tmp_path / "s.db"))
    store.replace_dividends(
        "SPLT",
        [("2024-03-01", "", 4.00, "CD"), ("2026-03-01", "", 1.10, "CD")],
        [("2025-06-01", 4.0)], "2026-12-30",
    )
    store.replace_dividends("NONE", [], [], "2026-12-30")
    record = store.dividend_record()
    assert record["SPLT"] == [("2024-03-01", 1.00, "CD"), ("2026-03-01", 1.10, "CD")]
    assert record["NONE"] == [], "asked, and pays nothing: known, not unknown"
    assert "NEVER" not in record


def test_twelve_months_of_dividends_and_five_years_of_growth():
    paid = [("2021-03-01", 0.50, "CD"), ("2021-09-01", 0.50, "CD"),
            ("2026-03-01", 0.80, "CD"), ("2026-09-01", 0.80, "CD"),
            ("2025-11-01", 9.99, "CD")]
    said = _dividend_scalars(paid, date(2026, 12, 30))
    assert said["div_ps_12m"] == pytest.approx(1.60)
    assert said["div_ps_growth_5y"] == pytest.approx((1.60 / 1.00) ** 0.2 - 1)


def test_a_special_dividend_is_cash_received_and_not_growth():
    """Costco: a $30 special in a year of $5.71 of regular dividends."""
    paid = [("2021-06-01", 3.00, "CD"), ("2026-06-01", 5.71, "CD"),
            ("2026-11-24", 30.0, "SC")]
    said = _dividend_scalars(paid, date(2026, 12, 30))
    assert said["div_ps_12m"] == pytest.approx(35.71)
    assert said["div_ps_growth_5y"] == pytest.approx((5.71 / 3.00) ** 0.2 - 1)


def test_a_special_the_exchange_did_not_label_is_not_growth_either():
    """T. Rowe Price, 2021: four of $1.08 and a $3.00, all filed as ordinary."""
    paid = [("2021-03-15", 1.08, "CD"), ("2021-06-14", 1.08, "CD"),
            ("2021-06-24", 3.00, "CD"), ("2021-09-14", 1.08, "CD"),
            ("2021-12-14", 1.08, "CD")] + [
        (day, 1.30, "CD") for day in ("2026-03-13", "2026-06-12", "2026-09-14", "2026-12-14")
    ]
    said = _dividend_scalars(paid, date(2026, 12, 30))
    assert said["div_ps_growth_5y"] == pytest.approx((5.20 / 4.32) ** 0.2 - 1)


class _Filed:
    def __init__(self, dps, end="2026-09-30"):
        self._dps, self.latest_period = dps, end

    def current(self, name, back=0):
        return self._dps


def test_a_record_short_of_the_filing_is_set_aside():
    """Freeport: the filing states $0.15 a quarter, the record $0.075."""
    quarters = ["2025-10-15", "2026-01-15", "2026-04-15", "2026-07-15"]
    short = [(day, 0.075, "CD") for day in quarters]
    whole = [(day, 0.15, "CD") for day in quarters]
    assert not _record_holds(short, _Filed(0.60))
    assert _record_holds(whole, _Filed(0.60))
    assert not _record_holds([], _Filed(0.915)), "a symbol the provider does not know"


def test_a_payment_days_after_the_quarter_closed_still_counts():
    """General Electric: the year's fourth dividend went ex on 5 October."""
    paid = [("2025-12-29", 0.36, "CD"), ("2026-03-09", 0.47, "CD"),
            ("2026-07-06", 0.47, "CD"), ("2026-10-05", 0.47, "CD")]
    assert _record_holds(paid, _Filed(1.77))


def test_a_record_that_says_more_or_has_nothing_to_answer_to_stands():
    year = [("2025-11-12", 0.67, "CD"), ("2026-02-10", 0.67, "CD"),
            ("2026-05-12", 0.67, "CD"), ("2026-08-12", 0.67, "CD")]
    assert _record_holds(year, _Filed(0.67)), "Visa: the filing tags one quarter"
    assert _record_holds([], _Filed(None)), "Boeing: no dividend per share is filed"
    nothing = _dividend_scalars([], date(2026, 12, 30))
    assert nothing == {"div_ps_12m": 0.0, "div_ps_growth_5y": None}


def test_the_yield_is_what_the_common_share_was_paid_not_what_the_filing_totals():
    """Boeing pays a preferred dividend and nothing on its common. The
    filing's one dividends line read as a yield on the common stock."""
    rows = growing_company() + [
        year_fact("dividends_paid", "PaymentsOfDividends", 2025, 345),
    ]
    store = store_with({"AAA": {"facts": rows, "price": 50.0}})
    before = build_panel(store, load_library(), as_of="2026-03-01")
    assert before.values["dividend_yield"]["AAA"] > 0
    store.replace_dividends("AAA", [], [], "2026-03-01")
    still = build_panel(store, load_library(), as_of="2026-03-01")
    assert still.values["dividend_yield"]["AAA"] > 0, "not until every company has been asked"
    store.set_meta("dividends_built", "2026-03-01")
    after = build_panel(store, load_library(), as_of="2026-03-01")
    assert after.values["dividend_yield"]["AAA"] == 0
    assert after.reasons["dividend_cover"]["AAA"] == "Pays no dividend"


# ----------------------------------------------------------- said on screen

def test_every_blank_that_is_not_blank_by_rule_carries_its_reason():
    rows = _without(growing_company(), "capex")
    _, panel = _panel(rows)
    for cid, values in panel.values.items():
        for ticker, value in values.items():
            if value is None and ticker not in panel.not_applicable[cid]:
                assert panel.reasons[cid][ticker].strip(), cid
    assert panel.reasons["fcf_yield"]["AAA"] == "Capital expenditure is not filed under a standard tag"


def test_the_workspace_is_sent_each_reason_once():
    rows = _without(growing_company(), "capex")
    _, panel = _panel(rows)
    sent = workspace.payload(panel)["why"]
    order = list(panel.criteria)
    at = sent["at"][order.index("fcf_yield")]
    assert sent["text"][at["0"]] == "Capital expenditure is not filed under a standard tag"
    assert len(sent["text"]) == len(set(sent["text"]))
