"""Price analytics, short interest and insider transactions.

All on series written out here. The one network-shaped test replaces
`requests.get` and checks what would have been sent.
"""

from __future__ import annotations

import math
from datetime import date, timedelta

import pytest

from asset_screener import insiders, market
from asset_screener.store import Store


def _days(n: int, start=date(2025, 1, 1)) -> list[str]:
    return [(start + timedelta(days=i)).isoformat() for i in range(n)]


def _series(closes: list[float]) -> list[tuple[str, float]]:
    return list(zip(_days(len(closes)), closes))


def test_momentum_leaves_out_the_last_month():
    """Twelve months less the last: the most recent month tends to
    reverse, so it is measured from 252 sessions ago to 21 ago."""
    closes = [100.0] * 280
    closes[-253] = 100.0
    closes[-22] = 150.0
    closes[-1] = 75.0
    out = market.analyse_prices({"A": _series(closes), "B": _series([50.0] * 280)})
    assert out["A"]["mom_12_1"] == pytest.approx(0.5)
    assert out["A"]["ret_12m"] == pytest.approx(-0.25)
    assert out["A"]["ret_1m"] == pytest.approx(-0.5)


def test_too_little_history_is_missing_not_annualised_from_a_month():
    out = market.analyse_prices({"A": _series([100.0 + i for i in range(30)])})
    assert out["A"]["vol_1y"] is None
    assert out["A"]["ret_12m"] is None
    assert out["A"]["ret_1m"] is not None


def test_volatility_is_annualised_daily_dispersion():
    closes = [100.0]
    for i in range(260):
        closes.append(closes[-1] * (1.01 if i % 2 else 1 / 1.01))
    out = market.analyse_prices({"A": _series(closes)})
    assert out["A"]["vol_1y"] == pytest.approx(math.log(1.01) * math.sqrt(252), rel=0.02)


def test_drawdown_and_distance_from_high():
    closes = [100.0] * 200 + [200.0] * 30 + [100.0] * 30
    out = market.analyse_prices({"A": _series(closes)})
    assert out["A"]["max_drawdown_1y"] == pytest.approx(-0.5)
    assert out["A"]["pct_from_high"] == pytest.approx(-0.5)


def test_beta_is_against_the_universe_itself():
    """A stock that moves twice as far as the rest has a beta well above
    one, and the measure needs no index."""
    calm, wild = [100.0], [100.0]
    for i in range(300):
        step = 0.01 if i % 3 else -0.012
        calm.append(calm[-1] * (1 + step))
        wild.append(wild[-1] * (1 + 2 * step))
    history = {f"C{i}": _series(calm) for i in range(9)}
    history["W"] = _series(wild)
    out = market.analyse_prices(history)
    assert out["W"]["beta_universe"] > 1.5
    assert out["C0"]["beta_universe"] < 1.0


def test_a_single_bar_is_not_a_history():
    assert market.analyse_prices({"A": [("2026-01-02", 10.0)]}) == {}
    assert market.analyse_prices({}) == {}


def _run(start: date, closes: list[float]) -> list[tuple[str, float, float | None]]:
    """One bar per weekday from `start`."""
    bars, day = [], start
    for close in closes:
        while day.weekday() > 4:
            day += timedelta(days=1)
        bars.append((day.isoformat(), close, 1000.0))
        day += timedelta(days=1)
    return bars


def test_a_reused_symbol_keeps_only_the_security_that_trades_today():
    # BNY, as the provider served it: a bond fund at ten dollars, a hole
    # of three months, then a bank at a hundred and thirty-nine.
    fund = _run(date(2026, 1, 5), [10.1, 10.2, 10.2])
    bank = _run(date(2026, 5, 21), [138.98, 139.15, 141.05])
    assert market.unbroken_run(fund + bank) == bank


def test_a_long_weekend_is_not_a_hole():
    bars = [("2026-07-02", 50.0, None), ("2026-07-06", 51.0, None)]
    assert market.unbroken_run(bars) == bars
    assert market.unbroken_run([]) == []


