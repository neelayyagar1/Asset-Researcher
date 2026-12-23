"""Asset Screener.

A view layer only. Everything it shows is computed by `asset_screener`,
which is importable and tested without Streamlit; this file arranges
widgets and calls it.

Run with:  streamlit run screener_app.py
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path

import streamlit as st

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
from asset_screener.ui import workspace

ROOT = Path(__file__).resolve().parent
DB_PATH = Path(os.environ.get("SCREENER_DB") or ROOT / "data" / "screener" / "screener.db")
PRESETS_PATH = ROOT / "asset_screener" / "config" / "presets.yaml"

# Three places in the bar. A screen, a company and a new criterion are
# things you open from them, so they are views without a tab.
NAV = ("Screens", "Portfolio", "Criteria")
VIEWS = NAV + ("Screen", "Company", "New criterion", "Data")
NAV_OF = {
    "Screens": "Screens", "Screen": "Screens", "Portfolio": "Portfolio",
    "Criteria": "Criteria", "New criterion": "Criteria",
}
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
st.markdown(theme.stylesheet(), unsafe_allow_html=True)


def write(html: str) -> None:
    """Emit a rendered block. The components own escaping."""
    if html:
        st.markdown(html, unsafe_allow_html=True)


if not gate_module.require(st, write, ui.gate(), ui.status):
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


@st.cache_resource(show_spinner=False)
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
    write(ui.status(
        "warning", "No data",
        "The screen has no data store yet. Build one with "
        "`python scripts/build-screener-data.py facts` and then `quotes`.",
    ))
    st.stop()

# The first visitor after a restart waits while every filing is read.
# They are told so, in the middle of the page, and it clears when done.
_waiting = st.empty()
_waiting.markdown(ui.loading(), unsafe_allow_html=True)
BASE, META = _load(str(DB_PATH), _data_version(str(DB_PATH)))
_waiting.empty()
if not BASE.companies:
    write(ui.status(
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
    "picks", "recipe_name", "recipe_description", "filters", "within", "sectors", "method", "combine",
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


def _load_recipe(recipe: Recipe, adopt: bool = True) -> list[str]:
    """Make a recipe the session's screen. Returns criteria it named
    that this library does not have.

    `adopt` tells the workspace to take this screen as its own. It is
    False only when the screen CAME from the workspace, which already
    has it and would lose the reader's place if handed it back."""
    if adopt:
        st.session_state["ws_token"] = st.session_state.get("ws_token", 0) + 1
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
    st.session_state["recipe_description"] = recipe.description
    st.session_state["within"] = SECTOR if recipe.within_sector else UNIVERSE
    st.session_state["sectors"] = [
        s for s in recipe.sectors if s in _sectors()
    ]
    st.session_state["method"] = ZSCORE if recipe.method == "zscore" else PERCENTILE
    st.session_state["combine"] = recipe.combine
    st.session_state["min_coverage"] = float(recipe.min_coverage)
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
        description=st.session_state.get("recipe_description") or "",
        picks=picks,
        filters=filters,
        sectors=list(st.session_state.get("sectors", [])),
        within_sector=st.session_state.get("within") == SECTOR,
        method="zscore" if st.session_state.get("method") == ZSCORE else "percentile",
        combine=st.session_state.get("combine") or "average",
        min_coverage=float(
            st.session_state.get("min_coverage", DEFAULT_MIN_COVERAGE)
        ),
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

# A view change asked for by a button. Applied before the bar is drawn,
# which is the only moment its state can be set.
pending = st.session_state.pop("goto", None)
if pending:
    st.session_state["view"] = pending[0]
    if pending[1]:
        st.session_state["stock"] = pending[1]
if st.session_state.get("view") not in VIEWS:
    st.session_state["view"] = VIEWS[0]


def _go(view: str, ticker: str | None = None) -> None:
    st.session_state["goto"] = (view, ticker)
    st.rerun()


def _to(view: str) -> None:
    """A button's own way to change view: a callback, so no second run."""
    st.session_state["view"] = view


def _nav_changed() -> None:
    # Pressing the tab you are already under clears it; that is a
    # request for the top of that section, which is Screens.
    st.session_state["view"] = st.session_state.get("nav") or "Screens"


def _company_found() -> None:
    ticker = st.session_state.get("find")
    if ticker:
        st.session_state["view"] = "Company"
        st.session_state["stock"] = ticker
        st.session_state["find"] = None


def _company_label(ticker: str) -> str:
    return f"{ticker}  {ui.display_name(PANEL.company(ticker).name)}"


# The day the filings were last read, which is what "as of" means to a
# reader. Today's date would be true of the page and false of the data.
DATA_DAY = fmt.day(str(META.get("facts_built") or "")[:10]) or fmt.day(PANEL.as_of)

