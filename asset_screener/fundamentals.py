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

import math
import statistics
from dataclasses import dataclass, field, replace
from datetime import date, timedelta

from asset_screener.concepts import Concept
from asset_screener.ingest import is_annual, duration_days
from asset_screener.store import FactRow

# Fiscal calendars drift. A 52/53-week year ends on a different date each
# year and its quarters with it, so "the same period last year" is found
# within a tolerance rather than by subtracting 365 days and hoping.
_PERIOD_TOLERANCE_DAYS = 12
_STALE_BALANCE_DAYS = 130
# Three quarters past a year-end is as stale as a fiscal year gets
# before the next one is filed; fifteen months allows for a long year.
_STALE_YEAR_DAYS = 460
# A year whose figure a later filing moved by more than this was recast,
# not corrected: a spin-off, a merger of entities, a new standard.
_RESTATED = 0.05
# Two tags within this of each other for the same year are the same line.
_SAME_LINE = 0.03
# A year's revenue restated by this much is a different company: a
# spin-off or a disposal, recast for the years the next report shows.
_RECAST = 0.10

# What anchors "the latest period": the three statements' top lines. A
# company is as current as the newest period any of them reports.
_ANCHORS = ("revenue", "net_income", "operating_cash_flow")

_ANNUAL_FORMS = ("10-K", "20-F", "40-F")

# Shares are filed in units, and now and then in thousands or millions
# by mistake. Nothing else moves a count a thousandfold.
_UNIT_SLIPS = (1e3, 1e6, 1e-3, 1e-6)
# A restated share count this far from the first is a new share basis -
# a split, a stock dividend, a reverse split - and not a correction.
_NEW_BASIS = 1.15
# And one this far is not a split either. A filer that was a shell with
# a thousand shares before a merger restates its count 600,000-fold.
_NO_SPLIT = 300
# No company here pays a dividend of this many dollars a share in a
# period; a figure above it is in the wrong units.
_DIVIDEND_CEILING = 500.0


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
    # Fiscal year end -> when its standing revenue was filed, and, for
    # a year whose revenue was recast, when the recast was filed.
    revenue_filed: dict[str, str] = field(default_factory=dict)
    revenue_recast: dict[str, str] = field(default_factory=dict)

    def same_company(self, years_back: int, further_back: int) -> bool:
        """Do two fiscal years describe one company?

        After a spin-off the next annual report restates the two years
        beside the new one and nothing ever restates the years before
        those. GE's 2025 is GE Aerospace and its 2020 is the conglomerate:
        revenue "fell 4.6% a year" across a line no business crossed. A
        rate measured across the recast is not given.
        """
        ends = self.fiscal_year_ends
        if not (0 <= years_back < len(ends) and 0 <= further_back < len(ends)):
            return True
        newer, older = ends[-1 - years_back], ends[-1 - further_back]
        stated = self.revenue_filed.get(older)
        if stated is None:
            return True
        # A later year recast after the older year was last stated: the
        # older year was not carried onto the new basis with it. (GE's
        # 2020 was itself restated once, in 2023, for the first spin-off;
        # it was not restated for the second.)
        return not any(
            older < end <= newer and filed > stated
            for end, filed in self.revenue_recast.items()
        )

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
        first: dict[tuple[str, str, str, str], FactRow] = {}
        for row in rows:
            key = (row.metric, row.tag, row.start, row.end)
            held = first.get(key)
            if held is None or (row.filed, row.accn) < (held.filed, held.accn):
                first[key] = row
        # (metric, tag, start, end) -> when the standing value was filed,
        # for the periods whose value was materially restated.
        self.restated: dict[tuple[str, str, str, str], str] = {
            key: row.filed
            for key, row in latest.items()
            if abs(row.value - first[key].value) > _RESTATED * abs(first[key].value)
        }
        self.filed: dict[tuple[str, str, str, str], str] = {
            key: row.filed for key, row in latest.items()
        }
        # How far each restated period moved: standing value over first.
        self.moved: dict[tuple[str, str, str, str], float] = {
            key: latest[key].value / first[key].value
            for key in self.restated if first[key].value
        }
        # metric -> tag -> [(start, end, value)]
        self.by_tag: dict[str, dict[str, list[tuple[str, str, float]]]] = {}
        self.rows = list(latest.values())
        for (metric, tag, start, end), row in latest.items():
            self.by_tag.setdefault(metric, {}).setdefault(tag, []).append(
                (start, end, row.value)
            )


