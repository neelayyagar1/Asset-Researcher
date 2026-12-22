"""One company's figures as they were known on a date.

The store holds every filing's version of every fact. This module turns
that into the two views everything else reads:

  annual    a value for each fiscal year, newest last
  current   the trailing twelve months for a flow, the latest balance
            sheet for a stock

Both are built from the facts handed in and nothing else, so the same
function answers "now" and "as of 14 March 2023": the caller filters by
filing date and this module never knows the difference. That is what
makes a later backtest a loop around existing code instead of a second
data model.

THE TRAILING TWELVE MONTHS

A company nine months into its year has not filed an annual figure for
those nine months, so a multiple resting on the last fiscal year is up
to fifteen months stale by the time the next 10-K lands. The standard
repair is

    TTM = last fiscal year + this year to date - last year to the same date

and it works off facts every 10-Q carries: the year-to-date column and
its prior-year comparative. Nothing is estimated. Where one of the
three pieces is missing the figure falls back to the last fiscal year
and says so in `basis`, because a stale number labelled as stale is
usable and a blend of periods labelled as current is not.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta

from asset_screener.concepts import Concept
from asset_screener.ingest import is_annual, duration_days
from asset_screener.store import FactRow

# Fiscal calendars drift. A 52/53-week year ends on a different date each
# year and its quarters with it, so "the same period last year" is found
# within a tolerance rather than by subtracting 365 days and hoping.
_PERIOD_TOLERANCE_DAYS = 12
_STALE_BALANCE_DAYS = 130

# What anchors "the latest period": the three statements' top lines. A
# company is as current as the newest period any of them reports.
_ANCHORS = ("revenue", "net_income", "operating_cash_flow")

_ANNUAL_FORMS = ("10-K", "20-F", "40-F")


def _days_between(a: str, b: str) -> int:
    return abs((date.fromisoformat(a) - date.fromisoformat(b)).days)


def _shift(day: str, days: int) -> str:
    return (date.fromisoformat(day) + timedelta(days=days)).isoformat()


def _matches_year_end(end: str, fiscal_year_end: str) -> bool:
    """Is `end` within a few days of the filer's stated fiscal year-end?

    `fiscal_year_end` is MMDD from the SEC's record of the filer. The
    comparison is circular across the new year.
    """
    if len(fiscal_year_end) != 4 or not fiscal_year_end.isdigit():
        return False
    month, day = int(fiscal_year_end[:2]), int(fiscal_year_end[2:])
    when = date.fromisoformat(end)
    best = 366
    for year in (when.year - 1, when.year, when.year + 1):
        try:
            target = date(year, month, min(day, 28) if month == 2 else day)
        except ValueError:
            continue
        best = min(best, abs((when - target).days))
    return best <= _PERIOD_TOLERANCE_DAYS


@dataclass
class Fundamentals:
    fiscal_year_ends: list[str] = field(default_factory=list)  # oldest first
    anchors: list[str | None] = field(default_factory=list)    # [now, 1y ago, 2y ago]
    # metric -> fiscal year end -> value
    _annual: dict[str, dict[str, float]] = field(default_factory=dict)
    # (metric, years back) -> value
    _current: dict[tuple[str, int], float | None] = field(default_factory=dict)
    # metric -> "TTM" | "FY" | "MRQ" for the current value at offset 0
    basis: dict[str, str] = field(default_factory=dict)

    @property
    def latest_period(self) -> str | None:
        return self.anchors[0] if self.anchors else None

    @property
    def latest_fiscal_year(self) -> str | None:
        return self.fiscal_year_ends[-1] if self.fiscal_year_ends else None

    def annual(self, metric: str, years_back: int = 0) -> float | None:
        if years_back < 0 or years_back >= len(self.fiscal_year_ends):
            return None
        end = self.fiscal_year_ends[-1 - years_back]
        return self._annual.get(metric, {}).get(end)

    def annual_series(self, metric: str) -> list[tuple[str, float]]:
        values = self._annual.get(metric, {})
        return [(end, values[end]) for end in self.fiscal_year_ends if end in values]

    def current(self, metric: str, years_back: int = 0) -> float | None:
        return self._current.get((metric, years_back))


class _Facts:
    """The as-of facts, indexed for the lookups below."""

    def __init__(self, rows: list[FactRow]) -> None:
        latest: dict[tuple[str, str, str, str], FactRow] = {}
        for row in rows:
            key = (row.metric, row.tag, row.start, row.end)
            held = latest.get(key)
            if held is None or (row.filed, row.accn) > (held.filed, held.accn):
                latest[key] = row
        # metric -> tag -> [(start, end, value)]
        self.by_tag: dict[str, dict[str, list[tuple[str, str, float]]]] = {}
        self.rows = list(latest.values())
        for (metric, tag, start, end), row in latest.items():
            self.by_tag.setdefault(metric, {}).setdefault(tag, []).append(
                (start, end, row.value)
            )


def _pick(concept: Concept, per_tag: dict[str, float]) -> float | None:
    """One value from the tags that carry one for this period."""
    if not per_tag:
        return None
    if concept.pick == "max":
        return max(per_tag.values())
    for tag in concept.tags:
        if tag in per_tag:
            return per_tag[tag]
    return None


def _fiscal_year_ends(
    facts: _Facts, concepts: dict[str, Concept], fiscal_year_end: str
) -> list[str]:
    ends: set[str] = set()
    for row in facts.rows:
        concept = concepts.get(row.metric)
        if concept is None or concept.kind != "flow" or not row.start:
            continue
        if not is_annual(row.start, row.end):
            continue
        # Either the filing says it is an annual report, or the period
        # ends where the filer's fiscal year does. The second arm exists
        # because a value is stored under the FIRST filing that carried
        # it, and that is occasionally an 8-K; the first arm because a
        # filer that changed its year-end has history the current
        # year-end does not describe.
        if row.form.startswith(_ANNUAL_FORMS) or _matches_year_end(
            row.end, fiscal_year_end
        ):
            ends.add(row.end)
    ordered = sorted(ends)
    # Two "year ends" a few days apart are one year seen through two
    # tags. Keep the later of any pair closer than half a year.
    kept: list[str] = []
    for end in ordered:
        if kept and _days_between(end, kept[-1]) < 180:
            kept[-1] = end
        else:
            kept.append(end)
    return kept


def _annual_value(
    facts: _Facts, concept: Concept, end: str
) -> float | None:
    per_tag: dict[str, float] = {}
    for tag, entries in facts.by_tag.get(concept.name, {}).items():
        for start, fact_end, value in entries:
            if fact_end != end:
                continue
            if concept.is_duration:
                if start and is_annual(start, end):
                    per_tag[tag] = value
            elif not start:
                per_tag[tag] = value
    return _pick(concept, per_tag)


def _year_to_date(
    entries: list[tuple[str, str, float]], year_start_after: str, end: str
) -> float | None:
    """The fact running from just after a fiscal year-end to `end`."""
    for start, fact_end, value in entries:
        if fact_end != end or not start:
            continue
        if _days_between(start, _shift(year_start_after, 1)) <= _PERIOD_TOLERANCE_DAYS:
            return value
    return None


def _nearest(candidates: list[str], target: str) -> str | None:
    best = None
    for candidate in candidates:
        gap = _days_between(candidate, target)
        if gap <= _PERIOD_TOLERANCE_DAYS and (
            best is None or gap < _days_between(best, target)
        ):
            best = candidate
    return best


def _trailing_twelve_months(
    facts: _Facts,
    concept: Concept,
    anchor: str,
    year_ends: list[str],
    prior_anchor: str | None,
) -> tuple[float | None, str]:
    """(value, basis) for a flow at a period end."""
    done = [end for end in year_ends if end <= anchor]
    if not done:
        return None, ""
    last_year = done[-1]
    if last_year == anchor:
        return _annual_value(facts, concept, anchor), "FY"
    if len(done) >= 2 and prior_anchor is not None:
        per_tag: dict[str, float] = {}
        for tag, entries in facts.by_tag.get(concept.name, {}).items():
            base = next(
                (v for s, e, v in entries
                 if e == last_year and s and is_annual(s, e)),
                None,
            )
            this_year = _year_to_date(entries, last_year, anchor)
            that_year = _year_to_date(entries, done[-2], prior_anchor)
            if base is None or this_year is None or that_year is None:
                continue
            per_tag[tag] = base + this_year - that_year
        value = _pick(concept, per_tag)
        if value is not None:
            return value, "TTM"
    return _annual_value(facts, concept, last_year), "FY"


def _balance(
    facts: _Facts, concept: Concept, anchor: str
) -> float | None:
    """The balance at the anchor, or the nearest earlier one if recent."""
    per_tag_exact: dict[str, float] = {}
    per_tag_near: dict[str, tuple[str, float]] = {}
    for tag, entries in facts.by_tag.get(concept.name, {}).items():
        for start, end, value in entries:
            if start:
                continue
            if end == anchor:
                per_tag_exact[tag] = value
            elif end < anchor and _days_between(end, anchor) <= _STALE_BALANCE_DAYS:
                held = per_tag_near.get(tag)
                if held is None or end > held[0]:
                    per_tag_near[tag] = (end, value)
    exact = _pick(concept, per_tag_exact)
    if exact is not None:
        return exact
    return _pick(concept, {tag: v for tag, (_, v) in per_tag_near.items()})


def _latest_average(
    facts: _Facts, concept: Concept, anchor: str
) -> float | None:
    """An average (a share count) for the most recent period.

    The shortest period ending at the anchor: a quarter's weighted
    average describes the share count now, a year-to-date one describes
    it six months ago on average. Never summed.
    """
    per_tag: dict[str, float] = {}
    for tag, entries in facts.by_tag.get(concept.name, {}).items():
        best: tuple[int, float] | None = None
        for start, end, value in entries:
            if end != anchor or not start:
                continue
            days = duration_days(start, end)
            if days is None:
                continue
            if best is None or days < best[0]:
                best = (days, value)
        if best is not None:
            per_tag[tag] = best[1]
    return _pick(concept, per_tag)


def _floating_balance(facts: _Facts, concept: Concept) -> float | None:
    """The most recently dated value, wherever it falls.

    For the cover-page share count, which is dated the day the cover was
    signed rather than at a period end.
    """
    per_tag: dict[str, tuple[str, float]] = {}
    for tag, entries in facts.by_tag.get(concept.name, {}).items():
        for start, end, value in entries:
            if start:
                continue
            held = per_tag.get(tag)
            if held is None or end > held[0]:
                per_tag[tag] = (end, value)
    return _pick(concept, {tag: v for tag, (_, v) in per_tag.items()})


def resolve(
    rows: list[FactRow],
    concepts: dict[str, Concept],
    fiscal_year_end: str = "",
) -> Fundamentals:
    """Build the annual and current views from as-of facts."""
    facts = _Facts(rows)
    out = Fundamentals()
    out.fiscal_year_ends = _fiscal_year_ends(facts, concepts, fiscal_year_end)

    for concept in concepts.values():
        values: dict[str, float] = {}
        for end in out.fiscal_year_ends:
            value = _annual_value(facts, concept, end)
            if value is not None:
                values[end] = value
        if values:
            out._annual[concept.name] = values

    period_ends = sorted({
        end
        for name in _ANCHORS
        for entries in facts.by_tag.get(name, {}).values()
        for start, end, _ in entries
        if start
    })
    if not period_ends:
        return out
    latest = period_ends[-1]
    out.anchors = [latest]
    for years_back in (1, 2):
        out.anchors.append(
            _nearest(period_ends, _shift(latest, -365 * years_back))
        )

    for concept in concepts.values():
        for years_back, anchor in enumerate(out.anchors[:2]):
            if anchor is None:
                continue
            prior = out.anchors[years_back + 1]
            if concept.kind == "flow":
                value, basis = _trailing_twelve_months(
                    facts, concept, anchor, out.fiscal_year_ends, prior
                )
            elif concept.kind == "average":
                value = _latest_average(facts, concept, anchor)
                basis = "MRQ"
            elif concept.taxonomy == "dei":
                value = _floating_balance(facts, concept) if years_back == 0 else None
                basis = "MRQ"
            else:
                value = _balance(facts, concept, anchor)
                basis = "MRQ"
            out._current[(concept.name, years_back)] = value
            if years_back == 0 and value is not None:
                out.basis[concept.name] = basis
    return out
