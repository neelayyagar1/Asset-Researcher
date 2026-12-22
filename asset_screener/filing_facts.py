"""Facts read from a filing itself, where the SEC's fact feed lacks them.

The screen reads `companyfacts`, the SEC's own extraction of every
XBRL fact a company has filed. For most filers it is complete within a
day. For some it is not: on 22 December 2026 the feed held nothing from
Citigroup after its 10-K, and nothing after March from NextEra, Duke,
Southern, Prologis and twenty-odd other utilities and REITs - though
each had filed two further 10-Qs, on time, with the facts in them. Their
trailing figures were six to nine months old beside a price from today,
and nothing on the page said so.

The facts are in the filing. Every 10-Q and 10-K carries an XBRL
instance document, and this module reads the consolidated figures out
of it - the ones with no dimension attached, which is the same rule the
feed applies - and puts them into the payload in the feed's own shape,
so everything downstream treats them exactly as it treats the rest.

It supplements; it never overrides. A filing the feed already covers is
left alone.
"""

from __future__ import annotations

from datetime import date, timedelta

from lxml import etree

from asset_screener.store import FilingRow

_XBRLI = "http://www.xbrl.org/2003/instance"
_XBRLDI = "http://xbrl.org/2006/xbrldi"
_NS = {"xbrli": _XBRLI, "xbrldi": _XBRLDI}

# Linkbases and the rendering summary sit beside the instance and are
# also XML. The instance is the one that is none of these.
_NOT_INSTANCE = ("_cal.xml", "_def.xml", "_lab.xml", "_pre.xml")

SUPPLEMENT_FORMS = ("10-Q", "10-K")
# How far back a filing is looked for. A year of quarters and the annual
# report before them: what a trailing-twelve-month figure is built from.
LOOKBACK_DAYS = 460


def _taxonomy(namespace: str) -> str | None:
    if "fasb.org/us-gaap/" in namespace:
        return "us-gaap"
    if "xbrl.sec.gov/dei/" in namespace:
        return "dei"
    return None


def _measure(node) -> str:
    text = (node.text or "").strip()
    name = text.split(":")[-1]
    return name.upper() if text.lower().startswith("iso4217:") else name


def _units(root) -> dict[str, str]:
    """Unit id -> the feed's name for it: USD, shares, USD/shares, pure."""
    out = {}
    for unit in root.findall("xbrli:unit", _NS):
        divide = unit.find("xbrli:divide", _NS)
        if divide is None:
            measure = unit.find("xbrli:measure", _NS)
            if measure is not None:
                out[unit.get("id")] = _measure(measure)
            continue
        top = divide.find("xbrli:unitNumerator/xbrli:measure", _NS)
        bottom = divide.find("xbrli:unitDenominator/xbrli:measure", _NS)
        if top is not None and bottom is not None:
            out[unit.get("id")] = f"{_measure(top)}/{_measure(bottom)}"
    return out


def _contexts(root) -> dict[str, tuple[str, str]]:
    """Context id -> (start, end) for contexts with no dimension.

    A dimension marks a part of the company: a segment, a subsidiary, a
    class of share. The consolidated figure is the one without any.
    """
    out = {}
    for context in root.findall("xbrli:context", _NS):
        entity = context.find("xbrli:entity", _NS)
        if entity is not None and entity.find("xbrli:segment", _NS) is not None:
            continue
        if context.find("xbrli:scenario", _NS) is not None:
            continue
        period = context.find("xbrli:period", _NS)
        if period is None:
            continue
        instant = period.findtext("xbrli:instant", None, _NS)
        if instant:
            out[context.get("id")] = ("", instant.strip()[:10])
            continue
        start = period.findtext("xbrli:startDate", None, _NS)
        end = period.findtext("xbrli:endDate", None, _NS)
        if start and end:
            out[context.get("id")] = (start.strip()[:10], end.strip()[:10])
    return out