def _pick(concept: Concept, per_tag: dict[str, float]) -> float | None:
    """One value from the tags that carry one for this period."""
    value = _pick_signed(concept, per_tag)
    if value is not None and concept.magnitude:
        return abs(value)
    return value


def _pick_signed(concept: Concept, per_tag: dict[str, float]) -> float | None:
    value = _pick_main(concept, per_tag)
    # A fallback stands down for the whole line, not for a part of it.
    if any(tag in per_tag for tag in concept.tags if tag not in concept.parts):
        return value
    for tag in concept.fallbacks:
        if tag in per_tag:
            return per_tag[tag] if value is None else max(value, per_tag[tag])
    return value


def _pick_main(concept: Concept, per_tag: dict[str, float]) -> float | None:
    if not per_tag:
        return None
    if concept.pick == "max":
        candidates = [per_tag[tag] for tag in concept.tags if tag in per_tag]
        candidates += [
            sum(per_tag[tag] for tag in group)
            for group in concept.sums
            if all(tag in per_tag for tag in group)
        ]
        return max(candidates) if candidates else None
    for tag in concept.tags:
        if tag in per_tag:
            # A tag that states under half of the line's widest reading
            # is one class of holder's share, not the company's: the
            # public shareholders of Interactive Brokers own a quarter
            # of it, and its market value here is the whole company's.
            whole = per_tag.get(concept.whole) if concept.whole else None
            # The line's own first tag is never second-guessed.
            if (
                whole and whole > 0 and tag not in (concept.whole, concept.tags[0])
                and per_tag[tag] < whole / 2
            ):
                return whole
            return per_tag[tag]
    return None


# ------------------------------------------------------- one share basis
#
# A share count, and anything per share, is stated on the basis of the
# filing that carries it. After a five-for-one split the next annual
# report restates the two years beside the new one and no filing ever
# restates the years before those, so a six-year history is three years
# of new shares and three of old. ServiceNow's count "grew 39% a year"
# and KLA's 53%; every per-share growth rate had the same fault in the
# other direction. The facts say when the basis changed and by how
# much - the same period, filed twice, a multiple apart - and everything
# filed before that is moved onto the basis in use now.
#
# Units come first, because a count in millions looks like a split of a
# million for one. McDonald's has tagged its weighted average as 716.4
# since 2024 and as 750,100,000 before, which was a share count falling
# 94% a year.

def _same(a: float, b: float) -> bool:
    """Within a factor of two, either way."""
    return a > 0 and b > 0 and 0.5 < a / b < 2


class _AsFiled:
    """One line item, period by period, as each filing knew it."""

    def __init__(self, rows: list[FactRow], concept: Concept) -> None:
        self.concept = concept
        self.versions: dict[tuple[str, str], list[FactRow]] = {}
        for row in rows:
            if row.metric == concept.name:
                self.versions.setdefault((row.start, row.end), []).append(row)

    def rows_at(self, like: FactRow) -> dict[str, FactRow]:
        """Tag -> the row standing for `like`'s period when it was filed."""
        held: dict[str, FactRow] = {}
        for row in self.versions.get((like.start, like.end), ()):
            if (row.filed, row.accn) > (like.filed, like.accn):
                continue
            kept = held.get(row.tag)
            if kept is None or (row.filed, row.accn) > (kept.filed, kept.accn):
                held[row.tag] = row
        return held

    def at(self, like: FactRow) -> float | None:
        return _pick(
            self.concept, {t: r.value for t, r in self.rows_at(like).items()}
        )