def test_a_renamed_company_gets_its_earlier_history_back():
    former = _run(date(2026, 5, 11), [130.0, 132.0, 134.0, 135.0, 136.0, 137.0, 137.1, 137.16])
    current = _run(date(2026, 5, 21), [138.98, 139.15])
    joined, problem = market.join_former(current, former)
    assert problem is None
    assert joined == former + current
    assert [day for day, _, _ in joined] == sorted(day for day, _, _ in joined)


def test_a_former_symbol_that_overlaps_gives_up_only_what_came_before():
    # The old symbol may itself have been reused since.
    former = _run(date(2026, 5, 18), [136.0, 137.0, 137.16, 9.0, 9.1])
    current = _run(date(2026, 5, 21), [138.98, 139.15])
    joined, problem = market.join_former(current, former)
    assert problem is None
    assert [close for _, close, _ in joined] == [136.0, 137.0, 137.16, 138.98, 139.15]


def test_a_wrong_former_symbol_is_refused_and_says_why():
    current = _run(date(2026, 5, 21), [138.98, 139.15])
    stale, problem = market.join_former(current, _run(date(2026, 1, 5), [137.0, 137.2]))
    assert stale == current and "days before" in problem
    other, problem = market.join_former(current, _run(date(2026, 5, 18), [10.1, 10.2, 10.2]))
    assert other == current and "10.20" in problem and "138.98" in problem
    none, problem = market.join_former(current, [])
    assert none == current and problem


def test_every_former_symbol_on_file_names_a_company_in_the_universe():
    from asset_screener.universe import load_former_tickers, load_universe

    tickers = {ticker for ticker, _ in load_universe()}
    former = load_former_tickers()
    assert former
    for now, was in former.items():
        assert now in tickers
        assert was not in tickers, f"{was} is itself a current constituent"


def test_the_build_trims_a_reused_symbol_and_joins_the_former_one(monkeypatch, tmp_path):
    fund = _run(date(2026, 1, 5), [10.1, 10.2])
    bank = _run(date(2026, 5, 21), [138.98, 139.15])
    old = _run(date(2026, 5, 18), [136.0, 137.0, 137.16])
    served = {"BNY": fund + bank, "BK": old}
    monkeypatch.setenv("MASSIVE_API_KEY", "k")
    monkeypatch.setattr(market, "fetch_daily_bars", lambda t, *a: served[t])
    monkeypatch.setattr(market, "load_former_tickers", lambda: {"BNY": "BK"})
    monkeypatch.setattr(market.time, "sleep", lambda _: None)
    store = Store(tmp_path / "s.db")
    assert market.build_price_history(store, [("BNY", 1)], force=True) == 0
    assert [close for _, close in store.prices("BNY")] == [136.0, 137.0, 137.16, 138.98, 139.15]


def test_short_interest_reads_the_latest_settlement_and_its_change():
    store = Store(":memory:")
    store.upsert_short_interest([
        ("AAA", "2026-01-15", 100.0, 50.0, 2.0),
        ("AAA", "2026-01-30", 120.0, 40.0, 3.0),
        ("BBB", "2026-01-30", 10.0, None, None),
    ])
    out = market.short_scalars(store, ["AAA", "BBB", "CCC"])
    assert out["AAA"]["short_shares"] == 120.0
    assert out["AAA"]["short_shares_change"] == pytest.approx(0.2)
    assert out["BBB"]["short_shares_change"] is None
    assert "CCC" not in out


def test_the_price_key_travels_in_a_header_never_in_the_url(monkeypatch):
    """A key in a URL reaches every log and exception that records one."""
    seen = {}

    class Reply:
        status_code, ok = 200, True

        def json(self):
            return {"results": [{"t": 1767225600000, "c": 12.5, "v": 9}]}

    def fake_get(url, params=None, headers=None, timeout=None):
        seen.update(url=url, params=params, headers=headers)
        return Reply()

    monkeypatch.setattr(market.requests, "get", fake_get)
    bars = market.fetch_daily_bars("BRK-B", date(2025, 1, 1), date(2026, 1, 1), "SECRET")
    assert bars and bars[0][1] == 12.5
    assert bars[0][0] == "2026-01-01", "a bar is dated in UTC, not the laptop's zone"
    assert "SECRET" not in seen["url"] and "SECRET" not in str(seen["params"])
    assert seen["headers"]["Authorization"] == "Bearer SECRET"
    assert "/BRK.B/" in seen["url"], "the exchange writes the class with a dot"


