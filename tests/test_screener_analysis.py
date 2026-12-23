"""The Analysis view's figures, held to the same sums done in Python.

analysis.js works out everything the view draws - the spread of the
scores, how much of it each criterion accounts for, the sector mix of
the top quarter, criteria that rank alike, what the weights changed.
Each is recomputed here from the Python ranking, by the plainest code
that does it, over the same awkward panel the ranking itself is tested
on. A chart is only as good as the number under it.
"""

from __future__ import annotations

import json
import math
import statistics
import subprocess

import pytest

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
process.stdout.write(JSON.stringify(job.recipes.map(r => Analysis.build(ctx, r, Scoring.score(ctx, r)))));
"""


def analysed(panel, recipes, tmp_path) -> list[dict | None]:
    job = tmp_path / "job.json"
    job.write_text(json.dumps({
        "data": workspace.payload(panel),
        "recipes": [r.to_dict() for r in recipes],
    }))
    runner = tmp_path / "run.js"
    runner.write_text(RUNNER)
    done = subprocess.run(
        [NODE, str(runner), str(workspace.FOLDER), str(job)],
        capture_output=True, text=True, timeout=120,
    )
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


@pytest.fixture(scope="module")
def cases(tmp_path_factory):
    panel = made_up_panel()
    recipes = [r for r in screens(panel)]
    seen = analysed(panel, recipes, tmp_path_factory.mktemp("analysis"))
    out = []
    for recipe, got in zip(recipes, seen):
        try:
            result = score(panel, recipe)
        except Exception:
            result = None
        out.append((panel, recipe, result, got))
    return out


def ranked(cases):
    return [c for c in cases if c[2] is not None and c[2].rows]


def close(a, b, tolerance=1e-9):
    if a is None or b is None:
        return a is None and b is None
    return math.isclose(a, b, rel_tol=tolerance, abs_tol=tolerance)


def active(recipe):
    return [p for p in recipe.picks if p.weight > 0]


def covariance(xs, ys):
    mx, my = sum(xs) / len(xs), sum(ys) / len(ys)
    return sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / len(xs)


def test_a_screen_that_ranks_nothing_has_no_analysis(cases):
    empty = [c for c in cases if c[2] is None or not c[2].rows]
    for _, _, _, got in empty:
        assert got is None
    assert len(ranked(cases)) > 30, "the fixture stopped exercising anything"


def test_the_spread_is_the_quartiles_and_the_gap_between_the_ends(cases):
    for _, recipe, result, got in ranked(cases):
        scores = sorted(row.score for row in result.rows)
        n = len(scores)
        assert got["spread"]["n"] == got["n"] == n
        if n >= 2:
            q1, mid, q3 = statistics.quantiles(scores, n=4, method="inclusive")
            assert close(got["spread"]["q1"], q1)
            assert close(got["spread"]["median"], mid)
            assert close(got["spread"]["q3"], q3)
        tenth = max(1, n // 10)
        gap = sum(scores[-tenth:]) / tenth - sum(scores[:tenth]) / tenth
        assert close(got["spread"]["gap"], gap)
        assert sum(got["spread"]["bins"]) == n
        assert close(got["spread"]["min"], scores[0]) and close(got["spread"]["max"], scores[-1])


def test_influence_splits_a_weighted_average_into_its_criteria(cases):
    """Weight times covariance with the score, as a share of the total.
    For a weighted average over full data that is an exact split of the
    variance, which the last assertion checks on a screen built for it."""
    for _, recipe, result, got in ranked(cases):
        picks = active(recipe)
        total = sum(p.weight for p in picks)
        raw = []
        for pick in picks:
            pairs = [(row.parts[pick.criterion], row.score) for row in result.rows
                     if row.parts.get(pick.criterion) is not None]
            c = covariance(*zip(*pairs)) if len(pairs) > 1 else 0.0
            raw.append(max(0.0, (pick.weight if recipe.combine == "average" else 1.0) * c))
        for pick, mine, theirs in zip(picks, raw, got["influence"]):
            assert theirs["id"] == pick.criterion
            assert close(theirs["weight"], pick.weight / total)
            assert close(theirs["share"], mine / sum(raw) if sum(raw) > 0 else None, 1e-7)


def test_with_no_gaps_the_shares_are_exactly_the_variance(tmp_path):
    panel = made_up_panel(seed=3)
    ids = list(panel.criteria)
    full = [t for t in (c.ticker for c in panel.companies)
            if all(panel.values[i].get(t) is not None for i in (ids[0], ids[3], ids[5]))]
    for cid in (ids[0], ids[3], ids[5]):
        panel.values[cid] = {t: v for t, v in panel.values[cid].items() if t in full}
    panel.companies = [c for c in panel.companies if c.ticker in full]
    recipe = Recipe(picks=[Pick(ids[0], 50.0), Pick(ids[3], 30.0), Pick(ids[5], 20.0)])
    got = analysed(panel, [recipe], tmp_path)[0]
    result = score(panel, recipe)
    scores = [row.score for row in result.rows]
    variance = covariance(scores, scores)
    for pick, theirs in zip(recipe.picks, got["influence"]):
        part = [row.parts[pick.criterion] for row in result.rows]
        assert close(theirs["share"], pick.weight / 100.0 * covariance(part, scores) / variance, 1e-7)
    assert close(sum(x["share"] for x in got["influence"]), 1.0)


def test_sectors_are_the_top_quarter_against_everyone_ranked(cases):
    for panel, _, result, got in ranked(cases):
        sector = {c.ticker: c.sector for c in panel.companies}
        rows = result.rows
        top = rows[: max(1, len(rows) // 4)]
        assert got["quarter"] == len(top)
        for entry in got["sectors"]:
            everyone = sum(1 for r in rows if sector[r.ticker] == entry["name"])
            leading = sum(1 for r in top if sector[r.ticker] == entry["name"])
            assert (entry["nAll"], entry["nTop"]) == (everyone, leading)
            assert close(entry["all"], everyone / len(rows))
            assert close(entry["top"], leading / len(top))
        assert close(sum(e["top"] for e in got["sectors"]), 1.0)
        assert [e["top"] for e in got["sectors"]] == sorted(
            (e["top"] for e in got["sectors"]), reverse=True)


def test_overlap_is_the_rank_correlation_of_two_criteria(cases):
    checked = 0
    for _, recipe, result, got in ranked(cases):
        picks = active(recipe)
        for a in range(len(picks)):
            for b in range(a + 1, len(picks)):
                both = [(r.parts[picks[a].criterion], r.parts[picks[b].criterion])
                        for r in result.rows
                        if r.parts.get(picks[a].criterion) is not None
                        and r.parts.get(picks[b].criterion) is not None]
                rho = None
                if len(both) >= 20:
                    xs = percentile_ranks(dict(enumerate(x for x, _ in both)))
                    ys = percentile_ranks(dict(enumerate(y for _, y in both)))
                    keys = sorted(xs)
                    sx = math.sqrt(covariance([xs[k] for k in keys], [xs[k] for k in keys]))
                    sy = math.sqrt(covariance([ys[k] for k in keys], [ys[k] for k in keys]))
                    if sx and sy:
                        rho = covariance([xs[k] for k in keys], [ys[k] for k in keys]) / (sx * sy)
                assert close(got["overlap"]["m"][a][b], rho, 1e-7)
                assert close(got["overlap"]["m"][b][a], rho, 1e-7)
                checked += 1
        assert all(p["rho"] >= 0.7 for p in got["overlap"]["close"])
        assert got["headline"]["repeats"] == len(got["overlap"]["close"])
    assert checked > 100


def test_a_criterion_against_itself_and_its_mirror(tmp_path):
    panel = made_up_panel(seed=5)
    ids = list(panel.criteria)
    twin = "twin"
    panel.values[twin] = dict(panel.values[ids[0]])
    panel.not_applicable[twin] = set()
    panel.criteria[twin] = panel.criteria[ids[0]]
    same = Recipe(picks=[Pick(ids[0], 10.0, "higher"), Pick(twin, 10.0, "higher")], min_coverage=1.0)
    opposite = Recipe(picks=[Pick(ids[0], 10.0, "higher"), Pick(twin, 10.0, "lower")], min_coverage=1.0)
    one, two = analysed(panel, [same, opposite], tmp_path)
    assert close(one["overlap"]["m"][0][1], 1.0)
    assert len(one["overlap"]["close"]) == 1 and not one["overlap"]["against"]
    assert close(two["overlap"]["m"][0][1], -1.0)
    assert len(two["overlap"]["against"]) == 1 and not two["overlap"]["close"]


def test_what_the_weights_changed_against_equal_weights(cases):
    for _, _, result, got in ranked(cases):
        rows = result.rows
        size = min(25, len(rows))
        kept = sum(1 for r in rows if r.rank <= size and r.equal_weight_rank <= size)
        assert (got["equal"]["of"], got["equal"]["kept"]) == (size, kept)
        gains = sorted((r.equal_weight_rank - r.rank for r in rows), reverse=True)
        assert [m["d"] for m in got["equal"]["up"]] == [d for d in gains if d > 0][:5]
        assert [m["d"] for m in got["equal"]["down"]] == [d for d in reversed(gains) if d < 0][:5]


def test_everyone_left_out_is_counted_once_under_a_reason(cases):
    for panel, recipe, result, got in ranked(cases):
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
    got = analysed(panel, [recipe], tmp_path)[0]
    reasons = {r["reason"] for r in got["left"]["reasons"]}
    assert "Outside the sectors you chose" in reasons
    assert "Too little data for this screen" in reasons
    assert not any(ch.isdigit() for r in reasons for ch in r)


def test_the_profile_is_the_top_quarters_median_place_in_the_universe(cases):
    seen = 0
    for panel, recipe, result, got in ranked(cases):
        rows = result.rows
        top = rows[: max(1, len(rows) // 4)]
        for entry in got["profile"]:
            held = {t: v for t, v in panel.values[entry["id"]].items() if v is not None}
            place = percentile_ranks(held)
            mine = [place[r.ticker] for r in top if r.ticker in place]
            everyone = [place[r.ticker] for r in rows if r.ticker in place]
            assert close(entry["top"], statistics.median(mine) if len(mine) >= 3 else None)
            assert close(entry["all"], statistics.median(everyone) if len(everyone) >= 3 else None)
            assert entry["inScreen"] == any(p.criterion == entry["id"] for p in active(recipe))
            seen += 1
    assert seen > 30


def test_the_headline_names_the_criterion_that_carries_most(cases):
    for _, _, _, got in ranked(cases):
        shares = [x for x in got["influence"] if x["share"] is not None]
        lead = got["headline"]["lead"]
        if not shares:
            assert lead is None
            continue
        assert close(lead["share"], max(x["share"] for x in shares))
        tilt = got["headline"]["tilt"]
        if len(got["sectors"]) > 1:
            assert close(abs(tilt["d"]), max(abs(s["top"] - s["all"]) for s in got["sectors"]))
        else:
            assert tilt is None
