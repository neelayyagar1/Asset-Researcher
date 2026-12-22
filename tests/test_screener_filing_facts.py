"""Reading a filing's own XBRL where the SEC's fact feed lacks it.

The instance below is a cut-down 10-Q in the shape EDGAR serves: one
consolidated figure and one for a subsidiary under the same tag, which
is the distinction the whole module rests on.
"""

from __future__ import annotations

from datetime import date

from asset_screener import filing_facts
from asset_screener.concepts import load_concepts
from asset_screener.ingest import extract_facts
from asset_screener.store import FilingRow

TODAY = date(2026, 12, 22)

INSTANCE = b"""<?xml version="1.0" encoding="UTF-8"?>
<xbrl xmlns="http://www.xbrl.org/2003/instance"
      xmlns:xbrldi="http://xbrl.org/2006/xbrldi"
      xmlns:us-gaap="http://fasb.org/us-gaap/2025"
      xmlns:dei="http://xbrl.sec.gov/dei/2025"
      xmlns:co="http://example.com/20260930"
      xmlns:iso4217="http://www.xbrl.org/2003/iso4217">
  <context id="ytd"><entity><identifier scheme="x">1</identifier></entity>
    <period><startDate>2026-01-01</startDate><endDate>2026-09-30</endDate></period></context>
  <context id="ytd_sub"><entity><identifier scheme="x">1</identifier>
    <segment><xbrldi:explicitMember dimension="dei:LegalEntityAxis">co:SubMember</xbrldi:explicitMember></segment></entity>
    <period><startDate>2026-01-01</startDate><endDate>2026-09-30</endDate></period></context>
  <context id="now"><entity><identifier scheme="x">1</identifier></entity>
    <period><instant>2026-09-30</instant></period></context>
  <unit id="usd"><measure>iso4217:USD</measure></unit>
  <unit id="shares"><measure>shares</measure></unit>
  <unit id="eps"><divide><unitNumerator><measure>iso4217:USD</measure></unitNumerator>
    <unitDenominator><measure>shares</measure></unitDenominator></divide></unit>
  <us-gaap:Revenues contextRef="ytd" unitRef="usd" decimals="-6">7069000000</us-gaap:Revenues>
  <us-gaap:Revenues contextRef="ytd" unitRef="usd" decimals="-6">7069000000</us-gaap:Revenues>
  <us-gaap:Revenues contextRef="ytd_sub" unitRef="usd" decimals="-6">5787000000</us-gaap:Revenues>
  <us-gaap:Assets contextRef="now" unitRef="usd" decimals="-6">245052000000</us-gaap:Assets>
  <us-gaap:EarningsPerShareDiluted contextRef="ytd" unitRef="eps" decimals="2">4.82</us-gaap:EarningsPerShareDiluted>
  <dei:EntityCommonStockSharesOutstanding contextRef="now" unitRef="shares" decimals="0">2097306049</dei:EntityCommonStockSharesOutstanding>
  <co:SomethingOfItsOwn contextRef="ytd" unitRef="usd" decimals="-6">5</co:SomethingOfItsOwn>
  <dei:EntityRegistrantName contextRef="ytd">Example Energy, Inc.</dei:EntityRegistrantName>
</xbrl>"""

Q3 = FilingRow("0000000001-26-000081", "10-Q", "2026-10-21", period="2026-09-30")


def _by_tag(facts):
    return {f["tag"]: f for f in facts}


def test_the_consolidated_figure_is_read_and_the_subsidiarys_is_not():
    facts = filing_facts.parse_instance(INSTANCE)
    revenue = [f for f in facts if f["tag"] == "Revenues"]
    assert revenue == [{
        "taxonomy": "us-gaap", "tag": "Revenues", "unit": "USD",
        "start": "2026-01-01", "end": "2026-09-30", "val": 7069000000.0,
    }]


def test_units_and_periods_come_out_in_the_feeds_own_vocabulary():
    facts = _by_tag(filing_facts.parse_instance(INSTANCE))
    assert facts["Assets"]["start"] == "" and facts["Assets"]["end"] == "2026-09-30"
    assert facts["EarningsPerShareDiluted"]["unit"] == "USD/shares"
    assert facts["EntityCommonStockSharesOutstanding"]["unit"] == "shares"
    assert facts["EntityCommonStockSharesOutstanding"]["taxonomy"] == "dei"


