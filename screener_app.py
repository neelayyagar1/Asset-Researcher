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
from asset_screener import saved
from asset_screener.concepts import load_concepts
from asset_screener.describe import MAX_PER_SESSION, DescribeError, draft, system_prompt
from asset_screener.engine import SessionPanel, build_panel
from asset_screener.formula import FUNCTION_HELP, FormulaError
from asset_screener.library import (
    FAMILIES, SCALARS, load_library, make_criterion, sources_of,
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

VIEWS = ("Home", "Screen", "Company", "Portfolio", "Library", "Your criteria", "Data")
HIGHER, LOWER = "Higher is better", "Lower is better"
UNIVERSE, SECTOR = "The whole universe", "Its own sector"
PERCENTILE, ZSCORE = "Percentile rank", "Z-score"
COMBINE_LABELS = {
    "average": "Weighted average",
    "geometric": "Geometric mean",
    "weakest": "Weakest criterion",
}
COMBINE_HELP = {
    "average": "Strength on one criterion makes up for weakness on another.",
    "geometric": "A weak criterion costs more than a strong one earns, so it "
                 "favours companies with no bad marks.",
    "weakest": "A company scores its worst mark among the criteria. Weights "
               "only decide which criteria count.",
}
SCREENS_DIR = saved.directory(ROOT)
RESEARCHER_URL = "https://asset-researcher.streamlit.app"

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

# Streamlit forgets a widget's value on any run that does not draw the
# widget. The screen is built on one view and read on three others, so
# leaving the Screen view threw the reader's criteria away and the next
# visit silently put the first example back. Writing a value to itself
# makes it ordinary session state, which is kept.
_KEPT = (
    "picks", "recipe_name", "within", "sectors", "method", "combine",
    "min_coverage", "holdings", "holding_sizes", "stock", "profile_order",
)
for _key in list(st.session_state):
    if _key in _KEPT or str(_key).startswith(("w::", "d::")):
        st.session_state[_key] = st.session_state[_key]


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
    st.session_state["combine"] = recipe.combine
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
        combine=st.session_state.get("combine") or "average",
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
    # A blank screen. The examples are on the first page for whoever
    # wants one; what goes in a screen is the reader's own business.
    _load_recipe(Recipe())

# Criteria chosen in the browse dialog, applied here because a widget's
# value can only be set before the widget is drawn.
if st.session_state.pop("pending_clear", False):
    _load_recipe(Recipe())
chosen = st.session_state.pop("pending_picks", None)
if chosen is not None:
    st.session_state["picks"] = [c for c in chosen if c in PANEL.criteria]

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
    message for the reader, never an exception on the page.

    Every click reruns the whole script, and most clicks - opening a
    drawer, paging the table, moving to a company and back - do not
    change the screen. The last ranking is kept for the session and
    reused until the screen or the reader's own criteria change.
    """
    key = (json.dumps(recipe.to_dict(), sort_keys=True), PANEL.revision)
    held = st.session_state.get("_scored")
    if held and held[0] == key:
        return held[1], held[2]
    try:
        result, problem = score(PANEL, recipe), ""
    except RecipeError as refused:
        result, problem = None, str(refused)
    st.session_state["_scored"] = (key, result, problem)
    st.session_state.pop("_ranking_csv", None)
    return result, problem


def _csv_for(result) -> str:
    """The ranking as a file, built once per ranking and not per click."""
    held = st.session_state.get("_ranking_csv")
    if held and held[0] is result:
        return held[1]
    text = _ranking_csv(result)
    st.session_state["_ranking_csv"] = (result, text)
    return text


# ----------------------------------------------------------------- screen

def _save_payload() -> dict:
    recipe = _recipe_from_state()
    payload = recipe.to_dict()
    payload["custom"] = _own_specs()
    return payload


@st.dialog("Browse criteria", width="large")
def _browse_dialog() -> None:
    """Every criterion, by family, as a tick list."""
    current = list(st.session_state.get("picks", []))
    options = _criterion_options()
    families = [f for f in FAMILIES if any(PANEL.criteria[c].family == f for c in options)]
    extra = sorted({PANEL.criteria[c].family for c in options} - set(families))
    def tick(column, cid: str) -> None:
        criterion = PANEL.criteria[cid]
        column.checkbox(
            criterion.label, key=f"br::{cid}",
            help=criterion.description or None,
        )

    wanted = st.text_input(
        "Find", key="browse_find", placeholder="margin, growth, insider...",
    ).strip().lower()
    if wanted:
        found = [
            c for c in options
            if wanted in PANEL.criteria[c].label.lower()
            or wanted in (PANEL.criteria[c].description or "").lower()
            or wanted in PANEL.criteria[c].family.lower()
        ]
        if not found:
            write(ui.empty("No criterion matches that."))
        cols = st.columns(2)
        for index, cid in enumerate(found):
            tick(cols[index % 2], cid)
    else:
        for tab, name in zip(st.tabs(families + extra), families + extra):
            with tab:
                cols = st.columns(2)
                members = [c for c in options if PANEL.criteria[c].family == name]
                for index, cid in enumerate(members):
                    tick(cols[index % 2], cid)
    # Read from state, not from the boxes drawn: a search hides most of
    # them, and a hidden box is still ticked.
    chosen = [c for c in options if st.session_state.get(f"br::{c}")]
    cols = st.columns([2, 1, 3])
    if cols[0].button(f"Use these {len(chosen)} criteria", type="primary",
                      key="browse_use", use_container_width=True):
        kept = [c for c in current if c in chosen]
        st.session_state["pending_picks"] = kept + [c for c in chosen if c not in kept]
        st.rerun()
    if cols[1].button("Cancel", key="browse_cancel", use_container_width=True):
        st.rerun()


def _add_pick() -> None:
    """The search box's choice joins the list and the box empties."""
    cid = st.session_state.get("pick_add")
    held = list(st.session_state.get("picks", []))
    if cid in PANEL.criteria and cid not in held:
        st.session_state["picks"] = held + [cid]
    st.session_state["pick_add"] = None


def _remove_pick(cid: str) -> None:
    st.session_state["picks"] = [
        c for c in st.session_state.get("picks", []) if c != cid
    ]


def _screen_builder() -> None:
    top = st.columns([3.2, 0.8, 0.9, 0.8], vertical_alignment="bottom")
    top[0].text_input("Screen name", key="recipe_name")
    if top[1].button("Save", use_container_width=True, key="screen_save",
                     help="Keeps this screen on the Home page."):
        try:
            kept = saved.save(SCREENS_DIR, _save_payload())
            st.session_state["flash"] = ("success", "Saved", f"{kept.name} is on the Home page.")
        except (OSError, ValueError) as problem:
            st.session_state["flash"] = ("error", "Not saved", str(problem))
        st.rerun()
    name = st.session_state.get("recipe_name") or "screen"
    top[2].download_button(
        "Download", data=json.dumps(_save_payload(), indent=2),
        file_name=f"{saved.slug_for(name)}.screen.json", mime="application/json",
        use_container_width=True, key="screen_download",
        help="The same screen as a file, to keep or send. Open it from Home.",
    )
    if top[3].button("Clear", use_container_width=True, key="screen_clear"):
        st.session_state["pending_clear"] = True
        st.rerun()

    picks = [c for c in st.session_state.get("picks", []) if c in PANEL.criteria]
    st.session_state["picks"] = picks
    row = st.columns([5, 1], vertical_alignment="bottom")
    # One search box that adds. The list below is the only place the
    # screen's criteria are shown; they used to be listed twice, once as
    # chips in this box and again as the rows under it.
    row[0].selectbox(
        "Add a criterion", [c for c in _criterion_options() if c not in picks],
        index=None, key="pick_add", format_func=_option_label,
        placeholder="Type to search: margin, growth, insider buying...",
        on_change=_add_pick,
    )
    if row[1].button("Browse all", use_container_width=True, key="browse_open"):
        for cid in PANEL.criteria:
            st.session_state[f"br::{cid}"] = cid in picks
        st.session_state["browse_find"] = ""
        _browse_dialog()
    if not picks:
        return

    for cid in picks:
        if f"w::{cid}" not in st.session_state:
            st.session_state[f"w::{cid}"] = 10.0
        if f"d::{cid}" not in st.session_state:
            better = PANEL.criteria[cid].better
            st.session_state[f"d::{cid}"] = (
                HIGHER if better == "higher" else LOWER if better == "lower" else None
            )
    total = sum(float(st.session_state.get(f"w::{c}") or 0.0) for c in picks)
    # Weights are relative. When they add to 100 the number typed is
    # already the share; only when they do not is the share worth a column.
    shares = total > 0 and abs(total - 100.0) > 1e-6
    write(ui.family("Criteria and weights"))
    widths = [3.4, 1.1, 0.6, 1.7, 0.8] if shares else [3.4, 1.1, 1.7, 0.8]
    last = len(widths) - 1
    heads = st.columns(widths)
    heads[1].markdown("<span class='as-sub'>Weight</span>", unsafe_allow_html=True)
    heads[last - 1].markdown(
        "<span class='as-sub'>Better when</span>", unsafe_allow_html=True,
    )
    for cid in picks:
        criterion = PANEL.criteria[cid]
        cols = st.columns(widths, vertical_alignment="center")
        # Escaped: a label can arrive in a screen file somebody else
        # sent, and this block is rendered as markup.
        cols[0].markdown(
            f"<b>{ui.text(criterion.label)}</b> "
            f"<span class='as-sub'>{ui.text(criterion.family)}</span>",
            unsafe_allow_html=True,
        )
        cols[1].number_input(
            f"Weight for {criterion.label}", min_value=0.0, max_value=1000.0,
            step=5.0, format="%.0f", key=f"w::{cid}",
            label_visibility="collapsed",
        )
        if shares:
            weight = float(st.session_state.get(f"w::{cid}") or 0.0)
            cols[2].markdown(
                f"<span class='as-share'>{weight / total:.0%}</span>",
                unsafe_allow_html=True,
            )
        cols[last - 1].selectbox(
            f"Direction for {criterion.label}", [HIGHER, LOWER],
            key=f"d::{cid}", label_visibility="collapsed",
            placeholder="Which way is better?",
        )
        cols[last].button(
            "Remove", key=f"rm::{cid}", use_container_width=True,
            on_click=_remove_pick, args=(cid,),
        )
    if shares:
        write(ui.note(
            f"The weights add to {total:.0f}, so each counts for the share shown."
        ))

    write(ui.family("Scoring"))
    cols = st.columns(3, gap="medium")
    cols[0].selectbox("Compare each company with", [UNIVERSE, SECTOR], key="within")
    cols[1].multiselect("Sectors", _sectors(), key="sectors",
                        placeholder="Every sector")
    if st.session_state.get("combine") not in COMBINE_LABELS:
        st.session_state["combine"] = "average"
    combine = cols[2].selectbox(
        "Combine the criteria by", list(COMBINE_LABELS), key="combine",
        format_func=COMBINE_LABELS.get, help=" ".join(
            f"{COMBINE_LABELS[k]}: {COMBINE_HELP[k]}" for k in COMBINE_LABELS
        ),
    )
    if combine != "average":
        write(ui.note(COMBINE_HELP[combine]))
    with st.expander("Scoring method and coverage"):
        st.radio(
            "Score each criterion as a", [PERCENTILE, ZSCORE], key="method",
            horizontal=True,
            help="A percentile rank ignores outliers and is the default. "
                 "A z-score lets the size of a difference count.",
        )
        if "min_coverage" not in st.session_state:
            st.session_state["min_coverage"] = int(round(DEFAULT_MIN_COVERAGE * 100))
        st.slider(
            "Rank a company only if it has data for at least this share "
            "of the screen (%)", 10, 100, key="min_coverage", step=1,
        )
    _filters_drawer(st)


def _filters_drawer(column) -> None:
    count = len(st.session_state.get("filters", []))
    with column.expander(f"Filters ({count})" if count else "Filters"):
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
    st.session_state["goto"] = ("Screen", None)
    st.rerun()


def _results(recipe: Recipe) -> None:
    result, problem = _scored(recipe)
    if result is None:
        write(shell_ui.shell_status("warning", "Not ranked yet", problem))
        return
    if not result.rows:
        write(shell_ui.shell_status(
            "warning", "Nothing to rank",
            "No company passes the filters with enough data for this screen.",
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
         "share of the screen with data"),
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
        "Download the ranking (CSV)", data=_csv_for(result),
        file_name="ranking.csv", mime="text/csv", key="dl_ranking",
    )

    left, right = st.columns(2)
    if recipe.method == "percentile":
        left.markdown(ui.figure(
            charts.histogram(scores, title="How the scores are spread"),
            "Scores across the ranked companies. A screen that separates "
            "companies well is spread out; one bunched in the middle is "
            "being pulled both ways by its own criteria.",
            title="How the scores are spread",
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
        "dominating usually means the screen is ranking an industry, not "
        "companies; ranking within sector removes it.",
        title="Sectors in the top quarter",
    ), unsafe_allow_html=True)

    picks = [p.criterion for p in recipe.picks if p.weight > 0]
    if len(picks) >= 2 and recipe.method == "percentile":
        write(ui.head("Two criteria against each other"))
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
            "named. A list that sits in one corner is being decided by "
            "these two; one scattered across it is being decided elsewhere.",
            wide=True,
        ))

    overlap = ui.redundancy(PANEL, result)
    if overlap:
        write(ui.head("Criteria that overlap"))
        write(ui.note(
            "These pairs rank companies in nearly the same order, so their "
            "weights add up to more of one idea than the screen suggests."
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
    write(ui.head("Build a screen", level=1))
    _screen_builder()
    recipe = _recipe_from_state()
    if not [p for p in recipe.picks if p.weight > 0]:
        write(ui.empty(
            "Pick at least one criterion to see a ranking. Type in the box "
            "above, or press Browse all."
        ))
        return
    write(ui.head(recipe.name))
    _results(recipe)


# ------------------------------------------------------------------- home

def _go(view: str, ticker: str | None = None) -> None:
    st.session_state["goto"] = (view, ticker)
    st.rerun()


_HOME_BUTTONS = {
    "Screen": "New screen", "Portfolio": "Open portfolio",
    "Library": "Open library",
}


def view_home() -> None:
    write(ui.opening(len(PANEL.companies), len(PANEL.criteria)))
    steps = (
        ("Screen", "Build a screen",
         "Pick criteria, weight them, and rank every company on exactly that."),
        ("Portfolio", "Check a portfolio",
         "Paste your holdings and read them on the screen you built."),
        ("Library", "The criteria library",
         f"All {len(PANEL.criteria):,}, each with its formula and how many "
         "companies have a value."),
    )
    for column, (view, title, said) in zip(st.columns(3, gap="large"), steps):
        column.markdown(ui.step(title, said), unsafe_allow_html=True)
        if column.button(_HOME_BUTTONS[view], key=f"home_{view}",
                         type="primary" if view == "Screen" else "secondary",
                         use_container_width=True):
            _go(view)

    write(ui.head("Your screens"))
    kept = saved.listing(SCREENS_DIR)
    if not kept:
        write(ui.empty("Nothing saved yet. Build a screen and press Save."))
    for item in kept:
        cols = st.columns([3.4, 1.2, 1.6, 0.8, 0.8], vertical_alignment="center")
        cols[0].markdown(f"<b>{ui.text(item.name)}</b>", unsafe_allow_html=True)
        cols[1].markdown(
            f"<span class='as-quiet'>{item.criteria} criteria</span>",
            unsafe_allow_html=True,
        )
        cols[2].markdown(
            f"<span class='as-quiet'>{ui.text(item.saved_at.replace('T', ' '))}</span>",
            unsafe_allow_html=True,
        )
        if cols[3].button("Open", key=f"saved_open_{item.slug}", use_container_width=True):
            try:
                _open_saved(saved.read(SCREENS_DIR, item.slug))
            except (OSError, ValueError):
                st.session_state["flash"] = ("error", "Not opened", "That screen could not be read.")
                st.rerun()
        if cols[4].button("Delete", key=f"saved_rm_{item.slug}", use_container_width=True):
            saved.delete(SCREENS_DIR, item.slug)
            st.rerun()

    write(ui.head(
        "Examples",
        note="Well-known approaches written out as criteria and weights, to "
             "open and change. None is a recommendation.",
    ))
    for index, preset in enumerate(_presets()):
        cols = st.columns([1.6, 5.4, 0.8], vertical_alignment="center")
        cols[0].markdown(f"<b>{ui.text(preset['name'])}</b>", unsafe_allow_html=True)
        cols[1].markdown(
            f"<span class='as-quiet'>{ui.text(preset.get('description', ''))}</span>",
            unsafe_allow_html=True,
        )
        if cols[2].button("Open", key=f"preset_open_{index}", use_container_width=True):
            _load_recipe(Recipe.from_dict(preset))
            _go("Screen")

    with st.expander("Open a screen from a file"):
        opened = st.file_uploader("A .screen.json file", type=["json"], key="recipe_file")
        if opened is not None:
            token = f"{opened.name}:{opened.size}"
            if st.session_state.get("recipe_file_seen") != token:
                st.session_state["recipe_file_seen"] = token
                _open_saved(opened.getvalue())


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
            "family": criterion.family,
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
        # The top of the reader's own ranking, if there is one; the first
        # ticker in the alphabet is nobody's question.
        ranked, _ = _scored(_recipe_from_state())
        st.session_state["stock"] = (
            ranked.rows[0].ticker if ranked and ranked.rows else tickers[0]
        )
    ticker = st.selectbox(
        "Company", tickers, key="stock",
        format_func=lambda t: f"{t} \u2014 {ui.display_name(PANEL.company(t).name)}",
    )
    view = PANEL.views[ticker]
    company = view.company
    fundamentals = view.fundamentals
    write(ui.head(ui.display_name(company.name), note=f"{ticker} \u00b7 {company.sector}", level=1))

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
        ("Market capitalisation", fmt.value(market_cap, "usd"), ""),
        (f"Rank on {recipe.name}", standing_text, f"score {score_text}"),
        ("Latest period filed", fundamentals.latest_period or fmt.MISSING,
         f"fiscal year ends {fundamentals.latest_fiscal_year or fmt.MISSING}"),
        ("Filer type", STATEMENT_MODELS.get(company.statement_model, "Standard"),
         company.sic_description.title() if company.sic_description else ""),
    ]))
    if result is not None and placed is None and ticker in result.excluded:
        write(ui.note(
            f"Not ranked on this screen: {ui.text(result.excluded[ticker])}."
        ))
    if len(fundamentals.fiscal_year_ends) < 5:
        write(ui.note(
            f"Only {len(fundamentals.fiscal_year_ends)} fiscal years are on "
            "file for this registrant, so the multi-year criteria are blank. "
            "A recent listing or spin-off has a short history and that is "
            "the truth of it."
        ))

    by_family = {family: _profile_rows(ticker, family) for family in FAMILIES}
    placed_rows = [
        r for rows in by_family.values() for r in rows
        if r["universe"] is not None and not r["neutral"]
    ]
    placed_rows.sort(key=lambda r: -r["universe"])
    strong = [(r["label"], r["universe"]) for r in placed_rows[:5]
              if r["universe"] >= charts.STRONG]
    weak = [(r["label"], r["universe"]) for r in reversed(placed_rows[-5:])
            if r["universe"] <= charts.WEAK]
    if placed_rows:
        write(ui.standouts(strong, weak))
    cols = st.columns([2, 3], vertical_alignment="bottom")
    order = cols[0].radio(
        "Order", ["By family", "Strongest first"], key="profile_order",
        horizontal=True,
    )
    write(ui.note(
        "Each mark is where the company stands among the others, 0 to 100, "
        "<b>further right being better</b>. Top third is green, bottom third "
        "red. The short tick is the middle. "
        f"For the full story on one company, <a href='{RESEARCHER_URL}' "
        "target='_blank' rel='noopener'>Asset Researcher</a> writes a "
        "research report from the same filings."
    ))
    if order == "Strongest first":
        rest = [
            r for rows in by_family.values() for r in rows
            if r["universe"] is None or r["neutral"]
        ]
        write(ui.profile_table(placed_rows + rest))
    else:
        for family, rows in by_family.items():
            if not rows:
                continue
            write(ui.family(family))
            write(ui.profile_table([{**r, "family": ""} for r in rows]))

    write(ui.head("The filed record"))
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

