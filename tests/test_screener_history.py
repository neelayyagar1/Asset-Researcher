"""The screen as it stood on a past day.

The Analysis view tests a ranking against what prices did afterwards.
That is only a test if the ranking is built from what could have been
known on the day: figures filed by then, that day's close, the trades
insiders had reported by then, and a share count and a price that
describe the same share. Each of those is pinned here.
"""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from asset_screener import history, insiders
from asset_screener.concepts import load_concepts
from asset_screener.engine import build_panel, later_splits
from asset_screener.library import load_library
from asset_screener.store import Store
from tests.screener_factory import growing_company, store_with, year_fact, year_of_facts
from tests.test_screener_market import _store_with_trades

LIBRARY = load_library()
DILUTED = "WeightedAverageNumberOfDilutedSharesOutstanding"
EPS = "EarningsPerShareDiluted"


def daily(first: str, last: str, start: float, step: float = 0.0):
    """One close for every day from `first` to `last`."""
    day, stop, bars, close = date.fromisoformat(first), date.fromisoformat(last), [], start
    while day <= stop:
        bars.append((day.isoformat(), close, 1000.0))
        day += timedelta(days=1)
        close += step
    return bars


def store_with_prices(companies: dict[str, dict]) -> Store:
    store = store_with(companies)
    for ticker, spec in companies.items():
        if "bars" in spec:
            store.replace_prices(ticker, spec["bars"])
    return store


def test_a_past_panel_reads_only_what_was_filed_and_that_days_close():
    """Fiscal 2025 is filed in February 2026. Asked for the summer of
    2025, the panel must be standing on fiscal 2024 and on the close of
    the day asked for, not on the quote held today."""
    store = store_with_prices({"GROW": {
        "facts": growing_company(0.10), "price": 99.0,
        "bars": daily("2025-01-01", "2026-02-27", 20.0, 0.1),
    }})
    then = build_panel(store, LIBRARY, as_of="2025-06-30", historical=True)
    close = 20.0 + 0.1 * (date(2025, 6, 30) - date(2025, 1, 1)).days
    assert then.values["market_cap"]["GROW"] == pytest.approx(close * 100)
    earned_2024 = 152 / 1.10
    assert then.values["pe"]["GROW"] == pytest.approx(close * 100 / earned_2024)
    with pytest.raises(ValueError):
        build_panel(store, LIBRARY, historical=True)
    now = build_panel(store, LIBRARY, as_of=None)
    assert now.values["market_cap"]["GROW"] == pytest.approx(99.0 * 100)
    assert now.values["pe"]["GROW"] == pytest.approx(99.0 * 100 / 152)


def split_five_for_one():
    """Years to 2024 on 100 shares; a 10-K for 2025, filed February
    2026, on 500 and restating 2024 and 2023 beside it."""
    rows = [r for year in range(2019, 2025) for r in year_of_facts(year, shares=100)]
    rows += year_of_facts(2025, shares=500)
    after = {"filed": "2026-02-14", "accn": "acc-2026-02-14"}
    for year in (2023, 2024):
        rows += [
            year_fact("shares_diluted", DILUTED, year, 500, **after),
            year_fact("eps_diluted", EPS, year, 152 / 500, **after),
        ]
    return rows


def test_a_split_since_the_day_is_undone_in_that_days_price():
    """KLA split ten for one in 2026. A stored close from 2025 is already
    divided by ten; the share count filed in 2025 is not. Multiplied
    together as they stand, the company is a tenth of its size."""
    store = store_with_prices({"SPLT": {
        "facts": split_five_for_one(), "price": 30.0,
        # as a provider stores it: every close on today's shares
        "bars": daily("2025-01-01", "2026-02-27", 30.0),
    }})
    concepts = load_concepts()
    assert later_splits(store.facts(1), concepts, "2025-06-30") == pytest.approx(5.0)
    assert later_splits(store.facts(1), concepts, "2026-02-20") == 1.0
    then = build_panel(store, LIBRARY, as_of="2025-06-30", historical=True)
    assert then.values["market_cap"]["SPLT"] == pytest.approx(30.0 * 5 * 100)
    now = build_panel(store, LIBRARY)
    assert now.values["market_cap"]["SPLT"] == pytest.approx(30.0 * 500)


def test_a_count_known_to_be_short_gives_no_past_market_value():
    store = store_with_prices({"TWOC": {
        "facts": growing_company(0.05), "price": 50.0,
        "bars": daily("2025-01-01", "2026-02-27", 50.0),
    }})
    trusted = build_panel(store, LIBRARY, as_of="2025-06-30", historical=True)
    assert trusted.values["market_cap"]["TWOC"] == pytest.approx(5000.0)
    doubted = build_panel(store, LIBRARY, as_of="2025-06-30", historical=True, distrust=frozenset({"TWOC"}))
    assert doubted.values["market_cap"]["TWOC"] is None
    assert doubted.values["pe"]["TWOC"] is None
    # what does not rest on the price is still there
    assert doubted.values["gross_margin"]["TWOC"] == pytest.approx(0.4)


