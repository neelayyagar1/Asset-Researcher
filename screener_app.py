"""Asset Screener.

A view layer only. Everything it shows is computed by `asset_screener`,
which is importable and tested without Streamlit; this file arranges
widgets and calls it.

Run with:  streamlit run screener_app.py
"""

from __future__ import annotations

import csv
import io
import json
import os
import re
from pathlib import Path

import streamlit as st

from asset_researcher.ui import components as shell_ui
from asset_researcher.ui import theme as shell_theme
from asset_screener import audit
from asset_screener import gate as gate_module
from asset_screener.concepts import load_concepts
from asset_screener.engine import SessionPanel, build_panel
from asset_screener.formula import FUNCTION_HELP, FormulaError
from asset_screener.library import (
    FAMILIES, load_library, make_criterion, sources_of,
)
from asset_screener.portfolio import parse_holdings, read_portfolio
from asset_screener.scoring import (
    DEFAULT_MIN_COVERAGE, Filter, Pick, Recipe, RecipeError, score, standing,
)
from asset_screener.store import Store
from asset_screener.uploads import MAX_BYTES as MAX_UPLOAD_BYTES
from asset_screener.uploads import read_columns, slug
from asset_screener.ui import charts, fmt
from asset_screener.ui import components as ui
from asset_screener.ui import theme

ROOT = Path(__file__).resolve().parent
DB_PATH = Path(os.environ.get("SCREENER_DB") or ROOT / "data" / "screener" / "screener.db")
PRESETS_PATH = ROOT / "asset_screener" / "config" / "presets.yaml"

VIEWS = ("Screen", "Company", "Portfolio", "Library", "Your criteria", "Data")
HIGHER, LOWER = "Higher is better", "Lower is better"
UNIVERSE, SECTOR = "The whole universe", "Its own sector"
PERCENTILE, ZSCORE = "Percentile rank", "Z-score"

MAX_CUSTOM = 40

STATEMENT_MODELS = {
    "standard": "Standard", "financial": "Bank, insurer or asset manager",
    "reit": "Real estate investment trust", "energy": "Energy",
    "biotech": "Biotechnology",
}

st.set_page_config(
    page_title="Asset Screener", layout="wide",
    initial_sidebar_state="collapsed",
)
st.markdown(shell_theme.stylesheet(), unsafe_allow_html=True)
st.markdown(theme.stylesheet(), unsafe_allow_html=True)


def write(html: str) -> None:
    """Emit a rendered block. The components own escaping."""
    if html:
        st.markdown(html, unsafe_allow_html=True)


if not gate_module.require(st, write, ui.gate(), shell_ui.shell_status):
    st.stop()


# ------------------------------------------------------------------- data

_STAGES = (
    "facts_built", "quotes_built", "prices_built", "short_interest_built",
    "insiders_built", "reference_built", "audit_built",
)


def _data_version(path: str) -> str:
    """The build stamps of the store, as one string.

    This is what the panel is cached on, and it is deliberately not the
    file's modification time. A price build writes one company every
    twelve seconds for a hundred minutes; keyed on the clock, every
    click during it rebuilt the whole panel, and the app spent the build
    showing a spinner. A stage stamps the store once, when it finishes.
    """
    store = Store(path)
    try:
        return "|".join(f"{key}={store.get_meta(key)}" for key in _STAGES)
    finally:
        store.close()


@st.cache_resource(show_spinner="Reading the filings for every company...")
def _load(path: str, version: str):
    """The shared panel, rebuilt only when a data stage completes.

    Shared by every visitor, and therefore never written to after it is
    built: a visitor's own criteria live in a SessionPanel over it.
    """
    store = Store(path)
    try:
        panel = build_panel(store, load_library())
        meta = {
            key: store.get_meta(key)
            for key in (
                "facts_built", "quotes_built", "prices_built",
                "short_interest_built", "reference_built", "market_cap_check",
                "audit_built",
            )
        }
        meta["facts"] = f"{store.fact_count():,}"
        meta["audit"] = audit.compare(panel.values, store.reference_metrics())
    finally:
        store.close()
    return panel, meta


@st.cache_data(show_spinner=False)
def _presets() -> list[dict]:
    import yaml

    return yaml.safe_load(PRESETS_PATH.read_text(encoding="utf-8"))["presets"]


if not DB_PATH.exists():
    write(ui.topbar("Setup"))
    write(shell_ui.shell_status(
        "warning", "No data",
        "The screen has no data store yet. Build one with "
        "`python scripts/build-screener-data.py facts` and then `quotes`.",
    ))
    st.stop()

BASE, META = _load(str(DB_PATH), _data_version(str(DB_PATH)))
if not BASE.companies:
    write(ui.topbar("Setup"))
    write(shell_ui.shell_status(
        "warning", "No data", "The data store holds no companies.",
    ))
    st.stop()

held = st.session_state.get("panel")
if held is None or held.base is not BASE:
    st.session_state["panel"] = SessionPanel(BASE)
PANEL: SessionPanel = st.session_state["panel"]
LIBRARY = load_library()


# ------------------------------------------------------------ recipe state

def _criterion_options() -> list[str]:
    order = {name: i for i, name in enumerate(FAMILIES)}
    return sorted(
        PANEL.criteria,
        key=lambda cid: (
            order.get(PANEL.criteria[cid].family, 99),
            PANEL.criteria[cid].label.lower(),
        ),
    )


def _option_label(cid: str) -> str:
    criterion = PANEL.criteria.get(cid)
    if criterion is None:
        return cid
    return f"{criterion.family} \u00b7 {criterion.label}"


