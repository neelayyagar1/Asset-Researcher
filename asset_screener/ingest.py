"""SEC payloads -> rows for the store. Pure functions, no network.

Two payloads per company, both free and both published by the SEC:

  companyfacts  every XBRL fact the filer has ever tagged
  submissions   who the filer is, and the index of what it has filed

Everything here is a transformation of those two documents, so all of it
is tested against small hand-written payloads rather than against the
network.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta

from asset_screener.concepts import Concept
from asset_screener.store import FactRow, FilingRow

# How far back each kind of fact is kept. Annual history is long because
# ten-year growth rates need eleven year-ends; sub-annual history is short
# because its only job is the trailing twelve months and the year-ago
# comparison, and it is two thirds of the volume.
ANNUAL_YEARS = 13
RECENT_YEARS = 3.5

ANNUAL_MIN_DAYS = 330
ANNUAL_MAX_DAYS = 400

# Forms worth indexing. Everything a criterion can be built on; the long
# tail (prospectus supplements run to thousands for a bank) is dropped.
FILING_FORMS = frozenset({
    "10-K", "10-K/A", "10-KT", "10-Q", "10-Q/A", "8-K", "8-K/A",
    "NT 10-K", "NT 10-Q", "DEF 14A", "4", "4/A",
    "SC 13D", "SC 13D/A", "SCHEDULE 13D", "SCHEDULE 13D/A",
})


def duration_days(start: str, end: str) -> int | None:
    try:
        return (date.fromisoformat(end) - date.fromisoformat(start)).days
    except ValueError:
        return None


def is_annual(start: str, end: str) -> bool:
    """A duration fact that actually spans a year.

    The form and fiscal-period labels on a fact describe the FILING it
    came in, not the fact. Realty Income tags ninety-day interest
    expense `form=10-K, fp=FY`, and a series built on the label mixes a
    $78m quarter with a $309m year. Only the dates say what a fact
    covers.
    """
    days = duration_days(start, end)
    return days is not None and ANNUAL_MIN_DAYS <= days <= ANNUAL_MAX_DAYS


@dataclass
class Extracted:
    facts: list[FactRow] = field(default_factory=list)
    # A currency other than USD that a monetary item was tagged in. Such an
    # item is refused, not converted: nothing downstream can price euros
    # against a dollar market capitalisation.
    foreign_currency: str = ""
    fiscal_year_ends: list[str] = field(default_factory=list)


def _is_currency(unit: str) -> bool:
    return len(unit) == 3 and unit.isalpha() and unit.isupper()


def _unit_facts(units: dict, wanted: str) -> tuple[list[dict], str]:
    """The facts in the wanted unit, and any currency that was refused."""
    if wanted in units:
        return units[wanted], ""
    if wanted == "USD":
        foreign = [u for u in units if _is_currency(u)]
        return [], (foreign[0] if foreign else "")
    if wanted == "USD/shares":
        foreign = [
            u for u in units
            if "/" in u and _is_currency(u.split("/")[0])
        ]
        return [], (foreign[0].split("/")[0] if foreign else "")
    return [], ""


def extract_facts(
    payload: dict,
    concepts: dict[str, Concept],
    today: date,
) -> Extracted:
    """Turn a companyfacts payload into point-in-time rows.

    Three reductions, in this order, none of which loses information a
    point-in-time query needs:

    1. Only tags a concept names.
    2. Only periods inside the retention windows.
    3. A period's value is kept when first filed, and again only when a
       later filing changes it. An unchanged comparative says nothing
       about what was known when.
    """
    out = Extracted()
    taxonomies = payload.get("facts", {})
    annual_cutoff = (today - timedelta(days=int(ANNUAL_YEARS * 365.25))).isoformat()
    recent_cutoff = (today - timedelta(days=int(RECENT_YEARS * 365.25))).isoformat()

    staged: dict[tuple[str, str, str, str], list[dict]] = {}
    year_ends: set[str] = set()

    for concept in concepts.values():
        tags = taxonomies.get(concept.taxonomy, {})
        for tag in concept.tags:
            entry = tags.get(tag)
            if not entry:
                continue
            raw_facts, refused = _unit_facts(entry.get("units", {}), concept.unit)
            if refused and not out.foreign_currency:
                out.foreign_currency = refused
            for raw in raw_facts:
                end = raw.get("end")
                value = raw.get("val")
                filed = raw.get("filed")
                if not end or value is None or not filed:
                    continue
                start = raw.get("start") or ""
                if concept.is_duration:
                    if not start:
                        continue
                    days = duration_days(start, end)
                    if days is None or days <= 0 or days > ANNUAL_MAX_DAYS:
                        continue
                    annual = days >= ANNUAL_MIN_DAYS
                    if annual:
                        if end < annual_cutoff:
                            continue
                        form = raw.get("form", "")
                        if form.startswith("10-K") or form in ("20-F", "40-F"):
                            year_ends.add(end)
                    elif end < recent_cutoff:
                        continue
                else:
                    if start:
                        continue  # a duration under a balance-sheet tag
                    if end < annual_cutoff:
                        continue
                staged.setdefault((concept.name, tag, start, end), []).append(raw)

    for (metric, tag, start, end), raws in staged.items():
        # A balance sheet is kept at every fiscal year-end in the window,
        # and at every date in the recent window. Old quarter-ends are the
        # bulk of the instants and nothing reads them.
        if not start and end < recent_cutoff and end not in year_ends:
            continue
        raws.sort(key=lambda r: (r["filed"], r.get("accn", "")))
        last_value = None
        for raw in raws:
            value = float(raw["val"])
            if last_value is not None and value == last_value:
                continue
            last_value = value
            out.facts.append(FactRow(
                metric=metric, tag=tag, start=start, end=end, value=value,
                filed=raw["filed"], accn=raw.get("accn", ""),
                form=raw.get("form", ""),
            ))

    out.fiscal_year_ends = sorted(year_ends)
    return out


@dataclass(frozen=True)
class Identity:
    name: str
    sic: str
    sic_description: str
    exchange: str
    fiscal_year_end: str
    tickers: tuple[str, ...]


def extract_identity(submissions: dict) -> Identity:
    exchanges = [e for e in submissions.get("exchanges") or [] if e]
    return Identity(
        name=submissions.get("name", ""),
        sic=str(submissions.get("sic") or ""),
        sic_description=submissions.get("sicDescription") or "",
        exchange=exchanges[0] if exchanges else "",
        fiscal_year_end=submissions.get("fiscalYearEnd") or "",
        tickers=tuple(submissions.get("tickers") or ()),
    )


def extract_filings(submissions: dict) -> tuple[list[FilingRow], str]:
    """The indexed filings, and the earliest date the index reaches.

    The second value matters. `filings.recent` holds roughly the last
    thousand filings, which is a decade for a quiet company and four
    months for a bank issuing structured notes daily. A criterion that
    counts events "in the last year" has to know whether the index
    reaches back a year, or it reports zero late filings for a filer
    whose window simply does not cover the period - a fabricated clean
    record. Callers compare against this date and return nothing when
    the window is short.
    """
    recent = (submissions.get("filings") or {}).get("recent") or {}
    accns = recent.get("accessionNumber") or []
    forms = recent.get("form") or []
    filed = recent.get("filingDate") or []
    periods = recent.get("reportDate") or []
    items = recent.get("items") or []
    rows: list[FilingRow] = []
    earliest = ""
    for i, accn in enumerate(accns):
        when = filed[i] if i < len(filed) else ""
        if when and (not earliest or when < earliest):
            earliest = when
        form = forms[i] if i < len(forms) else ""
        if form not in FILING_FORMS or not when:
            continue
        rows.append(FilingRow(
            accn=accn, form=form, filed=when,
            period=periods[i] if i < len(periods) else "",
            items=items[i] if i < len(items) else "",
        ))
    return rows, earliest