def test_the_count_is_short_where_the_provider_disagrees():
    store = store_with_prices({
        "FULL": {"facts": growing_company(0.05), "price": 50.0},
        "HALF": {"facts": growing_company(0.05), "price": 50.0},
    })
    store.set_reference_cap("FULL", 5100.0, "2026-02-27", "test")
    store.set_reference_cap("HALF", 10000.0, "2026-02-27", "test")
    assert history.count_is_short(build_panel(store, LIBRARY)) == frozenset({"HALF"})


def test_a_year_ago_is_a_year_before_the_last_price():
    store = store_with_prices({
        "RISE": {"facts": growing_company(0.10), "price": 30.0,
                 "bars": daily("2025-01-01", "2026-02-27", 20.0, 0.1)},
        "FLAT": {"facts": growing_company(0.02), "price": 40.0,
                 "bars": daily("2025-01-01", "2026-02-27", 40.0)},
        "LATE": {"facts": growing_company(0.02), "price": 40.0,
                 "bars": daily("2025-09-01", "2026-02-27", 40.0)},
    })
    panel = build_panel(store, LIBRARY)
    then = history.year_ago(store, LIBRARY, panel)
    assert (then["as_of"], then["end"]) == ("2025-02-27", "2026-02-27")
    start = 20.0 + 0.1 * (date(2025, 2, 27) - date(2025, 1, 1)).days
    assert then["returns"]["RISE"] == pytest.approx((start + 36.5) / start - 1)
    assert then["returns"]["FLAT"] == pytest.approx(0.0)
    assert "LATE" not in then["returns"], "it had no price a year ago"
    assert then["values"]["market_cap"]["RISE"] == pytest.approx(start * 100)
    # fiscal 2024 was filed on 14 February 2025, thirteen days before
    assert then["values"]["pe"]["RISE"] == pytest.approx(start * 100 / (152 / 1.10))
    assert "LATE" not in then["values"]["market_cap"]


def test_less_than_a_year_of_prices_is_no_test_at_all():
    store = store_with_prices({"NEWP": {
        "facts": growing_company(0.10), "price": 30.0,
        "bars": daily("2025-09-01", "2026-02-27", 20.0),
    }})
    assert history.year_ago(store, LIBRARY, build_panel(store, LIBRARY)) is None
    bare = store_with({"NONE": {"facts": growing_company(0.10), "price": 30.0}})
    assert history.year_ago(bare, LIBRARY, build_panel(bare, LIBRARY)) is None


def test_a_trade_reported_after_the_day_is_not_known_on_it():
    store = _store_with_trades("2024-01-01")
    seen = insiders.insider_scalars(store, 7, date(2026, 1, 31), as_of="2026-01-31")
    assert seen["insider_buyers_12m"] == 1, "the February purchase had not happened"
    assert seen["insider_net_value_12m"] == 1000 * 20 - 200 * 30
    assert insiders.insider_scalars(store, 7, date(2026, 3, 1))["insider_buyers_12m"] == 2


# ------------------------------------------------- what the notes have said

def _note(finding: str) -> str:
    return (
        '<div class="ar-summary"><p>At 23 times free cash flow the price requires '
        "6.8% annual growth.</p><p>Where this departs from consensus, at high "
        f"confidence: {finding} A second sentence that is not the finding.</p></div>"
    )


def test_a_notes_finding_is_read_out_of_the_sealed_notes(tmp_path, monkeypatch):
    from asset_researcher.hosting import samples
    from asset_screener import notes

    sealed = tmp_path / "notes.enc"
    sealed.write_bytes(samples.pack(
        {"grow": _note("The margin is real and the growth is not."),
         "gone": _note("Nobody ranks this one.")},
        {"grow": "GROW CORP (GROW)", "gone": "GONE CORP (GONE)"}, "a-key",
    ))
    monkeypatch.setattr(samples, "SAMPLES_PATH", sealed)
    found = notes.research_notes({"GROW", "STDY"}, key="a-key")
    assert list(found) == ["GROW"], "a note on a company the screen does not hold is left out"
    assert found["GROW"]["finding"] == "The margin is real and the growth is not."
    assert found["GROW"]["title"] == "GROW CORP (GROW)"
    # Without the key, or with the wrong one, there are no notes: not an error.
    assert notes.research_notes({"GROW"}, key="") == {}
    assert notes.research_notes({"GROW"}, key="not-the-key") == {}