def _load_recipe(recipe: Recipe) -> list[str]:
    """Put a recipe into the widgets' state. Returns criteria it named
    that this library does not have."""
    missing = [p.criterion for p in recipe.picks if p.criterion not in PANEL.criteria]
    picks = [p for p in recipe.picks if p.criterion in PANEL.criteria]
    st.session_state["picks"] = [p.criterion for p in picks]
    for pick in picks:
        st.session_state[f"w::{pick.criterion}"] = float(pick.weight)
        better = pick.better or PANEL.criteria[pick.criterion].better
        st.session_state[f"d::{pick.criterion}"] = (
            HIGHER if better == "higher" else LOWER if better == "lower" else None
        )
    st.session_state["recipe_name"] = recipe.name
    st.session_state["within"] = SECTOR if recipe.within_sector else UNIVERSE
    st.session_state["sectors"] = [
        s for s in recipe.sectors if s in _sectors()
    ]
    st.session_state["method"] = ZSCORE if recipe.method == "zscore" else PERCENTILE
    st.session_state["min_coverage"] = int(round(recipe.min_coverage * 100))
    st.session_state["filters"] = [
        {"criterion": f.criterion, "op": f.op, "value": f.value, "upper": f.upper}
        for f in recipe.filters if f.criterion in PANEL.criteria
    ]
    return missing


def _sectors() -> list[str]:
    return sorted({c.sector for c in PANEL.companies})


def _recipe_from_state() -> Recipe:
    picks = []
    for cid in st.session_state.get("picks", []):
        if cid not in PANEL.criteria:
            continue
        chosen = st.session_state.get(f"d::{cid}")
        better = "higher" if chosen == HIGHER else "lower" if chosen == LOWER else ""
        picks.append(Pick(
            criterion=cid,
            weight=float(st.session_state.get(f"w::{cid}", 10.0) or 0.0),
            better=better,
        ))
    filters = [
        Filter(f["criterion"], f["op"], f["value"], f.get("upper"))
        for f in st.session_state.get("filters", [])
        if f["criterion"] in PANEL.criteria
    ]
    return Recipe(
        name=st.session_state.get("recipe_name") or "Untitled screen",
        picks=picks,
        filters=filters,
        sectors=list(st.session_state.get("sectors", [])),
        within_sector=st.session_state.get("within") == SECTOR,
        method="zscore" if st.session_state.get("method") == ZSCORE else "percentile",
        min_coverage=st.session_state.get(
            "min_coverage", int(round(DEFAULT_MIN_COVERAGE * 100))
        ) / 100.0,
    )


def _own_specs() -> list[dict]:
    """The reader's formula criteria, in a form a saved screen can carry."""
    out = []
    for cid in PANEL.own_ids():
        criterion = PANEL.criteria[cid]
        if criterion.origin != "formula":
            continue
        out.append({
            "id": criterion.id, "label": criterion.label,
            "formula": criterion.formula, "unit": criterion.unit,
            "better": criterion.better, "not_for": list(criterion.not_for),
            "description": criterion.description,
        })
    return out


def _add_formula(spec: dict) -> None:
    if len(PANEL.own_ids()) >= MAX_CUSTOM and spec.get("id") not in PANEL.own_ids():
        raise FormulaError(
            f"A session holds at most {MAX_CUSTOM} criteria of your own."
        )
    spec = {**spec, "family": "Custom"}
    criterion = make_criterion(
        spec, PANEL.known_names() | {str(spec.get("id", ""))}, origin="formula"
    )
    PANEL.add_formula(criterion)


if "picks" not in st.session_state:
    _load_recipe(Recipe.from_dict(_presets()[0]))

# A view change asked for by a button. Applied before the navigation
# widget exists, which is the only moment its state can be set.
pending = st.session_state.pop("goto", None)
if pending:
    st.session_state["view"] = pending[0]
    if pending[1]:
        st.session_state["stock"] = pending[1]
if st.session_state.get("view") not in VIEWS:
    st.session_state["view"] = VIEWS[0]

write(ui.topbar(st.session_state["view"]))
chosen_view = st.segmented_control(
    "Section", VIEWS, key="view", label_visibility="collapsed",
)
VIEW = chosen_view or VIEWS[0]


def _scored(recipe: Recipe):
    """(result, error message). A recipe that cannot be scored is a
    message for the reader, never an exception on the page."""
    try:
        return score(PANEL, recipe), ""
    except RecipeError as problem:
        return None, str(problem)


# ----------------------------------------------------------------- screen

def _recipe_builder() -> None:
    presets = _presets()
    names = [p["name"] for p in presets]
    row = st.columns([2, 0.8, 2.6], vertical_alignment="bottom")
    choice = row[0].selectbox("Start from", names, key="preset_choice")
    if row[1].button("Load", use_container_width=True, key="preset_load"):
        _load_recipe(Recipe.from_dict(presets[names.index(choice)]))
        st.rerun()
    row[2].text_input("Screen name", key="recipe_name")
    described = presets[names.index(choice)].get("description", "")
    if described:
        st.caption(f"{choice}: {described}")

    st.multiselect(
        "Criteria", _criterion_options(), key="picks",
        format_func=_option_label,
        placeholder="Choose what to rank on",
        help="Everything in the library, grouped by family. Add your own "
             "under Your criteria.",
    )
    picks = [c for c in st.session_state.get("picks", []) if c in PANEL.criteria]
    if picks:
        write(ui.note(
            "Weights are relative: 20 and 10 means the first counts twice "
            "as much. They are normalised to 100%."
        ))
    # Two criteria to a row. One to a row put eight criteria in a column
    # a third of the page wide, with the ranking squeezed beside it and
    # the space under the recipe empty.
    halves = st.columns(2, gap="large")
    for index, cid in enumerate(picks):
        criterion = PANEL.criteria[cid]
        cols = halves[index % 2].columns([2.6, 1.1, 1.9], vertical_alignment="center")
        # Escaped: a label can arrive in a screen file somebody else
        # sent, and this block is rendered as markup.
        cols[0].markdown(
            f"<b>{ui.text(criterion.label)}</b><br>"
            f"<span style='font-size:11.5px;color:var(--shell-mute)'>"
            f"{ui.text(criterion.family)}</span>",
            unsafe_allow_html=True,
        )
        if f"w::{cid}" not in st.session_state:
            st.session_state[f"w::{cid}"] = 10.0
        cols[1].number_input(
            f"Weight for {criterion.label}", min_value=0.0, max_value=1000.0,
            step=5.0, key=f"w::{cid}", label_visibility="collapsed",
        )
        if f"d::{cid}" not in st.session_state:
            st.session_state[f"d::{cid}"] = (
                HIGHER if criterion.better == "higher"
                else LOWER if criterion.better == "lower" else None
            )
        cols[2].selectbox(
            f"Direction for {criterion.label}", [HIGHER, LOWER],
            key=f"d::{cid}", label_visibility="collapsed",
            placeholder="Which way is better?",
        )

    row = st.columns([1.4, 2.6])
    row[0].radio("Rank each company against", [UNIVERSE, SECTOR], key="within",
                 horizontal=True)
    row[1].multiselect("Sectors", _sectors(), key="sectors",
                       placeholder="Every sector")
    drawers = st.columns(3)
    _filters_drawer(drawers[0])
    _method_drawer(drawers[1])
    _save_drawer(drawers[2])