def test_a_bar_stamped_early_in_the_utc_day_keeps_its_trading_day(monkeypatch):
    """The provider stamps a session at 02:00 UTC. Read in New York time
    that is the evening before, and Monday's close landed on Sunday."""
    class Reply:
        status_code, ok = 200, True

        def json(self):
            return {"results": [{"t": 1797818400000, "c": 342.01}]}

    monkeypatch.setattr(market.requests, "get", lambda *a, **k: Reply())
    bars = market.fetch_daily_bars("AAPL", date(2026, 12, 1), date(2026, 12, 22), "k")
    assert bars == [("2026-12-21", 342.01, None)]


def test_a_rejected_key_is_reported_without_repeating_it(monkeypatch):
    class Reply:
        status_code, ok, text = 403, False, "forbidden SECRET"

    monkeypatch.setattr(market.requests, "get", lambda *a, **k: Reply())
    with pytest.raises(market.MarketDataError) as caught:
        market.fetch_daily_bars("AAPL", date(2025, 1, 1), date(2026, 1, 1), "SECRET")
    assert "SECRET" not in str(caught.value)
    assert "MASSIVE_API_KEY" in str(caught.value)


def test_without_a_key_the_price_build_stops_and_says_how_to_get_one(monkeypatch, capsys):
    monkeypatch.delenv("MASSIVE_API_KEY", raising=False)
    monkeypatch.setattr("dotenv.load_dotenv", lambda *a, **k: False)
    assert market.build_price_history(Store(":memory:"), [("AAPL", 1)]) == 1
    assert "MASSIVE_API_KEY" in capsys.readouterr().out


# ---------------------------------------------------------------- insiders

FORM4 = """<?xml version="1.0"?>
<ownershipDocument>
  <aff10b5One>{planned}</aff10b5One>
  <reportingOwner>
    <reportingOwnerId><rptOwnerName>{owner}</rptOwnerName></reportingOwnerId>
    <reportingOwnerRelationship>
      <isDirector>{director}</isDirector><isOfficer>{officer}</isOfficer>
      <officerTitle>{title}</officerTitle>
    </reportingOwnerRelationship>
  </reportingOwner>
  <nonDerivativeTable>
    <nonDerivativeTransaction>
      <transactionDate><value>2026-01-10</value></transactionDate>
      <transactionCoding><transactionCode>{code}</transactionCode></transactionCoding>
      <transactionAmounts>
        <transactionShares><value>{shares}</value></transactionShares>
        <transactionPricePerShare><value>20</value></transactionPricePerShare>
        <transactionAcquiredDisposedCode><value>A</value></transactionAcquiredDisposedCode>
      </transactionAmounts>
      <postTransactionAmounts>
        <sharesOwnedFollowingTransaction><value>{after}</value></sharesOwnedFollowingTransaction>
      </postTransactionAmounts>
    </nonDerivativeTransaction>
  </nonDerivativeTable>
</ownershipDocument>"""


def _form(owner="Pat Lee", title="Chief Executive Officer", officer=1, director=0,
          code="P", shares=1000, after=3000, planned=0):
    return FORM4.format(owner=owner, title=title, officer=officer,
                        director=director, code=code, shares=shares,
                        after=after, planned=planned)


def test_a_form_4_is_read_for_who_what_and_how_much():
    rows = insiders.parse_form4(_form())
    assert len(rows) == 1
    row = rows[0]
    assert (row["owner"], row["code"], row["shares"]) == ("Pat Lee", "P", 1000.0)
    assert row["is_officer"] == 1 and row["officer_title"].startswith("Chief")
    assert row["shares_after"] == 3000.0 and row["price"] == 20.0


