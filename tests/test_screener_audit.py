"""The audit against a second provider: pure arithmetic, no network."""

from __future__ import annotations

import pytest

from asset_screener import audit
from asset_screener.audit import Comparison
from asset_screener.store import Store

MARGIN = Comparison("gross_margin", "grossMarginTTM", 0.01, "points", 0.03)
MULTIPLE = Comparison("pe", "peTTM", tolerance=0.15)


def test_a_percentage_is_read_in_our_units_before_it_is_compared():
    values = {"gross_margin": {"A": 0.48, "B": 0.30}}
    theirs = {"A": {"grossMarginTTM": 48.79}, "B": {"grossMarginTTM": 41.0}}
    (finding,) = audit.compare(values, theirs, (MARGIN,))
    assert (finding.compared, finding.agree) == (2, 1)
    assert finding.apart == [("B", 0.30, pytest.approx(0.41))]


def test_a_multiple_agrees_relatively_and_a_changed_sign_never_does():
    values = {"pe": {"A": 20.0, "B": 20.0, "C": 20.0}}
    theirs = {"A": {"peTTM": 22.0}, "B": {"peTTM": 30.0}, "C": {"peTTM": -20.0}}
    (finding,) = audit.compare(values, theirs, (MULTIPLE,))
    assert finding.agree == 1
    assert [ticker for ticker, _, _ in finding.apart] == ["C", "B"]


def test_only_what_both_sides_have_is_compared():
    values = {"pe": {"A": 20.0, "B": None, "C": 15.0, "D": float("nan")}}
    theirs = {"A": {"peTTM": 20.0}, "B": {"peTTM": 9.0}, "C": {"peTTM": None},
              "D": {"peTTM": 3.0}, "E": {"peTTM": 3.0}}
    (finding,) = audit.compare(values, theirs, (MULTIPLE,))
    assert (finding.compared, finding.agree, finding.apart) == (1, 1, [])


def test_a_criterion_nobody_computed_is_reported_as_nothing_compared():
    (finding,) = audit.compare({}, {"A": {"peTTM": 20.0}}, (MULTIPLE,))
    assert finding.compared == 0 and finding.share is None
    assert finding.rank_correlation is None


def test_rank_correlation_is_one_for_the_same_order_and_minus_one_reversed():
    same = [(float(i), float(i) * 3 + 1) for i in range(12)]
    assert audit.rank_correlation(same) == pytest.approx(1.0)
    assert audit.rank_correlation([(a, -b) for a, b in same]) == pytest.approx(-1.0)
    assert audit.rank_correlation(same[:5]) is None
    assert audit.rank_correlation([(1.0, float(i)) for i in range(12)]) is None


def test_every_comparison_names_a_criterion_in_the_library():
    from asset_screener.library import load_library

    known = load_library().by_id()
    for comparison in audit.COMPARISONS:
        assert comparison.criterion in known, comparison.criterion
        assert comparison.kind in ("ratio", "points")
    assert len({c.criterion for c in audit.COMPARISONS}) == len(audit.COMPARISONS)


def test_the_second_providers_figures_round_trip_through_the_store(tmp_path):
    store = Store(tmp_path / "s.db")
    store.set_reference_metrics("AAPL", {"peTTM": 37.4, "beta": None}, "2026-12-22", "Finnhub")
    store.set_reference_metrics("AAPL", {"peTTM": 38.0}, "2026-12-23", "Finnhub")
    assert store.reference_metrics() == {"AAPL": {"peTTM": 38.0}}