def parse_instance(
    xml: bytes | str, wanted: set[tuple[str, str]] | None = None
) -> list[dict]:
    """The consolidated numeric facts in one XBRL instance document.

    Each is {taxonomy, tag, unit, start, end, val}; `start` is "" for a
    balance. `wanted` limits the result to those (taxonomy, tag) pairs.
    A document that cannot be read yields nothing.
    """
    if isinstance(xml, str):
        xml = xml.encode("utf-8")
    try:
        root = etree.fromstring(xml, parser=etree.XMLParser(
            resolve_entities=False, no_network=True, huge_tree=False,
        ))
    except etree.XMLSyntaxError:
        return []
    if root is None:
        return []
    contexts = _contexts(root)
    units = _units(root)
    seen: set[tuple] = set()
    facts = []
    for node in root:
        if not isinstance(node.tag, str) or not node.tag.startswith("{"):
            continue
        namespace, _, tag = node.tag[1:].partition("}")
        taxonomy = _taxonomy(namespace)
        if taxonomy is None or (wanted is not None and (taxonomy, tag) not in wanted):
            continue
        period = contexts.get(node.get("contextRef") or "")
        unit = units.get(node.get("unitRef") or "")
        if period is None or unit is None:
            continue
        try:
            value = float((node.text or "").strip())
        except ValueError:
            continue
        key = (taxonomy, tag, unit, period[0], period[1], value)
        if key in seen:
            continue
        seen.add(key)
        facts.append({
            "taxonomy": taxonomy, "tag": tag, "unit": unit,
            "start": period[0], "end": period[1], "val": value,
        })
    return facts


def accessions_in(payload: dict) -> set[str]:
    """Every filing the feed has at least one fact from."""
    found = set()
    for tags in (payload.get("facts") or {}).values():
        for entry in tags.values():
            for raw_facts in (entry.get("units") or {}).values():
                for raw in raw_facts:
                    if raw.get("accn"):
                        found.add(raw["accn"])
    return found


def missing_filings(
    payload: dict, filings: list[FilingRow], today: date
) -> list[FilingRow]:
    """Recent periodic reports the feed has no fact from, oldest first."""
    covered = accessions_in(payload)
    cutoff = (today - timedelta(days=LOOKBACK_DAYS)).isoformat()
    return sorted(
        (f for f in filings
         if f.form in SUPPLEMENT_FORMS and f.filed >= cutoff and f.accn not in covered),
        key=lambda f: (f.filed, f.accn),
    )


def instance_name(index: dict) -> str | None:
    """The XBRL instance among a filing's documents, or None."""
    names = [
        item.get("name", "")
        for item in ((index.get("directory") or {}).get("item") or [])
    ]
    extracted = [n for n in names if n.endswith("_htm.xml")]
    if extracted:
        return extracted[0]
    plain = [
        n for n in names
        if n.endswith(".xml") and not n.endswith(_NOT_INSTANCE)
        and n != "FilingSummary.xml" and not (n.startswith("R") and n[1:-4].isdigit())
    ]
    return plain[0] if len(plain) == 1 else None


def merge(payload: dict, facts: list[dict], filing: FilingRow) -> int:
    """Add a filing's facts to a companyfacts payload, in its own shape."""
    taxonomies = payload.setdefault("facts", {})
    for fact in facts:
        raw = {
            "end": fact["end"], "val": fact["val"], "accn": filing.accn,
            "form": filing.form, "filed": filing.filed,
        }
        if fact["start"]:
            raw["start"] = fact["start"]
        (
            taxonomies.setdefault(fact["taxonomy"], {})
            .setdefault(fact["tag"], {"units": {}})
            .setdefault("units", {})
            .setdefault(fact["unit"], [])
            .append(raw)
        )
    return len(facts)


def supplement(
    payload: dict,
    filings: list[FilingRow],
    cik: int,
    wanted: set[tuple[str, str]],
    today: date,
    fetch_json,
    fetch_bytes,
) -> list[str]:
    """Fill the payload from each recent report the feed has nothing from.

    Returns one line per filing for the build log. `fetch_json` and
    `fetch_bytes` take a URL; a filing that cannot be fetched or read is
    reported and skipped, and the company keeps what the feed gave it.
    """
    log = []
    for filing in missing_filings(payload, filings, today):
        folder = (
            f"https://www.sec.gov/Archives/edgar/data/{cik}/"
            f"{filing.accn.replace('-', '')}"
        )
        try:
            name = instance_name(fetch_json(f"{folder}/index.json"))
            if name is None:
                log.append(f"{filing.form} filed {filing.filed}: no XBRL instance found")
                continue
            facts = parse_instance(fetch_bytes(f"{folder}/{name}"), wanted)
        except Exception as problem:  # noqa: BLE001 - reported, never fatal
            log.append(
                f"{filing.form} filed {filing.filed}: {type(problem).__name__}"
            )
            continue
        added = merge(payload, facts, filing)
        log.append(
            f"{filing.form} filed {filing.filed}: {added} facts read from "
            f"the filing, absent from the SEC's feed"
        )
    return log
