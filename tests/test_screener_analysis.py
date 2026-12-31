"""The Analysis view's figures, held to the same sums done in Python.

analysis.js works out everything the view says - what the screen's top
quarter of a year ago has made since, who has climbed, which names
survive a change of weights, what the price expects, who is on the
other side, who is one criterion away. Each is recomputed here from the
Python ranking, by the plainest code that does it, over the same awkward
panel the ranking itself is tested on. A sentence on the page is only as
good as the number under it.
"""

from __future__ import annotations

import copy
import json
import math
import random
import statistics
import subprocess

import pytest

from asset_screener.library import load_library
from asset_screener.scoring import Pick, Recipe, percentile_ranks, score
from asset_screener.ui import workspace
from tests.test_screener_workspace import NODE, made_up_panel, screens

pytestmark = pytest.mark.skipif(NODE is None, reason="node is not installed")

RUNNER = """
const fs = require('fs');
const Scoring = require(process.argv[2] + '/score.js');
const Analysis = require(process.argv[2] + '/analysis.js');
const job = JSON.parse(fs.readFileSync(process.argv[3], 'utf8'));
const ctx = Scoring.context(job.data);
process.stdout.write(JSON.stringify({
  constants: {runs: Analysis.RUNS, seed: Analysis.SEED, swing: Analysis.SWING, beneish: Analysis.BENEISH, tests: Analysis.TESTS,
    draws: Analysis.DRAWS, floor: Analysis.YIELD_FLOOR, priced: Object.keys(Analysis.PRICED), styles: Analysis.STYLES},
  built: job.recipes.map(r => Analysis.build(ctx, r, Scoring.score(ctx, r))),
}));
"""

# The criteria the analysis reads by name, whatever the screen ranks on.
READ = (
    "implied_growth", "expectations_gap", "ebit_yield", "short_interest",
    "return_12m", "insider_net_buying", "insider_cluster", "accruals",
    "receivables_vs_revenue", "beneish_m", "late_filings", "restatement_notices",
)


def panel_with_everything():
    """The made-up panel, plus every criterion the analysis reads."""
    panel = made_up_panel()
    library = {c.id: c for c in load_library().criteria}
    rng = random.Random(23)
    for cid in READ:
        values = {}
        for row in panel.companies:
            if rng.random() < 0.15:
                values[row.ticker] = None
            elif cid in ("late_filings", "restatement_notices"):
                values[row.ticker] = float(rng.random() < 0.08)
            elif cid == "insider_cluster":
                values[row.ticker] = float(rng.choice([0, 0, 0, 1, 2, 3]))
            elif cid == "beneish_m":
                values[row.ticker] = rng.gauss(-2.4, 0.6)
            elif cid == "ebit_yield":
                values[row.ticker] = rng.gauss(0.06, 0.05)
            else:
                values[row.ticker] = rng.gauss(0.0, 0.2)
        panel.values[cid] = values
        panel.not_applicable[cid] = set()
        panel.criteria[cid] = library[cid]
    return panel


def a_year_ago(panel) -> tuple[object, dict]:
    """The same panel with every figure moved a little and a few gone,
    and a price change for most companies."""
    rng = random.Random(41)
    then = copy.deepcopy(panel)
    for cid, held in then.values.items():
        for ticker, value in held.items():
            if value is None:
                continue
            held[ticker] = None if rng.random() < 0.05 else value + rng.gauss(0, 0.15) * (abs(value) + 0.1)
    returns = {
        c.ticker: rng.gauss(0.08, 0.3) for c in panel.companies if rng.random() > 0.06
    }
    slice_ = {
        "as_of": "2025-03-01", "end": "2026-03-01", "returns": returns,
        "values": {cid: {t: v for t, v in held.items() if v is not None}
                   for cid, held in then.values.items()},
    }
    return then, slice_


def analysed(panel, recipes, tmp_path, then=None, notes=None) -> dict:
    job = tmp_path / "job.json"
    job.write_text(json.dumps({
        "data": workspace.payload(panel, then=then, notes=notes),
        "recipes": [r.to_dict() for r in recipes],
    }))
    runner = tmp_path / "run.js"
    runner.write_text(RUNNER)
    done = subprocess.run(
        [NODE, str(runner), str(workspace.FOLDER), str(job)],
        capture_output=True, text=True, timeout=180,
    )
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def ranked_or_none(panel, recipe):
    try:
        return score(panel, recipe)
    except Exception:
        return None


