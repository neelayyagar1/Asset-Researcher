"""The workspace ranks in the browser; this holds it to the Python.

score.js is a port of scoring.score(). Both are run here over the same
made-up panel and the same screens - every way of combining, both
scoring methods, sector-relative, filters, a coverage floor, criteria
that do not apply - and must agree on who is ranked, in what order, on
what score, and on why each of the others was left out.
"""

from __future__ import annotations

import json
import random
import shutil
import subprocess

import pytest

from asset_screener.engine import Panel
from asset_screener.library import load_library
from asset_screener.scoring import Filter, Pick, Recipe, score
from asset_screener.store import CompanyRow
from asset_screener.ui import workspace

NODE = shutil.which("node")
SECTORS = ("Technology", "Industrials", "Energy", "Financials")

RUNNER = """
const fs = require('fs');
const Scoring = require(process.argv[2]);
const job = JSON.parse(fs.readFileSync(process.argv[3], 'utf8'));
const ctx = Scoring.context(job.data);
const out = job.recipes.map(r => {
  const res = Scoring.score(ctx, r);
  if (res.error) return {error: res.error};
  return {
    rows: res.rows.map(x => [x.t, x.score, x.rank, x.coverage, x.equalRank, x.parts]),
    excluded: res.excluded.map(e => [job.data.companies[e[0]].t, e[1]]),
    compared: res.compared,
  };
});
process.stdout.write(JSON.stringify(out));
"""


def made_up_panel(seed: int = 7, companies: int = 140, criteria: int = 9) -> Panel:
    """A panel with the awkward cases in it: gaps, ties, a criterion that
    does not apply to one sector, and one with no direction of its own."""
    rng = random.Random(seed)
    rows = [
        CompanyRow(cik=i + 1, ticker=f"T{i:03d}", name=f"Company {i} Inc",
                   sector=SECTORS[i % len(SECTORS)], fiscal_year_end="1231")
        for i in range(companies)
    ]
    panel = Panel(as_of="2026-03-01", companies=rows)
    library = list(load_library().criteria)
    chosen = [c for c in library if c.better in ("higher", "lower")][:criteria - 1]
    chosen.append(next(c for c in library if c.better not in ("higher", "lower")))
    for position, criterion in enumerate(chosen):
        values, skipped = {}, set()
        for row in rows:
            if position == 2 and row.sector == "Financials":
                skipped.add(row.ticker)
                values[row.ticker] = None
            elif rng.random() < 0.18:
                values[row.ticker] = None
            elif position == 1:
                values[row.ticker] = float(rng.randint(0, 6))   # many ties
            elif position == 4:
                # The same for everyone in a sector, and not zero: a
                # group with no spread, whose mean is not quite itself.
                values[row.ticker] = 0.1 + 0.3 * SECTORS.index(row.sector)
            else:
                values[row.ticker] = rng.gauss(0.1, 0.4) * (10 ** (position % 3))
        panel.values[criterion.id] = values
        panel.not_applicable[criterion.id] = skipped
        panel.criteria[criterion.id] = criterion
    return panel


