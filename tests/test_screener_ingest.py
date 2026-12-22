"""SEC payloads into point-in-time rows.

Every case is a hand-written payload, because what is being tested is a
transformation and the network adds nothing to it but a way to fail.
"""

from __future__ import annotations

from datetime import date

from asset_screener.concepts import load_concepts
from asset_screener.ingest import (
    extract_facts, extract_filings, extract_identity, is_annual,
)

TODAY = date(2026, 3, 1)


def _payload(tag_facts: dict, taxonomy: str = "us-gaap", unit: str = "USD") -> dict:
    return {"facts": {taxonomy: {
        tag: {"units": {unit: facts}} for tag, facts in tag_facts.items()
    }}}


def _f(end, val, filed, start=None, accn=None, form="10-K"):
    fact = {"end": end, "val": val, "filed": filed, "form": form,
            "accn": accn or f"a-{filed}", "fy": 2025, "fp": "FY"}
    if start:
        fact["start"] = start
    return fact


def test_a_year_is_measured_by_its_dates_not_its_label():
    """Realty Income tags ninety-day interest expense `form=10-K,
    fp=FY`. The labels describe the filing a fact arrived in; only the
    dates say what the fact covers."""
    assert is_annual("2025-01-01", "2025-12-31")
    assert is_annual("2024-09-29", "2025-09-27")  # a 52-week year
    assert not is_annual("2025-10-01", "2025-12-31")
    assert not is_annual("not-a-date", "2025-12-31")


def test_an_unchanged_comparative_is_not_stored_twice():
    """The same FY2024 revenue reappears in the FY2025 10-K as a
    comparative. It says nothing new about what was known when."""
    payload = _payload({"Revenues": [
        _f("2024-12-31", 100, "2025-02-10", start="2024-01-01"),
        _f("2024-12-31", 100, "2026-02-10", start="2024-01-01"),
    ]})
    rows = extract_facts(payload, load_concepts(), TODAY).facts
    assert [(r.value, r.filed) for r in rows] == [(100.0, "2025-02-10")]


def test_a_restatement_is_kept_beside_the_original():
    """Both rows, each under its own filing date: that pair is what lets
    the store answer "what was known on this date"."""
    payload = _payload({"Revenues": [
        _f("2024-12-31", 100, "2025-02-10", start="2024-01-01"),
        _f("2024-12-31", 92, "2026-02-10", start="2024-01-01"),
    ]})
    rows = extract_facts(payload, load_concepts(), TODAY).facts
    assert sorted((r.filed, r.value) for r in rows) == [
        ("2025-02-10", 100.0), ("2026-02-10", 92.0),
    ]


def test_a_value_restated_and_then_restated_back_keeps_all_three():
    payload = _payload({"Revenues": [
        _f("2024-12-31", 100, "2025-02-10", start="2024-01-01"),
        _f("2024-12-31", 92, "2025-08-10", start="2024-01-01"),
        _f("2024-12-31", 100, "2026-02-10", start="2024-01-01"),
    ]})
    rows = extract_facts(payload, load_concepts(), TODAY).facts
    assert len(rows) == 3


def test_old_quarters_are_dropped_and_old_years_are_kept():
    payload = _payload({"Revenues": [
        _f("2018-12-31", 50, "2019-02-10", start="2018-01-01"),
        _f("2018-06-30", 25, "2018-08-01", start="2018-04-01", form="10-Q"),
        _f("2025-06-30", 30, "2025-08-01", start="2025-04-01", form="10-Q"),
        _f("2005-12-31", 9, "2006-02-10", start="2005-01-01"),
    ]})
    ends = sorted(r.end for r in extract_facts(payload, load_concepts(), TODAY).facts)
    assert ends == ["2018-12-31", "2025-06-30"]


def test_a_balance_sheet_is_kept_at_year_ends_and_recently_only():
    """Old quarter-end balances are most of the instants and nothing
    reads them; year-end ones anchor every annual ratio."""
    payload = _payload({
        "Revenues": [_f("2019-12-31", 50, "2020-02-10", start="2019-01-01")],
        "Assets": [
            _f("2019-12-31", 900, "2020-02-10"),
            _f("2019-06-30", 880, "2019-08-01", form="10-Q"),
            _f("2025-09-30", 990, "2025-11-01", form="10-Q"),
        ],
    })
    rows = extract_facts(payload, load_concepts(), TODAY).facts
    assets = sorted(r.end for r in rows if r.metric == "total_assets")
    assert assets == ["2019-12-31", "2025-09-30"]


def test_a_foreign_currency_is_refused_and_named():
    """Euros loaded as dollars and priced against a dollar market cap is
    a multiple that is wrong by the cross rate and flags nothing."""
    payload = _payload(
        {"Revenues": [_f("2024-12-31", 100, "2025-02-10", start="2024-01-01")]},
        unit="EUR",
    )
    out = extract_facts(payload, load_concepts(), TODAY)
    assert out.facts == []
    assert out.foreign_currency == "EUR"


def test_share_counts_are_read_in_shares_not_refused_as_currency():
    payload = _payload(
        {"WeightedAverageNumberOfDilutedSharesOutstanding": [
            _f("2024-12-31", 5000, "2025-02-10", start="2024-01-01")]},
        unit="shares",
    )
    out = extract_facts(payload, load_concepts(), TODAY)
    assert [r.metric for r in out.facts] == ["shares_diluted"]
    assert out.foreign_currency == ""


def test_the_cover_page_share_count_comes_from_its_own_taxonomy():
    payload = _payload(
        {"EntityCommonStockSharesOutstanding": [_f("2026-01-20", 4800, "2026-02-10")]},
        taxonomy="dei", unit="shares",
    )
    rows = extract_facts(payload, load_concepts(), TODAY).facts
    assert [(r.metric, r.value) for r in rows] == [("cover_shares", 4800.0)]


def test_a_duration_under_a_balance_sheet_tag_is_ignored():
    payload = _payload({"Assets": [
        _f("2024-12-31", 900, "2025-02-10", start="2024-01-01"),
    ]})
    assert extract_facts(payload, load_concepts(), TODAY).facts == []


def test_tags_no_concept_names_are_left_behind():
    payload = _payload({"SomethingNobodyMapped": [
        _f("2024-12-31", 1, "2025-02-10", start="2024-01-01"),
    ]})
    assert extract_facts(payload, load_concepts(), TODAY).facts == []


def test_the_filing_index_reports_how_far_back_it_reaches():
    """A count of events "in three years" from an index four months
    long would be a clean record invented from an absence."""
    submissions = {"filings": {"recent": {
        "accessionNumber": ["a1", "a2", "a3"],
        "form": ["8-K", "424B2", "NT 10-K"],
        "filingDate": ["2026-01-05", "2025-11-30", "2025-10-01"],
        "reportDate": ["2026-01-05", "", "2025-09-30"],
        "items": ["5.02,9.01", "", ""],
    }}}
    rows, earliest = extract_filings(submissions)
    assert earliest == "2025-10-01"
    assert [(r.form, r.items) for r in rows] == [("8-K", "5.02,9.01"), ("NT 10-K", "")]


def test_identity_survives_missing_fields():
    identity = extract_identity({"name": "Example Corp", "sic": 3571})
    assert identity.sic == "3571"
    assert identity.exchange == "" and identity.tickers == ()