SIZES = ("Weights", "Dollar values", "Share counts")


def view_portfolio() -> None:
    write(ui.head("Your holdings, on your screen", level=1))
    recipe = _recipe_from_state()
    if not [p for p in recipe.picks if p.weight > 0]:
        write(ui.empty(
            "There is no screen to read a portfolio on yet. Build one under "
            "Screen, or open an example from Home."
        ))
        return
    write(ui.note(
        f"Read on <b>{ui.text(recipe.name)}</b>. Each holding is scored "
        "against the whole market, not against your other holdings. Sizes "
        "are rescaled to add to 100%. Nothing you paste is stored."
    ))
    # A form, so there is a button to press. Without one the only way to
    # send the box was a key combination nobody is told about.
    with st.form("holdings_form", border=False):
        text = st.text_area(
            "Holdings", key="holdings", height=150,
            placeholder="AAPL 12.5\nMSFT 8\nJPM 6\nCOST 4",
            help="Tickers with a number after each, on one line or many. "
                 "With no numbers, every holding counts equally.",
        )
        cols = st.columns([4, 1], vertical_alignment="bottom")
        kind = cols[0].radio(
            "The number after each ticker is a", SIZES, key="holding_sizes",
            horizontal=True,
            help="A share count is multiplied by the latest price to size "
                 "the position. Weights and dollar values are used as they "
                 "are.",
        )
        cols[1].form_submit_button(
            "Score holdings", type="primary", use_container_width=True,
        )
    if not (text or "").strip():
        return
    prices = None
    if kind == "Share counts":
        prices = {
            t: view.scalars.get("price")
            for t, view in PANEL.views.items() if view.scalars.get("price")
        }
    holdings = parse_holdings(text, set(PANEL.tickers()), prices)
    if holdings.unpriced:
        write(shell_ui.shell_status(
            "warning", "No price",
            "Left out, because a share count cannot be sized without one: "
            + ", ".join(holdings.unpriced[:20]),
        ))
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
        ("Screen", recipe.name, f"{len([p for p in recipe.picks if p.weight > 0])} criteria"),
    ]))
    write(ui.holdings_table(PANEL, reading))
    ordered = sorted(holdings.weights, key=lambda t: -holdings.weights[t])
    cols = st.columns([2, 1, 3], vertical_alignment="bottom")
    opened = cols[0].selectbox(
        "Look into a holding", ordered, key="holding_open",
        format_func=lambda t: f"{t} \u2014 {ui.display_name(PANEL.company(t).name)}",
    )
    if cols[1].button("Open", use_container_width=True, key="holding_go"):
        _go("Company", opened)
    if reading.exposures and recipe.method == "percentile":
        rows = [
            (PANEL.criteria[cid].label, value)
            for cid, value in reading.exposures.items()
        ]
        write(ui.head("Where the portfolio is strong and weak"))
        write(ui.figure(
            charts.bars(rows, "Where the portfolio stands on each criterion",
                        reference=50.0, high=100.0, width=900, toned=True),
            "The holdings' position-weighted standing on each criterion in "
            "the screen, 0 to 100 with better to the right. The line at 50 "
            "is the middle of the market: green is above it, red below.",
            wide=True,
        ))


