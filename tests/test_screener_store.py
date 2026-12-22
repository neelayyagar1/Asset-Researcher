"""The point-in-time store.

One property carries the whole design: a query for a past date must not
see anything filed after it.
"""

from __future__ import annotations

from asset_screener.store import CompanyRow, FactRow, Store


def _row(value, filed, end="2024-12-31"):
    return FactRow("revenue", "Revenues", "2024-01-01", end, value, filed,
                   f"acc-{filed}", "10-K")


def test_a_past_date_cannot_see_a_later_restatement():
    store = Store(":memory:")
    store.replace_facts(1, [_row(100, "2025-02-10"), _row(92, "2026-02-10")])
    then = store.facts(1, as_of="2025-12-31")
    now = store.facts(1)
    assert [f.value for f in then] == [100.0]
    assert sorted(f.value for f in now) == [92.0, 100.0]


def test_a_date_before_any_filing_sees_nothing():
    store = Store(":memory:")
    store.replace_facts(1, [_row(100, "2025-02-10")])
    assert store.facts(1, as_of="2025-02-09") == []
    assert len(store.facts(1, as_of="2025-02-10")) == 1


def test_an_ingest_replaces_rather_than_merges():
    """An ingest is a complete statement of what the SEC publishes now.
    Merging would keep rows the SEC has withdrawn."""
    store = Store(":memory:")
    store.replace_facts(1, [_row(100, "2025-02-10"), _row(92, "2026-02-10")])
    store.replace_facts(1, [_row(100, "2025-02-10")])
    assert [f.value for f in store.facts(1)] == [100.0]


def test_one_companys_ingest_does_not_touch_anothers():
    store = Store(":memory:")
    store.replace_facts(1, [_row(100, "2025-02-10")])
    store.replace_facts(2, [_row(7, "2025-02-10")])
    store.replace_facts(1, [])
    assert [f.value for f in store.facts(2)] == [7.0]


def test_a_ticker_that_moves_to_another_filer_does_not_fail_the_write():
    store = Store(":memory:")
    store.upsert_company(CompanyRow(cik=1, ticker="ABC", name="Old Holder"))
    store.upsert_company(CompanyRow(cik=2, ticker="ABC", name="New Holder"))
    assert [(c.cik, c.name) for c in store.companies()] == [(2, "New Holder")]


def test_meta_round_trips_and_defaults():
    store = Store(":memory:")
    assert store.get_meta("missing", "fallback") == "fallback"
    store.set_meta("built", "2026-03-01")
    store.set_meta("built", "2026-03-02")
    assert store.get_meta("built") == "2026-03-02"


def test_filings_are_filtered_by_filing_date_too():
    from asset_screener.store import FilingRow

    store = Store(":memory:")
    store.replace_filings(1, [
        FilingRow("a1", "8-K", "2025-06-01", items="4.02"),
        FilingRow("a2", "8-K", "2026-01-01", items="5.02"),
    ])
    assert [f.accn for f in store.filings(1, as_of="2025-12-31")] == ["a1"]