def test_a_malformed_filing_yields_nothing_rather_than_raising():
    assert insiders.parse_form4("<not xml") == []
    assert insiders.parse_form4("<ownershipDocument/>") == []
    assert insiders.parse_form4(b"") == []


def test_an_entity_bomb_is_not_expanded():
    bomb = ('<?xml version="1.0"?><!DOCTYPE d [<!ENTITY a "aaaaaaaaaa">'
            '<!ENTITY b "&a;&a;&a;&a;&a;&a;&a;&a;">]>'
            "<ownershipDocument><reportingOwner><reportingOwnerId>"
            "<rptOwnerName>&b;</rptOwnerName></reportingOwnerId>"
            "</reportingOwner></ownershipDocument>")
    assert insiders.parse_form4(bomb) == []


def test_the_ownership_document_is_lifted_out_of_a_full_submission():
    wrapped = (b"<SEC-DOCUMENT>header\n<XML>\n" + _form().split("?>", 1)[1].strip().encode()
               + b"\n</XML>\n</SEC-DOCUMENT>")
    xml = insiders.ownership_xml(wrapped)
    assert xml is not None and insiders.parse_form4(xml)[0]["owner"] == "Pat Lee"
    assert insiders.ownership_xml(b"no document here") is None
    assert insiders.ownership_xml(b"</ownershipDocument><ownershipDocument>") is None


def test_only_an_open_market_purchase_counts_as_buying():
    """An option exercise is compensation and a tax withholding is
    housekeeping. Neither is a view on the price."""
    bought = insiders.parse_form4(_form(code="P"))
    exercised = insiders.parse_form4(_form(code="M"))
    withheld = insiders.parse_form4(_form(code="F"))
    assert insiders.conviction(bought) > 0
    assert insiders.conviction(exercised) == 0
    assert insiders.conviction(withheld) == 0


def test_a_chief_executive_adding_to_a_stake_outweighs_a_director_topping_up():
    ceo = insiders.parse_form4(_form(shares=1000, after=3000))
    director = insiders.parse_form4(_form(
        title="", officer=0, director=1, shares=10, after=100000))
    assert insiders.conviction(ceo) > 100 * insiders.conviction(director)


def test_a_scheduled_plan_halves_what_a_purchase_says():
    free = insiders.conviction(insiders.parse_form4(_form(planned=0)))
    planned = insiders.conviction(insiders.parse_form4(_form(planned=1)))
    assert planned == pytest.approx(free / 2)


def _store_with_trades(covered_from: str) -> Store:
    store = Store(":memory:")
    store.set_meta("insiders_from:7", covered_from)
    store.replace_insider_transactions(7, [
        (7, "a1", 0, "2026-01-12", "2026-01-10", "Pat Lee", 1, 0, "CEO", "P", 1, 1000.0, 20.0, 3000.0, 0),
        (7, "a2", 0, "2026-02-12", "2026-02-10", "Sam Roe", 0, 1, "", "P", 1, 500.0, 22.0, 1500.0, 0),
        (7, "a3", 0, "2025-09-12", "2025-09-10", "Pat Lee", 1, 0, "CEO", "S", 0, 200.0, 30.0, 2000.0, 0),
        (7, "a4", 0, "2025-06-12", "2025-06-10", "Kim Poe", 1, 0, "CFO", "M", 1, 900.0, 5.0, 900.0, 0),
    ])
    return store


def test_insider_criteria_net_purchases_against_sales():
    out = insiders.insider_scalars(_store_with_trades("2025-01-01"), 7, date(2026, 3, 1))
    assert out["insider_net_value_12m"] == 1000 * 20 + 500 * 22 - 200 * 30
    assert out["insider_buyers_12m"] == 2
    assert out["insider_buyers_3m"] == 2
    assert out["insider_conviction"] > 0


def test_an_insider_window_shorter_than_a_year_reports_nothing():
    out = insiders.insider_scalars(_store_with_trades("2025-11-01"), 7, date(2026, 3, 1))
    assert all(value is None for value in out.values())


def test_a_company_with_no_insider_build_contributes_no_criteria():
    assert insiders.insider_scalars(Store(":memory:"), 7, date(2026, 3, 1)) == {}