def screens(panel: Panel) -> list[Recipe]:
    ids = list(panel.criteria)
    undirected = ids[-1]
    rng = random.Random(11)
    out = [
        Recipe(picks=[Pick(ids[0], 1.0)]),
        Recipe(picks=[Pick(c, 10.0) for c in ids[:5]]),
        Recipe(picks=[Pick(c, w) for c, w in zip(ids[:6], (25, 10, 10, 15, 30, 10))],
               within_sector=True),
        Recipe(picks=[Pick(c, 10.0) for c in ids[:4]], combine="geometric"),
        Recipe(picks=[Pick(c, 10.0) for c in ids[:4]], combine="weakest",
               within_sector=True),
        Recipe(picks=[Pick(c, 10.0) for c in ids[:5]], method="zscore"),
        Recipe(picks=[Pick(c, 7.0) for c in ids[:5]], method="zscore",
               within_sector=True, combine="weakest"),
        Recipe(picks=[Pick(ids[0], 3.0, "lower"), Pick(ids[1], 1.0, "higher"),
                      Pick(undirected, 2.0, "lower")]),
        Recipe(picks=[Pick(c, 10.0) for c in ids[:6]], sectors=["Technology", "Energy"]),
        Recipe(picks=[Pick(c, 10.0) for c in ids[:6]], min_coverage=1.0),
        Recipe(picks=[Pick(c, 10.0) for c in ids[:6]], min_coverage=0.2),
        Recipe(picks=[Pick(ids[2], 50.0), Pick(ids[3], 1.0)]),
        Recipe(picks=[Pick(ids[2], 1.0)]),
        Recipe(picks=[Pick(c, 10.0) for c in ids[:4]],
               filters=[Filter(ids[0], ">=", 0.0), Filter(ids[4], "between", -5.0, 5.0)]),
        Recipe(picks=[Pick(ids[0], 10.0), Pick(ids[1], 0.0), Pick(ids[3], 5.5)]),
        Recipe(picks=[Pick(c, 10.0) for c in ids[:8]], min_coverage=1.0),
        Recipe(picks=[Pick(ids[4], 10.0), Pick(ids[0], 10.0)], method="zscore",
               within_sector=True),
        Recipe(picks=[Pick(ids[4], 10.0)], method="zscore"),
        # a missing figure read as the middle of the group, or the worst
        Recipe(picks=[Pick(c, 10.0) for c in ids[:6]], missing="middle"),
        Recipe(picks=[Pick(c, w) for c, w in zip(ids[:6], (25, 10, 10, 15, 30, 10))],
               missing="worst", min_coverage=0.2),
        Recipe(picks=[Pick(c, 10.0) for c in ids[:5]], method="zscore", missing="worst"),
        Recipe(picks=[Pick(c, 10.0) for c in ids[:4]], combine="geometric", missing="middle"),
        Recipe(picks=[Pick(c, 10.0) for c in ids[:4]], combine="weakest", missing="worst",
               side="short"),
    ]
    for _ in range(25):
        picked = rng.sample(ids[:-1], rng.randint(1, 7))
        method = rng.choice(["percentile", "percentile", "zscore"])
        out.append(Recipe(
            picks=[Pick(c, float(rng.choice([1, 5, 10, 12.5, 33, 100])),
                        rng.choice(["", "", "higher", "lower"])) for c in picked],
            within_sector=rng.random() < 0.4,
            method=method,
            combine=rng.choice(["average", "weakest"] if method == "zscore"
                               else ["average", "geometric", "weakest"]),
            min_coverage=rng.choice([2 / 3, 0.5, 0.9, 1.0]),
            sectors=rng.choice([[], [], ["Technology"], ["Industrials", "Financials"]]),
        ))
    return out


def in_the_browser(panel: Panel, recipes: list[Recipe], tmp_path) -> list[dict]:
    job = tmp_path / "job.json"
    job.write_text(json.dumps({
        "data": workspace.payload(panel),
        "recipes": [r.to_dict() for r in recipes],
    }))
    runner = tmp_path / "run.js"
    runner.write_text(RUNNER)
    done = subprocess.run(
        [NODE, str(runner), str(workspace.FOLDER / "score.js"), str(job)],
        capture_output=True, text=True, timeout=120,
    )
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def test_the_payload_is_one_row_of_values_per_criterion_in_company_order():
    panel = made_up_panel()
    data = workspace.payload(panel)
    assert [c["t"] for c in data["companies"]] == [c.ticker for c in panel.companies]
    assert [c["id"] for c in data["crit"]] == list(panel.criteria)
    assert all(len(row) == len(panel.companies) for row in data["V"])
    third = data["crit"][2]
    assert third["na"] == [i for i, c in enumerate(panel.companies) if c.sector == "Financials"]
    assert data["crit"][-1]["better"] == ""
    json.dumps(data, allow_nan=False)   # nothing a browser cannot parse


