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
  <issuer><issuerCik>{issuer}</issuerCik></issuer>
  <aff10b5One>{planned}</aff10b5One>{joint}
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
        <transactionPricePerShare><value>20</value>{noted}</transactionPricePerShare>
        <transactionAcquiredDisposedCode><value>A</value></transactionAcquiredDisposedCode>
      </transactionAmounts>
      <postTransactionAmounts>
        <sharesOwnedFollowingTransaction><value>{after}</value></sharesOwnedFollowingTransaction>
      </postTransactionAmounts>
    </nonDerivativeTransaction>
  </nonDerivativeTable>
  <footnotes>{footnote}</footnotes>
</ownershipDocument>"""


def _form(owner="Pat Lee", title="Chief Executive Officer", officer=1, director=0,
          code="P", shares=1000, after=3000, planned=0, issuer="0000000007",
          joint="", footnote=""):
    note = f'<footnote id="F1">{footnote}</footnote>' if footnote else ""
    noted = '<footnoteId id="F1"/>' if footnote else ""
    return FORM4.format(footnote=note, noted=noted, owner=owner, title=title, officer=officer,
                        director=director, code=code, shares=shares,
                        after=after, planned=planned, issuer=issuer, joint=joint)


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
        (7, "a1", 0, "2026-01-12", "2026-01-10", "Pat Lee", 1, 0, "CEO", "P", 1, 1000.0, 20.0, 3000.0, 0, 0),
        (7, "a2", 0, "2026-02-12", "2026-02-10", "Sam Roe", 0, 1, "", "P", 1, 500.0, 22.0, 1500.0, 0, 0),
        (7, "a3", 0, "2025-09-12", "2025-09-10", "Pat Lee", 1, 0, "CEO", "S", 0, 200.0, 30.0, 2000.0, 0, 0),
        (7, "a4", 0, "2025-06-12", "2025-06-10", "Kim Poe", 1, 0, "CFO", "M", 1, 900.0, 5.0, 900.0, 0, 0),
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


# --- What a Form 4 does not say unless it is asked ---


def _trade(owner, officer, director, code="S", shares=100.0, price=50.0,
           day="2026-01-10", accn="x", line=0, title="", reinvested=0):
    return (7, accn, line, day, day, owner, officer, director, title, code,
            1 if code == "P" else 0, shares, price, 5000.0, 0, reinvested)


def _scalars(rows):
    store = Store(":memory:")
    store.set_meta("insiders_from:7", "2025-01-01")
    store.replace_insider_transactions(7, rows)
    return insiders.insider_scalars(store, 7, date(2026, 3, 1))


def test_a_large_holder_who_is_not_an_insider_is_not_insider_selling():
    """LS Power sold $2.6bn of NRG it had been paid in a deal. It filed
    a Form 4 because it held over ten percent; it ran nothing."""
    out = _scalars([
        _trade("LS Power Equity Advisors, LLC", 0, 0, shares=16_000_000, price=164.0),
        _trade("Chung Bruce", 1, 0, shares=20_000, price=155.0, accn="y", title="CFO"),
    ])
    assert out["insider_net_value_12m"] == -20_000 * 155.0


def test_a_large_holder_buying_is_not_an_insider_buying():
    out = _scalars([_trade("BERKSHIRE HATHAWAY INC", 0, 0, code="P", shares=7_500_000)])
    assert out["insider_buyers_12m"] == 0
    assert out["insider_net_value_12m"] == 0
    assert out["insider_conviction"] == 0


def test_the_same_sale_reported_by_two_joint_filers_is_one_sale():
    out = _scalars([
        _trade("SLTA IV (GP), L.L.C.", 0, 1, shares=155_479, price=176.5, accn="a"),
        _trade("SLTA V (GP), L.L.C.", 0, 1, shares=155_479, price=176.5, accn="b"),
    ])
    assert out["insider_net_value_12m"] == -155_479 * 176.5


def test_the_same_purchase_reported_jointly_is_one_buyer():
    out = _scalars([
        _trade("SANDS RICHARD", 0, 1, code="P", accn="a"),
        _trade("SANDS ROBERT", 0, 1, code="P", accn="b"),
    ])
    assert out["insider_buyers_12m"] == 1


def test_two_equal_lots_by_one_person_are_two_lots():
    out = _scalars([
        _trade("Pat Lee", 1, 0, accn="a", line=0),
        _trade("Pat Lee", 1, 0, accn="a", line=1),
    ])
    assert out["insider_net_value_12m"] == -2 * 100 * 50.0


def test_a_joint_form_is_the_insiders_wherever_they_are_listed():
    """A fund files first and its partner, a director, second."""
    fund = (
        "<reportingOwner><reportingOwnerId><rptOwnerName>Ridge LP"
        "</rptOwnerName></reportingOwnerId><reportingOwnerRelationship>"
        "<isTenPercentOwner>1</isTenPercentOwner></reportingOwnerRelationship>"
        "</reportingOwner>"
    )
    rows = insiders.parse_form4(_form(owner="Dana Hill", title="", officer=0,
                                      director=1, joint=fund))
    assert rows[0]["owner"] == "Dana Hill"
    assert rows[0]["is_director"] == 1 and rows[0]["is_officer"] == 0


def test_a_reinvested_dividend_filed_as_a_purchase_is_not_a_purchase():
    """Simon Property's directors, every quarter-end, in the footnote's
    own words."""
    rows = insiders.parse_form4(_form(footnote=(
        "Represents shares of common stock acquired through the reinvestment "
        "of dividends received on restricted stock awarded to the Reporting "
        "Person as non-cash compensation."
    )))
    assert rows[0]["code"] == "P" and rows[0]["reinvested"] == 1
    assert insiders.conviction(rows) == 0
    out = _scalars([_trade("GLASSCOCK LARRY C", 0, 1, code="P", reinvested=1)])
    assert out["insider_buyers_12m"] == 0 and out["insider_net_value_12m"] == 0


def test_every_lot_of_a_reinvestment_is_the_reinvestment():
    """Simon Property, 30 June 2026: 330 shares footnoted, then 54 and
    13 more on the same form and day with no footnote."""
    out = _scalars([
        _trade("GLASSCOCK LARRY C", 0, 1, code="P", shares=330, price=223.14,
               accn="f", line=0, reinvested=1),
        _trade("GLASSCOCK LARRY C", 0, 1, code="P", shares=54, price=224.92,
               accn="f", line=1),
        _trade("GLASSCOCK LARRY C", 0, 1, code="P", shares=13, price=223.10,
               accn="f", line=2),
    ])
    assert out["insider_buyers_12m"] == 0 and out["insider_net_value_12m"] == 0


def test_a_purchase_on_another_day_or_form_is_still_a_purchase():
    out = _scalars([
        _trade("LEWIS RANDALL J", 0, 1, code="P", accn="f", reinvested=1),
        _trade("LEWIS RANDALL J", 0, 1, code="P", shares=588, price=180.8,
               accn="g", day="2025-11-18"),
    ])
    assert out["insider_buyers_12m"] == 1
    assert out["insider_net_value_12m"] == 588 * 180.8


def test_a_footnote_about_something_else_leaves_a_purchase_a_purchase():
    rows = insiders.parse_form4(_form(footnote="The price is a weighted average."))
    assert rows[0]["reinvested"] == 0 and insiders.conviction(rows) > 0


def test_an_older_store_gains_the_new_column_in_place(tmp_path):
    import sqlite3

    path = tmp_path / "old.db"
    db = sqlite3.connect(path)
    db.execute(
        "CREATE TABLE insider_transactions (cik INTEGER NOT NULL, accn TEXT NOT NULL, "
        "line INTEGER NOT NULL, filed TEXT NOT NULL, transaction_date TEXT NOT NULL, "
        "owner TEXT NOT NULL, is_officer INTEGER NOT NULL DEFAULT 0, "
        "is_director INTEGER NOT NULL DEFAULT 0, officer_title TEXT NOT NULL DEFAULT '', "
        "code TEXT NOT NULL, acquired INTEGER NOT NULL, shares REAL NOT NULL, price REAL, "
        "shares_after REAL, planned INTEGER NOT NULL DEFAULT 0, PRIMARY KEY (cik, accn, line))"
    )
    db.execute("INSERT INTO insider_transactions VALUES "
               "(7,'a',0,'2026-01-12','2026-01-10','Pat Lee',1,0,'CEO','P',1,10,20,30,0)")
    db.commit(); db.close()
    from asset_screener.store import Store as Opened
    row = Opened(path).insider_transactions(7)[0]
    assert row["reinvested"] == 0 and row["owner"] == "Pat Lee"


def test_an_amended_line_replaces_the_line_it_corrects():
    """Phillips 66: a sale at $2,110,482 a share, amended to $211.0482."""
    from asset_screener.store import FilingRow

    store = Store(":memory:")
    store.set_meta("insiders_from:7", "2025-01-01")
    store.replace_filings(7, [
        FilingRow(accn="orig", form="4", filed="2026-01-12"),
        FilingRow(accn="fix", form="4/A", filed="2026-01-20"),
    ])
    store.replace_insider_transactions(7, [
        _trade("Sutherland Vanessa", 1, 0, shares=3523, price=2110482.0, accn="orig"),
        _trade("Sutherland Vanessa", 1, 0, shares=563, price=211.0082, accn="orig", line=1),
        _trade("Sutherland Vanessa", 1, 0, shares=3523, price=211.0482, accn="fix"),
    ])
    out = insiders.insider_scalars(store, 7, date(2026, 3, 1))
    assert out["insider_net_value_12m"] == pytest.approx(
        -(3523 * 211.0482 + 563 * 211.0082)
    )


def test_an_amendment_that_adds_a_trade_leaves_the_original_standing():
    rows = [
        dict(owner="Pat Lee", transaction_date="2026-01-10", code="S",
             shares=100.0, price=50.0, accn="orig"),
        dict(owner="Pat Lee", transaction_date="2026-01-10", code="S",
             shares=40.0, price=51.0, accn="fix"),
    ]
    assert insiders.without_superseded(rows, {"fix"}) == rows


def test_a_price_nowhere_near_the_days_close_is_not_a_price():
    typo = dict(price=2110482.0, transaction_date="2026-07-21")
    assert insiders.believable_price(typo, {"2026-07-21": 212.27}) is None
    # A stock that later split 26 for 1 was really sold at 26 times
    # today's adjusted close, and that stands.
    split = dict(price=5083.61, transaction_date="2025-11-17")
    assert insiders.believable_price(split, {"2025-11-17": 192.16}) == 5083.61
    # No close to judge by: the filed price is all there is.
    assert insiders.believable_price(typo, {}) == 2110482.0
    assert insiders.believable_price(dict(price=None, transaction_date="x"), {}) is None


def test_a_form_4_says_which_company_it_is_about():
    assert insiders.parse_form4(_form())[0]["issuer_cik"] == 7
    assert insiders.parse_form4(_form(issuer=""))[0]["issuer_cik"] is None


def test_a_form_where_the_company_is_the_owner_is_not_its_insiders(tmp_path):
    """A bank's trading desks file Form 4s on other companies' shares,
    and those sit in the bank's own filing index."""
    store, _ = _store_with_form4s(tmp_path, ["0001-26-000001", "0001-26-000002"])

    class Mixed(_Edgar):
        def fetch_bytes(self, url):
            super().fetch_bytes(url)
            other = url.endswith("000002.txt")
            return _form(issuer="0000000099" if other else "0000000007").encode()

    assert insiders.build_insider_transactions(store, Mixed(), [("ACME", 7)]) == 0
    assert {r["accn"] for r in store.insider_transactions(7)} == {"0001-26-000001"}