@pytest.fixture(scope="module")
def world(tmp_path_factory):
    panel = panel_with_everything()
    then, slice_ = a_year_ago(panel)
    recipes = list(screens(panel))
    seen = analysed(panel, recipes, tmp_path_factory.mktemp("analysis"), then=slice_)
    cases = [
        (recipe, ranked_or_none(panel, recipe), ranked_or_none(then, recipe), got)
        for recipe, got in zip(recipes, seen["built"])
    ]
    return {"panel": panel, "then": then, "slice": slice_, "cases": cases,
            "constants": seen["constants"]}


def ranked(world):
    return [c for c in world["cases"] if c[1] is not None and c[1].rows]


def close(a, b, tolerance=1e-9):
    if a is None or b is None:
        return a is None and b is None
    return math.isclose(a, b, rel_tol=tolerance, abs_tol=tolerance)


def active(recipe):
    return [p for p in recipe.picks if p.weight > 0]


def top_count(n):
    return 0 if n < 8 else min(25, max(3, math.floor(n / 4 + 0.5)))


def mid_ranks(xs):
    order = sorted(range(len(xs)), key=lambda i: xs[i])
    out, i = [0.0] * len(xs), 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and xs[order[j + 1]] == xs[order[i]]:
            j += 1
        for k in range(i, j + 1):
            out[order[k]] = (i + j) / 2 + 1
        i = j + 1
    return out


def spearman(xs, ys):
    if len(xs) < 20:
        return None
    a, b = mid_ranks(xs), mid_ranks(ys)
    ma, mb = sum(a) / len(a), sum(b) / len(b)
    sa = math.sqrt(sum((x - ma) ** 2 for x in a))
    sb = math.sqrt(sum((y - mb) ** 2 for y in b))
    if sa == 0 or sb == 0:
        return None
    return sum((x - ma) * (y - mb) for x, y in zip(a, b)) / (sa * sb)


def combined(parts, weights, combine, skip=None):
    """One company's score from its standings, as scoring.py combines them."""
    held = [(w, p) for k, (w, p) in enumerate(zip(weights, parts)) if p is not None and k != skip]
    if not held:
        return None
    covered = sum(w for w, _ in held)
    if combine == "geometric":
        return math.exp(sum(w * math.log(max(p, 0.5)) for w, p in held) / covered)
    if combine == "weakest":
        return min(p for _, p in held)
    return sum(w * p for w, p in held) / covered


def standings(panel, recipe, row, picks):
    """A company's standings as the score counted them: a figure it does
    not have stands in at the middle or the bottom where the screen says
    so, and is left out otherwise."""
    from asset_screener.scoring import _stand_in

    fill, out = _stand_in(recipe), []
    for pick in picks:
        part = row.parts.get(pick.criterion)
        if part is None and fill is not None and row.ticker not in panel.not_applicable.get(pick.criterion, set()):
            part = fill
        out.append(part)
    return out


def test_a_screen_that_ranks_nothing_has_no_analysis(world):
    for _, result, _, got in world["cases"]:
        if result is None or not result.rows:
            assert got is None
    assert len(ranked(world)) > 30, "the fixture stopped exercising anything"


def test_the_top_is_twenty_five_or_a_quarter_of_a_short_list(world):
    for _, result, _, got in ranked(world):
        assert got["top"] == top_count(len(result.rows))
        assert got["n"] == len(result.rows)


# ---------------------------------------------------------------- a year on

def test_a_year_on_is_the_old_ranking_set_against_what_prices_did(world):
    returns, seen = world["slice"]["returns"], 0
    for recipe, result, old, got in ranked(world):
        past = got["past"]
        if not got["top"]:
            assert past is None
            continue
        held = [r for r in (old.rows if old else []) if r.ticker in returns]
        if old is None or len(old.rows) < 8 or len(held) < 8:
            assert past["ok"] is False
            continue
        assert past["ok"] and past["n"] == len(held) and past["ranked"] == len(old.rows)
        rets = [returns[r.ticker] for r in held]
        size = len(held) // 4
        groups = [rets[:size], rets[size:2 * size], rets[2 * size:3 * size], rets[3 * size:]]
        for group, quarter in zip(groups, past["quarters"]):
            assert quarter["n"] == len(group)
            assert close(quarter["mean"], statistics.fmean(group))
            assert close(quarter["median"], statistics.median(group))
        assert close(past["all"]["mean"], statistics.fmean(rets))
        assert close(past["all"]["median"], statistics.median(rets))
        assert close(past["spread"], statistics.fmean(groups[0]) - statistics.fmean(groups[3]))
        typical = statistics.median(rets)
        assert (past["beat"], past["of"]) == (sum(1 for x in groups[0] if x > typical), size)
        assert close(past["ic"], spearman([r.score for r in held], rets), 1e-7)
        seen += 1
    assert seen > 25


