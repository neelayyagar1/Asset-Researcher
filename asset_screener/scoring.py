"""Turns a recipe and a panel into a ranking.

A recipe is the reader's whole decision: which criteria, how much each
matters, which way each cuts, and what a company must clear to be
listed at all. Everything here is arithmetic on the panel and is
deterministic - the same recipe on the same data is the same ranking,
on any machine, every time.

FOUR DECISIONS THAT DECIDE WHETHER THE OUTPUT CAN BE TRUSTED

1. Percentile rank by default, not z-score. Financial ratios have
   brutal outliers: one P/E of 900 stretches a z-score scale until
   every other company looks identical. A percentile is immune, and
   "87th percentile on ROIC" needs no statistics to read. Z-scores are
   offered, winsorised, for a reader who wants magnitudes to count.

2. The comparison group is stated. Within the universe a value screen
   returns a list of banks, because banks trade at ten times earnings
   and software at forty. Within sector, each company is ranked against
   its own kind. Neither is right in general, so it is a switch.

3. A missing value is never a low score - and a company is never
   ranked on a sliver of the recipe. It is scored on the criteria it
   has values for, the weights renormalised, and the share of the
   WHOLE recipe that covers is printed beside the score. Below a stated
   floor it is left out and listed with the reason.

   The floor is measured against the whole recipe on purpose. The first
   version measured it against the criteria that APPLY to the company,
   which sounds fairer and is not: a quality screen built on return on
   capital, margins and leverage has two criteria out of eight that
   describe a bank, a bank has data for both, and so every bank scored
   "100% covered" on a quarter of the recipe. The top of a compounder
   screen was a credit-card lender and two asset managers. A recipe
   that mostly does not describe a company cannot rank it, and saying
   so - "only 20% of this recipe applies" - is the honest output.

4. Filters remove companies from the list, not from the comparison.
   A percentile is always against the whole group, so tightening a
   filter never changes a surviving company's score.
"""

from __future__ import annotations

import math
import statistics
from dataclasses import dataclass, field

from asset_screener.engine import Panel

RECIPE_VERSION = 1
MAX_RECIPE_ITEMS = 200
METHODS = ("percentile", "zscore")

# How a company's standings on the chosen criteria become one score.
#
#   average    the weighted mean. Strength on one criterion makes up
#              for weakness on another.
#   geometric  the weighted geometric mean. A weak criterion drags the
#              score down more than a strong one lifts it, so it favours
#              companies with no bad marks. Needs scores above zero, so
#              percentiles only.
#   weakest    the lowest standing among the criteria with a weight.
#              A company is as good as its worst mark; weights only say
#              which criteria count.
COMBINES = ("average", "geometric", "weakest")
# Which way the screen is meant to be traded. A short screen ranks the
# names to bet AGAINST first, and everything that judges the screen - the
# year-ago test, the colours - has to know that doing badly is the point.
SIDES = ("long", "short")
# What to do where a company has no figure for a criterion that applies
# to it. "skip" spreads the weight over the criteria it does have, which
# in effect gives it its own average there. "middle" reads it as an
# average company on that criterion; "worst" as the worst. A loss-maker
# has no P/E, and "skip" lets it past a value screen untouched.
MISSING = ("skip", "middle", "worst")
OPERATORS = (">=", "<=", ">", "<", "between")

# Beyond this many standard deviations a value says "outlier" and no
# more; letting it say more hands the ranking to whichever company has
# the strangest denominator.
_Z_LIMIT = 3.0
_WINSOR = 0.01

# Two thirds of the recipe, by weight. At one half, a two-criterion
# recipe ranks a company on either criterion alone, which is a different
# screen from the one the reader built.
DEFAULT_MIN_COVERAGE = 2 / 3


def _percent(share: float) -> str:
    """A whole percentage, halves rounded up. Spelled out because the
    browser's copy of this must print the same figure."""
    return f"{math.floor(share * 100 + 0.5)}%"


def _stand_in(recipe: "Recipe") -> float | None:
    """The standing a missing figure is given, or None to leave it out."""
    if recipe.missing == "skip":
        return None
    if recipe.method == "percentile":
        return 50.0 if recipe.missing == "middle" else 0.0
    return 0.0 if recipe.missing == "middle" else -_Z_LIMIT