# --- The insider build does not call a company done with a filing unread ---


class _Edgar:
    """Serves Form 4 submissions, refusing the ones it is told to."""

    def __init__(self, refuse=()):
        self.refuse = set(refuse)
        self.asked: list[str] = []

    def fetch_bytes(self, url: str) -> bytes:
        from asset_researcher.sources.edgar.client import EdgarError

        accn = url.rsplit("/", 1)[1].removesuffix(".txt")
        self.asked.append(accn)
        if accn in self.refuse:
            raise EdgarError("503")
        return ("<SEC-DOCUMENT>" + _form() + "</SEC-DOCUMENT>").encode()


def _store_with_form4s(tmp_path, accns):
    from datetime import date

    from asset_screener.store import FilingRow, Store

    store = Store(tmp_path / "s.db")
    today = date.today().isoformat()
    store.replace_filings(7, [FilingRow(accn=a, form="4", filed=today) for a in accns])
    return store, today


def test_a_company_with_an_unread_filing_is_not_marked_as_built(tmp_path, capsys):
    store, today = _store_with_form4s(tmp_path, ["0001-26-000001", "0001-26-000002"])
    code = insiders.build_insider_transactions(
        store, _Edgar(refuse={"0001-26-000002"}), [("ACME", 7)]
    )
    assert code == 1
    assert store.get_meta("insiders_built:7") == ""
    assert store.get_meta("insiders_built") == ""
    said = capsys.readouterr().out
    assert "ACME" in said and "0001-26-000002" in said
    # What could be read is kept.
    assert {r["accn"] for r in store.insider_transactions(7)} == {"0001-26-000001"}


def test_the_next_run_reads_the_company_again_and_then_calls_it_built(tmp_path):
    store, today = _store_with_form4s(tmp_path, ["0001-26-000001", "0001-26-000002"])
    insiders.build_insider_transactions(
        store, _Edgar(refuse={"0001-26-000002"}), [("ACME", 7)]
    )
    client = _Edgar()
    assert insiders.build_insider_transactions(store, client, [("ACME", 7)]) == 0
    assert sorted(client.asked) == ["0001-26-000001", "0001-26-000002"]
    assert store.get_meta("insiders_built:7") == today
    assert store.get_meta("insiders_built") == today
    assert {r["accn"] for r in store.insider_transactions(7)} == {
        "0001-26-000001", "0001-26-000002",
    }
    # And a third run asks for nothing.
    again = _Edgar()
    insiders.build_insider_transactions(store, again, [("ACME", 7)])
    assert again.asked == []