def _filters_drawer(column) -> None:
    with column.expander("Filters"):
        write(ui.note(
            "A filter removes companies from the list. It does not change "
            "anyone's score: standings are always against the whole group."
        ))
        filters = st.session_state.setdefault("filters", [])
        for index, flt in enumerate(list(filters)):
            criterion = PANEL.criteria.get(flt["criterion"])
            if criterion is None:
                continue
            shown = fmt.value(flt["value"], criterion.unit)
            text = f"{criterion.label} {flt['op']} {shown}"
            if flt["op"] == "between" and flt.get("upper") is not None:
                text += f" and {fmt.value(flt['upper'], criterion.unit)}"
            cols = st.columns([4, 1])
            cols[0].markdown(text)
            if cols[1].button("Remove", key=f"flt_rm_{index}",
                              use_container_width=True):
                filters.pop(index)
                st.rerun()
        target = st.selectbox(
            "Criterion", _criterion_options(), key="flt_criterion",
            format_func=_option_label,
        )
        unit = PANEL.criteria[target].unit if target else "ratio"
        hint = fmt.unit_hint(unit)
        cols = st.columns(3)
        op = cols[0].selectbox("Is", [">=", "<=", ">", "<", "between"],
                               key="flt_op")
        low = cols[1].number_input(
            f"Value{' (' + hint + ')' if hint else ''}", value=0.0,
            key="flt_value", format="%.2f",
        )
        high = None
        if op == "between":
            high = cols[2].number_input("And", value=0.0, key="flt_upper",
                                        format="%.2f")
        if st.button("Add filter", key="flt_add"):
            if op == "between" and high is not None and high < low:
                low, high = high, low
            filters.append({
                "criterion": target, "op": op,
                "value": fmt.to_filter_value(low, unit),
                "upper": None if high is None else fmt.to_filter_value(high, unit),
            })
            st.rerun()



def _method_drawer(column) -> None:
    with column.expander("Scoring method"):
        st.radio(
            "Turn each criterion into a score by", [PERCENTILE, ZSCORE],
            key="method",
            help="Percentile rank is immune to outliers and is the default. "
                 "Z-score lets the size of a difference count, with the "
                 "extreme 1% at each end pulled in.",
        )
        if "min_coverage" not in st.session_state:
            st.session_state["min_coverage"] = int(round(DEFAULT_MIN_COVERAGE * 100))
        st.slider(
            "Rank a company only if it has data for at least this share of "
            "the recipe (%)", 10, 100, key="min_coverage", step=1,
        )



def _save_drawer(column) -> None:
    with column.expander("Save or open a screen"):
        recipe = _recipe_from_state()
        payload = recipe.to_dict()
        payload["custom"] = _own_specs()
        slug = re.sub(r"[^a-z0-9]+", "-", recipe.name.lower()).strip("-") or "screen"
        st.download_button(
            "Save this screen", data=json.dumps(payload, indent=2),
            file_name=f"{slug}.screen.json", mime="application/json",
            use_container_width=True,
            help="The criteria, weights, filters and any formulas of your "
                 "own. Uploaded data is not saved in it.",
        )
        opened = st.file_uploader("Open a saved screen", type=["json"],
                                  key="recipe_file")
        if opened is not None:
            token = f"{opened.name}:{opened.size}"
            if st.session_state.get("recipe_file_seen") != token:
                st.session_state["recipe_file_seen"] = token
                _open_saved(opened.getvalue())


def _open_saved(raw: bytes) -> None:
    if len(raw) > MAX_UPLOAD_BYTES:
        st.session_state["flash"] = ("error", "Refused", "That file is too large to be a saved screen.")
        st.rerun()
    try:
        payload = json.loads(raw.decode("utf-8"))
        recipe = Recipe.from_dict(payload)
    except (UnicodeDecodeError, json.JSONDecodeError):
        st.session_state["flash"] = ("error", "Refused", "That file is not a saved screen.")
        st.rerun()
        return
    except RecipeError as problem:
        st.session_state["flash"] = ("error", "Refused", str(problem))
        st.rerun()
        return
    problems = []
    custom = payload.get("custom") if isinstance(payload, dict) else None
    for spec in (custom if isinstance(custom, list) else [])[:MAX_CUSTOM]:
        if not isinstance(spec, dict):
            continue
        try:
            _add_formula(spec)
        except FormulaError as problem:
            problems.append(str(problem))
    missing = _load_recipe(recipe)
    if missing:
        problems.append(
            "Not in this library and left out: " + ", ".join(missing[:8])
        )
    st.session_state["flash"] = (
        ("warning", "Opened with gaps", " ".join(problems)) if problems
        else ("success", "Opened", f"Loaded {recipe.name}.")
    )
    st.rerun()