class RecipeError(ValueError):
    """A recipe that cannot be scored, in words for the reader."""


@dataclass(frozen=True)
class Pick:
    criterion: str
    weight: float = 1.0
    better: str = ""  # "" = the criterion's own direction


@dataclass(frozen=True)
class Filter:
    criterion: str
    op: str
    value: float
    upper: float | None = None

    def passes(self, x: float | None) -> bool:
        if x is None:
            return False
        if self.op == ">=":
            return x >= self.value
        if self.op == "<=":
            return x <= self.value
        if self.op == ">":
            return x > self.value
        if self.op == "<":
            return x < self.value
        if self.op == "between":
            return self.upper is not None and self.value <= x <= self.upper
        return False


@dataclass
class Recipe:
    name: str = "Untitled screen"
    picks: list[Pick] = field(default_factory=list)
    filters: list[Filter] = field(default_factory=list)
    sectors: list[str] = field(default_factory=list)  # empty = every sector
    within_sector: bool = False
    method: str = "percentile"
    min_coverage: float = DEFAULT_MIN_COVERAGE
    description: str = ""
    combine: str = "average"
    side: str = "long"
    missing: str = "skip"
    # Criteria shown beside the ranking without counting in it: a price
    # change, a market value, whatever the reader wants to read across.
    columns: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "version": RECIPE_VERSION,
            "name": self.name,
            "description": self.description,
            "method": self.method,
            "combine": self.combine,
            "side": self.side,
            "missing": self.missing,
            "columns": list(self.columns),
            "within_sector": self.within_sector,
            "min_coverage": self.min_coverage,
            "sectors": list(self.sectors),
            "picks": [
                {"criterion": p.criterion, "weight": p.weight, "better": p.better}
                for p in self.picks
            ],
            "filters": [
                {"criterion": f.criterion, "op": f.op, "value": f.value,
                 "upper": f.upper}
                for f in self.filters
            ],
        }

    @classmethod
    def from_dict(cls, raw: dict) -> "Recipe":
        """Rebuild a saved recipe. Everything is validated, because the
        file comes from an upload box."""
        if not isinstance(raw, dict):
            raise RecipeError("That file is not a saved screen.")
        version = raw.get("version", RECIPE_VERSION)
        if isinstance(version, bool) or not isinstance(version, (int, float)):
            raise RecipeError("That file is not a saved screen.")
        if version > RECIPE_VERSION:
            raise RecipeError(
                "That screen was saved by a newer version of this tool."
            )
        method = raw.get("method", "percentile")
        if method not in METHODS:
            raise RecipeError(f"Unknown scoring method {method!r}.")
        combine = raw.get("combine", "average")
        if combine not in COMBINES:
            raise RecipeError(f"Unknown way of combining criteria {combine!r}.")
        if combine == "geometric" and method != "percentile":
            raise RecipeError(
                "A geometric mean needs percentile scores; z-scores go below zero."
            )
        side = raw.get("side", "long")
        if side not in SIDES:
            raise RecipeError(f"Unknown side {side!r}.")
        missing = raw.get("missing", "skip")
        if missing not in MISSING:
            raise RecipeError(f"Unknown treatment of missing figures {missing!r}.")
        for key in ("picks", "filters", "sectors", "columns"):
            held = raw.get(key) or []
            if not isinstance(held, list) or len(held) > MAX_RECIPE_ITEMS:
                raise RecipeError(
                    f"That screen lists more {key} than this tool reads."
                )
        try:
            picks = [
                Pick(
                    criterion=str(p["criterion"]),
                    weight=float(p.get("weight", 1.0)),
                    better=str(p.get("better") or ""),
                )
                for p in raw.get("picks") or []
            ]
            filters = [
                Filter(
                    criterion=str(f["criterion"]),
                    op=str(f["op"]),
                    value=float(f["value"]),
                    upper=None if f.get("upper") is None else float(f["upper"]),
                )
                for f in raw.get("filters") or []
            ]
            coverage = float(raw.get("min_coverage", DEFAULT_MIN_COVERAGE))
            # NaN passes every comparison a clamp makes, and then every
            # comparison the floor makes: the floor was switched off.
            if not math.isfinite(coverage):
                raise ValueError(coverage)
            for f in filters:
                if not math.isfinite(f.value) or (
                    f.upper is not None and not math.isfinite(f.upper)
                ):
                    raise ValueError(f.value)
        except (KeyError, TypeError, ValueError, OverflowError):
            raise RecipeError(
                "That file is not a saved screen, or it has been edited "
                "into a shape this tool cannot read."
            ) from None
        for f in filters:
            if f.op not in OPERATORS:
                raise RecipeError(f"Unknown filter operator {f.op!r}.")
        for p in picks:
            if p.better not in ("", "higher", "lower"):
                raise RecipeError(f"Unknown direction {p.better!r}.")
            if not math.isfinite(p.weight) or p.weight < 0:
                raise RecipeError("A weight must be zero or more.")
        return cls(
            name=str(raw.get("name") or "Untitled screen")[:120],
            description=str(raw.get("description") or "")[:600],
            picks=picks,
            filters=filters,
            sectors=[str(s) for s in raw.get("sectors") or []],
            within_sector=bool(raw.get("within_sector", False)),
            side=side,
            missing=missing,
            columns=list(dict.fromkeys(str(c)[:80] for c in raw.get("columns") or [])),
            method=method,
            combine=combine,
            min_coverage=min(max(coverage, 0.0), 1.0),
        )