def test_who_has_moved_is_rank_then_against_rank_now(world):
    """The headline counts the top N, so the two lists are the top N: in
    it now and not then, in it then and not now. They used to be the top
    QUARTER under a sentence about the top 25."""
    returns, seen = world["slice"]["returns"], 0
    for recipe, result, old, got in ranked(world):
        past = got["past"]
        if not past or not past["ok"]:
            continue
        top = got["top"]
        before = {r.ticker: r.rank for r in old.rows}
        assert past["was"] == before
        stayed = sum(1 for r in result.rows[:top] if before.get(r.ticker, 10 ** 9) <= top)
        assert (past["stayed"], past["top"]) == (stayed, top)
        new = sorted(
            ((before[r.ticker] - r.rank, r.rank) for r in result.rows
             if r.ticker in before and r.rank <= top < before[r.ticker]),
            key=lambda x: (-x[0], x[1]),
        )
        assert [(m["d"], m["rank"]) for m in past["up"]] == new
        gone = sorted(
            ((before[r.ticker] - r.rank, before[r.ticker]) for r in result.rows
             if r.ticker in before and before[r.ticker] <= top < r.rank),
        )
        assert [(m["d"], m["was"]) for m in past["down"]] == gone
        typical = statistics.median([returns[r.ticker] for r in old.rows if r.ticker in returns])
        # The price "has not followed" a name that rose up the list. On a
        # screen for buying that is one that did less than the typical
        # company; on a short screen, where rising means looking worse,
        # it is one that did no worse.
        short = getattr(recipe, "side", "long") == "short"

        def lagged(ticker: str) -> bool:
            if ticker not in returns:
                return False
            return returns[ticker] >= typical if short else returns[ticker] < typical

        for m in past["up"]:
            assert close(m["ret"], returns.get(m["t"]))
            assert m["lag"] == lagged(m["t"])
        edge = max(top, len(result.rows) // 4)
        # INTO the top quarter: from outside it. A name already inside
        # that rose further used to be counted as having climbed in.
        quiet = [
            r.ticker for r in result.rows
            if r.ticker in before and r.rank <= edge < before[r.ticker]
            and lagged(r.ticker)
        ]
        assert past["quiet"] == len(quiet) and past["edge"] == edge
        assert {m["t"] for m in past["quietNames"]} <= set(quiet)
        assert len(past["quietNames"]) == min(10, len(quiet))
        seen += 1
    assert seen > 25


def sector_relative(panel, held, rets):
    by = {}
    sector = {c.ticker: c.sector for c in panel.companies}
    for r, x in zip(held, rets):
        by.setdefault(sector[r.ticker], []).append(x)
    everyone = statistics.fmean(rets)
    return [
        x - (statistics.fmean(by[sector[r.ticker]]) if len(by[sector[r.ticker]]) >= 3 else everyone)
        for r, x in zip(held, rets)
    ]


def test_the_gap_is_the_typical_name_and_is_given_within_sectors_and_with_a_range(world):
    """A mean is one stock's to move: Moderna alone took a quarter from
    +13% to +23%. The headline gap is median against median, it is given
    again with each return set against its own sector, and it carries the
    range it falls in when the same companies are drawn again."""
    panel, returns, seen = world["panel"], world["slice"]["returns"], 0
    assert world["constants"]["draws"] == 400
    for recipe, result, old, got in ranked(world):
        past = got["past"]
        if not past or not past["ok"]:
            continue
        held = [r for r in old.rows if r.ticker in returns]
        rets = [returns[r.ticker] for r in held]
        size = len(held) // 4
        assert close(past["gap"], statistics.median(rets[:size]) - statistics.median(rets))
        inside = sector_relative(panel, held, rets)
        assert close(past["inside"]["gap"], statistics.median(inside[:size]) - statistics.median(inside))
        assert close(past["inside"]["ic"], spearman([r.score for r in held], inside), 1e-7)
        assert close(past["icBand"], 1.96 / math.sqrt(len(held) - 1))
        for low, high in (past["gapBand"], past["inside"]["band"]):
            assert low <= high
        # the range is a range of THIS figure: it straddles it far more often than not
        seen += past["gapBand"][0] <= past["gap"] <= past["gapBand"][1]
        means = {x["s"]: x["mean"] for x in past["inside"]["sectors"]}
        sector = {c.ticker: c.sector for c in panel.companies}
        for name, mean in means.items():
            group = [x for r, x in zip(held, rets) if sector[r.ticker] == name]
            assert len(group) >= 3 and close(mean, statistics.fmean(group))
        assert past["short"] == (recipe.side == "short")
    assert seen > 20


def test_each_criterion_is_tested_on_its_own(world):
    """Which criteria earned their weight: each one's standing a year ago
    against the return since, raw and within sectors."""
    panel, then, returns, seen = world["panel"], world["then"], world["slice"]["returns"], 0
    for recipe, result, old, got in ranked(world):
        past = got["past"]
        if not past or not past["ok"]:
            continue
        held = [r for r in old.rows if r.ticker in returns]
        rets = [returns[r.ticker] for r in held]
        inside = sector_relative(panel, held, rets)
        assert [c["id"] for c in past["criteria"]] == [p.criterion for p in active(recipe)]
        for pick, line in zip(active(recipe), past["criteria"]):
            better = pick.better or panel.criteria[pick.criterion].better
            values = {t: v for t, v in then.values[pick.criterion].items() if v is not None}
            groups = {c.ticker: c.sector for c in panel.companies} if recipe.within_sector else None
            from asset_screener.scoring import _normalise

            stand = _normalise(values, groups, recipe.method, better == "higher")
            xs, ys, zs = [], [], []
            for r, x, z in zip(held, rets, inside):
                if r.ticker in stand and r.ticker not in then.not_applicable.get(pick.criterion, set()):
                    xs.append(stand[r.ticker]); ys.append(x); zs.append(z)
            assert line["n"] == len(xs)
            assert close(line["ic"], spearman(xs, ys), 1e-7)
            assert close(line["icInside"], spearman(xs, zs), 1e-7)
            seen += line["ic"] is not None
    assert seen > 40


def test_the_same_test_is_run_on_each_quarter(tmp_path):
    panel = panel_with_everything()
    slices = []
    for seed in (5, 6, 7):
        rng = random.Random(seed)
        then = copy.deepcopy(panel)
        for held in then.values.values():
            for ticker, value in held.items():
                if value is not None:
                    held[ticker] = value + rng.gauss(0, 0.1) * (abs(value) + 0.1)
        slices.append((then, {
            "as_of": f"2026-0{seed - 4}-01", "end": f"2026-0{seed - 3}-01",
            "returns": {c.ticker: rng.gauss(0.02, 0.12) for c in panel.companies if rng.random() > 0.05},
            "values": {cid: {t: v for t, v in held.items() if v is not None}
                       for cid, held in then.values.items()},
        }))
    recipes = [r for r in screens(panel)][:8]
    job = tmp_path / "job.json"
    job.write_text(json.dumps({
        "data": workspace.payload(panel, periods=[s for _, s in slices]),
        "recipes": [r.to_dict() for r in recipes],
    }))
    runner = tmp_path / "run.js"
    runner.write_text(RUNNER)
    done = subprocess.run([NODE, str(runner), str(workspace.FOLDER), str(job)],
                          capture_output=True, text=True, timeout=180)
    assert done.returncode == 0, done.stderr
    seen = 0
    for recipe, got in zip(recipes, json.loads(done.stdout)["built"]):
        if got is None or not got["top"]:
            continue
        lines = {x["as_of"]: x for x in got["periods"]["names"]}
        for then, slice_ in slices:
            old = ranked_or_none(then, recipe)
            held = [r for r in (old.rows if old else []) if r.ticker in slice_["returns"]]
            if old is None or len(old.rows) < 8 or len(held) < 8:
                assert slice_["as_of"] not in lines
                continue
            rets = [slice_["returns"][r.ticker] for r in held]
            size = len(held) // 4
            line = lines[slice_["as_of"]]
            # the quarterly panels go over the wire at six figures
            assert math.isclose(line["gap"], statistics.median(rets[:size]) - statistics.median(rets), abs_tol=2e-5)
            assert line["n"] == len(held)
            seen += 1
        assert got["periods"]["led"] == sum(1 for x in got["periods"]["names"] if x["gapInside"] > 0)
    assert seen > 10


def test_two_criteria_that_rank_alike_are_named_and_the_score_is_set_beside_plain_styles(world):
    panel, seen = world["panel"], 0
    assert [s["id"] for s in world["constants"]["styles"]] == [
        "ebit_yield", "momentum_12_1", "roic", "market_cap", "volatility"]
    for recipe, result, _, got in ranked(world):
        overlap, picks = got["overlap"], active(recipe)
        if len(result.rows) < 20:
            assert overlap is None
            continue
        expected = {}
        for a in range(len(picks)):
            for b in range(a + 1, len(picks)):
                xs, ys = [], []
                for r in result.rows:
                    x, y = r.parts.get(picks[a].criterion), r.parts.get(picks[b].criterion)
                    if x is not None and y is not None:
                        xs.append(x); ys.append(y)
                rho = spearman(xs, ys)
                if rho is not None:
                    expected[(picks[a].criterion, picks[b].criterion)] = rho
        assert {(t["a"], t["b"]) for t in overlap["twins"]} == set(expected)
        for t in overlap["twins"]:
            assert close(t["rho"], expected[(t["a"], t["b"])], 1e-7)
        sizes = [abs(t["rho"]) for t in overlap["twins"]]
        assert sizes == sorted(sizes, reverse=True)
        assert [t for t in overlap["close"]] == [t for t in overlap["twins"] if abs(t["rho"]) >= 0.6]
        for style in overlap["styles"]:
            if style["id"] != "ebit_yield":
                continue
            place = percentile_ranks({k: v for k, v in panel.values["ebit_yield"].items() if v is not None})
            pairs = [(r.score, place[r.ticker]) for r in result.rows if r.ticker in place]
            assert close(style["rho"], spearman([a for a, _ in pairs], [b for _, b in pairs]), 1e-7)
            assert style["own"] == any(p.criterion == "ebit_yield" for p in picks)
            seen += 1
    assert seen > 20


def test_a_criterion_with_no_figure_a_year_ago_is_named(tmp_path):
    panel = panel_with_everything()
    _, slice_ = a_year_ago(panel)
    ids = list(panel.criteria)
    slice_["values"][ids[0]] = {}
    recipe = Recipe(picks=[Pick(c, 10.0) for c in ids[:4]])
    got = analysed(panel, [recipe], tmp_path, then=slice_)["built"][0]
    assert [m["id"] for m in got["past"]["missing"]] == [ids[0]]
    assert got["past"]["ok"], "three of four criteria is enough to rank on"
    without = analysed(panel, [recipe], tmp_path)["built"][0]
    assert without["past"] is None, "no year of prices, so nothing is claimed"


# ------------------------------------------------------- a change of weights

def generator(seed):
    """The generator in analysis.js, bit for bit."""
    state = seed & 0xFFFFFFFF

    def imul(a, b):
        return (a * b) & 0xFFFFFFFF

    def step():
        nonlocal state
        state = (state + 0x6D2B79F5) & 0xFFFFFFFF
        t = state
        t = imul(t ^ (t >> 15), t | 1)
        t ^= (t + imul(t ^ (t >> 7), t | 61)) & 0xFFFFFFFF
        return ((t ^ (t >> 14)) & 0xFFFFFFFF) / 4294967296

    return step


def test_the_weights_are_moved_and_each_top_name_counted(world):
    constants, seen = world["constants"], 0
    runs, span = constants["runs"], math.log(constants["swing"])
    for recipe, result, _, got in ranked(world):
        robust, top = got["robust"], got["top"]
        if not top:
            assert robust is None
            continue
        picks = active(recipe)
        fixed = len(picks) < 2 or recipe.combine == "weakest"
        assert robust["fixed"] == fixed and robust["n"] == top
        assert [x["t"] for x in robust["names"]] == [r.ticker for r in result.rows[:top]]
        if fixed:
            assert all(x["stay"] == 1 for x in robust["names"])
            assert robust["core"] == top and not robust["shaky"] and not robust["knocking"]
            continue
        rows = [(r.ticker, standings(world["panel"], recipe, r, picks)) for r in result.rows]
        weights, count, draw = [p.weight for p in picks], {t: 0 for t, _ in rows}, generator(constants["seed"])
        for _ in range(runs):
            moved = [w * math.exp((draw() * 2 - 1) * span) for w in weights]
            order = sorted(rows, key=lambda row: (-combined(row[1], moved, recipe.combine), row[0]))
            for ticker, _ in order[:top]:
                count[ticker] += 1
        # Two scores a rounding error apart can swap between the two
        # languages, so a count may differ by a run or two and no more.
        for x in robust["names"]:
            assert abs(x["stay"] * runs - count[x["t"]]) <= 2, (x, count[x["t"]])
        assert abs(robust["core"] - sum(1 for r in result.rows[:top] if count[r.ticker] / runs >= 0.9)) <= 1
        # "however the weights are moved" is the names that never leave, counted apart
        assert robust["always"] == sum(1 for x in robust["names"] if x["stay"] == 1)
        assert robust["always"] <= robust["core"]
        for x in robust["shaky"]:
            assert x["stay"] < 0.5
        for x in robust["knocking"]:
            assert x["stay"] >= 0.5 and x["rank"] > top
        seen += 1
    assert seen > 15


def test_what_the_weights_changed_against_equal_weights(world):
    for _, result, _, got in ranked(world):
        rows = result.rows
        size = got["top"] or min(25, len(rows))
        kept = sum(1 for r in rows if r.rank <= size and r.equal_weight_rank <= size)
        assert (got["equal"]["of"], got["equal"]["kept"]) == (size, kept)
        gains = sorted((r.equal_weight_rank - r.rank for r in rows), reverse=True)
        assert [m["d"] for m in got["equal"]["up"]] == [d for d in gains if d > 0][:5]
        assert [m["d"] for m in got["equal"]["down"]] == [d for d in reversed(gains) if d < 0][:5]


# ------------------------------------------------------------------ the price

def test_what_the_price_expects_is_two_library_criteria(world):
    panel, seen = world["panel"], 0
    need, gap = panel.values["implied_growth"], panel.values["expectations_gap"]

    def both(rows):
        return [r for r in rows if need.get(r.ticker) is not None and gap.get(r.ticker) is not None]

    for recipe, result, _, got in ranked(world):
        price, top = got["price"], got["top"]
        mine = both(result.rows[:top])
        if not top or not mine:
            assert price is None
            continue
        everyone = both(result.rows)
        assert (price["read"], price["under"]) == (len(mine), sum(1 for r in mine if gap[r.ticker] < 0))
        assert (price["listRead"], price["listUnder"]) == (
            len(everyone), sum(1 for r in everyone if gap[r.ticker] < 0))
        for x in price["names"]:
            assert close(x["need"], need[x["t"]]) and close(x["gap"], gap[x["t"]])
            assert close(x["done"], need[x["t"]] - gap[x["t"]])
        gaps = [x["gap"] for x in price["names"]]
        assert gaps == sorted(gaps), "the most underpriced comes first"
        assert price["inScreen"] == any(
            p.criterion in ("implied_growth", "expectations_gap") for p in active(recipe))
        seen += 1
    assert seen > 25


# -------------------------------------------------------------- the other side

def flags(panel, places, tests, ticker):
    out = []
    for test in tests:
        value = panel.values[test["id"]].get(ticker)
        if value is None:
            continue
        place = places[test["id"]][ticker]
        if "high" in test and not place >= test["high"]:
            continue
        if "low" in test and not place <= test["low"]:
            continue
        if "above" in test and not value > test["above"]:
            continue
        if "below" in test and not value < test["below"]:
            continue
        out.append(test["id"])
    return out


POSITIONED = {"shorts", "price", "insiders"}


def test_the_other_side_is_each_test_read_off_the_panel(world):
    """Every test with a figure for the company, except the ones the
    screen itself ranks on: a screen built on accruals is not told that
    its top names have high accruals."""
    panel, tests, seen, skipped = world["panel"], world["constants"]["tests"], 0, 0
    assert world["constants"]["beneish"] == -1.78
    kind = {t["id"]: t["kind"] for t in tests}
    places = {
        t["id"]: percentile_ranks({k: v for k, v in panel.values[t["id"]].items() if v is not None})
        for t in tests
    }
    cluster = panel.values["insider_cluster"]
    for recipe, result, _, got in ranked(world):
        against, top = got["against"], got["top"]
        if not top:
            assert against is None
            continue
        own = {p.criterion for p in active(recipe)} & set(kind)
        run = [t for t in tests if t["id"] not in own]
        assert [o["id"] for o in against["own"]] == [p.criterion for p in active(recipe) if p.criterion in kind]
        assert against["tests"] == [t["id"] for t in run]
        skipped += bool(own)
        mine = {r.ticker: flags(panel, places, run, r.ticker) for r in result.rows[:top]}
        mine = {t: f for t, f in mine.items() if f}
        assert {x["t"]: [f["id"] for f in x["flags"]] for x in against["names"]} == mine
        assert against["clear"] == top - len(mine)
        # someone positioned against it, and a mark on the accounts, are counted apart
        assert [x["t"] for x in against["positioned"]] == [
            t for t, f in mine.items() if any(kind[i] in POSITIONED for i in f)]
        assert [x["t"] for x in against["accounts"]] == [
            t for t, f in mine.items() if any(kind[i] not in POSITIONED for i in f)]
        # unflagged and unread on some test is not the same as clean
        read = lambda t: sum(1 for x in run if panel.values[x["id"]].get(t) is not None)
        assert against["partly"] == sum(
            1 for r in result.rows[:top] if r.ticker not in mine and read(r.ticker) < len(run))
        listed = sum(1 for r in result.rows if flags(panel, places, run, r.ticker))
        assert (against["listFlagged"], against["list"]) == (listed, len(result.rows))
        assert [x["t"] for x in against["buying"]] == [
            r.ticker for r in result.rows[:top] if (cluster.get(r.ticker) or 0) >= 2]
        bottom = result.rows[int(len(result.rows) * 0.75):]
        buying = [r.ticker for r in bottom if (cluster.get(r.ticker) or 0) >= 2]
        assert {x["t"] for x in against["contrary"]} <= set(buying)
        assert len(against["contrary"]) == min(5, len(buying))
        seen += 1
    assert seen > 25


# ---------------------------------------------------------- one criterion away

def test_one_criterion_away_is_the_score_without_the_weakest(world):
    seen = 0
    for recipe, result, _, got in ranked(world):
        flaw, top, picks = got["flaw"], got["top"], active(recipe)
        if not top or len(picks) < 3:
            assert flaw is None
            continue
        weak = -0.67 if recipe.method == "zscore" else 25
        weights = [p.weight for p in picks]
        scores = [r.score for r in result.rows]
        expected = []
        for r in result.rows[top:]:
            parts = [r.parts.get(p.criterion) for p in picks]
            have = [(part, k) for k, part in enumerate(parts) if part is not None]
            if len(have) < 3:
                continue
            worst = min(have, key=lambda x: (x[0], x[1]))
            if worst[0] > weak:
                continue
            again = combined(standings(world["panel"], recipe, r, picks), weights, recipe.combine, skip=worst[1])
            would = 1 + sum(1 for s in scores if s > again + 1e-12)
            if would <= top:
                expected.append((would, r.rank, r.ticker, picks[worst[1]].criterion))
        expected.sort()
        assert flaw["found"] == len(expected)
        assert [(x["would"], x["rank"], x["t"], x["id"]) for x in flaw["names"]] == expected[:6]
        seen += bool(expected)
    assert seen > 5


# --------------------------------------------------------------------- pairs

def test_a_pair_is_one_sector_one_score_and_two_prices(world):
    panel, seen = world["panel"], 0
    constants = world["constants"]
    yields = panel.values["ebit_yield"]
    sector = {c.ticker: c.sector for c in panel.companies}
    assert constants["floor"] == 0.01
    for recipe, result, _, got in ranked(world):
        pairs = got["pairs"]
        if len(result.rows) < 8:
            assert pairs is None
            continue
        assert pairs["id"] == "ebit_yield"
        picks = active(recipe)
        priced = [p for p in picks if p.criterion in constants["priced"]]
        assert len(pairs["priced"]) == len(priced)
        if len(priced) == len(picks):
            assert pairs.get("all") and pairs["names"] == []
            continue
        near = 0.15 if recipe.method == "zscore" else 3
        # A screen that ranks on price is matched on the rest of itself.
        weights = [0 if p.criterion in constants["priced"] else p.weight for p in picks]

        def like(r):
            if not priced:
                return r.score
            parts = [part if w > 0 else None for part, w in zip(standings(panel, recipe, r, picks), weights)]
            return combined(parts, weights, recipe.combine)

        quarter = {r.ticker: r for r in result.rows[:math.ceil(len(result.rows) / 4)]}
        used = set()
        for pair in pairs["names"]:
            cheap, dear = pair["cheap"], pair["dear"]
            assert cheap["t"] in quarter and dear["t"] in quarter
            assert sector[cheap["t"]] == sector[dear["t"]] == pair["sector"]
            assert abs(like(quarter[cheap["t"]]) - like(quarter[dear["t"]])) <= near + 1e-9
            assert close(cheap["y"], yields[cheap["t"]]) and close(dear["y"], yields[dear["t"]])
            # the dearer side still earns something: no ratio to almost nothing
            assert cheap["y"] >= dear["y"] >= constants["floor"]
            assert close(pair["ratio"], cheap["y"] / dear["y"])
            assert pair["ratio"] >= 1.5
            assert not {cheap["t"], dear["t"]} & used, "a company is in one pair at most"
            used |= {cheap["t"], dear["t"]}
            seen += 1
        ratios = [p["ratio"] for p in pairs["names"]]
        assert ratios == sorted(ratios, reverse=True) and len(ratios) <= 5
    assert seen > 10


def test_each_side_of_a_pair_carries_its_flags(world):
    """Super Micro was offered as the cheap half of a pair with the worst
    accruals on the list and nothing on the row to say so."""
    panel, tests, seen = world["panel"], world["constants"]["tests"], 0
    places = {
        t["id"]: percentile_ranks({k: v for k, v in panel.values[t["id"]].items() if v is not None})
        for t in tests
    }
    for recipe, result, _, got in ranked(world):
        for pair in (got["pairs"] or {}).get("names", []):
            for side in (pair["cheap"], pair["dear"]):
                assert side["flags"] == len(flags(panel, places, tests, side["t"]))
                seen += 1
    assert seen > 10


# --------------------------------------------------------------------- notes

def test_a_note_is_quoted_as_written_beside_the_rank(tmp_path):
    panel = panel_with_everything()
    ids = list(panel.criteria)
    recipe = Recipe(picks=[Pick(c, 10.0) for c in ids[:4]], sectors=["Technology", "Energy"])
    result = score(panel, recipe)
    inside, outside = result.rows[3].ticker, next(iter(result.excluded))
    notes = {
        inside: {"title": "A", "finding": "The margin is <b>not</b> what it looks.",
                 "metric": "Price implies FCF growth", "value": "6.8%", "record": "12.5%"},
        outside: {"title": "B", "finding": "Left out.", "metric": "", "value": "", "record": ""},
    }
    got = analysed(panel, [recipe], tmp_path, notes=notes)["built"][0]["notes"]
    assert got["of"] == len(result.rows)
    assert [(x["t"], x["rank"], x["finding"]) for x in got["names"]] == [
        (inside, 4, "The margin is <b>not</b> what it looks."), (outside, None, "Left out."),
    ]
    assert analysed(panel, [recipe], tmp_path)["built"][0]["notes"] is None


# ------------------------------------------------------------------ left out

def test_everyone_left_out_is_counted_once_under_a_reason(world):
    panel = world["panel"]
    for recipe, result, _, got in ranked(world):
        assert got["left"]["total"] == len(result.excluded)
        assert sum(r["n"] for r in got["left"]["reasons"]) == len(result.excluded)
        pool = [c.ticker for c in panel.companies
                if not recipe.sectors or c.sector in recipe.sectors]
        assert got["left"]["pool"] == len(pool)
        for pick, entry in zip(active(recipe), got["left"]["coverage"]):
            skipped = panel.not_applicable.get(pick.criterion, set())
            applies = [t for t in pool if t not in skipped]
            have = [t for t in applies if panel.values[pick.criterion].get(t) is not None]
            assert (entry["applies"], entry["have"]) == (len(applies), len(have))


def test_reasons_are_said_once_however_many_figures_they_carry(tmp_path):
    panel = made_up_panel()
    ids = list(panel.criteria)
    recipe = Recipe(picks=[Pick(c, 10.0) for c in ids[:6]], min_coverage=1.0,
                    sectors=["Technology", "Energy"])
    got = analysed(panel, [recipe], tmp_path)["built"][0]
    reasons = {r["reason"] for r in got["left"]["reasons"]}
    assert "Outside the sectors you chose" in reasons
    assert "Too little data for this screen" in reasons
    assert not any(ch.isdigit() for r in reasons for ch in r)