def _results(recipe: Recipe) -> None:
    result, problem = _scored(recipe)
    if result is None:
        write(shell_ui.shell_status("warning", "Not ranked yet", problem))
        return
    if not result.rows:
        write(shell_ui.shell_status(
            "warning", "Nothing to rank",
            "No company passes the filters with enough data for this recipe.",
        ))
        if result.excluded:
            with st.expander(f"{len(result.excluded)} companies not ranked"):
                write(ui.excluded_table(PANEL, result))
        return

    scores = [row.score for row in result.rows]
    coverage = sorted(row.coverage for row in result.rows)
    write(ui.stats([
        ("Ranked", f"{len(result.rows):,}", f"of {result.compared:,} companies"),
        ("Not ranked", f"{len(result.excluded):,}", "filtered out or short of data"),
        ("Median coverage", fmt.share(coverage[len(coverage) // 2]),
         "share of the recipe with data"),
        ("Top score", fmt.score(scores[0], recipe.method), result.rows[0].ticker),
    ]))

    cols = st.columns([1, 1, 3])
    size = cols[0].selectbox("Show", [25, 50, 100, 250, "All"], index=1,
                             key="page_size")
    count = len(result.rows) if size == "All" else int(size)
    start = 0
    if count < len(result.rows):
        start = int(cols[1].number_input(
            "From rank", min_value=1, max_value=len(result.rows), value=1,
            step=count, key="page_start",
        )) - 1
    write(ui.rank_table(PANEL, result, start, count))

    cols = st.columns([2, 1, 3], vertical_alignment="bottom")
    opened = cols[0].selectbox(
        "Open a company", [row.ticker for row in result.rows],
        key="open_ticker", label_visibility="collapsed",
        format_func=lambda t: f"{t} \u2014 {ui.display_name(PANEL.company(t).name)}",
    )
    if cols[1].button("Open", use_container_width=True, key="open_go"):
        st.session_state["goto"] = ("Company", opened)
        st.rerun()
    cols[2].download_button(
        "Download the ranking (CSV)", data=_ranking_csv(result),
        file_name="ranking.csv", mime="text/csv", key="dl_ranking",
    )

    left, right = st.columns(2)
    if recipe.method == "percentile":
        left.markdown(ui.figure(
            charts.histogram(scores, title="How the scores are spread"),
            "Scores across the ranked companies. A screen that separates "
            "companies well is spread out; one bunched in the middle is "
            "being pulled both ways by its own criteria.",
        ), unsafe_allow_html=True)
    quartile = result.rows[: max(1, len(result.rows) // 4)]
    by_sector: dict[str, int] = {}
    for row in quartile:
        sector = PANEL.company(row.ticker).sector
        by_sector[sector] = by_sector.get(sector, 0) + 1
    shares = sorted(
        ((s, 100.0 * n / len(quartile)) for s, n in by_sector.items()),
        key=lambda kv: -kv[1],
    )
    right.markdown(ui.figure(
        charts.bars(shares, "Sectors in the top quarter", suffix="%", high=100.0),
        "Where the top quarter of the ranking comes from. One sector "
        "dominating usually means the recipe is ranking an industry, not "
        "companies; ranking within sector removes it.",
    ), unsafe_allow_html=True)

    picks = [p.criterion for p in recipe.picks if p.weight > 0]
    if len(picks) >= 2 and recipe.method == "percentile":
        write(ui.head("Two criteria against each other",
                      eyebrow="Where the list comes from"))
        cols = st.columns([1, 1, 2])
        if st.session_state.get("plot_x") not in picks:
            st.session_state["plot_x"] = picks[0]
        if st.session_state.get("plot_y") not in picks:
            st.session_state["plot_y"] = picks[1]

        def label(cid: str) -> str:
            return PANEL.criteria[cid].label

        across = cols[0].selectbox("Across", picks, key="plot_x", format_func=label)
        up = cols[1].selectbox("Up", picks, key="plot_y", format_func=label)
        points = [
            (row.ticker, row.parts[across], row.parts[up])
            for row in result.rows
            if row.parts.get(across) is not None and row.parts.get(up) is not None
        ]
        leaders = {row.ticker for row in result.rows[:10]}
        write(ui.figure(
            charts.scatter(points, label(across), label(up), leaders),
            "Each company's standing on the two criteria, better to the "
            "right and to the top. The ten highest-ranked companies are "
            "marked. A list that sits in one corner is being decided by "
            "these two; one scattered across it is being decided elsewhere.",
        ))

    overlap = ui.redundancy(PANEL, result)
    if overlap:
        write(ui.head("Criteria that overlap", eyebrow="Check the recipe"))
        write(ui.note(
            "These pairs rank companies in nearly the same order, so their "
            "weights add up to more of one idea than the recipe suggests."
        ))
        write(overlap)
    if result.excluded:
        with st.expander(f"{len(result.excluded)} companies not ranked, and why"):
            write(ui.excluded_table(PANEL, result))


def _ranking_csv(result) -> str:
    picks = [p for p in result.recipe.picks if p.weight > 0]
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    header = ["rank", "ticker", "company", "sector", "score", "coverage",
              "equal_weight_rank"]
    for pick in picks:
        label = PANEL.criteria[pick.criterion].label
        header += [label, f"{label} (standing)"]
    writer.writerow(header)
    for row in result.rows:
        company = PANEL.company(row.ticker)
        line = [row.rank, row.ticker, ui.display_name(company.name),
                company.sector, f"{row.score:.4f}", f"{row.coverage:.4f}",
                row.equal_weight_rank]
        for pick in picks:
            value = row.values.get(pick.criterion)
            part = row.parts.get(pick.criterion)
            line += ["" if value is None else f"{value:.6g}",
                     "" if part is None else f"{part:.2f}"]
        writer.writerow(line)
    return buffer.getvalue()


def view_screen() -> None:
    write(ui.opening(len(PANEL.companies), len(PANEL.criteria)))
    write(ui.head("Recipe", eyebrow="What matters to you"))
    _recipe_builder()
    recipe = _recipe_from_state()
    write(ui.head(recipe.name, eyebrow="Ranking"))
    _results(recipe)


# ---------------------------------------------------------------- company

def _profile_rows(ticker: str, family: str) -> list[dict]:
    company = PANEL.company(ticker)
    peers = {c.ticker for c in PANEL.companies if c.sector == company.sector}
    rows = []
    for cid in _criterion_options():
        criterion = PANEL.criteria[cid]
        if criterion.family != family:
            continue
        values = PANEL.values[cid]
        skipped = ticker in PANEL.not_applicable.get(cid, set())
        higher = criterion.better != "lower"
        rows.append({
            "label": criterion.label,
            "value": fmt.value(values.get(ticker), criterion.unit),
            "universe": None if skipped else standing(values, ticker, higher),
            "sector": None if skipped else standing(values, ticker, higher, peers),
            "neutral": criterion.better == "neutral",
            "not_applicable": skipped,
        })
    return rows


def _fiscal_label(end: str) -> str:
    return f"FY{end[:4]}"


def view_company() -> None:
    tickers = PANEL.tickers()
    if st.session_state.get("stock") not in tickers:
        st.session_state["stock"] = tickers[0]
    ticker = st.selectbox(
        "Company", tickers, key="stock",
        format_func=lambda t: f"{t} \u2014 {ui.display_name(PANEL.company(t).name)}",
    )
    view = PANEL.views[ticker]
    company = view.company
    fundamentals = view.fundamentals
    write(ui.head(ui.display_name(company.name), eyebrow=f"{ticker} \u00b7 {company.sector}"))

    recipe = _recipe_from_state()
    result, _ = _scored(recipe)
    placed = result.by_ticker().get(ticker) if result else None
    if placed is not None:
        standing_text = f"{placed.rank:,} of {len(result.rows):,}"
        score_text = fmt.score(placed.score, recipe.method)
    elif result is not None and ticker in result.excluded:
        standing_text, score_text = "Not ranked", fmt.MISSING
    else:
        standing_text, score_text = fmt.MISSING, fmt.MISSING
    market_cap = PANEL.values.get("market_cap", {}).get(ticker)
    write(ui.stats([
        ("Market capitalisation", fmt.value(market_cap, "usd"),
         "see Data for how it is measured"),
        (f"Rank on {recipe.name}", standing_text, f"score {score_text}"),
        ("Latest period filed", fundamentals.latest_period or fmt.MISSING,
         f"fiscal year ends {fundamentals.latest_fiscal_year or fmt.MISSING}"),
        ("Statement model", STATEMENT_MODELS.get(company.statement_model, "Standard"),
         company.sic_description.title() if company.sic_description else ""),
    ]))
    if result is not None and placed is None and ticker in result.excluded:
        write(ui.note(
            f"Not ranked on this recipe: {ui.text(result.excluded[ticker])}."
        ))
    if len(fundamentals.fiscal_year_ends) < 5:
        write(ui.note(
            f"Only {len(fundamentals.fiscal_year_ends)} fiscal years are on "
            "file for this registrant, so the multi-year criteria are blank. "
            "A recent listing or spin-off has a short history and that is "
            "the truth of it."
        ))

    write(ui.note(
        "Each mark shows where the company stands among the others, "
        "<b>further right being better</b>. The short tick is the middle. "
        "Flows are the trailing twelve months; balances are the latest "
        "filed."
    ))
    for family in FAMILIES:
        rows = _profile_rows(ticker, family)
        if not rows:
            continue
        write(ui.family(family))
        write(ui.profile_table(rows))

    write(ui.head("The filed record", eyebrow="By fiscal year"))
    concepts = load_concepts()
    derived = [
        name for name in LIBRARY.derived
        if not name.startswith("m_") and name not in ("shares_now", "market_cap", "ev")
    ]
    options = sorted(set(concepts) | set(derived))

    def series_label(name: str) -> str:
        if name in concepts and name not in LIBRARY.derived:
            return concepts[name].label
        return name.replace("_", " ").capitalize()

    default = options.index("revenue") if "revenue" in options else 0
    item = st.selectbox("Line item", options, index=default, key="history_item",
                        format_func=series_label)
    ends = fundamentals.fiscal_year_ends[-10:]
    points = []
    for back in range(len(ends) - 1, -1, -1):
        try:
            value = PANEL.scope_for(ticker).value(item, "fy", back)
        except FormulaError:
            value = None
        if value is not None:
            points.append((_fiscal_label(ends[len(ends) - 1 - back]), value))
    if points:
        biggest = max(abs(v) for _, v in points)
        if biggest >= 1e9:
            scale, unit = 1e9, "$ billions"
        elif biggest >= 1e6:
            scale, unit = 1e6, "$ millions"
        else:
            scale, unit = 1.0, "as filed"
        write(ui.figure(
            charts.columns([(l, v / scale) for l, v in points], series_label(item)),
            f"{series_label(item)} by fiscal year, {unit}. Each figure is "
            "the value most recently filed for that year.",
        ))
        write(ui.history_table(
            [label for label, _ in points],
            [(series_label(item), [f"{v / scale:,.2f}" for _, v in points])],
        ))
    else:
        write(ui.empty("Nothing is filed under this line item for this company."))
    write(ui.note(
        "For the reasoning behind the numbers - what management says "
        "against what was filed - generate this company in Asset Researcher."
    ))


# -------------------------------------------------------------- portfolio

def view_portfolio() -> None:
    write(ui.head("Your holdings, on your recipe", eyebrow="Portfolio"))
    write(ui.note(
        "Paste tickers, one per line, each optionally followed by a "
        "weight, a share count or a value. Each holding is scored against "
        "the whole universe on the recipe set under Screen - its standing "
        "is in the market, not among your other holdings. Nothing you "
        "paste is stored."
    ))
    text = st.text_area(
        "Holdings", key="holdings", height=170,
        placeholder="AAPL 12.5\nMSFT 8\nJPM 6\nCOST 4",
    )
    if not (text or "").strip():
        return
    holdings = parse_holdings(text, set(PANEL.tickers()))
    if holdings.rejected:
        write(shell_ui.shell_status(
            "warning", "Not tickers",
            "Skipped: " + ", ".join(holdings.rejected[:12]),
        ))
    if holdings.unknown:
        write(shell_ui.shell_status(
            "warning", "Not in the universe",
            ", ".join(holdings.unknown[:20])
            + ". The screen covers the companies listed under Data.",
        ))
    if not holdings.weights:
        return
    recipe = _recipe_from_state()
    try:
        reading = read_portfolio(PANEL, recipe, holdings)
    except RecipeError as problem:
        write(shell_ui.shell_status("warning", "Not ranked yet", str(problem)))
        return
    ranked = len(reading.result.rows)
    write(ui.stats([
        ("Holdings", f"{len(holdings.weights):,}", f"{ranked:,} ranked"),
        ("Portfolio score", fmt.score(reading.score, recipe.method),
         "position-weighted" if recipe.method == "percentile" else "weighted z"),
        ("Recipe", recipe.name, f"{len([p for p in recipe.picks if p.weight > 0])} criteria"),
    ]))
    write(ui.holdings_table(PANEL, reading))
    if reading.exposures and recipe.method == "percentile":
        rows = [
            (PANEL.criteria[cid].label, value)
            for cid, value in reading.exposures.items()
        ]
        write(ui.figure(
            charts.bars(rows, "Where the portfolio stands on each criterion",
                        reference=50.0, high=100.0),
            "The position-weighted standing of the holdings on each "
            "criterion in the recipe, 0 to 100 with better to the right. "
            "The line at 50 is the middle of the universe.",
        ))


# ---------------------------------------------------------------- library

def view_library() -> None:
    write(ui.head("Everything you can rank on", eyebrow="Library"))
    cols = st.columns([2, 2])
    families = ["All"] + [
        f for f in FAMILIES if any(c.family == f for c in PANEL.criteria.values())
    ]
    family = cols[0].selectbox("Family", families, key="lib_family")
    query = cols[1].text_input("Search", key="lib_query",
                               placeholder="margin, debt, insider...").strip().lower()
    rows = []
    for cid in _criterion_options():
        criterion = PANEL.criteria[cid]
        if family != "All" and criterion.family != family:
            continue
        haystack = f"{criterion.label} {criterion.description} {criterion.formula}".lower()
        if query and query not in haystack:
            continue
        have, applicable = PANEL.coverage(cid)
        if criterion.origin == "upload":
            source = "Your upload"
        elif criterion.origin == "formula":
            source = "Your formula"
        else:
            source = ", ".join(sources_of(criterion, LIBRARY.derived)) or "SEC filings"
        rows.append({
            "label": criterion.label, "better": criterion.better,
            "description": criterion.description,
            "formula": "(your uploaded column)" if criterion.origin == "upload"
            else criterion.formula,
            "source": source,
            "coverage": f"{have:,} / {applicable:,}" if applicable else fmt.MISSING,
        })
    write(ui.note(
        f"{len(rows):,} criteria. Coverage is companies with a value over "
        "companies the criterion describes: a bank is not counted against "
        "gross margin. Every formula is written in the language under "
        "Your criteria, so anything here can be copied and changed."
    ))
    if rows:
        write(ui.library_table(rows))
    else:
        write(ui.empty("Nothing in the library matches that."))


# ---------------------------------------------------------- your criteria

def view_custom() -> None:
    write(ui.head("Criteria of your own", eyebrow="Build"))
    write(ui.note(
        "Two ways to add what the library does not have. Write a formula "
        "over anything already here, or upload a column of your own data. "
        "Both become criteria you can weight like any other. They belong "
        "to this session and nobody else sees them."
    ))
    left, right = st.columns([1.15, 1], gap="large")
    with left:
        write(ui.family("Write a formula"))
        with st.form("formula_form", border=False):
            label = st.text_input("Name", key="formula_name",
                                  placeholder="Cash margin after buybacks")
            formula = st.text_area(
                "Formula", height=90, key="formula_text",
                placeholder="(fcf - nz(buybacks)) / pos(revenue)",
            )
            cols = st.columns(2)
            unit = cols[0].selectbox(
                "Shown as", ["pct", "x", "ratio", "usd", "days", "score", "count"],
                key="formula_unit",
                format_func={
                    "pct": "A percentage", "x": "A multiple (x)",
                    "ratio": "A plain number", "usd": "Dollars",
                    "days": "Days", "score": "A score", "count": "A count",
                }.get,
            )
            better = cols[1].selectbox(
                "Better when", ["higher", "lower", "neutral"],
                key="formula_better",
                format_func={
                    "higher": "Higher", "lower": "Lower",
                    "neutral": "Neither (decide per screen)",
                }.get,
            )
            submitted = st.form_submit_button("Add criterion", type="primary")
        if submitted:
            cid = slug(label)
            if not cid:
                write(shell_ui.shell_status(
                    "error", "Not added", "Give the criterion a name."))
            else:
                try:
                    _add_formula({
                        "id": cid, "label": label.strip()[:80],
                        "formula": formula, "unit": unit, "better": better,
                        "description": "Your formula.",
                    })
                except FormulaError as problem:
                    write(shell_ui.shell_status("error", "Not added", str(problem)))
                else:
                    st.session_state["custom_last"] = cid
                    st.rerun()

        last = st.session_state.get("custom_last")
        if last in PANEL.own_ids():
            criterion = PANEL.criteria[last]
            have, applicable = PANEL.coverage(last)
            values = sorted(
                ((t, v) for t, v in PANEL.values[last].items() if v is not None),
                key=lambda kv: -kv[1],
            )
            write(shell_ui.shell_status(
                "success", "Added",
                f"{criterion.label} has a value for {have:,} of "
                f"{applicable:,} companies. It is in the Criteria list on "
                f"the Screen tab.",
            ))
            if values:
                write(ui.note("Highest and lowest, as a check that it measures what you meant:"))
                shown = values[:5] + (values[-5:] if len(values) > 10 else [])
                write(ui.preview_table(PANEL, criterion, shown))

        write(ui.family("Upload your own data"))
        write(ui.note(
            "A CSV whose first column is the ticker and whose other columns "
            "are numbers - your own scores, estimates, anything the SEC "
            "does not publish. Each column becomes a criterion."
        ))
        uploaded = st.file_uploader("CSV file", type=["csv"], key="data_file")
        if uploaded is not None:
            token = f"{uploaded.name}:{uploaded.size}"
            if st.session_state.get("data_file_seen") != token:
                st.session_state["data_file_seen"] = token
                if uploaded.size > MAX_UPLOAD_BYTES:
                    st.session_state["upload_note"] = (
                        "error", "Refused", "The file is larger than 2 MB.")
                else:
                    columns, problems = read_columns(
                        uploaded.getvalue(), set(PANEL.tickers())
                    )
                    added = []
                    for name, column in columns.items():
                        cid = slug(name)
                        if not cid or len(PANEL.own_ids()) >= MAX_CUSTOM:
                            continue
                        try:
                            criterion = make_criterion(
                                {"id": cid, "label": name[:80], "formula": "0",
                                 "unit": "ratio", "better": "neutral",
                                 "family": "Custom",
                                 "description": f"Uploaded from {uploaded.name[:60]}."},
                                set(), origin="upload",
                            )
                            PANEL.add_column(criterion, column)
                            added.append(f"{name} ({len(column):,} companies)")
                        except FormulaError as problem:
                            problems.append(str(problem))
                    if added:
                        st.session_state["upload_note"] = (
                            "success" if not problems else "warning", "Uploaded",
                            "Added " + "; ".join(added) + ". "
                            + " ".join(problems)
                            + " Each needs a direction when you add it to a screen.",
                        )
                    else:
                        st.session_state["upload_note"] = (
                            "error", "Nothing added",
                            " ".join(problems) or "No column held numbers for a "
                            "company in the universe.",
                        )
                st.rerun()
        note = st.session_state.get("upload_note")
        if note:
            write(shell_ui.shell_status(*note))

        own = PANEL.own_ids()
        if own:
            write(ui.family("Yours, this session"))
            for cid in own:
                criterion = PANEL.criteria[cid]
                have, applicable = PANEL.coverage(cid)
                cols = st.columns([4, 1])
                kind = "uploaded" if criterion.origin == "upload" else criterion.formula
                cols[0].markdown(
                    f"<b>{ui.text(criterion.label)}</b><br>"
                    f"<span style='font-size:11.5px;color:var(--shell-mute)'>"
                    f"{ui.text(kind)} \u00b7 {have:,} of {applicable:,} companies</span>",
                    unsafe_allow_html=True,
                )
                if cols[1].button("Remove", key=f"own_rm_{cid}",
                                  use_container_width=True):
                    PANEL.remove(cid)
                    st.session_state["picks"] = [
                        p for p in st.session_state.get("picks", []) if p != cid
                    ]
                    st.rerun()

    with right:
        write(ui.family("The language"))
        write(ui.note(
            "Arithmetic over line items. A bare name means now: the "
            "trailing twelve months for a flow, the latest balance sheet "
            "for a stock. A missing input makes the result missing, never "
            "zero."
        ))
        write(ui.reference(list(FUNCTION_HELP)))
        write(ui.family("Line items"))
        concepts = load_concepts()
        filed = ", ".join(f"<code>{name}</code>" for name in sorted(concepts))
        built = ", ".join(
            f"<code>{name}</code>" for name in sorted(LIBRARY.derived)
            if not name.startswith("m_")
        )
        write(ui.note(f"<b>As filed.</b> {filed}"))
        write(ui.note(f"<b>Built from those.</b> {built}"))
        write(ui.note(
            "Any criterion in the library can be used by its id too, and "
            "so can a criterion of your own once it is added."
        ))


# ------------------------------------------------------------------- data

def view_data() -> None:
    write(ui.head("What the screen is built on", eyebrow="Data"))
    companies = PANEL.companies
    thin = sum(
        1 for c in companies
        if len(PANEL.views[c.ticker].fundamentals.fiscal_year_ends) < 5
    )
    foreign = [c.ticker for c in companies if c.foreign_currency]
    priced = sum(
        1 for v in PANEL.values.get("market_cap", {}).values() if v is not None
    )
    write(ui.stats([
        ("Companies", f"{len(companies):,}", "one row per SEC registrant"),
        ("Filed facts", META.get("facts", fmt.MISSING), "kept with their filing dates"),
        ("Criteria", f"{len(PANEL.criteria):,}", f"{len(PANEL.own_ids())} of your own"),
        ("Priced", f"{priced:,}", "have a market capitalisation"),
    ]))
    loaded = PANEL.loaded
    write(ui.data_table([
        ("SEC filings", f"Built {META.get('facts_built') or 'never'}",
         "Every fundamental criterion. Read from each company's XBRL "
         "submissions; no figure is estimated or supplied by a model."),
        ("SEC filing index", f"Built {META.get('facts_built') or 'never'}",
         "Late-filing notices, non-reliance notices, auditor and officer "
         "changes. Blank where the index does not reach back far enough "
         "to say."),
        ("Quotes", f"Built {META.get('quotes_built') or 'never'}"
         if loaded.get("quotes") else "Not loaded",
         "Market capitalisation and every valuation multiple. A closing "
         "price, not a live one."),
        ("Market value check", META.get("market_cap_check") or "Not run",
         "Each company's market value is price times its filed share count, "
         "compared with the quote provider's own figure. Where they differ "
         "by more than 15% - share classes the filed count does not "
         "cover - the provider's is used."),
        ("Price history", f"Built {META.get('prices_built')}"
         if loaded.get("prices") else "Not loaded",
         "Momentum, returns, volatility, beta and drawdown. Needs a "
         "MASSIVE_API_KEY; those criteria are blank until it is built."),
        ("Short interest", f"Settled {META.get('short_interest_built')}"
         if loaded.get("short_interest") else "Not loaded",
         "Short interest, days to cover and its change. Published by "
         "FINRA twice a month."),
        ("Insider transactions", "Loaded" if loaded.get("insiders") else "Not loaded",
         "Open-market purchases and sales from Form 4. Built separately; "
         "those criteria are blank until it is."),
    ]))
    findings = [f for f in META.get("audit") or [] if f.compared]
    if findings:
        compared = sum(f.compared for f in findings)
        agreed = sum(f.agree for f in findings)
        by_id = PANEL.criteria
        write(ui.family("Checked against a second provider"))
        write(ui.note(
            f"<b>{agreed:,} of {compared:,} figures agree.</b> "
            f"{len(findings)} criteria that the quote provider also "
            "publishes, compared company by company on "
            f"{ui.text(META.get('audit_built') or 'the last build')}. The "
            "provider is not the truth - its definitions differ in small "
            "ways and it is sometimes wrong - but a figure two sources reach "
            "independently is unlikely to be wrong the same way. The "
            "companies that part are listed by the build, and every one at "
            "the top of a list was read by hand."
        ))
        write(ui.data_table([
            (
                by_id[f.comparison.criterion].label
                if f.comparison.criterion in by_id else f.comparison.criterion,
                f"{f.agree} of {f.compared} agree"
                + (f" · rank {f.rank_correlation:.2f}"
                   if f.rank_correlation is not None else ""),
                f.comparison.note or "Same definition on both sides.",
            )
            for f in findings
        ], headers=("Criterion", "Agreement", "How the two definitions differ")))
    write(ui.family("What to know before trusting a ranking"))
    write(ui.note(
        "<b>Figures are as filed, mapped by fixed rules.</b> Each line item "
        "is read from a priority list of US-GAAP tags, chosen per period. "
        "A filer that tags something unusually may show a blank rather "
        "than a number; it will not show a guess."
    ))
    write(ui.note(
        "<b>Flows are the trailing twelve months.</b> The last fiscal year "
        "plus the current year to date, less the same period a year "
        "earlier - all three as filed. Where a piece is missing the last "
        "fiscal year is used instead."
    ))
    write(ui.note(
        "<b>Where the SEC's fact feed is behind, the filing is read "
        "directly.</b> The feed sometimes lacks a company's latest "
        "quarters for months after they are filed. The build reads those "
        "filings' own XBRL and stores the consolidated figures exactly as "
        "the feed's would have been."
    ))
    write(ui.note(
        "<b>Three gross margins are known to be too high.</b> CVS, Yum "
        "Brands and Waters tag part of their cost of revenue under lines "
        "the screen does not read as cost. Gross margin is not reported at "
        "all for utilities and oil producers, whose cost-of-goods tag is "
        "fuel or purchased product."
    ))
    write(ui.note(
        "<b>Sectors are ours, not GICS.</b> Each company is grouped by the "
        "industry code on its own SEC record, with a short list of named "
        "exceptions. The table is in the repository."
    ))
    write(ui.note(
        f"<b>Short histories are real.</b> {thin} companies have fewer than "
        "five fiscal years on file - recent listings and spin-offs - and "
        "their multi-year criteria are blank."
        + (f" {len(foreign)} report{'s' if len(foreign) == 1 else ''} in a "
           "currency other than dollars; monetary figures there are "
           "withheld rather than mixed: "
           + ui.text(", ".join(foreign[:10])) + "." if foreign else "")
    ))
    write(ui.note(
        "<b>The store is point-in-time.</b> Every fact is kept with the "
        "date it was filed, so the screen can be rebuilt as it would have "
        "looked on any past date without reading a later restatement. "
        "Today's ranking uses the latest filed value for each period."
    ))


flash = st.session_state.pop("flash", None)
if flash:
    write(shell_ui.shell_status(*flash))

if VIEW == "Screen":
    view_screen()
elif VIEW == "Company":
    view_company()
elif VIEW == "Portfolio":
    view_portfolio()
elif VIEW == "Library":
    view_library()
elif VIEW == "Your criteria":
    view_custom()
else:
    view_data()

write(ui.closing([
    "Fundamentals are read from each company's own SEC filings and kept "
    "with their filing dates. Prices and short interest come from the "
    "sources named under Data.",
    "A screening tool, not investment advice. A ranking is the arithmetic "
    "of the criteria and weights you chose; whether those are the right "
    "ones is the judgement it leaves to you.",
]))