@dataclass
class Scored:
    ticker: str
    score: float
    rank: int
    coverage: float                       # share of the recipe's weight with data
    parts: dict[str, float | None]        # criterion -> normalised score
    values: dict[str, float | None]       # criterion -> raw value
    equal_weight_rank: int = 0


@dataclass
class Result:
    recipe: Recipe
    rows: list[Scored] = field(default_factory=list)
    excluded: dict[str, str] = field(default_factory=dict)  # ticker -> reason
    compared: int = 0                     # size of the comparison group
    correlations: list[tuple[str, str, float]] = field(default_factory=list)

    def by_ticker(self) -> dict[str, Scored]:
        return {row.ticker: row for row in self.rows}


# ------------------------------------------------------------ normalising

def percentile_ranks(values: dict[str, float]) -> dict[str, float]:
    """Mid-rank percentiles, 0 to 100. Ties share a rank."""
    if not values:
        return {}
    ordered = sorted(values.values())
    n = len(ordered)
    out = {}
    for key, x in values.items():
        below = _count_below(ordered, x)
        equal = _count_below_or_equal(ordered, x) - below
        out[key] = 100.0 * (below + 0.5 * equal) / n
    return out


def _count_below(ordered: list[float], x: float) -> int:
    low, high = 0, len(ordered)
    while low < high:
        mid = (low + high) // 2
        if ordered[mid] < x:
            low = mid + 1
        else:
            high = mid
    return low


def _count_below_or_equal(ordered: list[float], x: float) -> int:
    low, high = 0, len(ordered)
    while low < high:
        mid = (low + high) // 2
        if ordered[mid] <= x:
            low = mid + 1
        else:
            high = mid
    return low


def z_scores(values: dict[str, float]) -> dict[str, float]:
    """Winsorised z-scores, held within three standard deviations."""
    if len(values) < 3:
        return {key: 0.0 for key in values}
    ordered = sorted(values.values())
    n = len(ordered)
    low = ordered[int(_WINSOR * (n - 1))]
    high = ordered[int(math.ceil((1 - _WINSOR) * (n - 1)))]
    clipped = {k: min(max(v, low), high) for k, v in values.items()}
    mean = sum(clipped.values()) / n
    spread = statistics.pstdev(clipped.values())
    if spread == 0:
        return {key: 0.0 for key in values}
    return {
        k: min(max((v - mean) / spread, -_Z_LIMIT), _Z_LIMIT)
        for k, v in clipped.items()
    }