def _in_units(rows: list[FactRow], concepts: dict[str, Concept]) -> list[FactRow]:
    """Counts and EPS tagged in thousands or millions, put back in units.

    Shares times EPS is net income. Where the product is out by a
    thousand or a million, one of the two was tagged in the wrong units,
    and which one is settled by the company's other share counts: the
    ones that do agree with their own net income and EPS. A count far
    from those is the slip; a count in line with them leaves the EPS.
    Bloom Energy filed a nine-month loss of $380 a share that way, and
    Waters a share count of 82 billion.

    With no count that agrees there is nothing to judge by, and nothing
    is changed. A count with no EPS beside it cannot be judged either,
    and one far out of line with the rest is left out, not repaired.
    """
    count, income, eps = (
        concepts.get(name) for name in ("shares_diluted", "net_income", "eps_diluted")
    )
    if count is None or income is None or eps is None:
        return rows
    incomes, per_share = _AsFiled(rows, income), _AsFiled(rows, eps)

    def implied(row: FactRow) -> float | None:
        earned, each = incomes.at(row), per_share.at(row)
        if earned is None or not each or earned / each <= 0:
            return None
        return earned / each

    counts = [row for row in rows if row.metric == count.name and row.value > 0]
    agreed = [
        row.value for row in counts
        if (says := implied(row)) is not None and _same(row.value, says)
    ]
    if not agreed:
        return rows
    usual = statistics.median(agreed)
    scale: dict[FactRow, float] = {}
    unreadable: set[FactRow] = set()
    for row in counts:
        says = implied(row)
        if says is None:
            # No EPS filed beside it, so nothing says which way it is
            # out. Hundreds of times from the counts that are confirmed,
            # it is not one of them: ConocoPhillips in thousands in
            # 2018, or the thousand shares of the shell that became
            # Paramount Skydance. Left out rather than guessed at.
            if not 1 / _NO_SPLIT < row.value / usual < _NO_SPLIT:
                unreadable.add(row)
            continue
        for slip in _UNIT_SLIPS:
            if not _same(row.value * slip, says):
                continue
            off_now = abs(math.log(row.value / usual))
            off_then = abs(math.log(row.value * slip / usual))
            if off_then < off_now:
                scale[row] = slip
            else:
                for each in per_share.rows_at(row).values():
                    scale[each] = slip
    return [
        replace(row, value=row.value * scale[row]) if row in scale else row
        for row in rows if row not in unreadable
    ]


def _dividends_in_units(rows: list[FactRow], concepts: dict[str, Concept]) -> list[FactRow]:
    """A dividend per share tagged in thousands or millions, put back.

    Mosaic's 10-Q gives nine months of dividends as 440,000 a share: 44
    cents, entered in the units of the table it came from. The share
    count and EPS have a check to be read against (`_in_units`); a
    dividend has only the company's own other dividends, which is
    enough to tell cents from hundreds of thousands of dollars. One that
    fits neither way is left out, not guessed at.
    """
    concept = concepts.get("dps")
    if concept is None:
        return rows
    paid = [row for row in rows if row.metric == concept.name and row.value > 0]
    usual = [row.value for row in paid if row.value < _DIVIDEND_CEILING]
    wild = [row for row in paid if row.value >= _DIVIDEND_CEILING]
    if not wild:
        return rows
    typical = statistics.median(usual) if usual else None
    scale: dict[FactRow, float] = {}
    unreadable: set[FactRow] = set()
    for row in wild:
        fits = [
            slip for slip in (1e-3, 1e-6)
            if typical and 1 / 8 < row.value * slip / typical < 8
        ]
        if len(fits) == 1:
            scale[row] = fits[0]
        else:
            unreadable.add(row)
    return [
        replace(row, value=row.value * scale[row]) if row in scale else row
        for row in rows if row not in unreadable
    ]