def test_a_value_json_cannot_carry_is_sent_as_missing():
    panel = made_up_panel(companies=8, criteria=3)
    first = next(iter(panel.criteria))
    panel.values[first]["T000"] = float("inf")
    panel.values[first]["T001"] = float("nan")
    assert workspace.payload(panel)["V"][0][:2] == [None, None]


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_the_browser_ranks_exactly_as_the_python_does(tmp_path):
    panel = made_up_panel()
    recipes = screens(panel)
    theirs = in_the_browser(panel, recipes, tmp_path)
    assert len(theirs) == len(recipes)
    ranked_somewhere = 0
    for number, (recipe, got) in enumerate(zip(recipes, theirs)):
        ours = score(panel, recipe)
        where = f"screen {number}: {recipe.to_dict()}"
        assert "error" not in got, where
        assert [r[0] for r in got["rows"]] == [r.ticker for r in ours.rows], where
        active = [p.criterion for p in recipe.picks if p.weight > 0]
        for mine, row in zip(got["rows"], ours.rows):
            assert mine[1] == pytest.approx(row.score, rel=1e-9, abs=1e-9), where
            assert mine[2] == row.rank and mine[4] == row.equal_weight_rank, where
            assert mine[3] == pytest.approx(row.coverage, rel=1e-12), where
            for part, cid in zip(mine[5], active):
                held = row.parts[cid]
                assert (part is None) == (held is None), where
                if held is not None:
                    assert part == pytest.approx(held, rel=1e-9, abs=1e-9), where
        assert dict(got["excluded"]) == ours.excluded, where
        assert got["compared"] == ours.compared
        ranked_somewhere += len(ours.rows)
    assert ranked_somewhere > 1000, "the screens ranked too little to prove anything"


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_the_browser_refuses_what_the_python_refuses(tmp_path):
    from asset_screener.scoring import RecipeError

    panel = made_up_panel()
    ids = list(panel.criteria)
    refused = [
        Recipe(picks=[]),
        Recipe(picks=[Pick(ids[0], 0.0)]),
        Recipe(picks=[Pick(ids[0], 1.0), Pick(ids[0], 2.0)]),
        Recipe(picks=[Pick(ids[-1], 1.0)]),                      # no direction
        Recipe(picks=[Pick(ids[0], 1.0)], method="zscore", combine="geometric"),
    ]
    theirs = in_the_browser(panel, refused, tmp_path)
    for recipe, got in zip(refused, theirs):
        with pytest.raises(RecipeError) as said:
            score(panel, recipe)
        assert got.get("error") == str(said.value)


def test_the_workspace_page_loads_every_script_it_ships():
    """A script the page does not load is a view that never draws, and
    one it loads that is not there is a blank screen."""
    import re

    page = (workspace.FOLDER / "index.html").read_text()
    loaded = re.findall(r'<script src="([^"]+)"', page)
    assert loaded == ["score.js", "analysis.js", "analysis-view.js", "workspace.js"]
    for name in loaded + ["workspace.css"]:
        assert (workspace.FOLDER / name).is_file(), name
    for wanted in ('id="tab-an"', 'id="an"', 'id="tease"', 'id="tip"'):
        assert wanted in page, wanted


def test_the_table_that_opens_rows_is_given_the_apps_own_stylesheet(monkeypatch):
    from asset_screener.ui import rows, theme

    assert (rows.FOLDER / "index.html").is_file()
    page = (rows.FOLDER / "index.html").read_text()
    assert "data-open" in page and "setComponentValue" in page
    sheet = theme.sheet()
    assert "<style" not in sheet and "--accent" in sheet and "table.as-table" in sheet