def _normalise(
    values: dict[str, float], groups: dict[str, str] | None, method: str,
    higher_is_better: bool,
) -> dict[str, float]:
    scorer = percentile_ranks if method == "percentile" else z_scores
    if groups is None:
        scores = scorer(values)
    else:
        scores = {}
        by_group: dict[str, dict[str, float]] = {}
        for ticker, value in values.items():
            by_group.setdefault(groups.get(ticker, ""), {})[ticker] = value
        for members in by_group.values():
            scores.update(scorer(members))
    if higher_is_better:
        return scores
    if method == "percentile":
        return {k: 100.0 - v for k, v in scores.items()}
    return {k: -v for k, v in scores.items()}


def direction_of(panel: Panel, pick: Pick) -> str:
    criterion = panel.criteria.get(pick.criterion)
    if criterion is None:
        raise RecipeError(
            f"'{pick.criterion}' is not a criterion in this library."
        )
    better = pick.better or criterion.better
    if better not in ("higher", "lower"):
        raise RecipeError(
            f"'{criterion.label}' has no built-in direction. Say whether "
            f"higher or lower is better before ranking on it."
        )
    return better


# ----------------------------------------------------------------- scoring

def _spearman(a: dict[str, float], b: dict[str, float]) -> float | None:
    common = sorted(set(a) & set(b))
    if len(common) < 20:
        return None
    ra = percentile_ranks({k: a[k] for k in common})
    rb = percentile_ranks({k: b[k] for k in common})
    xs = [ra[k] for k in common]
    ys = [rb[k] for k in common]
    mean_x, mean_y = sum(xs) / len(xs), sum(ys) / len(ys)
    sx = math.sqrt(sum((x - mean_x) ** 2 for x in xs))
    sy = math.sqrt(sum((y - mean_y) ** 2 for y in ys))
    if sx == 0 or sy == 0:
        return None
    return sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, ys)) / (sx * sy)