# ---------------------------------------------------------------- library

def view_library() -> None:
    write(ui.head("Everything you can rank on", level=1))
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

@st.cache_resource(show_spinner=False)
def _model():
    """The model that drafts formulas. Built on first use, so the rest
    of the screen needs no key."""
    from asset_researcher.config import get_settings
    from asset_researcher.llm.claude import ClaudeProvider

    # Reading the settings loads .env into the environment, and .env also
    # holds the passphrase. A session that started with no gate would
    # meet one on its next click, in the middle of adding a criterion.
    # Whether there is a gate is decided when the app starts, not here.
    gate_before = os.environ.get("DEMO_PASSPHRASE")
    try:
        return ClaudeProvider(get_settings())
    finally:
        if gate_before is None:
            os.environ.pop("DEMO_PASSPHRASE", None)


def _draft_from_words(idea: str) -> None:
    """Draft a formula from a description and put it in the form below.

    Runs before the formula form is drawn, which is the only moment its
    fields can be filled.
    """
    import anthropic

    from asset_researcher.llm.errors import StructuredOutputError

    used = st.session_state.get("idea_count", 0)
    if used >= MAX_PER_SESSION:
        st.session_state["idea_note"] = (
            "warning", "Limit reached",
            f"A session drafts at most {MAX_PER_SESSION} formulas. The "
            "formula box below still works.",
        )
        return
    concepts = load_concepts()
    derived = [n for n in sorted(LIBRARY.derived) if not n.startswith("m_")]
    examples = [
        (c.label, c.formula, c.unit)
        for c in list(LIBRARY.criteria)[::9][:14]
    ]
    try:
        with st.spinner("Drafting a formula..."):
            drafted = draft(
                _model(), idea, PANEL.known_names(),
                system_prompt(
                    sorted(concepts), derived, sorted(SCALARS),
                    list(FUNCTION_HELP), examples,
                ),
            )
    except DescribeError as problem:
        st.session_state["idea_note"] = ("warning", "Not drafted", str(problem))
        return
    except RuntimeError:
        st.session_state["idea_note"] = (
            "warning", "Not set up",
            "Drafting from a description needs ANTHROPIC_API_KEY. The "
            "formula box below works without it.",
        )
        return
    except anthropic.AuthenticationError:
        st.session_state["idea_note"] = (
            "error", "Not drafted",
            "The model refused the ANTHROPIC_API_KEY this app is running "
            "with. The formula box below works without it.",
        )
        return
    except (StructuredOutputError, anthropic.AnthropicError):
        st.session_state["idea_note"] = (
            "error", "Not drafted",
            "The model could not be reached. Try again, or write the "
            "formula below.",
        )
        return
    st.session_state["idea_count"] = used + 1
    st.session_state["formula_name"] = drafted.name.strip()[:80]
    st.session_state["formula_text"] = drafted.formula
    st.session_state["formula_unit"] = drafted.unit
    st.session_state["formula_better"] = drafted.better
    st.session_state["idea_note"] = (
        "success", "Drafted",
        f"{drafted.explanation.strip()[:400]} It is in the form below: "
        "check it, change it if you like, and press Add criterion.",
    )