VIEW = st.session_state["view"]
st.session_state["nav"] = NAV_OF.get(VIEW)
with st.container(key="topbar"):
    bar = st.columns([1.3, 3.4, 2.6, 1.5, 0.6], vertical_alignment="center")
    bar[0].markdown(ui.brand(), unsafe_allow_html=True)
    bar[1].segmented_control(
        "Section", NAV, key="nav", label_visibility="collapsed",
        on_change=_nav_changed,
    )
    bar[2].selectbox(
        "Find a company", PANEL.tickers(), index=None, key="find",
        placeholder="Find a company", format_func=_company_label,
        label_visibility="collapsed", on_change=_company_found,
    )
    bar[3].markdown(ui.as_of(DATA_DAY), unsafe_allow_html=True)
    bar[4].button("Data", key="nav_data", type="tertiary", on_click=_to, args=("Data",))


def _scored(recipe: Recipe):
    """(result, error message). A recipe that cannot be scored is a
    message for the reader, never an exception on the page.

    Every click reruns the whole script, and most clicks do not change
    the screen. The last ranking is kept for the session and reused
    until the screen or the reader's own criteria change.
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
    return result, problem


def _has_screen(recipe: Recipe) -> bool:
    return any(p.weight > 0 for p in recipe.picks)


# ----------------------------------------------------------------- screens

def _save_payload() -> dict:
    payload = _recipe_from_state().to_dict()
    payload["custom"] = _own_specs()
    return payload


def _open_saved(raw: bytes, then: str = "Screen") -> None:
    """Open a saved screen from its bytes. Says what went wrong in words."""
    def refuse(text: str) -> None:
        st.session_state["flash"] = ("error", "Not opened", text)

    if len(raw) > MAX_UPLOAD_BYTES:
        return refuse("That file is too large to be a saved screen.")
    try:
        payload = json.loads(raw.decode("utf-8"))
        recipe = Recipe.from_dict(payload)
    except RecipeError as problem:
        return refuse(str(problem))
    except (ValueError, TypeError, RecursionError):
        return refuse("That file is not a saved screen.")
    problems = []
    custom = payload.get("custom") if isinstance(payload, dict) else None
    for spec in (custom if isinstance(custom, list) else [])[:MAX_CUSTOM]:
        if not isinstance(spec, dict):
            continue
        try:
            _add_formula(spec)
        except FormulaError as problem:
            problems.append(str(problem))
        except (TypeError, ValueError, AttributeError):
            problems.append("One of its criteria could not be read.")
    missing = _load_recipe(recipe)
    if missing:
        problems.append(
            "Not in this library and left out: " + ", ".join(missing[:8])
        )
    if problems:
        st.session_state["flash"] = ("warning", "Opened with gaps", " ".join(problems))
    st.session_state["view"] = then


def _open_preset(index: int) -> None:
    presets = _presets()
    if 0 <= index < len(presets):
        _load_recipe(Recipe.from_dict(presets[index]))
        st.session_state["view"] = "Screen"


def _open_kept(slug_name: str) -> None:
    try:
        _open_saved(saved.read(SCREENS_DIR, slug_name))
    except (OSError, ValueError):
        st.session_state["flash"] = ("error", "Not opened", "That screen could not be read.")


def _new_screen() -> None:
    _load_recipe(Recipe())
    st.session_state["view"] = "Screen"


def _count(n: int, one: str, many: str = "") -> str:
    return f"{n:,} {one if n == 1 else (many or one + 's')}"


def _short(name: str, most: int = 26) -> str:
    return name if len(name) <= most else name[: most - 1].rstrip() + "\u2026"


def view_screens() -> None:
    current = _recipe_from_state()
    cols = st.columns([4, 1.6, 1] if _has_screen(current) else [5, 1],
                      vertical_alignment="bottom")
    if _has_screen(current):
        # The screen being worked on is not on this page until it is
        # saved, and this is the way back to it.
        cols[1].button(f"Back to {_short(current.name)}", key="screen_back",
                       use_container_width=True, on_click=_to, args=("Screen",))
    cols[0].markdown(ui.head(
        "Screens",
        note=f"Rank {len(PANEL.companies):,} US companies on the criteria you "
             "choose, weighted the way you want.",
        level=1,
    ), unsafe_allow_html=True)
    cols[-1].button("New screen", key="screen_new", type="primary",
                   use_container_width=True, on_click=_new_screen)

    write(ui.head("Start from an example",
                  note="Well-known approaches, written out as criteria and "
                       "weights. Open one and change it."))
    presets = _presets()
    for start in range(0, len(presets), 4):
        for column, index in zip(st.columns(4, gap="medium"),
                                 range(start, min(start + 4, len(presets)))):
            preset = presets[index]
            column.markdown(ui.card(
                preset["name"], preset.get("description", ""),
                _count(len(preset.get("picks") or []), "criterion", "criteria"),
            ), unsafe_allow_html=True)
            column.button("Open", key=f"preset_open_{index}",
                          on_click=_open_preset, args=(index,))

    write(ui.head("Your screens"))
    kept = saved.listing(SCREENS_DIR)
    if not kept:
        write(ui.note("Nothing saved yet. Open an example or start a new "
                      "screen, then press Save."))
    for item in kept:
        cols = st.columns([4, 1.4, 1.8, 0.8, 0.8], vertical_alignment="center")
        cols[0].markdown(f"<span class='as-row'><b>{ui.text(item.name)}</b></span>",
                         unsafe_allow_html=True)
        cols[1].markdown(
            f"<span class='as-quiet'>{_count(item.criteria, 'criterion', 'criteria')}</span>",
            unsafe_allow_html=True,
        )
        # Deleting asks first. A saved screen is somebody's work and
        # there is no bin to fetch it back from.
        if st.session_state.get("saved_rm_asked") == item.slug:
            cols[2].markdown("<span class='as-row'>Delete this screen?</span>",
                             unsafe_allow_html=True)
            if cols[3].button("Delete", key=f"saved_rm_yes_{item.slug}",
                              use_container_width=True):
                saved.delete(SCREENS_DIR, item.slug)
                st.session_state.pop("saved_rm_asked", None)
                st.rerun()
            if cols[4].button("Keep", key=f"saved_rm_no_{item.slug}",
                              type="tertiary", use_container_width=True):
                st.session_state.pop("saved_rm_asked", None)
                st.rerun()
            continue
        cols[2].markdown(
            f"<span class='as-quiet'>Saved {ui.text(fmt.day(item.saved_at[:10]))}</span>",
            unsafe_allow_html=True,
        )
        cols[3].button("Open", key=f"saved_open_{item.slug}", use_container_width=True,
                       on_click=_open_kept, args=(item.slug,))
        if cols[4].button("Delete", key=f"saved_rm_{item.slug}", type="tertiary",
                          use_container_width=True):
            st.session_state["saved_rm_asked"] = item.slug
            st.rerun()

    with st.expander("Open a screen from a file"):
        opened = st.file_uploader("A .screen.json file", type=["json"],
                                  key="recipe_file", label_visibility="collapsed")
        if opened is None:
            st.session_state.pop("recipe_file_seen", None)
        else:
            token = f"{opened.file_id}:{opened.name}:{opened.size}"
            if st.session_state.get("recipe_file_seen") != token:
                st.session_state["recipe_file_seen"] = token
                _open_saved(opened.getvalue())
                st.rerun()


# ------------------------------------------------------------------ screen

def _screen_list() -> list[dict]:
    """The screens the workspace offers under its title."""
    out = [
        {"kind": "Your screens", "name": item.name,
         "note": _count(item.criteria, "criterion", "criteria"),
         "ref": f"saved:{item.slug}"}
        for item in saved.listing(SCREENS_DIR)
    ]
    out += [
        {"kind": "Examples", "name": preset["name"],
         "note": preset.get("description", ""), "ref": f"preset:{index}"}
        for index, preset in enumerate(_presets())
    ]
    return out


def _take_from_workspace(value) -> bool:
    """Take in what the workspace last reported: the screen as it now
    stands, and anything it asked for. True if the page must be redrawn.

    A report is used once. One from before the last screen was loaded is
    stale - it describes the screen that was replaced - and is dropped.
    """
    if not isinstance(value, dict):
        return False
    seq = value.get("seq") or 0
    if seq <= st.session_state.get("ws_seq", 0):
        return False
    st.session_state["ws_seq"] = seq
    action = value.get("action") if isinstance(value.get("action"), dict) else {}
    if action.get("type") == "need":
        st.session_state["ws_need"] = True
        return True
    if value.get("token") != st.session_state.get("ws_token"):
        return False
    reported = value.get("recipe")
    if isinstance(reported, dict):
        try:
            _load_recipe(Recipe.from_dict(reported), adopt=False)
        except RecipeError:
            pass
    kind = action.get("type")
    if kind == "save":
        try:
            kept = saved.save(SCREENS_DIR, _save_payload())
            st.session_state["ws_flash"] = ("ok", f"Saved {kept.name}.")
        except (OSError, ValueError) as problem:
            st.session_state["ws_flash"] = ("error", str(problem))
        return True
    if kind == "company" and action.get("ticker") in PANEL.views:
        st.session_state["view"] = "Company"
        st.session_state["stock"] = action["ticker"]
        return True
    if kind == "new":
        _load_recipe(Recipe())
        return True
    if kind == "open":
        ref = str(action.get("ref") or "")
        if ref.startswith("preset:") and ref[7:].isdigit():
            _open_preset(int(ref[7:]))
        elif ref.startswith("saved:"):
            _open_kept(ref[6:])
        return True
    return False


def _panel_payload() -> tuple[str, dict]:
    """The panel as the workspace reads it, built once per change to it."""
    version = f"{id(BASE)}:{PANEL.revision}"
    held = st.session_state.get("_ws_payload")
    if not held or held[0] != version:
        held = (version, workspace.payload(PANEL))
        st.session_state["_ws_payload"] = held
    return held


def view_screen() -> None:
    # What the workspace reported since the last run is taken in first,
    # so everything drawn below is of the screen as it now stands.
    if _take_from_workspace(st.session_state.get("workspace")):
        if st.session_state["view"] != "Screen":
            st.rerun()
    version, data = _panel_payload()
    held = st.session_state.get("workspace")
    has_it = isinstance(held, dict) and held.get("have") == version
    send = not has_it or st.session_state.pop("ws_need", False)
    # Something that went wrong while taking that in is said here, on
    # this page, and not on whatever the reader does next.
    late = st.session_state.pop("flash", None)
    if late:
        st.session_state["ws_flash"] = ("error" if late[0] == "error" else "ok", late[2])
    flash = st.session_state.pop("ws_flash", None)
    if flash:
        st.session_state["ws_flash_id"] = st.session_state.get("ws_flash_id", 0) + 1
    returned = workspace.render(
        version=version,
        data=data if send else None,
        recipe=_recipe_from_state().to_dict(),
        token=st.session_state.get("ws_token", 0),
        floor=st.session_state.get("ws_seq", 0),
        screens=_screen_list(),
        custom=_own_specs(),
        flash={"id": st.session_state.get("ws_flash_id", 0), "kind": flash[0],
               "text": flash[1]} if flash else None,
        key="workspace",
    )
    if _take_from_workspace(returned):
        st.rerun()
    recipe = _recipe_from_state()
    if _has_screen(recipe):
        with st.container(key="analysis"):
            _analysis(recipe)


def _analysis(recipe: Recipe) -> None:
    """What the ranking is made of: its spread, where it comes from, and
    criteria that say the same thing twice."""
    result, _ = _scored(recipe)
    if result is None or not result.rows:
        return
    write(ui.peek("Analysis", "How this screen behaves across the companies "
                              "it ranks."))
    scores = [row.score for row in result.rows]
    left, right = st.columns(2, gap="large")
    if recipe.method == "percentile":
        left.markdown(ui.figure(
            charts.histogram(scores, title="How the scores are spread"),
            "A screen that separates companies well is spread out. One "
            "bunched in the middle is being pulled both ways by its criteria.",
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
        "One sector dominating usually means the screen is ranking an "
        "industry, not companies. Comparing within sector removes it.",
        title="Sectors in the top quarter",
    ), unsafe_allow_html=True)

    picks = [p.criterion for p in recipe.picks if p.weight > 0]
    if len(picks) >= 2 and recipe.method == "percentile":
        write(ui.family("Two criteria against each other"))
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
        leaders = {row.ticker for row in result.rows[:5]}
        write(ui.figure(
            charts.scatter(points, label(across), label(up), leaders),
            "Each company's standing on the two, better to the right and "
            "to the top. The five highest-ranked are named.",
            wide=True,
        ))
    overlap = ui.redundancy(PANEL, result)
    if overlap:
        write(ui.family("Criteria that overlap"))
        write(ui.note(
            "These pairs rank companies in nearly the same order, so their "
            "weights add up to more of one idea than the screen suggests."
        ))
        write(overlap)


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
            "yearly": ticker in PANEL.from_year.get(cid, set()),
            "universe": None if skipped else standing(values, ticker, higher),
            "sector": None if skipped else standing(values, ticker, higher, peers),
            "neutral": criterion.better == "neutral",
            "not_applicable": skipped,
        })
    return rows


def _fiscal_label(end: str) -> str:
    return f"FY{end[:4]}"


def _industry(sic: str | None) -> str:
    """The SEC's industry line as a reader would say it. "SERVICES-
    BUSINESS SERVICES, NEC" is a filing code; "Business services" is
    the industry."""
    text = re.sub(r",?\s*n\.?e\.?c\.?\b\.?", "", sic or "", flags=re.I)
    text = text.split("-", 1)[-1] if "-" in text else text
    text = re.sub(r"\s+", " ", text).strip(" ,")
    return text[:1].upper() + text[1:].lower() if text else ""


def view_company() -> None:
    tickers = PANEL.tickers()
    recipe = _recipe_from_state()
    result, _ = _scored(recipe) if _has_screen(recipe) else (None, "")
    if st.session_state.get("stock") not in tickers:
        # The top of the reader's own ranking, if there is one; the first
        # ticker in the alphabet is nobody's question.
        st.session_state["stock"] = (
            result.rows[0].ticker if result and result.rows else tickers[0]
        )
    ticker = st.session_state["stock"]
    view = PANEL.views[ticker]
    company = view.company
    fundamentals = view.fundamentals

    back = "Screen" if _has_screen(recipe) else "Screens"
    st.button(f"\u2190 Back to {recipe.name if back == 'Screen' else 'Screens'}",
              key="company_back", type="tertiary", on_click=_to, args=(back,))
    placed = result.by_ticker().get(ticker) if result else None
    side = None
    if placed is not None:
        side = (fmt.score(placed.score, recipe.method),
                f"Ranked {placed.rank:,} of {len(result.rows):,} on {recipe.name}")
    write(ui.head(ui.display_name(company.name), level=1,
                  eyebrow=f"{ticker} \u00b7 {company.sector}", side=side))
    market_cap = PANEL.values.get("market_cap", {}).get(ticker)
    industry = _industry(company.sic_description)
    kind = STATEMENT_MODELS.get(company.statement_model, "")
    write(ui.stats([
        ("Market value", fmt.value(market_cap, "usd"), ""),
        ("Industry", industry or company.sector,
         kind if company.statement_model != "standard" else ""),
        ("Fiscal year ends",
         fmt.day(fundamentals.latest_fiscal_year) or fmt.MISSING, ""),
        ("Latest filing covers",
         fmt.day(fundamentals.latest_period) or fmt.MISSING, ""),
    ]))
    if result is not None and placed is None and ticker in result.excluded:
        write(ui.status("warning", "Not ranked",
                        f"On {recipe.name}: {result.excluded[ticker]}."))
    if len(fundamentals.fiscal_year_ends) < 5:
        write(ui.status(
            "warning", "Short history",
            f"Only {_count(len(fundamentals.fiscal_year_ends), 'fiscal year')} "
            "on file, so the multi-year criteria are blank.",
        ))

    by_family = {family: _profile_rows(ticker, family) for family in FAMILIES}
    placed_rows = [
        r for rows in by_family.values() for r in rows
        if r["universe"] is not None and not r["neutral"]
    ]
    averages = []
    for family, rows in by_family.items():
        held = [r["universe"] for r in rows
                if r["universe"] is not None and not r["neutral"]]
        if rows:
            averages.append((family, sum(held) / len(held) if held else None))
    write(ui.head("Where it stands",
                  note="Average standing among all companies on each group of "
                       "criteria, 0 to 100. Higher is better."))
    write(ui.families(averages))

    placed_rows.sort(key=lambda r: -r["universe"])
    strong = [(r["label"], r["universe"]) for r in placed_rows[:5]
              if r["universe"] >= charts.STRONG]
    weak = [(r["label"], r["universe"]) for r in reversed(placed_rows[-5:])
            if r["universe"] <= charts.WEAK]
    if placed_rows:
        write(ui.standouts(strong, weak))

    every, filed = st.tabs(["All criteria", "Financials"])
    with every:
        orders = ["By group", "Strongest first"]
        if st.session_state.get("profile_order") not in orders:
            st.session_state["profile_order"] = orders[0]
        order = st.segmented_control(
            "Order", orders, key="profile_order", label_visibility="collapsed",
        ) or orders[0]
        write(ui.note(
            "Each mark is where the company stands, 0 to 100, further right "
            "being better. Green is the top third, red the bottom third."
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
    with filed:
        _filed_record(ticker, fundamentals)
    st.link_button("Write a research report on this company in Asset Researcher",
                   RESEARCHER_URL)


def _filed_record(ticker: str, fundamentals) -> None:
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
    if not points:
        write(ui.note("Nothing is filed under this line item for this company."))
        return
    biggest = max(abs(v) for _, v in points)
    if biggest >= 1e9:
        scale, unit = 1e9, "$ billions"
    elif biggest >= 1e6:
        scale, unit = 1e6, "$ millions"
    else:
        scale, unit = 1.0, "as filed"
    write(ui.figure(
        charts.columns([(l, v / scale) for l, v in points], series_label(item)),
        f"{series_label(item)} by fiscal year, {unit}. Each figure is the "
        "value most recently filed for that year.",
    ))
    write(ui.history_table(
        [label for label, _ in points],
        [(series_label(item), [f"{v / scale:,.2f}" for _, v in points])],
    ))


# -------------------------------------------------------------- portfolio

SIZES = ("Weights", "Dollar values", "Share counts")
SAMPLE = ("AAPL 14", "MSFT 12", "JPM 9", "COST 8", "XOM 7", "UNH 6", "HD 5", "CAT 4")


def _sample_holdings() -> None:
    known = set(PANEL.tickers())
    lines = [line for line in SAMPLE if line.split()[0] in known]
    if len(lines) < 4:
        lines = [f"{t} 10" for t in PANEL.tickers()[:6]]
    st.session_state["holdings"] = "\n".join(lines)
    st.session_state["holding_sizes"] = SIZES[0]


def view_portfolio() -> None:
    recipe = _recipe_from_state()
    if not _has_screen(recipe):
        write(ui.head("Portfolio", level=1))
        write(ui.empty(
            "A portfolio is read on a screen. Open an example or build one, "
            "then come back here.", title="Pick a screen first",
        ))
        st.button("Go to Screens", key="portfolio_screens", type="primary",
                  on_click=_to, args=("Screens",))
        return
    cols = st.columns([5, 1], vertical_alignment="bottom")
    cols[0].markdown(ui.head(
        "Portfolio",
        note=f"See how your holdings rank on {recipe.name}.", level=1,
    ), unsafe_allow_html=True)
    cols[1].button("Change the screen", key="portfolio_screen",
                   use_container_width=True, on_click=_to, args=("Screen",))
    left, right = st.columns([1, 2.2], gap="large")
    with left:
        # A form, so there is a button to press. Without one the only way
        # to send the box was a key combination nobody is told about.
        with st.form("holdings_form", border=False):
            text = st.text_area(
                "Holdings", key="holdings", height=220,
                placeholder="AAPL 12.5\nMSFT 8\nJPM 6\nCOST 4",
            )
            if st.session_state.get("holding_sizes") not in SIZES:
                st.session_state["holding_sizes"] = SIZES[0]
            kind = st.segmented_control(
                "The number after each ticker is a", SIZES, key="holding_sizes",
            ) or SIZES[0]
            st.form_submit_button("Rank holdings", type="primary",
                                  use_container_width=True)
        st.button("Try a sample", key="holdings_sample", type="tertiary",
                  on_click=_sample_holdings)
        write(ui.note(
            "One ticker per line, with a number after it. With no numbers, "
            "every holding counts equally. Nothing you paste is stored."
        ))
    with right:
        _portfolio_reading(recipe, text, kind)


def _portfolio_reading(recipe: Recipe, text: str, kind: str) -> None:
    if not (text or "").strip():
        write(ui.empty(
            "Paste your holdings on the left and press Rank holdings.",
            title="No holdings yet",
        ))
        return
    prices = None
    if kind == "Share counts":
        prices = {
            t: view.scalars.get("price")
            for t, view in PANEL.views.items() if view.scalars.get("price")
        }
    holdings = parse_holdings(text, set(PANEL.tickers()), prices)
    if holdings.unpriced:
        write(ui.status(
            "warning", "No price",
            "Left out, because a share count cannot be sized without one: "
            + ", ".join(holdings.unpriced[:20]),
        ))
    if holdings.short:
        write(ui.status(
            "warning", "Shorts left out",
            ", ".join(holdings.short[:20])
            + ". This reads long positions only.",
        ))
    if holdings.rejected:
        write(ui.status("warning", "Not tickers",
                        "Skipped: " + ", ".join(holdings.rejected[:12])))
    if holdings.unknown:
        write(ui.status(
            "warning", "Not covered",
            ", ".join(holdings.unknown[:20])
            + f". The screen covers {len(PANEL.companies):,} large US companies.",
        ))
    if not holdings.weights:
        return
    try:
        reading = read_portfolio(PANEL, recipe, holdings)
    except RecipeError as problem:
        write(ui.status("warning", "Not ranked yet", str(problem)))
        return
    ranked = len(reading.result.rows)
    write(ui.stats([
        ("Portfolio score", fmt.score(reading.score, recipe.method),
         "weighted by position size"),
        ("Holdings ranked", f"{ranked:,} of {len(holdings.weights):,}", ""),
        ("Screen", recipe.name,
         _count(len([p for p in recipe.picks if p.weight > 0]), "criterion", "criteria")),
    ]))
    write(ui.holdings_table(PANEL, reading))
    ordered = sorted(holdings.weights, key=lambda t: -holdings.weights[t])
    cols = st.columns([3, 1], vertical_alignment="bottom")
    opened = cols[0].selectbox("Open a holding", ordered, key="holding_open",
                               format_func=_company_label)
    if cols[1].button("Open", use_container_width=True, key="holding_go"):
        _go("Company", opened)
    if reading.exposures and recipe.method == "percentile":
        rows = [
            (PANEL.criteria[cid].label, value)
            for cid, value in reading.exposures.items()
        ]
        write(ui.family("Strong and weak points"))
        write(ui.figure(
            charts.bars(rows, "Where the portfolio stands on each criterion",
                        reference=50.0, high=100.0, width=760, toned=True),
            "The holdings' weighted standing on each criterion, 0 to 100. "
            "The line at 50 is the middle of the market.",
            wide=True,
        ))


# ---------------------------------------------------------------- criteria

def _family_names() -> list[str]:
    present = {c.family for c in PANEL.criteria.values()}
    return [f for f in FAMILIES if f in present] + sorted(present - set(FAMILIES))


def view_criteria() -> None:
    cols = st.columns([5, 1], vertical_alignment="bottom")
    cols[0].markdown(ui.head(
        "Criteria",
        note=f"The {len(PANEL.criteria):,} measures you can rank on, each "
             "with its formula.",
        level=1,
    ), unsafe_allow_html=True)
    cols[1].button("New criterion", key="criterion_new", type="primary",
                   use_container_width=True, on_click=_to, args=("New criterion",))

    counts = {"All": len(PANEL.criteria)}
    for criterion in PANEL.criteria.values():
        counts[criterion.family] = counts.get(criterion.family, 0) + 1
    left, right = st.columns([1, 4.6], gap="large")
    family = left.radio(
        "Group", ["All"] + _family_names(), key="lib_family",
        format_func=lambda f: f"{f}  {counts.get(f, 0)}",
        label_visibility="collapsed",
    )
    query = right.text_input(
        "Search", key="lib_query", placeholder="Search: margin, debt, insider\u2026",
        label_visibility="collapsed",
    ).strip().lower()
    rows = []
    for cid in _criterion_options():
        criterion = PANEL.criteria[cid]
        if family != "All" and criterion.family != family:
            continue
        haystack = f"{criterion.label} {criterion.description} {criterion.formula}".lower()
        if query and not all(word in haystack for word in query.split()):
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
            "coverage": f"{have:,} of {applicable:,}" if applicable else fmt.MISSING,
        })
    with right:
        if rows:
            write(ui.library_table(rows))
        else:
            write(ui.empty("Try a shorter word, or another group.",
                           title="Nothing matches"))
    _own_criteria()


def _own_criteria() -> None:
    own = PANEL.own_ids()
    if not own:
        return
    write(ui.head("Yours", note="Added this session. They are in the list "
                                "when you build a screen."))
    for cid in own:
        criterion = PANEL.criteria[cid]
        have, applicable = PANEL.coverage(cid)
        cols = st.columns([5, 1], vertical_alignment="center")
        kind = "Uploaded column" if criterion.origin == "upload" else criterion.formula
        cols[0].markdown(
            f"<span class='as-row'><b>{ui.text(criterion.label)}</b></span><br>"
            f"<span class='as-sub'>{ui.text(kind)} \u00b7 "
            f"{have:,} of {applicable:,} companies</span>",
            unsafe_allow_html=True,
        )
        if cols[1].button("Remove", key=f"own_rm_{cid}", use_container_width=True):
            PANEL.remove(cid)
            st.session_state["picks"] = [
                p for p in st.session_state.get("picks", []) if p != cid
            ]
            st.session_state["ws_token"] = st.session_state.get("ws_token", 0) + 1
            st.rerun()


# ---------------------------------------------------------- new criterion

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
            f"A session drafts at most {MAX_PER_SESSION} formulas. You can "
            "still write one below.",
        )
        return
    concepts = load_concepts()
    derived = [n for n in sorted(LIBRARY.derived) if not n.startswith("m_")]
    examples = [
        (c.label, c.formula, c.unit)
        for c in list(LIBRARY.criteria)[::9][:14]
    ]
    try:
        with st.spinner("Drafting a formula\u2026"):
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
            "Drafting from a description needs ANTHROPIC_API_KEY. You can "
            "still write the formula below.",
        )
        return
    except anthropic.AuthenticationError:
        st.session_state["idea_note"] = (
            "error", "Not drafted",
            "The model refused the ANTHROPIC_API_KEY this app is running "
            "with. You can still write the formula below.",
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
        f"{drafted.explanation.strip()[:400]} Check it below, then press "
        "Add criterion.",
    )


def view_new_criterion() -> None:
    st.button("\u2190 Criteria", key="criterion_back", type="tertiary",
              on_click=_to, args=("Criteria",))
    write(ui.head(
        "New criterion",
        note="Add a measure the library does not have. It can be weighted "
             "like any other.",
        level=1,
    ))
    formula_tab, upload_tab = st.tabs(["Write a formula", "Upload a column"])
    with formula_tab:
        left, right = st.columns([1.2, 1], gap="large")
        with left:
            _formula_forms()
        with right:
            _formula_reference()
    with upload_tab:
        _upload_column()
    _own_criteria()


def _formula_forms() -> None:
    with st.form("describe_form", border=False):
        idea = st.text_area(
            "Describe it, and a formula is drafted for you", height=80,
            key="idea_text",
            placeholder="How much of its profit a company turns into cash, "
                        "after what it spends buying back shares",
        )
        asked = st.form_submit_button("Draft a formula")
    if asked:
        _draft_from_words(idea)
    idea_note = st.session_state.pop("idea_note", None)
    if idea_note:
        write(ui.status(*idea_note))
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
            write(ui.status("error", "Not added", "Give the criterion a name."))
        else:
            try:
                _add_formula({
                    "id": cid, "label": label.strip()[:80],
                    "formula": formula, "unit": unit, "better": better,
                    "description": "Your formula.",
                })
            except FormulaError as problem:
                write(ui.status("error", "Not added", str(problem)))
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
        write(ui.status(
            "success", "Added",
            f"{criterion.label} has a value for {have:,} of {applicable:,} "
            "companies. It is in the list when you build a screen.",
        ))
        if values:
            write(ui.note("Highest and lowest, to check it measures what you meant:"))
            shown = values[:5] + (values[-5:] if len(values) > 10 else [])
            write(ui.preview_table(PANEL, criterion, shown))


def _formula_reference() -> None:
    write(ui.note(
        "A formula is arithmetic over line items. A bare name means now: "
        "the last twelve months for a flow, the latest balance sheet for a "
        "balance. A missing input makes the result missing, never zero."
    ))
    with st.expander("Functions", expanded=True):
        write(ui.reference(list(FUNCTION_HELP)))
    concepts = load_concepts()
    with st.expander("Line items you can use"):
        filed = ", ".join(f"<code>{name}</code>" for name in sorted(concepts))
        built = ", ".join(
            f"<code>{name}</code>" for name in sorted(LIBRARY.derived)
            if not name.startswith("m_")
        )
        write(ui.note(f"<b>As filed.</b> {filed}"))
        write(ui.note(f"<b>Built from those.</b> {built}"))
        write(ui.note(
            "Any criterion in the library can be used by its id too, and so "
            "can one of your own once it is added."
        ))


def _upload_column() -> None:
    write(ui.note(
        "A CSV whose first column is the ticker and whose other columns are "
        "numbers: your own scores, estimates, anything the filings do not "
        "hold. Each column becomes a criterion."
    ))
    uploaded = st.file_uploader("CSV file", type=["csv"], key="data_file",
                                label_visibility="collapsed")
    if uploaded is None:
        st.session_state.pop("data_file_seen", None)
    else:
        token = f"{uploaded.file_id}:{uploaded.name}:{uploaded.size}"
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
                        "company this screen covers.",
                    )
            st.rerun()
    note = st.session_state.get("upload_note")
    if note:
        write(ui.status(*note))


# ------------------------------------------------------------------- data

def view_data() -> None:
    companies = PANEL.companies
    loaded = PANEL.loaded
    write(ui.head(
        "Data",
        note=f"{len(companies):,} large US companies, read from their own "
             f"SEC filings to {DATA_DAY}.",
        level=1,
    ))

    def when(key: str, flag: str) -> str:
        if not loaded.get(flag):
            return "Not loaded"
        return fmt.day(str(META.get(key) or "")[:10]) or "Loaded"

    write(ui.data_table([
        ("Financial statements", "SEC filings",
         fmt.day(str(META.get("facts_built") or "")[:10]) or fmt.MISSING),
        ("Prices and market value", "Finnhub, daily close", when("quotes_built", "quotes")),
        ("Returns, volatility, beta", "Massive, two years of daily prices",
         when("prices_built", "prices")),
        ("Short interest", "FINRA, twice a month",
         when("short_interest_built", "short_interest")),
        ("Insider buying and selling", "SEC Form 4, last twelve months",
         "Loaded" if loaded.get("insiders") else "Not loaded"),
    ], headers=("What", "Source", "Last updated")))
    write(ui.note(
        "Flows are the last twelve months and balances are the latest "
        "filed. A figure that is not filed is blank, never estimated."
    ))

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
    with st.expander("What is not covered"):
        thin = sum(
            1 for c in companies
            if len(PANEL.views[c.ticker].fundamentals.fiscal_year_ends) < 5
        )
        write(ui.note(
            "Sectors are grouped from each company's SEC industry code, not "
            f"GICS. {thin} companies have fewer than five fiscal years on "
            "file, so their multi-year criteria are blank. Gross margin is "
            "not shown for utilities and oil producers. Banks and REITs are "
            "ranked only on the criteria that describe every company. Some "
            "lines, such as interest paid, are filed once a year. A ratio "
            "that uses one is read from the last fiscal year, top and "
            "bottom, and the company page marks it."
        ))


# An edit made in the workspace a moment before the reader went
# somewhere else arrives with the click that took them there.
if VIEW != "Screen" and _take_from_workspace(st.session_state.get("workspace")):
    st.rerun()

flash = st.session_state.pop("flash", None)

if VIEW == "Screen":
    if flash:
        st.session_state["ws_flash"] = ("error" if flash[0] == "error" else "ok", flash[2])
    view_screen()
else:
    with st.container(key="page"):
        if flash:
            write(ui.status(*flash))
        if VIEW == "Company":
            view_company()
        elif VIEW == "Portfolio":
            view_portfolio()
        elif VIEW == "Criteria":
            view_criteria()
        elif VIEW == "New criterion":
            view_new_criterion()
        elif VIEW == "Data":
            view_data()
        else:
            view_screens()

write(ui.closing(
    "Asset Screener. A screening tool, not investment advice.",
    f"Filings to {DATA_DAY}",
))