def test_the_companys_own_tags_and_its_text_are_left_out():
    tags = set(_by_tag(filing_facts.parse_instance(INSTANCE)))
    assert "SomethingOfItsOwn" not in tags and "EntityRegistrantName" not in tags


def test_only_the_tags_asked_for_are_returned():
    facts = filing_facts.parse_instance(INSTANCE, {("us-gaap", "Assets")})
    assert [f["tag"] for f in facts] == ["Assets"]


def test_a_document_that_is_not_xml_yields_nothing():
    assert filing_facts.parse_instance(b"<html>503 Service Unavailable") == []
    assert filing_facts.parse_instance(b"") == []


def test_an_entity_bomb_in_an_instance_is_not_expanded():
    bomb = (b'<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "aaaaaaaaaa">'
            b'<!ENTITY b "&a;&a;&a;&a;&a;&a;&a;&a;&a;&a;">]>'
            b'<xbrl xmlns="http://www.xbrl.org/2003/instance">&b;</xbrl>')
    assert filing_facts.parse_instance(bomb) == []


def _feed(accn="0000000001-26-000031"):
    return {"facts": {"us-gaap": {"Revenues": {"units": {"USD": [
        {"start": "2026-01-01", "end": "2026-03-31", "val": 2000000000,
         "accn": accn, "form": "10-Q", "filed": "2026-04-23"},
    ]}}}}}


def test_a_report_the_feed_has_nothing_from_is_the_one_to_fetch():
    q1 = FilingRow("0000000001-26-000031", "10-Q", "2026-04-23")
    old = FilingRow("0000000001-24-000009", "10-Q", "2024-04-23")
    proxy = FilingRow("0000000001-26-000040", "8-K", "2026-05-01")
    missing = filing_facts.missing_filings(_feed(), [Q3, q1, old, proxy], TODAY)
    assert missing == [Q3]


def test_the_instance_is_told_apart_from_the_linkbases_beside_it():
    index = {"directory": {"item": [{"name": n} for n in (
        "nee-20260930.htm", "nee-20260930_cal.xml", "nee-20260930_def.xml",
        "nee-20260930_htm.xml", "nee-20260930_lab.xml", "nee-20260930_pre.xml",
        "FilingSummary.xml", "R1.htm",
    )]}}
    assert filing_facts.instance_name(index) == "nee-20260930_htm.xml"
    older = {"directory": {"item": [{"name": n} for n in (
        "abc-20110930.xml", "abc-20110930_cal.xml", "abc-20110930_lab.xml",
        "FilingSummary.xml", "R2.xml",
    )]}}
    assert filing_facts.instance_name(older) == "abc-20110930.xml"
    assert filing_facts.instance_name({"directory": {"item": []}}) is None


def test_a_missing_quarter_reaches_the_store_as_if_the_feed_had_carried_it():
    payload = _feed()
    served = {
        "https://www.sec.gov/Archives/edgar/data/1/000000000126000081/index.json":
            {"directory": {"item": [{"name": "co-20260930_htm.xml"}]}},
    }
    log = filing_facts.supplement(
        payload, [Q3], 1, {("us-gaap", "Revenues")}, TODAY,
        served.__getitem__, lambda url: INSTANCE,
    )
    assert log == ["10-Q filed 2026-10-21: 1 facts read from the filing, "
                   "absent from the SEC's feed"]
    rows = extract_facts(payload, load_concepts(), TODAY).facts
    assert {(r.end, r.value, r.accn) for r in rows if r.metric == "revenue"} == {
        ("2026-03-31", 2000000000.0, "0000000001-26-000031"),
        ("2026-09-30", 7069000000.0, Q3.accn),
    }


def test_a_filing_that_cannot_be_fetched_is_reported_and_nothing_else_changes():
    payload = _feed()

    def refuse(url):
        raise ConnectionError(url)

    log = filing_facts.supplement(payload, [Q3], 1, set(), TODAY, refuse, refuse)
    assert log == ["10-Q filed 2026-10-21: ConnectionError"]
    assert payload == _feed()