def view_custom() -> None:
    write(ui.head("Criteria of your own", level=1))
    write(ui.note(
        "Three ways to add what the library does not have: describe it, "
        "write the formula, or upload a column of your own data. Each "
        "becomes a criterion you can weight like any other."
    ))
    left, right = st.columns([1.15, 1], gap="large")
    with left:
        write(ui.family("Describe it"))
        with st.form("describe_form", border=False):
            idea = st.text_area(
                "What should it measure?", height=80, key="idea_text",
                placeholder="How much of its profit a company turns into "
                            "cash, after what it spends buying back shares",
            )
            asked = st.form_submit_button("Draft a formula")  # secondary
        if asked:
            _draft_from_words(idea)
        idea_note = st.session_state.pop("idea_note", None)
        if idea_note:
            write(shell_ui.shell_status(*idea_note))
        write(ui.family("Or write the formula"))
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
                    f"<span class='as-sub'>"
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
    write(ui.head("Where the numbers come from", level=1))
    companies = PANEL.companies
    loaded = PANEL.loaded
    write(ui.stats([
        ("Companies", f"{len(companies):,}", "large US listings"),
        ("Criteria", f"{len(PANEL.criteria):,}", f"{len(PANEL.own_ids())} of your own"),
        ("Filed figures", META.get("facts", fmt.MISSING), "from SEC filings"),
        ("Last built", META.get("facts_built") or "never", ""),
    ]))
    write(ui.data_table([
        ("Fundamentals", "SEC filings",
         "Read from each company's own filings by fixed rules. Flows are "
         "the trailing twelve months; balances are the latest filed. A "
         "figure that is not filed is blank, never estimated."),
        ("Prices and market value",
         f"Finnhub, {META.get('quotes_built')}" if loaded.get("quotes") else "Not loaded",
         "A closing price, not a live one."),
        ("Returns, volatility, beta",
         f"Massive, {META.get('prices_built')}" if loaded.get("prices") else "Not loaded",
         "Two years of daily prices."),
        ("Short interest",
         f"FINRA, {META.get('short_interest_built')}"
         if loaded.get("short_interest") else "Not loaded",
         "Published twice a month."),
        ("Insider buying and selling",
         "SEC Form 4" if loaded.get("insiders") else "Not loaded",
         "Open-market trades by officers and directors over twelve months."),
    ], headers=("What", "Source", "Notes")))

    findings = [f for f in META.get("audit") or [] if f.compared]
    if findings:
        compared = sum(f.compared for f in findings)
        agreed = sum(f.agree for f in findings)
        by_id = PANEL.criteria
        with st.expander(
            f"Checked against a second provider: {agreed:,} of {compared:,} figures agree"
        ):
            write(ui.data_table([
                (
                    by_id[f.comparison.criterion].label
                    if f.comparison.criterion in by_id else f.comparison.criterion,
                    f"{f.agree} of {f.compared} agree",
                    f.comparison.note or "",
                )
                for f in findings
            ], headers=("Criterion", "Agreement", "Where the definitions differ")))
    with st.expander("Known limits"):
        thin = sum(
            1 for c in companies
            if len(PANEL.views[c.ticker].fundamentals.fiscal_year_ends) < 5
        )
        write(ui.note(
            "Sectors are grouped from each company's SEC industry code, not "
            "GICS. "
            f"{thin} companies have fewer than five fiscal years on file, so "
            "their multi-year criteria are blank. Gross margin is not shown "
            "for utilities and oil producers, and is too high for CVS, Yum "
            "Brands and Waters. Banks and REITs are ranked only on the "
            "criteria that describe every company."
        ))


flash = st.session_state.pop("flash", None)
if flash:
    write(shell_ui.shell_status(*flash))

if VIEW == "Home":
    view_home()
elif VIEW == "Screen":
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
    "Fundamentals come from each company's own SEC filings. Prices, short "
    "interest and insider trades come from the sources listed under Data.",
    "A screening tool, not investment advice.",
]))
