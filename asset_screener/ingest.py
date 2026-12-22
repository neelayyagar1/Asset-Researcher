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


def is_proxy(form: str) -> bool:
    """A proxy statement, in any of its preliminary or definitive forms.

    Since 2022 a proxy carries a pay-versus-performance table tagged in
    XBRL, and the table states net income under the same tag the income
    statement uses - in the table's own units. Arista's read 3,511 where
    its 10-K reads 3,511,400,000. It is filed two months after the annual
    report, so "the latest filing wins" preferred it, and a company
    earning three and a half billion dollars was ranked on three and a
    half thousand. Financial statements are in periodic reports; a proxy
    is not a source for them.
    """
    form = form.upper().replace(" ", "")
    return "14A" in form or "14C" in form


def _part_year_values(raw_facts: list[dict]) -> set[tuple[str, str, float]]:
    """(start, end, value) of every period under a tag shorter than a year."""
    out = set()
    for raw in raw_facts:
        start, end, value = raw.get("start"), raw.get("end"), raw.get("val")
        if not start or not end or value is None:
            continue
        days = duration_days(start, end)
        if days is not None and 0 < days < ANNUAL_MIN_DAYS:
            out.add((start, end, float(value)))
    return out


def _is_part_of(
    start: str, end: str, value, part_years: set[tuple[str, str, float]]
) -> bool:
    """Is this year-long figure exactly a shorter period inside that year?"""
    days = duration_days(start, end)
    if days is None or days < ANNUAL_MIN_DAYS:
        return False
    return any(
        part_value == float(value) and start <= part_start and part_end <= end
        for part_start, part_end, part_value in part_years
    )


def _drop_mislabelled(raws: list[dict], mislabelled: set[int]) -> list[dict]:
    """Drop a quarter that a quarterly report dated as a full year.

    Comfort Systems' 10-Q for March 2026 gives its prior-year comparative
    column the dates of the whole of 2025. Every line of the income
    statement says the year was a fifth of what the 10-K reported, and
    because the 10-Q was filed later, it won: revenue fell 80% overnight
    and the company dropped to the bottom of every growth ranking.

    A 10-Q can restate a year - Ameriprise and Elevance did, for a new
    accounting standard, and RTX after a spin-off - so a later quarterly
    figure is not wrong for being different. It is dropped only when it
    is exactly the figure the same tag carries for a shorter period of
    that year, and an annual report states the year differently.
    """
    suspects = [raw for raw in raws if id(raw) in mislabelled]
    if not suspects:
        return raws
    annual_values = {
        float(raw["val"]) for raw in raws
        if raw.get("form", "").startswith(("10-K", "20-F", "40-F"))
    }
    return [
        raw for raw in raws
        if id(raw) not in mislabelled
        or not (annual_values - {float(raw["val"])})
    ]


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
    # Annual-length figures in a quarterly report that are, to the
    # dollar, a quarter of the same year. See `_drop_mislabelled`.
    mislabelled: set[int] = set()
    year_ends: set[str] = set()

    for concept in concepts.values():
        tags = taxonomies.get(concept.taxonomy, {})
        for tag in concept.stored_tags:
            entry = tags.get(tag)
            if not entry:
                continue
            raw_facts, refused = _unit_facts(entry.get("units", {}), concept.unit)
            if refused and not out.foreign_currency:
                out.foreign_currency = refused
            part_years = _part_year_values(raw_facts) if concept.is_duration else set()
            for raw in raw_facts:
                end = raw.get("end")
                value = raw.get("val")
                filed = raw.get("filed")
                if not end or value is None or not filed:
                    continue
                if is_proxy(raw.get("form", "")):
                    continue
                start = raw.get("start") or ""
                if (
                    start
                    and raw.get("form", "").startswith("10-Q")
                    and _is_part_of(start, end, value, part_years)
                ):
                    mislabelled.add(id(raw))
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
        raws = _drop_mislabelled(raws, mislabelled)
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