def _basis_changes(
    rows: list[FactRow], concepts: dict[str, Concept]
) -> list[tuple[str, float]]:
    """(the first filing on a new share basis, new shares per old share).

    Read from the weighted-average counts: a period whose count a later
    filing restated by more than a correction would, with its EPS moved
    the other way by the same factor. The second half is what tells a
    split from a recast. EchoStar's count rose 3.7 times when it was
    combined with DISH and its EPS rose with it: a different company,
    not the same one in smaller pieces, and its history is left alone.

    One split is seen many times - in the annual report, then in each
    quarter's comparative for a year - so a restatement already
    explained by a change found between its two filings is not a second
    split.
    """
    eps = concepts.get("eps_diluted")
    if eps is None:
        return []
    per_share = _AsFiled(rows, eps)
    versions: dict[tuple[str, str, str, str], list[FactRow]] = {}
    for row in rows:
        concept = concepts.get(row.metric)
        if concept is None or concept.unit != "shares" or concept.kind != "average":
            continue
        if row.value > 0:
            versions.setdefault((row.metric, row.tag, row.start, row.end), []).append(row)
    restated: dict[str, list[tuple[str, float]]] = {}
    for held in versions.values():
        held.sort(key=lambda row: (row.filed, row.accn))
        for before, after in zip(held, held[1:]):
            ratio = after.value / before.value
            was, now = per_share.at(before), per_share.at(after)
            # A filer that tags no EPS for the period gives nothing to
            # check against, and its restated count is taken as read.
            if was and now and not 1 / _NEW_BASIS < ratio * now / was < _NEW_BASIS:
                continue
            restated.setdefault(after.filed, []).append((before.filed, ratio))
    changes: list[tuple[str, float]] = []
    for filed in sorted(restated):
        unexplained = []
        for before, ratio in restated[filed]:
            for when, factor in changes:
                if before < when <= filed:
                    ratio /= factor
            if _NEW_BASIS <= max(ratio, 1 / ratio) < _NO_SPLIT:
                unexplained.append(ratio)
        if unexplained:
            # The lower middle one: a ratio that was filed, where the
            # mean of two would be one that was not.
            changes.append((filed, statistics.median_low(unexplained)))
    return changes