def test_the_criterion_list_opens_on_a_click_as_well_as_on_focus():
    """Adding a criterion from the list leaves the box focused, so the
    next click on it is not a focus and the list stayed shut until
    something was typed. The click itself has to open it."""
    source = (workspace.FOLDER / "workspace.js").read_text(encoding="utf-8")
    assert '$("#add").addEventListener("focus", addMenu)' in source
    assert '$("#add").addEventListener("click"' in source


def test_a_table_cell_and_an_analysis_row_do_not_share_a_class():
    """The Analysis tab lays its company rows out as a grid under `.co`.
    The ranking table's company cell had the same class, took the grid,
    and printed the name over the ticker with a gap before the score."""
    source = (workspace.FOLDER / "workspace.js").read_text(encoding="utf-8")
    styles = (workspace.FOLDER / "workspace.css").read_text(encoding="utf-8")
    assert '<td class="co"' not in source and "td.co" not in styles
    assert '<td class="nm">' in source and "td.nm" in styles


def test_the_criterion_list_names_criteria_and_nothing_else():
    source = (workspace.FOLDER / "workspace.js").read_text(encoding="utf-8")
    start = source.index('menu.innerHTML')
    assert "companies" not in source[start:start + 700]


# ------------------------------------------------- a redraw is of what shows

def test_a_slider_step_does_not_rebuild_the_analysis_tab_behind_the_table():
    """Measured in Safari's engine: each step of a weight slider took 1.1
    seconds, 0.6 in Chrome. A fifth of a second of it was the Analysis
    tab being rebuilt while the ranking was on screen."""
    source = (workspace.FOLDER / "workspace.js").read_text(encoding="utf-8")
    update = source[source.index("  function update(instant) {"):source.index("  function analyse() {")]
    assert "Analysis.build" not in update
    assert 'if (tab === "an" || (sel && panelMode === "company")) analyse(); else anTimer = setTimeout(analyse, 250);' in update
    # and nothing reads it stale: the tab, the side panel and the export ask first
    assert 'if (name === "an") analyse();' in source
    panel = source[source.index("  function drawPanel() {"):]
    assert panel.index("analyse();") < panel.index("AnalysisView.dossier")
    export = source[source.index('$("#csv").addEventListener'):]
    assert export.index("analyse();") < export.index("an.past")


def test_the_table_draws_the_rows_in_the_window_first_and_the_rest_at_rest():
    source = (workspace.FOLDER / "workspace.js").read_text(encoding="utf-8")
    draw = source[source.index("  function drawTab(instant, dirty) {"):source.index("  function listButton(")]
    assert "if (k < now) frag.appendChild(rowEl(r, dirty));" in draw
    assert "rowTimer = setTimeout(fillRows, 140)" in draw
    # a new draw drops the old one's unfinished rows before it starts
    assert draw.index("later = null;") < draw.index("shown = display(rows)")
    # going to a row by keyboard or search cannot wait for it to be drawn
    select = source[source.index("  function select(t, scroll) {"):source.index("  function openList()")]
    assert select.index("finishRows();") < select.index("scrollIntoView")


def test_a_dragged_slider_ranks_once_a_frame():
    source = (workspace.FOLDER / "workspace.js").read_text(encoding="utf-8")
    assert "if (!dragFrame) dragFrame = requestAnimationFrame(function () { dragFrame = 0; update(); });" in source


def test_the_first_columns_are_pinned_only_while_the_table_is_slid_sideways():
    """Four pinned cells a row were most of what Safari spent redrawing
    the table: 158ms a frame with them, 63ms without."""
    styles = (workspace.FOLDER / "workspace.css").read_text(encoding="utf-8")
    assert "#rank.slid td.rk, #rank.slid td.dl, #rank.slid td.st, #rank.slid td.nm { position: sticky;" in styles
    assert "#rank .rk, #rank .dl, #rank .st, #rank .nm { position: sticky" not in styles
    source = (workspace.FOLDER / "workspace.js").read_text(encoding="utf-8")
    assert '$("#rank").classList.toggle("slid", $("#scroll").scrollLeft > 2)' in source