def score(panel: Panel, recipe: Recipe, only: list[str] | None = None) -> Result:
    """Rank the panel on a recipe.

    `only` restricts the LISTING to those tickers - a portfolio, a
    watchlist - while each is still scored against the whole comparison
    group. A holding's percentile is its standing in the universe, not
    among the reader's other holdings.
    """
    active = [p for p in recipe.picks if p.weight > 0]
    if not active:
        raise RecipeError(
            "Pick at least one criterion and give it a weight above zero."
        )
    if recipe.method not in METHODS:
        raise RecipeError(f"Unknown scoring method {recipe.method!r}.")
    if recipe.combine not in COMBINES:
        raise RecipeError(f"Unknown way of combining criteria {recipe.combine!r}.")
    if recipe.combine == "geometric" and recipe.method != "percentile":
        raise RecipeError(
            "A geometric mean needs percentile scores; z-scores go below zero."
        )
    seen: set[str] = set()
    for pick in active:
        if pick.criterion in seen:
            raise RecipeError(
                f"'{pick.criterion}' is in the screen twice."
            )
        seen.add(pick.criterion)
    for flt in recipe.filters:
        if flt.criterion not in panel.criteria:
            raise RecipeError(
                f"The filter on '{flt.criterion}' names a criterion that "
                f"is not in this library."
            )

    groups = (
        {c.ticker: c.sector for c in panel.companies}
        if recipe.within_sector else None
    )
    normalised: dict[str, dict[str, float]] = {}
    for pick in active:
        better = direction_of(panel, pick)
        present = {
            t: v for t, v in panel.values[pick.criterion].items()
            if v is not None
        }
        normalised[pick.criterion] = _normalise(
            present, groups, recipe.method, better == "higher"
        )

    result = Result(recipe=recipe, compared=len(panel.companies))
    fill = _stand_in(recipe)
    recipe_weight = sum(pick.weight for pick in active)
    wanted_sectors = set(recipe.sectors)
    listed = set(only) if only is not None else None
    scored: list[Scored] = []
    equal: dict[str, float] = {}
    for company in panel.companies:
        ticker = company.ticker
        if listed is not None and ticker not in listed:
            continue
        if wanted_sectors and company.sector not in wanted_sectors:
            result.excluded[ticker] = f"Sector is {company.sector}"
            continue
        failed = next(
            (f for f in recipe.filters
             if not f.passes(panel.values[f.criterion].get(ticker))),
            None,
        )
        if failed is not None:
            label = panel.criteria[failed.criterion].label
            held = panel.values[failed.criterion].get(ticker)
            result.excluded[ticker] = (
                f"No value for {label}" if held is None
                else f"Fails the filter on {label}"
            )
            continue
        applicable = 0.0
        covered = 0.0
        filled = 0.0
        total = 0.0
        flat_total = 0.0
        flat_count = 0
        log_total = 0.0
        lowest: float | None = None
        parts: dict[str, float | None] = {}
        values: dict[str, float | None] = {}
        for pick in active:
            cid = pick.criterion
            values[cid] = panel.values[cid].get(ticker)
            if ticker in panel.not_applicable.get(cid, set()):
                parts[cid] = None
                continue
            applicable += pick.weight
            part = normalised[cid].get(ticker)
            parts[cid] = part
            if part is None:
                # Counted at the stand-in, never as data: the coverage
                # floor still reads only what was filed.
                if fill is not None:
                    filled += pick.weight
                    total += pick.weight * fill
                    log_total += pick.weight * math.log(max(fill, 0.5))
                    lowest = fill if lowest is None else min(lowest, fill)
                continue
            covered += pick.weight
            total += pick.weight * part
            # A percentile of zero would make the whole product zero
            # whatever else the company did; half a point is the floor.
            log_total += pick.weight * math.log(max(part, 0.5))
            lowest = part if lowest is None else min(lowest, part)
            flat_total += part
            flat_count += 1
        if applicable == 0:
            result.excluded[ticker] = (
                "None of the chosen criteria apply to this kind of company"
            )
            continue
        coverage = covered / recipe_weight
        # A hair of tolerance: two thirds of three equal weights is
        # 0.6666..., and a floor of 2/3 must not reject it on rounding.
        if covered == 0 or coverage < recipe.min_coverage - 1e-9:
            if applicable / recipe_weight < recipe.min_coverage - 1e-9:
                result.excluded[ticker] = (
                    f"Only {_percent(applicable / recipe_weight)} of the screen "
                    f"applies to this kind of company"
                )
            else:
                result.excluded[ticker] = (
                    f"Data for only {_percent(coverage)} of the screen by weight"
                )
            continue
        if recipe.combine == "geometric":
            combined = math.exp(log_total / (covered + filled))
        elif recipe.combine == "weakest":
            combined = lowest if lowest is not None else 0.0
        else:
            combined = total / (covered + filled)
        scored.append(Scored(
            ticker=ticker, score=combined, rank=0, coverage=coverage,
            parts=parts, values=values,
        ))
        equal[ticker] = flat_total / flat_count

    scored.sort(key=lambda row: (-row.score, row.ticker))
    flat_order = sorted(equal, key=lambda t: (-equal[t], t))
    flat_rank = {ticker: i for i, ticker in enumerate(flat_order, 1)}
    for index, row in enumerate(scored, 1):
        row.rank = index
        row.equal_weight_rank = flat_rank[row.ticker]
    result.rows = scored

    ids = [p.criterion for p in active]
    for i, first in enumerate(ids):
        for second in ids[i + 1:]:
            rho = _spearman(normalised[first], normalised[second])
            if rho is not None:
                result.correlations.append((first, second, rho))
    return result


def standing(
    values: dict[str, float | None], ticker: str, higher_is_better: bool,
    among: set[str] | None = None,
) -> float | None:
    """Where one company sits on one criterion, 0 to 100, further right
    being better. `among` narrows the comparison to a set of tickers -
    the company's sector."""
    mine = values.get(ticker)
    if mine is None:
        return None
    population = [
        v for t, v in values.items()
        if v is not None and (among is None or t in among)
    ]
    if not population:
        return None
    below = sum(1 for v in population if v < mine)
    equal = sum(1 for v in population if v == mine)
    position = 100.0 * (below + 0.5 * equal) / len(population)
    return position if higher_is_better else 100.0 - position