def _on_one_share_basis(
    rows: list[FactRow], concepts: dict[str, Concept]
) -> list[FactRow]:
    """Every count and per-share figure on the share basis in use now."""
    rows = _in_units(rows, concepts)
    changes = _basis_changes(rows, concepts)
    if not changes:
        return rows
    out: list[FactRow] = []
    for row in rows:
        concept = concepts.get(row.metric)
        unit = concept.unit if concept else ""
        if unit not in ("shares", "USD/shares"):
            out.append(row)
            continue
        since = math.prod(factor for when, factor in changes if row.filed < when)
        if since == 1:
            out.append(row)
        elif unit == "shares":
            out.append(replace(row, value=row.value * since))
        else:
            out.append(replace(row, value=row.value / since))
    return out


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
        # Either the period ends where the filer's fiscal year does, or
        # an annual report states one of the three top lines for it.
        # The first arm exists because a value is stored under the
        # FIRST filing that carried it, and that is occasionally an
        # 8-K; the second because a filer that changed its year-end has
        # history the current year-end does not describe.
        #
        # The second arm is for the top lines only. Any other line can
        # carry a twelve-month figure that is not a fiscal year: TE
        # Connectivity tags the dividends approved from one March to
        # the next, in a 10-K, and every other "year" in its history
        # ended in March.
        if _matches_year_end(row.end, fiscal_year_end) or (
            row.metric in _ANCHORS and row.form.startswith(_ANNUAL_FORMS)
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
    found = _year_to_date_period(entries, year_start_after, end)
    return found[2] if found else None


def _year_to_date_period(
    entries: list[tuple[str, str, float]], year_start_after: str, end: str
) -> tuple[str, str, float] | None:
    for start, fact_end, value in entries:
        if fact_end != end or not start:
            continue
        if _days_between(start, _shift(year_start_after, 1)) <= _PERIOD_TOLERANCE_DAYS:
            return start, fact_end, value
    return None


def _year_to_date_near(
    entries: list[tuple[str, str, float]], year_start_after: str, target: str
) -> float | None:
    """As `_year_to_date`, for the period ending nearest `target`.

    Last year's comparative does not end on a date that can be computed.
    Waters closes its quarters on a Saturday - 27 September 2025, then 3
    October 2026 - and its 10-K restates the same quarters to calendar
    month-ends. Looking for the one exact date a year before the latest
    quarter found the calendar restatement, which has no year-to-date
    figure, and the company fell back to its last annual report.
    """
    found = _year_to_date_period_near(entries, year_start_after, target)
    return found[2] if found else None


def _year_to_date_period_near(
    entries: list[tuple[str, str, float]], year_start_after: str, target: str
) -> tuple[str, str, float] | None:
    best: tuple[int, tuple[str, str, float]] | None = None
    for start, fact_end, value in entries:
        if not start:
            continue
        if _days_between(start, _shift(year_start_after, 1)) > _PERIOD_TOLERANCE_DAYS:
            continue
        gap = _days_between(fact_end, target)
        if gap <= _PERIOD_TOLERANCE_DAYS and (best is None or gap < best[0]):
            best = (gap, (start, fact_end, value))
    return best[1] if best else None


def _nearest(candidates: list[str], target: str) -> str | None:
    best = None
    for candidate in candidates:
        gap = _days_between(candidate, target)
        if gap <= _PERIOD_TOLERANCE_DAYS and (
            best is None or gap < _days_between(best, target)
        ):
            best = candidate
    return best


def _last_year(year_ends: list[str], anchor: str) -> str | None:
    """The latest fiscal year complete at a period end."""
    done = [end for end in year_ends if end <= anchor]
    return done[-1] if done else None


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
    # A fiscal year can stand in for the trailing twelve months while it
    # is the latest one. Further back than this a year is missing in
    # between - Ferguson moved its year-end and Skydance is a new filer
    # - and "now" and "a year ago" were both the same old year: revenue
    # growth of exactly 0.0%.
    if _days_between(last_year, anchor) > _STALE_YEAR_DAYS:
        return None, ""
    if last_year == anchor:
        return _annual_value(facts, concept, anchor), "FY"
    if len(done) >= 2 and prior_anchor is not None:
        per_tag: dict[str, float] = {}
        bases: dict[str, float] = {}
        this_years: dict[str, float] = {}
        that_years: dict[str, float] = {}
        for tag, entries in facts.by_tag.get(concept.name, {}).items():
            year = next(
                ((s, e, v) for s, e, v in entries
                 if e == last_year and s and is_annual(s, e)),
                None,
            )
            earlier = _year_to_date_period_near(
                entries, done[-2], _shift(anchor, -365)
            )
            if year and earlier and _recast_between(facts, concept.name, tag, year, earlier):
                return _annual_value(facts, concept, last_year), "FY"
            base = year[2] if year else None
            this_year = _year_to_date(entries, last_year, anchor)
            that_year = earlier[2] if earlier else None
            if concept.magnitude:
                # A payment is a size, and its sign is the filer's habit:
                # Crown Castle files dividends paid as a negative in its
                # 10-K and a positive in its 10-Qs. Summed as signed and
                # sized afterwards, a year less nine months plus nine
                # months came to $2.3bn of dividends where $1.8bn was
                # paid. Each period is sized before the sum.
                base, this_year, that_year = (
                    None if v is None else abs(v) for v in (base, this_year, that_year)
                )
            if base is not None:
                bases[tag] = base
            if this_year is not None:
                this_years[tag] = this_year
            if that_year is not None:
                that_years[tag] = that_year
            if base is None or this_year is None or that_year is None:
                continue
            per_tag[tag] = base + this_year - that_year
        value = _trailing(concept, per_tag, bases, this_years, that_years)
        if value is not None:
            return value, "TTM"
    return _annual_value(facts, concept, last_year), "FY"


def _trailing(
    concept: Concept,
    per_tag: dict[str, float],
    bases: dict[str, float],
    this_years: dict[str, float],
    that_years: dict[str, float],
) -> float | None:
    """One trailing figure from what each tag has of the three periods.

    `per_tag` is the trailing figure of every tag that has all three:
    the year, this year to date, and last year to the same date. The
    others have some of them. Four companies decided what this does.

    Salesforce files $1.2bn under the depletion tag once a year and its
    real $3.6bn of depreciation and amortisation under the plain tag
    every quarter. A tag with all three periods is believed over one
    that only states the year, however the two are ordered.

    Freeport files the year's attributable profit under one tag, the
    quarters' under the line's first tag, and profit before minority
    interests under a third that has every period. The quarters' tag
    outranks the complete one, so the year is taken as the line reads
    it and the part-years from the tag they share.

    Cummins files its year under one revenue tag and its quarters under
    another, and no tag is complete. Same reading.

    Delta files its capital spending under one tag and a few hundred
    million of "other productive assets" under a last-resort tag, and
    in 2026 only the second has every period. A last-resort tag is the
    line only where it agrees with the year as the line reads it.
    """
    if concept.pick == "max":
        value = _pick(concept, per_tag)
        if value is not None:
            return value
        both = {tag: 0 for tag in this_years if tag in that_years}
        parts = [
            _pick(concept, bases),
            _pick(concept, {t: this_years[t] for t in both}),
            _pick(concept, {t: that_years[t] for t in both}),
        ]
        return parts[0] + parts[1] - parts[2] if all(p is not None for p in parts) else None

    def sized(value: float) -> float:
        return abs(value) if concept.magnitude else value

    order = {tag: rank for rank, tag in enumerate(concept.tags)}
    whole = _pick_signed(concept, bases)
    complete = min((t for t in per_tag if t in order), key=order.get, default=None)
    paired = min(
        (t for t in this_years if t in that_years and t in order),
        key=order.get, default=None,
    )
    year_tag = min((t for t in bases if t in order), key=order.get, default=None)
    if (
        paired is not None and year_tag is not None and whole is not None
        and (complete is None or (order[paired] < order[complete] and order[year_tag] < order[complete]))
    ):
        return sized(whole + this_years[paired] - that_years[paired])
    if complete is not None:
        # One class of holder's share is still not the company's
        # (`_pick_main`): the whole line, where this is under half of it.
        return sized(_pick_main(concept, per_tag))
    # Only a last-resort tag is left.
    for tag in concept.fallbacks:
        same_line = tag not in bases or whole is None or (
            abs(bases[tag] - whole) <= _SAME_LINE * abs(whole)
        )
        if not same_line:
            continue
        if tag in per_tag:
            return sized(per_tag[tag])
        if tag in this_years and tag in that_years and whole is not None:
            return sized(whole + this_years[tag] - that_years[tag])
    return None


def _recast_between(
    facts: _Facts, metric: str, tag: str,
    year: tuple[str, str, float], earlier: tuple[str, str, float],
) -> bool:
    """Was the year recast after its own part-year was last stated?

    A trailing figure is a year, plus this year to date, less last year
    to the same date. The last two must describe the same company as the
    first. DuPont spun off its electronics business in November 2025 and
    its next 10-K restated 2024 from $12.4bn of revenue to $6.7bn - but
    no filing ever restated the first nine months of 2024, so the
    twelve months to September 2025 came out as the new 2024, plus the
    new 2025 to date, less nine months of the OLD company: $3.6bn, and
    a reported revenue growth of 95%. Where the year was recast later
    than its part-year was last filed, there is no trailing figure to
    give, and none is given.
    """
    recast = facts.restated.get((metric, tag, year[0], year[1]))
    stated = facts.filed.get((metric, tag, earlier[0], earlier[1]))
    return bool(recast and stated and recast > stated)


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
    facts = _Facts(_on_one_share_basis(_dividends_in_units(rows, concepts), concepts))
    out = Fundamentals()
    out.fiscal_year_ends = _fiscal_year_ends(facts, concepts, fiscal_year_end)
    for (metric, _tag, start, end), filed in facts.filed.items():
        if metric == "revenue" and start and is_annual(start, end):
            out.revenue_filed[end] = max(filed, out.revenue_filed.get(end, ""))
    for (metric, _tag, start, end), ratio in facts.moved.items():
        if metric == "revenue" and start and is_annual(start, end) and abs(ratio - 1) > _RECAST:
            filed = facts.restated[(metric, _tag, start, end)]
            out.revenue_recast[end] = max(filed, out.revenue_recast.get(end, ""))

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
                # Twelve months to September against a fiscal year is
                # not a year's change, whichever of the two is today's.
                # Where the year-ago figure could not be built the way
                # today's was, it is left out and growth is blank.
                if years_back == 1 and basis != out.basis.get(concept.name, basis):
                    value = None
                # Nor is one fiscal year against itself.
                if years_back == 1 and basis == "FY" and _last_year(
                    out.fiscal_year_ends, anchor
                ) == _last_year(out.fiscal_year_ends, out.anchors[0]):
                    value = None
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
