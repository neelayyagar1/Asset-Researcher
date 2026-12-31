"""Asset Screener.

A view layer only. Everything it shows is computed by `asset_screener`,
which is importable and tested without Streamlit; this file arranges
widgets and calls it.

Run with:  streamlit run screener_app.py
"""

from __future__ import annotations

import concurrent.futures
import json
import math
import os
import re
import threading
from datetime import date, timedelta
from pathlib import Path
from urllib.parse import parse_qs

import streamlit as st

from asset_screener import audit
from asset_screener import bundle
from asset_screener import gate as gate_module
from asset_screener import history
from asset_screener import notes as notes_module
from asset_screener import saved
from asset_screener.concepts import load_concepts
from asset_screener.describe import MAX_PER_SESSION, DescribeError, draft, system_prompt
from asset_screener.engine import SessionPanel, build_panel, why_blank
from asset_screener.formula import FUNCTION_HELP, FormulaError, names_in, parse
from asset_screener.library import (
    FAMILIES, SCALARS, load_library, make_criterion, sources_of,
)
from asset_screener.flags import BENEISH_LINE, KINDS, Flagger
from asset_screener.portfolio import parse_holdings, read_portfolio
from asset_screener.scoring import (
    DEFAULT_MIN_COVERAGE, Filter, Pick, Recipe, RecipeError, score, standing,
)
from asset_screener.store import Store
from asset_screener.uploads import MAX_BYTES as MAX_UPLOAD_BYTES
from asset_screener.uploads import read_columns, slug
from asset_screener.ui import address, charts, fmt
from asset_screener.ui import components as ui
from asset_screener.ui import rows as row_table
from asset_screener.ui import theme, workspace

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
    "standard": "Standard", "financial": "Broker, lender or fund manager",
    "bank": "Bank", "insurer": "Insurer",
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
    "insiders_built", "reference_built", "audit_built", "dividends_built",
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
                "short_interest_built", "insiders_built", "reference_built",
                "dividends_built",
                "market_cap_check", "audit_built",
            )
        }
        meta["facts"] = f"{store.fact_count():,}"
        meta["audit"] = audit.compare(panel.values, store.reference_metrics())
        then = _year_ago(store, panel, path, version)
        charts = history.weekly_closes(store, panel.tickers())
    finally:
        store.close()
    return panel, meta, then, charts


# The quarter-by-quarter test rebuilds the panel four more times, which
# is minutes on a cold start. It is worked out behind the page instead:
# the app opens as quickly as it did, and that one table appears when it
# is ready. One job per version of the data, shared by every visitor.
@st.cache_resource(show_spinner=False)
def _jobs() -> dict:
    """Held by the server, not by a run of this script: the script is
    run again on every click, and a job kept in its own globals would be
    started again each time."""
    return {"lock": threading.Lock(), "held": {}}


def _quarters(path: str, version: str, panel) -> list[dict] | None:
    """The four quarterly slices, or None while they are being built."""
    jobs = _jobs()
    with jobs["lock"]:
        job = jobs["held"].get(version)
        if job is None:
            def build() -> list[dict]:
                store = Store(path)
                try:
                    return _kept(path, version, "quarters",
                                 lambda: history.quarters(store, load_library(), panel))
                finally:
                    store.close()

            job = concurrent.futures.ThreadPoolExecutor(max_workers=1).submit(build)
            jobs["held"].clear()
            jobs["held"][version] = job
    if not job.done() or job.exception() is not None:
        return None
    return job.result()


def _stamp(version: str) -> str:
    """One name for everything a rebuilt panel depends on: the data's
    build stamps and the files that turn filings into figures."""
    import hashlib

    stamp = hashlib.sha256(version.encode("utf-8"))
    package = ROOT / "asset_screener"
    for source in sorted([*package.glob("*.py"), *(package / "config").glob("*.yaml")]):
        stamp.update(source.read_bytes())
    return stamp.hexdigest()[:20]


def _kept(path: str, version: str, name: str, build):
    """Something slow to work out, kept on disk under `_stamp`."""
    kept = Path(path).parent / "cache" / f"{name}-{_stamp(version)}.json"
    if kept.exists():
        try:
            return json.loads(kept.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pass
    made = build()
    try:
        kept.parent.mkdir(parents=True, exist_ok=True)
        for old in kept.parent.glob(f"{name}-*.json"):
            old.unlink()
        kept.write_text(json.dumps(made), encoding="utf-8")
    except OSError:
        pass   # a disk that cannot be written to costs the next start, nothing else
    return made


def _year_ago(store: Store, panel, path: str, version: str) -> dict | None:
    """The screen as it stood a year ago (asset_screener/history.py).

    It costs as long again as the panel to work out, so it is kept on
    disk beside the store."""
    return _kept(path, version, "year-ago", lambda: history.year_ago(store, load_library(), panel))


@st.cache_resource(show_spinner=False)
def _research_notes(tickers: tuple[str, ...]) -> dict[str, dict]:
    return notes_module.research_notes(set(tickers), st)


@st.cache_data(show_spinner=False)
def _presets() -> list[dict]:
    import yaml

    return yaml.safe_load(PRESETS_PATH.read_text(encoding="utf-8"))["presets"]


# A deployment has no store of its own: it opens the one shipped sealed
# beside the code (asset_screener/bundle.py). Once per start of the host.
if bundle.stale(DB_PATH):
    with st.spinner("Unpacking the data\u2026"):
        bundle.restore(DB_PATH, notes_module._key(st))
if not DB_PATH.exists():
    write(ui.status(
        "warning", "No data",
        "The screen has no data store yet. Build one with "
        "`python scripts/build-screener-data.py facts` and then `quotes`.",
    ))
    st.stop()

# The first visitor after a restart waits while every filing is read.
# They are told so, in the middle of the page, and it clears when done.
#
# Only then. The notice used to be drawn and cleared on every run of the
# script, which is every click: a block with a third of the window above
# it appeared at the top of the page and went again, and the whole page
# jumped under it. That was the flicker between tabs.
_VERSION = _data_version(str(DB_PATH))
_read = _jobs().setdefault("read", set())
_waiting = None
if _VERSION not in _read:
    _waiting = st.empty()
    _waiting.markdown(ui.loading(), unsafe_allow_html=True)
BASE, META, THEN, CHARTS = _load(str(DB_PATH), _VERSION)
PERIODS = _quarters(str(DB_PATH), _VERSION, BASE)
NOTES = _research_notes(tuple(BASE.tickers()))
if _waiting is not None:
    _waiting.empty()
    _read.add(_VERSION)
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
    "min_coverage", "side", "missing", "columns", "holdings", "holding_sizes", "stock", "profile_order",
    "compare", "compare_for", "came_from", "portfolio_ref",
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
    st.session_state["side"] = recipe.side
    st.session_state["missing"] = recipe.missing
    st.session_state["columns"] = list(recipe.columns)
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
        side=st.session_state.get("side") or "long",
        missing=st.session_state.get("missing") or "skip",
        columns=list(st.session_state.get("columns") or []),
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


_SITE_PARAMS = ("app", "k")


def _preset_slugs() -> dict[str, int]:
    """slug -> position, for the example screens: the ones a link can name."""
    return {saved.slug_for(p["name"]): i for i, p in enumerate(_presets())}


def _open_slug() -> str:
    """The example the open screen was started from, if it was one."""
    name = st.session_state.get("recipe_name") or ""
    if not st.session_state.get("picks"):
        return ""
    slug_name = saved.slug_for(name)
    return slug_name if slug_name in _preset_slugs() else ""


def _address(view: str, ticker: str | None) -> dict[str, str]:
    """The page as it reads in the address bar. The first page is the bare
    address, so arriving does not add a step to the browser's history."""
    if view == VIEWS[0]:
        return {}
    if view == "Company" and ticker:
        return {"view": view, "company": ticker}
    if view == "Screen" and _open_slug():
        # An example screen has an address of its own, so it can be sent
        # to someone. A screen the reader has built lives in their
        # session; its file is how that one is sent.
        return {"view": view, "screen": _open_slug()}
    return {"view": view}


def _read_address(view: str | None, ticker: str | None, screen: str | None = None) -> dict[str, str]:
    """An address from outside, made safe to follow."""
    view = view if view in VIEWS else VIEWS[0]
    if view == "Screen" and screen in _preset_slugs():
        return {"view": view, "screen": screen}
    if view != "Company" or ticker not in PANEL.tickers():
        ticker = None  # the company page picks one of its own
    if view == VIEWS[0]:
        return {}
    if view == "Company" and ticker:
        return {"view": view, "company": ticker}
    return {"view": view}


def _follow_address() -> None:
    """Keep the view and the address bar saying the same thing.

    Streamlit keeps the whole app at one address, so the browser's Back
    left the app altogether. Each view now has its own address: moving in
    the app adds a step to the browser's history, and Back or Forward
    changes the address, which the listener (ui/address.py) reports and
    this follows.

    `address` is what the browser's bar shows as far as the app knows:
    what it last wrote there, or what the listener last reported.
    """
    shown = st.session_state.get("address")
    moved = st.session_state.get("address_listener")
    arrived = None
    if isinstance(moved, dict) and moved.get("at") != st.session_state.get("address_at"):
        # Back or Forward. The address wins.
        st.session_state["address_at"] = moved.get("at")
        asked = parse_qs(str(moved.get("search") or "").lstrip("?"))
        arrived = _read_address((asked.get("view") or [None])[0],
                                (asked.get("company") or [None])[0],
                                (asked.get("screen") or [None])[0])
    elif shown is None:
        # A first visit, perhaps by a link.
        arrived = _read_address(st.query_params.get("view"),
                                st.query_params.get("company"),
                                st.query_params.get("screen"))
        if arrived.get("view") in ("Screen", "New criterion") and not arrived.get("screen"):
            arrived = {}  # there is no screen open yet to show
        if not arrived:
            arrived, shown = None, {}  # the bare address says nothing
    if arrived is not None:
        shown = arrived
        wanted = arrived.get("screen")
        if wanted and wanted != _open_slug():
            # The address names an example that is not the one open:
            # a link followed, or Back to a screen opened before this one.
            _load_recipe(Recipe.from_dict(_presets()[_preset_slugs()[wanted]]))
        st.session_state["view"] = arrived.get("view", VIEWS[0])
        if arrived.get("company"):
            st.session_state["stock"] = arrived["company"]
    want = _address(st.session_state["view"], st.session_state.get("stock"))
    if want != shown:
        # The site's own parameters ride along: which of its two products
        # this is, and the token that reopens the gate after a reload.
        # Writing the page's address alone dropped both, and the next
        # reload landed on the passphrase screen.
        kept = {k: st.query_params[k] for k in _SITE_PARAMS if k in st.query_params}
        st.query_params.from_dict({**kept, **want})
    st.session_state["address"] = want


_follow_address()
VIEW = st.session_state["view"]
st.session_state["nav"] = NAV_OF.get(VIEW)
# Where the reader was before they opened a company, so its page can
# send them back there and not to wherever is first in the bar.
if VIEW != "Company":
    st.session_state["came_from"] = VIEW
with st.container(key="topbar"):
    bar = st.columns([1.3, 3.4, 2.6, 1.5, 0.6], vertical_alignment="center")
    # Run as one of the site's two products, the name leads back to the
    # door between them, carrying the token so the gate stays open.
    _home = ""
    if st.query_params.get("app"):
        _home = "?k=" + st.query_params["k"] if st.query_params.get("k") else "?"
    bar[0].markdown(ui.brand(_home), unsafe_allow_html=True)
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
with st.container(key="address"):
    address.listen()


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


SCREEN_FILE_SAMPLE = """{
  "name": "My screen",
  "picks": [
    {"criterion": "roic_5y", "weight": 60},
    {"criterion": "fcf_yield", "weight": 40}
  ]
}"""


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
             "choose, then see whether it would have worked: every screen is run "
             "again on last year\u2019s filings and set against what prices did since.",
        level=1,
    ), unsafe_allow_html=True)
    cols[-1].button("New screen", key="screen_new", type="primary",
                   use_container_width=True, on_click=_new_screen)

    write(ui.head("Start from an example",
                  note="Well-known approaches, written out as criteria and "
                       "weights. Open one and change it."))
    presets = _presets()
    # One row that wraps: as many across as the window has room for.
    with st.container(key="presets"):
        for column, (index, preset) in zip(st.columns(len(presets)), enumerate(presets)):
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
        write(ui.note(
            "A screen file is a small text file ending in "
            "<code>.screen.json</code>. The quickest way to get one is to "
            "open a screen and choose <b>Download this screen as a file</b> "
            "from the menu beside its name. To write one by hand, name the "
            "criteria and say how much each counts:"
        ))
        write(ui.sample(SCREEN_FILE_SAMPLE))
        write(ui.note(
            "Weights are relative, so 60 and 40 is the same as 3 and 2. Each "
            "criterion goes by the short name printed under it on the "
            "Criteria page. Optional lines: <code>within_sector</code> (true "
            "to compare each company with its own sector), "
            "<code>sectors</code>, <code>filters</code>, <code>combine</code> "
            "(average, geometric or weakest) and <code>method</code> "
            "(percentile or zscore)."
        ))
        st.download_button(
            "Download an example file",
            json.dumps(Recipe.from_dict(presets[0]).to_dict(), indent=2),
            file_name=f"{saved.slug_for(presets[0]['name'])}.screen.json",
            mime="application/json", key="screen_example",
        )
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


@st.cache_data(show_spinner=False)
def _settlement(version: str) -> str:
    store = Store(str(DB_PATH))
    try:
        return store.latest_settlement() or ""
    finally:
        store.close()


def _last_settlement() -> str:
    return _settlement(_data_version(str(DB_PATH)))


def _panel_payload() -> tuple[str, dict]:
    """The panel as the workspace reads it, built once per change to it."""
    # The quarterly slices arrive later than the rest; when they do the
    # version changes, and the workspace is handed the panel once more.
    version = f"{id(BASE)}:{PANEL.revision}:{'q' if PERIODS else '-'}"
    held = st.session_state.get("_ws_payload")
    if not held or held[0] != version:
        held = (version, workspace.payload(
            PANEL, then=THEN, notes=NOTES, researcher=RESEARCHER_URL,
            periods=PERIODS, charts=CHARTS,
            dates={"short": fmt.day(_last_settlement()),
                   "prices": fmt.day(str(META.get("prices_built") or "")[:10])}))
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
        # A figure most companies share is not a standing. No auditor
        # changes "beat 51%" of companies, every one of which also had
        # none, and a family's score was the average of such ties.
        mine = values.get(ticker)
        have = [v for v in values.values() if v is not None]
        tied = mine is not None and bool(have) and \
            sum(1 for v in have if v == mine) / len(have) >= TIE_SHARE
        said = fmt.value(mine, criterion.unit)
        if tied:
            said += " \u00b7 as most"
        rows.append({
            "id": cid,
            "label": criterion.label,
            "family": criterion.family,
            "value": said,
            "tied": tied,
            "yearly": ticker in PANEL.from_year.get(cid, set()),
            "universe": None if skipped or tied else standing(values, ticker, higher),
            "sector": None if skipped or tied else standing(values, ticker, higher, peers),
            "neutral": criterion.better == "neutral",
            "better": criterion.better,
            "not_applicable": skipped,
            # A blank says why it is blank (asset_screener/why.py).
            "why": "" if mine is not None or skipped else (
                PANEL.reasons.get(cid, {}).get(ticker) or why_blank(PANEL, cid, ticker)
            ),
        })
    return rows


MAX_COMPARED = 6
# The share of companies with the same figure past which it is a tie.
TIE_SHARE = 0.25
# The same fact stated twice. The second of each pair is left out of a
# company's strongest and weakest, which once read "EBIT / EV, EV / EBIT,
# EV / EBITDA" as three strengths.
_SAME_FACT = {
    "ev_ebit": "ebit_yield", "pe": "earnings_yield", "ev_fcf": "fcf_yield",
    "ev_ebitda": "ebit_yield", "debt_to_assets": "debt_to_equity",
    "equity_to_assets": "debt_to_equity",
}
_PROFILE_KEY = (
    "Each percentage is the share of companies this one beats on that line. "
    "The arrow says which way is better, so a low P/E beats a high one: 27% "
    "means it beats 27% of companies and trails the rest. Green is the top "
    "third, red is the bottom third, and the middle third is left plain. "
    "The last column asks the same of its own sector only, as a bar out "
    "from the sector's middle: right is ahead, left is behind."
)


def _compare_rows(tickers: list[str], family: str) -> list[dict]:
    """One row per criterion in a family, one cell per company."""
    rows = []
    for cid in _criterion_options():
        criterion = PANEL.criteria[cid]
        if criterion.family != family:
            continue
        values = PANEL.values[cid]
        skipped = PANEL.not_applicable.get(cid, set())
        higher = criterion.better != "lower"
        cells = [
            {
                "value": fmt.value(values.get(t), criterion.unit),
                "standing": None if t in skipped else standing(values, t, higher),
                "not_applicable": t in skipped,
            }
            for t in tickers
        ]
        if all(c["not_applicable"] or c["standing"] is None for c in cells):
            continue
        rows.append({"label": criterion.label, "cells": cells,
                     "neutral": criterion.better == "neutral"})
    return rows


def _nearest_peers(ticker: str) -> None:
    """The companies nearest in business, then in size.

    Same industry code first, then the same three digits of it, then
    two, then the sector - and within each, the closest in market value.
    Size alone gave JPMorgan the peers Visa, Mastercard and Berkshire:
    all "Financials", none of them a bank.
    """
    caps = PANEL.values.get("market_cap", {})
    mine = caps.get(ticker)
    me = PANEL.company(ticker)

    def distance(other) -> tuple[int, float]:
        a, b = me.sic or "", other.sic or ""
        if a and a == b:
            near = 0
        elif len(a) >= 3 and a[:3] == b[:3]:
            near = 1
        elif len(a) >= 2 and a[:2] == b[:2]:
            near = 2
        elif other.statement_model == me.statement_model and other.sector == me.sector:
            near = 3
        else:
            near = 4
        size = abs(math.log(caps[other.ticker] / mine)) if mine else 0.0
        return near, size

    others = [
        c for c in PANEL.companies
        if c.sector == me.sector and c.ticker != ticker and caps.get(c.ticker)
    ]
    others.sort(key=distance)
    st.session_state["compare"] = [c.ticker for c in others[:MAX_COMPARED]]
    st.session_state["compare_for"] = ticker


@st.cache_data(show_spinner=False)
def _filing_index(cik: int, version: str) -> list[dict]:
    """A company's filing index, read on demand: the panel does not keep it."""
    store = Store(str(DB_PATH))
    try:
        return [
            {"accn": f.accn, "form": f.form, "filed": f.filed, "period": f.period,
             "items": f.items}
            for f in store.filings(cik)
        ]
    finally:
        store.close()


def _filing_url(cik: int, accn: str) -> str:
    return f"https://www.sec.gov/Archives/edgar/data/{cik}/{accn.replace('-', '')}/"


_EVENTS = {
    "4.02": "Past accounts withdrawn", "4.01": "Auditor changed",
    "2.06": "Impairment", "2.02": "Results announced",
}


def _filing_lines(company) -> list[tuple[str, str, str]]:
    """(what, when, link) for the filings a reader goes to first: the
    last annual and quarterly reports, and anything that is an event."""
    filings = _filing_index(company.cik, _data_version(str(DB_PATH)))
    out = []
    for form, name in (("10-K", "Annual report"), ("10-Q", "Quarterly report")):
        last = next((f for f in reversed(filings) if f["form"] == form), None)
        if last:
            out.append((f"{name} ({form})", fmt.day(last["filed"]),
                        _filing_url(company.cik, last["accn"])))
    since = (date.today() - timedelta(days=3 * 365)).isoformat()
    for f in reversed(filings):
        if f["filed"] < since:
            break
        if f["form"] in ("NT 10-K", "NT 10-Q"):
            out.append((f"Late-filing notice ({f['form']})", fmt.day(f["filed"]),
                        _filing_url(company.cik, f["accn"])))
        elif f["form"] == "8-K":
            for item in (i.strip() for i in f["items"].split(",")):
                if item in ("4.02", "4.01", "2.06"):
                    out.append((f"{_EVENTS[item]} (8-K item {item})", fmt.day(f["filed"]),
                                _filing_url(company.cik, f["accn"])))
    return out[:12]


def _take_apart(ticker: str, recipe: Recipe) -> None:
    """One figure, opened up: its formula, what went into it, and the
    same arithmetic on each of the last ten fiscal years."""
    options = _criterion_options()
    preferred = [p.criterion for p in recipe.picks if p.criterion in PANEL.criteria]
    default = preferred[0] if preferred else ("roic" if "roic" in PANEL.criteria else options[0])
    if st.session_state.get("apart") not in options:
        st.session_state["apart"] = default
    cid = st.selectbox("Figure", options, key="apart", format_func=_option_label)
    criterion = PANEL.criteria[cid]
    scope = PANEL.scope_for(ticker)
    view = PANEL.views[ticker]
    value = PANEL.values[cid].get(ticker)
    yearly = ticker in PANEL.from_year.get(cid, set())
    period = (
        f"the fiscal year to {fmt.day(view.fundamentals.latest_fiscal_year)}" if yearly
        else f"the twelve months to {fmt.day(view.fundamentals.latest_period)}"
    )
    write(ui.stats([
        (criterion.label, fmt.value(value, criterion.unit),
         "Does not describe this kind of company" if ticker in PANEL.not_applicable.get(cid, set())
         else f"Flows are {period}; balances are the latest filed"),
        ("Formula", criterion.formula if criterion.origin != "upload" else "Your uploaded column", ""),
        ("From", ", ".join(sources_of(criterion, LIBRARY.derived)) or "SEC filings", ""),
    ]))
    if criterion.tree is None:
        return
    concepts = load_concepts()
    inputs = []
    # One level down where the formula is a single built-up item: "roic"
    # is its own formula, and what a reader wants is the profit and the
    # capital it is made of.
    names = set(names_in(criterion.tree))
    for name in list(names):
        inner = LIBRARY.derived.get(name)
        if inner is not None and len(names) <= 2:
            below = set(names_in(inner)) - {name}
            if below:
                names.discard(name)
                names |= below
    for name in sorted(names):
        try:
            now, before = scope.value(name, "now", 0), scope.value(name, "now", 1)
        except FormulaError:
            continue
        if name in concepts and name not in LIBRARY.derived:
            label, unit = concepts[name].label, "usd" if concepts[name].unit == "USD" else "ratio"
        else:
            label = _BUILT_UP.get(name) or name.replace("_", " ").capitalize()
            unit = "usd" if now is not None and abs(now) >= 1e5 else "ratio"
        inputs.append((label, [_plain(now, unit), _plain(before, unit)]))
    if inputs:
        write(ui.family("What went into it"))
        write(ui.history_table(["Now", "A year earlier"], inputs, corner="Input"))
    ends = view.fundamentals.fiscal_year_ends[-10:]
    series = []
    for back in range(len(ends) - 1, -1, -1):
        try:
            series.append((_fiscal_label(ends[len(ends) - 1 - back]), scope.at_year(criterion.tree, back)))
        except FormulaError:
            series.append((_fiscal_label(ends[len(ends) - 1 - back]), None))
    if any(v is not None for _, v in series):
        write(ui.family("The same figure, each fiscal year"))
        write(ui.history_table(
            [label for label, _ in series],
            [(criterion.label, [fmt.value(v, criterion.unit) for _, v in series])],
        ))
        write(ui.note(
            "Each year is the formula run on that year\u2019s filed figures. A criterion "
            "built on today\u2019s price has no history here: prices are held for two years."
        ))


# A filed line that is only meaningful where a criterion built on it is.
# A bank's "operating profit" is its profit before the interest it pays
# depositors, and its operating cash flow is the movement of its loan
# book: both are filed, and neither says what it says of a manufacturer.
_NEEDS = {
    "ebit": "operating_margin", "operating_margin": "operating_margin",
    "gross_profit": "gross_margin", "gross_margin": "gross_margin",
    "fcf": "fcf_margin", "fcf_margin": "fcf_margin", "capex": "fcf_margin",
    "operating_cash_flow": "fcf_margin", "roic": "roic", "dso": "dso", "dio": "dio",
    "net_debt": "net_debt_to_ebitda", "total_debt": "net_debt_to_ebitda",
    "cash_and_investments": "net_debt_to_ebitda", "acquisitions_paid": "fcf_margin",
}


def _describes(ticker: str, name: str) -> bool:
    cid = _NEEDS.get(name)
    if cid is None or cid not in PANEL.criteria:
        return True
    company = PANEL.company(ticker)
    return PANEL.criteria[cid].applies_to(company.statement_model, company.sector)


_BUILT_UP = {
    "nopat": "Operating profit after tax", "avg_invested_capital": "Invested capital, average",
    "invested_capital": "Invested capital", "ebit": "Operating profit", "ebitda": "EBITDA",
    "ev": "Enterprise value", "fcf": "Free cash flow", "net_debt": "Net debt",
    "market_cap": "Market value", "total_debt": "Total debt", "avg_equity": "Equity, average",
    "cash_and_investments": "Cash and short-term investments", "tax_rate": "Tax rate",
    "ffo": "Funds from operations", "tangible_equity": "Tangible equity",
    "bank_revenue": "Net interest and fee income", "sound_equity": "Shareholders\u2019 equity",
}


def _plain(x: float | None, unit: str) -> str:
    if x is None:
        return fmt.MISSING
    if unit == "usd":
        return fmt.value(x, "usd")
    return f"{x:,.2f}" if abs(x) >= 10 else f"{x:,.4g}"


_STATEMENTS = (
    ("Income", (
        ("Revenue", "revenue", "usd"), ("Gross profit", "gross_profit", "usd"),
        ("Operating profit", "ebit", "usd"), ("Net income", "net_income", "usd"),
        ("Diluted EPS", "eps_diluted", "ratio"),
    )),
    ("Cash", (
        ("Operating cash flow", "operating_cash_flow", "usd"), ("Capital expenditure", "capex", "usd"),
        ("Free cash flow", "fcf", "usd"), ("Acquisitions", "acquisitions_paid", "usd"),
        ("Buybacks", "buybacks", "usd"), ("Dividends", "dividends_paid", "usd"),
    )),
    ("Balance sheet", (
        ("Cash and investments", "cash_and_investments", "usd"), ("Total debt", "total_debt", "usd"),
        ("Shareholders\u2019 equity", "total_equity", "usd"), ("Total assets", "total_assets", "usd"),
        ("Diluted shares", "shares_diluted", "count"),
    )),
    ("Ratios", (
        ("Revenue growth", "growth(revenue)", "pct"), ("Gross margin", "gross_margin", "pct"),
        ("Operating margin", "operating_margin", "pct"), ("Free cash flow margin", "fcf_margin", "pct"),
        ("Return on invested capital", "roic", "pct"), ("Return on equity", "roe", "pct"),
        ("Days sales outstanding", "dso", "days"),
    )),
)


def _statements(ticker: str, fundamentals) -> None:
    """Ten fiscal years of the lines a reader checks first, side by side."""
    scope = PANEL.scope_for(ticker)
    ends = fundamentals.fiscal_year_ends[-10:]
    if not ends:
        write(ui.note("No fiscal years are on file for this company."))
        return
    labels = [_fiscal_label(e) for e in ends]

    def cell(value: float | None, unit: str) -> str:
        if value is None:
            return fmt.MISSING
        if unit == "usd":
            return f"{value / 1e6:,.0f}".replace("-", "\u2212")
        if unit == "count":
            return f"{value / 1e6:,.1f}"
        if unit == "ratio":
            return f"{value:,.2f}".replace("-", "\u2212")
        return fmt.value(value, unit)

    for title, lines in _STATEMENTS:
        rows = []
        for label, name, unit in lines:
            if not _describes(ticker, name):
                continue
            values = []
            for back in range(len(ends) - 1, -1, -1):
                try:
                    if "(" in name:
                        values.append(scope.at_year(parse(name), back))
                    else:
                        values.append(scope.value(name, "fy", back))
                except FormulaError:
                    values.append(None)
            if any(v is not None for v in values):
                rows.append((label, [cell(v, unit) for v in values]))
        if rows:
            write(ui.family(title))
            write(ui.history_table(labels, rows))
    write(ui.note(
        "Dollar lines in $ millions, shares in millions, as most recently filed for each "
        "year. A line the company does not tag is left out, not shown as zero."
    ))


def _since_last_year(ticker: str) -> list[tuple[str, list[str]]]:
    """What has changed in a year: each line now, a year earlier, and the move."""
    scope = PANEL.scope_for(ticker)
    lines = (
        ("Revenue, trailing", "revenue", "usd"), ("Gross margin", "gross_margin", "pct"),
        ("Operating margin", "operating_margin", "pct"), ("Free cash flow margin", "fcf_margin", "pct"),
        ("Return on invested capital", "roic", "pct"), ("Days sales outstanding", "dso", "days"),
        ("Days of inventory", "dio", "days"), ("Net debt", "net_debt", "usd"),
        ("Diluted shares", "shares_diluted", "count"),
    )
    rows = []
    for label, name, unit in lines:
        if not _describes(ticker, name):
            continue
        try:
            now, before = scope.value(name, "now", 0), scope.value(name, "now", 1)
        except FormulaError:
            continue
        if now is None or before is None:
            continue
        if unit == "pct":
            move = f"{(now - before) * 100:+.1f} pts"
        elif unit == "days":
            move = f"{now - before:+.0f} days" if round(now - before) else "no change"
        elif name == "net_debt":
            # A percentage of a figure that can be negative says nothing.
            move = ("+" if now > before else "") + fmt.value(now - before, "usd")
        elif before:
            move = f"{now / before - 1:+.1%}"
        else:
            move = fmt.MISSING
        shown = (lambda v: f"{v / 1e6:,.1f}M") if unit == "count" else (lambda v: fmt.value(v, unit))
        rows.append((label, [shown(now), shown(before), move.replace("-", "\u2212")]))
    return rows


def _capital_record(ticker: str) -> tuple[str, list[tuple[str, str]]] | None:
    """Five fiscal years of cash from operations, and where it went."""
    if not _describes(ticker, "operating_cash_flow"):
        return None
    scope = PANEL.scope_for(ticker)

    def total(name: str) -> float | None:
        held = []
        for back in range(5):
            try:
                held.append(scope.value(name, "fy", back))
            except FormulaError:
                return None
        return None if any(v is None for v in held[:3]) else sum(v or 0.0 for v in held)

    made = total("operating_cash_flow")
    if not made or made <= 0:
        return None
    uses = [
        ("Capital expenditure", total("capex")), ("Acquisitions", total("acquisitions_paid")),
        ("Buybacks", total("buybacks")), ("Dividends", total("dividends_paid")),
    ]
    lines = [
        (name, f"{fmt.value(value, 'usd')}, {value / made:.0%} of the cash")
        for name, value in uses if value
    ]
    biggest = max(((n, v) for n, v in uses if v), key=lambda kv: kv[1], default=None)
    try:
        shares_now = scope.value("shares_diluted", "fy", 0)
        shares_then = scope.value("shares_diluted", "fy", 5)
    except FormulaError:
        shares_now = shares_then = None
    bought = total("buybacks")
    price = PANEL.views[ticker].scalars.get("price")
    if bought and shares_now and shares_then and shares_then - shares_now > 0.01 * shares_then and price:
        paid = bought / (shares_then - shares_now)
        lines.append((
            "What the buybacks cost",
            f"About ${paid:,.0f} for each share by which the count fell, against "
            f"${price:,.0f} today. Shares issued to staff are in that figure: it is "
            "what shrinking the count cost, not the average price paid.",
        ))
    finding = (
        f"{fmt.value(made, 'usd')} of operating cash in five years; the largest use was "
        f"{biggest[0].lower()}." if biggest else f"{fmt.value(made, 'usd')} of operating cash in five years."
    )
    return finding, lines


def _own_range(ticker: str) -> list[tuple[str, str]]:
    """Each multiple today against where it has been over the past year,
    from the panels rebuilt at earlier dates."""
    out = []
    past = [THEN] if THEN else []
    past += list(PERIODS or [])
    for cid in ("ev_ebit", "pe", "fcf_yield", "price_to_ffo", "price_to_book"):
        if cid not in PANEL.criteria or ticker in PANEL.not_applicable.get(cid, set()):
            continue
        now = PANEL.values[cid].get(ticker)
        seen = [p["values"].get(cid, {}).get(ticker) for p in past]
        seen = [v for v in seen if v is not None]
        if now is None or len(seen) < 3:
            continue
        unit = PANEL.criteria[cid].unit
        low, high = min(seen + [now]), max(seen + [now])
        where = "at the top of" if now >= high else "at the bottom of" if now <= low else "inside"
        out.append((
            PANEL.criteria[cid].label,
            f"{fmt.value(now, unit)} now, {where} its range of {fmt.value(low, unit)} "
            f"to {fmt.value(high, unit)} over the past year.",
        ))
    return out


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

    back = st.session_state.get("came_from")
    if back not in ("Screen", "Portfolio", "Criteria", "Data"):
        back = "Screen" if _has_screen(recipe) else "Screens"
    if back == "Screen" and not _has_screen(recipe):
        back = "Screens"
    st.button(f"\u2190 Back to {recipe.name if back == 'Screen' else back}",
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

    def held(cid: str) -> float | None:
        return PANEL.values.get(cid, {}).get(ticker)

    def filed_now(name: str) -> float | None:
        try:
            return PANEL.scope_for(ticker).value(name, "now", 0)
        except FormulaError:
            return None

    price = view.scalars.get("price")
    year = held("return_12m")
    upcoming = held("next_report_days")
    write(ui.stats([
        ("Share price", f"${price:,.2f}" if price else fmt.MISSING,
         (f"{year:+.1%} in twelve months".replace("-", "\u2212") if year is not None else "")),
        ("Market value", fmt.value(market_cap, "usd"),
         f"Enterprise value {fmt.value(filed_now('ev'), 'usd')}"
         if filed_now("ev") and _describes(ticker, "net_debt") else ""),
        ("Revenue, trailing", fmt.value(filed_now("revenue"), "usd"),
         f"Operating profit {fmt.value(filed_now('ebit'), 'usd')}"
         if filed_now("ebit") is not None and _describes(ticker, "ebit") else ""),
        ("Diluted EPS, trailing",
         (f"${filed_now('eps_diluted'):,.2f}".replace("$-", "\u2212$") if filed_now("eps_diluted") is not None else fmt.MISSING),
         # Shown even where no trailing EPS could be built (Freeport files
         # no annual EPS tag): the multiple is market value over profit
         # and does not need the per-share figure.
         f"P/E {fmt.value(held('pe'), 'x')}" if held("pe") is not None else ""),
    ]))
    write(ui.stats([
        ("Industry", industry or company.sector,
         kind if company.statement_model != "standard"
         and kind.lower().rstrip("s") not in (industry or "").lower() else ""),
        ("Last fiscal year ended",
         fmt.day(fundamentals.latest_fiscal_year) or fmt.MISSING, ""),
        ("Latest filing covers",
         fmt.day(fundamentals.latest_period) or fmt.MISSING,
         "trailing figures are the twelve months to this date"),
        ("Next results, estimated",
         (fmt.day((date.today() + timedelta(days=int(upcoming))).isoformat()) if upcoming is not None else fmt.MISSING),
         "last year\u2019s date for the same quarter, moved on a year" if upcoming is not None else "no announcement in the filing index"),
    ]))
    closes = (CHARTS or {}).get(ticker)
    if closes:
        write(ui.figure(
            charts.price_line(closes, f"{ticker} share price"),
            f"Weekly closing price over the past year, with its high and low. "
            f"Prices to {fmt.day(str(META.get('prices_built') or '')[:10]) or 'the last build'}.",
            wide=True,
        ))
    unusual = []
    above, against = held("profit_above_operations"), held("operating_profit_vs_history")
    if above is not None and above > 1.3:
        unusual.append(
            f"net income is {above:.1f} times operating profit after tax, so part of it did "
            "not come from operations (a gain on a sale, a revaluation or a tax benefit)"
        )
    if against is not None and against > 2:
        unusual.append(
            f"trailing operating profit is {against:.1f} times its own three-year median"
        )
    elif against is None and _describes(ticker, "ebit") and (filed_now("ebit") or 0) > 0:
        # No ratio to a typical year that was a loss: Boeing's return on
        # capital read 36% on the first profitable twelve months in four
        # years, with nothing on the page to say so.
        years = []
        for back in range(3):
            try:
                years.append(PANEL.scope_for(ticker).value("ebit", "fy", back))
            except FormulaError:
                years.append(None)
        losses = sum(1 for y in years if y is not None and y <= 0)
        if losses >= 2:
            unusual.append(
                f"it made an operating profit over the last twelve months and a loss "
                f"in {losses} of the last three fiscal years"
            )
    if unusual:
        write(ui.status(
            "warning", "An unusual year",
            "Read its returns and multiples with care: " + "; and ".join(unusual) + ".",
        ))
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
    # A bank, an insurer, a property trust or a utility is judged against
    # its own kind by default. Against all 500, JPMorgan\u2019s balance sheet
    # was red because banks are geared, and Realty Income\u2019s best point
    # was a cash margin no ordinary company could have.
    own_kind = company.statement_model != "standard" or company.sector == "Utilities"
    bases = ["Everyone", "Its own sector"]
    if st.session_state.get("stands_for") != ticker:
        st.session_state["stands_for"] = ticker
        st.session_state["stands_basis"] = bases[1] if own_kind else bases[0]
    write(ui.rule())
    with st.container(key="stands_bar"):
        title, pick = st.columns([3, 1.4], vertical_alignment="bottom")
    with pick:
        basis = st.segmented_control(
            "Compared with", bases, key="stands_basis", label_visibility="collapsed",
        ) or bases[0]
    key = "sector" if basis == bases[1] else "universe"
    among = f"companies in {company.sector}" if key == "sector" else "all companies"
    placed_rows = [
        r for rows in by_family.values() for r in rows
        if r[key] is not None and not r["neutral"]
    ]
    averages = []
    for family, rows in by_family.items():
        counted = [r[key] for r in rows if r[key] is not None and not r["neutral"]]
        if rows:
            # Two criteria is the least an average can be made of.
            averages.append((family, sum(counted) / len(counted) if len(counted) >= 2 else None))
    title.markdown(ui.head(
        "Where it stands",
        note=f"The share of {among} it beats, averaged over each group of criteria. "
             "Green is the top third, red the bottom third. A group with fewer than "
             "two criteria that apply is left blank.", rule=False),
        unsafe_allow_html=True)
    write(ui.families(averages))

    placed_rows.sort(key=lambda r: -r[key])
    distinct = [r for r in placed_rows if r["id"] not in _SAME_FACT
                or not any(o["id"] == _SAME_FACT[r["id"]] for o in placed_rows)]
    strong = [(r["label"], r[key]) for r in distinct[:5] if r[key] >= charts.STRONG]
    weak = [(r["label"], r[key]) for r in reversed(distinct[-5:]) if r[key] <= charts.WEAK]
    if placed_rows:
        write(ui.standouts(strong, weak))

    _case_file(ticker, recipe, placed, result)

    every, filed, apart = st.tabs(["All criteria", "Financials", "Behind a figure"])
    with every:
        # Peers chosen for one company are not peers of the next.
        if st.session_state.get("compare_for") != ticker:
            st.session_state["compare_for"] = ticker
            st.session_state["compare"] = []
        st.session_state["compare"] = [
            t for t in st.session_state.get("compare", []) if t in tickers and t != ticker
        ][:MAX_COMPARED]
        with st.container(key="compare_bar"):
            bar = st.columns([3, 1.2, 1.6], vertical_alignment="bottom")
            peers = bar[0].multiselect(
                "Compare with", [t for t in tickers if t != ticker], key="compare",
                format_func=_company_label, max_selections=MAX_COMPARED,
                placeholder=f"Add up to {MAX_COMPARED} companies to set beside it",
            )
            bar[1].button("Nearest in its industry", key="compare_near",
                          use_container_width=True, on_click=_nearest_peers,
                          args=(ticker,))
            orders = ["By group", "Strongest first"]
            if st.session_state.get("profile_order") not in orders:
                st.session_state["profile_order"] = orders[0]
            with bar[2]:
                order = st.segmented_control(
                    "Order", orders, key="profile_order", label_visibility="collapsed",
                    disabled=bool(peers),
                ) or orders[0]
        if peers:
            columns = [(t, ui.display_name(PANEL.company(t).name)) for t in [ticker, *peers]]
            write(ui.note(
                "Each figure is washed green or red by where that company "
                "stands among all companies on the line."
            ))
            for family in FAMILIES:
                rows = _compare_rows([ticker, *peers], family)
                if rows:
                    write(ui.family(family))
                    write(ui.compare_table(columns, rows))
        elif order == "Strongest first":
            write(ui.note(_PROFILE_KEY))
            rest = [
                r for rows in by_family.values() for r in rows
                if r["universe"] is None or r["neutral"]
            ]
            write(ui.profile_table(placed_rows + rest))
        else:
            write(ui.note(_PROFILE_KEY))
            for family, rows in by_family.items():
                if not rows:
                    continue
                write(ui.family(family))
                write(ui.profile_table([{**r, "family": ""} for r in rows]))
    with filed:
        _statements(ticker, fundamentals)
        write(ui.head("One line, charted"))
        _filed_record(ticker, fundamentals)
    with apart:
        _take_apart(ticker, recipe)
    note = NOTES.get(ticker) if NOTES else None
    if note and note.get("slug"):
        st.link_button("Read the research note on this company in Asset Researcher",
                       f"{RESEARCHER_URL}/?view=report&s={note['slug']}")
    else:
        st.link_button("Write a research report on this company in Asset Researcher",
                       RESEARCHER_URL)


def _case_file(ticker: str, recipe: Recipe, placed, result) -> None:
    """What a reader wants before the first hour of work on a name: what
    stands against it, what the price asks of it, what has changed in a
    year, where the cash went, and where the filings are."""
    company = PANEL.company(ticker)
    blocks = []
    found, could = Flagger(PANEL).read(ticker)
    if could:
        positioned = [f for f in found if f.positioned]
        marks = [f for f in found if not f.positioned]
        if found:
            finding = (
                (f"{_count(len(positioned), 'reading')} from someone positioned against it"
                 if positioned else "")
                + (" and " if positioned and marks else "")
                + (f"{_count(len(marks), 'mark')} on the accounts or filings" if marks else "")
                + "."
            )
            finding = finding[:1].upper() + finding[1:]
        else:
            finding = f"Nothing flagged on the {_count(could, 'test')} that could be read."
        blocks.append(ui.block(
            "What stands against it?", finding,
            ui.reference([(KINDS[f.kind], f.said().capitalize() + ".") for f in found]) if found else "",
            "Heavy short interest, heavy insider selling, a weak twelve-month price, profit "
            "or receivables ahead of cash and sales, a high Beneish score, a late filing or "
            "withdrawn accounts. A flag is a reason to read further, not a verdict.",
        ))
    need = PANEL.values.get("implied_growth", {}).get(ticker)
    gap = PANEL.values.get("expectations_gap", {}).get(ticker)
    ranges = _own_range(ticker)
    if need is not None and gap is not None:
        did = need - gap
        blocks.append(ui.block(
            "What does the price expect?",
            f"The price needs free cash flow to grow {need:.1%} a year. It has grown {did:.1%}."
            .replace("-", "\u2212"),
            ui.reference(ranges) if ranges else "",
            "Needs: the growth a ten-year discounted cash flow requires at today\u2019s price, "
            "at 8.5% and 2.5% after. Has grown: the yearly rate between two three-year "
            "averages of free cash flow four years apart."
            + (" Ranges are from this screen\u2019s own figures at five earlier dates in the "
               "past year." if ranges else ""),
        ))
    elif ranges:
        blocks.append(ui.block(
            "Where is its multiple against its own year?",
            f"{ranges[0][0]} is {ranges[0][1]}", ui.reference(ranges[1:]),
            "From this screen\u2019s own figures at five earlier dates in the past year. "
            "Prices are held for two years, so a longer range cannot be drawn.",
        ))
    changed = _since_last_year(ticker)
    if changed:
        blocks.append(ui.block(
            "What has changed in a year?",
            "The trailing twelve months against the twelve before.",
            ui.history_table(["Now", "A year earlier", "Change"], changed, corner="Line"),
        ))
    record = _capital_record(ticker)
    if record:
        blocks.append(ui.block(
            "Where has the cash gone?", record[0], ui.reference(record[1]),
            "Five fiscal years of cash from operations and its uses, as filed. Uses can "
            "add to more than the cash where borrowing paid for some of them.",
        ))
    filed = _filing_lines(company)
    if filed:
        blocks.append(ui.block(
            "Where are the filings?", "The source documents, at the SEC.", ui.links(filed),
            "Every figure on this page is from these filings or the ones before them.",
        ))
    if placed is not None and result is not None:
        note = NOTES.get(ticker) if NOTES else None
        if note:
            blocks.append(ui.block(
                "What the research note found", note.get("title") or "Research note",
                f'<p class="as-quote">\u201c{ui.text(note["finding"])}\u201d</p>',
                "The note\u2019s own finding, as written in Asset Researcher.",
            ))
    if blocks:
        write(f'<div class="as-blocks">{"".join(blocks)}</div>')


def _filed_record(ticker: str, fundamentals) -> None:
    concepts = load_concepts()
    derived = [
        name for name in LIBRARY.derived
        if not name.startswith("m_") and name not in ("shares_now", "market_cap", "ev")
    ]
    def series_label(name: str) -> str:
        if name in concepts and name not in LIBRARY.derived:
            return concepts[name].label
        return name.replace("_", " ").capitalize()

    # In the order a reader looks for them, not the order of their
    # internal names; and without the screen\u2019s own working figures.
    hidden = {"own_market_cap", "reference_market_cap", "cover_shares", "sound_equity",
              "fcf_smooth", "fcf_growth_smooth", "debt_reported", "debt_by_maturity",
              "debt_by_instrument", "avg_invested_capital", "avg_equity", "shares_market"}
    options = sorted(
        (n for n in set(concepts) | set(derived) if n not in hidden),
        key=lambda n: series_label(n).lower(),
    )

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
SIZE_NAMES = {"Weights": "Weight", "Dollar values": "Value", "Share counts": "Shares"}
SAMPLE = ("AAPL 14", "MSFT 12", "JPM 9", "COST 8", "XOM 7", "UNH 6", "HD 5", "CAT 4",
          "TSLA -5", "INTC -4", "BA -3")


def _sample_holdings() -> None:
    known = set(PANEL.tickers())
    lines = [line for line in SAMPLE if line.split()[0] in known]
    if len(lines) < 4:
        lines = [f"{t} 10" for t in PANEL.tickers()[:6]]
    st.session_state["holdings"] = "\n".join(lines)
    st.session_state["holding_sizes"] = SIZES[0]


def _portfolio_screens() -> dict[str, str]:
    """ref -> name, for every screen a portfolio can be read on: the one
    being worked on, the saved ones, then the examples."""
    current = _recipe_from_state()
    out = {}
    if _has_screen(current):
        out["current"] = current.name
    for item in saved.listing(SCREENS_DIR):
        if item.name != out.get("current"):
            out[f"saved:{item.slug}"] = item.name
    for index, preset in enumerate(_presets()):
        if preset["name"] not in out.values():
            out[f"preset:{index}"] = preset["name"]
    return out


def _screen_for(ref: str) -> Recipe:
    """The screen a ref names, limited to criteria this session has. A
    saved screen's own formulas are part of the session only once that
    screen has been opened."""
    if ref.startswith("preset:"):
        recipe = Recipe.from_dict(_presets()[int(ref[7:])])
    elif ref.startswith("saved:"):
        try:
            recipe = Recipe.from_dict(json.loads(saved.read(SCREENS_DIR, ref[6:])))
        except (OSError, ValueError, RecipeError):
            recipe = Recipe()
    else:
        return _recipe_from_state()
    recipe.picks = [p for p in recipe.picks if p.criterion in PANEL.criteria]
    recipe.filters = [f for f in recipe.filters if f.criterion in PANEL.criteria]
    recipe.sectors = [s for s in recipe.sectors if s in _sectors()]
    return recipe


def _open_portfolio_screen(ref: str) -> None:
    if ref.startswith("preset:"):
        _open_preset(int(ref[7:]))
    elif ref.startswith("saved:"):
        _open_kept(ref[6:])
    else:
        st.session_state["view"] = "Screen"


def view_portfolio() -> None:
    screens = _portfolio_screens()
    if st.session_state.get("portfolio_ref") not in screens:
        st.session_state["portfolio_ref"] = next(iter(screens))
    rail, main = st.columns([1, 2.4], gap=None)
    with rail, st.container(key="pf_rail"):
        write(ui.rail("Screen"))
        ref = st.selectbox(
            "Read the holdings on", list(screens), key="portfolio_ref",
            format_func=lambda r: screens[r] + (" (open now)" if r == "current" else ""),
        )
        recipe = _screen_for(ref)
        counted = [p for p in recipe.picks if p.weight > 0]
        write(ui.note(
            f"{_count(len(counted), 'criterion', 'criteria')}, each holding "
            f"compared with {'its own sector' if recipe.within_sector else 'every company'}."
        ))
        st.button("Change this screen" if ref == "current" else "Open this screen",
                  key="portfolio_screen", on_click=_open_portfolio_screen, args=(ref,))
        write(ui.rail("Holdings"))
        # A form, so there is a button to press. Without one the only way
        # to send the box was a key combination nobody is told about.
        with st.form("holdings_form", border=False):
            text = st.text_area(
                "One ticker per line, with a number after it", key="holdings",
                height=220, placeholder="AAPL 12.5\nMSFT 8\nJPM 6\nCOST 4",
            )
            st.form_submit_button("Rank holdings", type="primary",
                                  use_container_width=True)
        # Outside the form, so choosing one redraws the reading at once.
        # Inside it the choice waited for the button, and the page went
        # on showing the last reading under the new label.
        if st.session_state.get("holding_sizes") not in SIZES:
            st.session_state["holding_sizes"] = SIZES[0]
        kind = st.segmented_control(
            "The number is its", SIZES, key="holding_sizes",
            format_func=SIZE_NAMES.get,
        ) or SIZES[0]
        st.button("Try a sample", key="holdings_sample", type="tertiary",
                  on_click=_sample_holdings)
        write(ui.note(
            "A minus sign is a short. Weights that add to 100 or less are "
            "kept as typed. With no numbers, every holding counts equally. "
            "Nothing you paste is stored."
        ))
    with main, st.container(key="pf_main"):
        _portfolio_reading(recipe, text, kind)


def _portfolio_reading(recipe: Recipe, text: str, kind: str) -> None:
    if not (text or "").strip():
        write(ui.head("Portfolio", level=1,
                      note=f"See how what you hold ranks on {recipe.name}."))
        write(ui.empty(
            "Paste your holdings on the left and press Rank holdings, or "
            "try the sample under the box to see what comes back. Longs and "
            "shorts are read on their own sides.", title="No holdings yet",
        ))
        return
    prices = None
    if kind == "Share counts":
        prices = {
            t: view.scalars.get("price")
            for t, view in PANEL.views.items() if view.scalars.get("price")
        }
    holdings = parse_holdings(
        text, set(PANEL.tickers()), prices, percentages=kind == "Weights"
    )
    problems = []
    if holdings.unpriced:
        problems.append(ui.status(
            "warning", "No price",
            "Left out, because a share count cannot be sized without one: "
            + ", ".join(holdings.unpriced[:20]),
        ))
    if holdings.rejected:
        problems.append(ui.status("warning", "Not tickers",
                                  "Skipped: " + ", ".join(holdings.rejected[:12])))
    if holdings.unknown:
        problems.append(ui.status(
            "warning", "Not covered",
            ", ".join(holdings.unknown[:20])
            + f". The screen covers {len(PANEL.companies):,} large US companies.",
        ))
    reading = None
    refused = ""
    if holdings.weights:
        try:
            reading = read_portfolio(PANEL, recipe, holdings)
        except RecipeError as problem:
            refused = str(problem)
    if reading is None:
        write(ui.head("Portfolio", level=1,
                      note=f"See how what you hold ranks on {recipe.name}."))
        for problem in problems:
            write(problem)
        if refused:
            write(ui.status("warning", "Not ranked yet", refused))
        return

    everyone, _ = _scored(recipe)
    places = {row.ticker: row.rank for row in everyone.rows} if everyone else {}
    rows = reading.result.by_ticker()
    longs, shorts = holdings.long, holdings.shorts
    short_screen = recipe.side == "short"
    side = None
    if reading.score is not None:
        side = (fmt.score(reading.score, recipe.method),
                ("Long book score" if shorts else "Portfolio score")
                + ", weighted by position size")
    book = f"{_count(len(longs), 'long')} and {_count(len(shorts), 'short')}" if shorts \
        else _count(len(holdings.weights), "holding")
    write(ui.head(
        "Portfolio", level=1, side=side,
        note=f"{book} read on {recipe.name}"
             + (", which ranks the most suspect first." if short_screen else "."),
    ))
    for problem in problems:
        write(problem)

    placed = sorted((rows[t] for t in longs if t in rows), key=lambda r: -r.score)
    unscored = [t for t in holdings.weights if t not in rows]
    why = ""
    if unscored:
        reasons = [reading.result.excluded.get(t, "") for t in unscored]
        kinds = sum(1 for r in reasons if "appl" in r)
        why = (
            "the screen does not describe the rest" if kinds == len(reasons)
            else "the rest have too little data" if kinds == 0
            else "the rest are not described by it or have too little data"
        )
    ahead = None
    if everyone and everyone.rows and reading.score is not None:
        below = sum(1 for row in everyone.rows if row.score < reading.score)
        ahead = below / len(everyone.rows)
    items = [
        ("Holdings scored", f"{len(rows):,} of {len(holdings.weights):,}",
         f"{reading.scored:.0%} of the long book by weight" + (f"; {why}" if why else "")),
        ("Long book scores above" if shorts else "Scores above",
         fmt.share(ahead) if ahead is not None else fmt.MISSING,
         "of the companies ranked"),
    ]
    if shorts:
        gap = None
        if reading.score is not None and reading.short_score is not None:
            gap = reading.score - reading.short_score
        wanted = "the shorts should score higher" if short_screen else "the longs should score higher"
        items.append((
            "Short book score",
            fmt.score(reading.short_score, recipe.method) if reading.short_score is not None else fmt.MISSING,
            (f"{abs(gap):.1f} {'below' if gap > 0 else 'above'} the longs; {wanted}" if gap is not None
             and recipe.method == "percentile" else wanted),
        ))
        items.append((
            "Net and gross",
            f"{holdings.net:+.0%} / {holdings.gross:.0%}".replace("-", "\u2212"),
            ("of the book, as typed" if holdings.stated else "of the positions listed")
            + (f"; net beta {reading.beta:+.2f}".replace("-", "\u2212") if reading.beta is not None else ""),
        ))
    else:
        items.append(("Strongest holding", placed[0].ticker if placed else fmt.MISSING,
                      fmt.score(placed[0].score, recipe.method) if placed else ""))
        items.append(("Weakest holding", placed[-1].ticker if placed else fmt.MISSING,
                      fmt.score(placed[-1].score, recipe.method) if placed else ""))
    write(ui.stats(items))

    flagger = Flagger(PANEL)
    read = {t: flagger.read(t)[0] for t in holdings.weights}
    said = {
        t: ", ".join(dict.fromkeys(KINDS[f.kind] for f in found)).capitalize()
        for t, found in read.items() if found
    }
    chosen = row_table.render(
        ui.holdings_table(PANEL, reading, places, len(everyone.rows) if everyone else 0, said),
        key="holdings_table",
    )
    if isinstance(chosen, dict) and chosen.get("open") in PANEL.views and \
            (chosen.get("seq") or 0) > st.session_state.get("holdings_seq", 0):
        st.session_state["holdings_seq"] = chosen["seq"]
        _go("Company", chosen["open"])
    write(ui.note("Click a holding to open the company."))

    def labelled(exposures: dict[str, float]) -> list[tuple[str, float]]:
        return sorted(
            ((PANEL.criteria[cid].label, value) for cid, value in exposures.items()),
            key=lambda kv: -kv[1],
        )

    blocks = []
    if reading.exposures and recipe.method == "percentile":
        lines = labelled(reading.exposures)
        best, worst = lines[0], lines[-1]
        high, low = ("most suspect", "least suspect") if short_screen else ("strongest", "weakest")
        if best[1] >= 50 > worst[1]:
            finding = f"{high.capitalize()} on {best[0]}, {low} on {worst[0]}."
        elif worst[1] >= 50:
            finding = ("More suspect than the typical company on every criterion."
                       if short_screen else "Better than the typical company on every criterion.")
        else:
            finding = ("Less suspect than the typical company on every criterion."
                       if short_screen else "Behind the typical company on every criterion.")
        blocks.append(ui.block(
            "Where are the longs strong and weak?" if shorts else "Where is it strong and weak?",
            finding, ui.versus_rows(lines),
            "The holdings\u2019 standing on each criterion, weighted by "
            "position size. The line in the middle is the typical company."
            + (" On this screen a high standing is the suspect end." if short_screen else ""),
        ))
    if reading.short_exposures and recipe.method == "percentile":
        # A short earns its place by standing LOWER than the longs on
        # what the screen values. Where it stands higher, the book is
        # short the better company on that criterion.
        wrong = [
            PANEL.criteria[cid].label for cid, value in reading.short_exposures.items()
            if cid in reading.exposures
            and (value > reading.exposures[cid]) != short_screen
        ]
        finding = (
            f"The shorts {'score lower' if short_screen else 'outscore the longs'} on {_listed_and(wrong[:3])}"
            + (f" and {len(wrong) - 3} more." if len(wrong) > 3 else ".")
            if wrong else
            ("The shorts are more suspect than the longs on every criterion."
             if short_screen else "The longs outscore the shorts on every criterion.")
        )
        blocks.append(ui.block(
            "Do the shorts belong on the other side?", finding,
            ui.versus_rows(labelled(reading.short_exposures)),
            "The short book\u2019s standing on each criterion, weighted by position size.",
        ))
    caps = PANEL.values.get("market_cap", {})
    total_cap = sum(v for v in caps.values() if v) or 1.0
    universe: dict[str, float] = {}
    for company in PANEL.companies:
        universe[company.sector] = universe.get(company.sector, 0.0) + (caps.get(company.ticker) or 0.0) / total_cap
    long_gross = sum(longs.values()) or 1.0
    by_sector: dict[str, float] = {}
    for ticker, weight in longs.items():
        sector = PANEL.company(ticker).sector
        by_sector[sector] = by_sector.get(sector, 0.0) + weight / long_gross
    shares = sorted(
        ((sector, by_sector.get(sector, 0.0), share) for sector, share in universe.items()),
        key=lambda row: (-row[1], -row[2]),
    )
    if by_sector:
        heaviest = max(by_sector.items(), key=lambda kv: kv[1])
        absent = [sector for sector, mine, _ in shares if mine == 0]
        short_by: dict[str, float] = {}
        for ticker, weight in shorts.items():
            sector = PANEL.company(ticker).sector
            short_by[sector] = short_by.get(sector, 0.0) + weight / (sum(shorts.values()) or 1.0)
        tail = f"Nothing held long in {_listed(absent)}." if absent else ""
        if short_by:
            most = max(short_by.items(), key=lambda kv: kv[1])
            tail += f" The shorts sit mostly in {most[0]} ({most[1]:.0%} of the short book)."
        blocks.append(ui.block(
            "Where does the money sit?",
            f"{heaviest[0]} is {heaviest[1]:.0%} of the long book and "
            f"{universe.get(heaviest[0], 0):.0%} of the market by value.",
            ui.share_rows(shares, "Your long book, by weight",
                          f"The {len(PANEL.companies):,} companies, by market value"),
            tail.strip(),
        ))
    flagged = [(t, found) for t, found in read.items() if found and t in longs]
    crowded = [(t, found) for t, found in read.items() if t in shorts and any(f.kind == "shorts" for f in found)]
    lines = [
        (f"{t} \u00b7 {ui.display_name(PANEL.company(t).name)}",
         ". ".join(f"{KINDS[f.kind]}: {f.said()}" for f in found) + ".")
        for t, found in flagged
    ]
    lines += [
        (f"{t} \u00b7 short", "A crowded short: "
         + next(f.said() for f in found if f.kind == "shorts") + ".")
        for t, found in crowded
    ]
    blocks.append(ui.block(
        "What stands against the holdings?",
        (f"{_count(len(flagged), 'long holding')} of {len(longs)} "
         f"{'is' if len(flagged) == 1 else 'are'} flagged."
         if flagged else f"None of the {len(longs)} long holdings is flagged."),
        ui.reference(lines) if lines else "",
        "Heavy short interest, heavy insider selling, a price in the lowest tenth "
        "over twelve months, profit or receivables running ahead of cash and sales, "
        f"a Beneish score above {BENEISH_LINE}, a late filing or withdrawn accounts. "
        "The same tests as the Analysis tab, run on what you hold.",
    ))
    if everyone and everyone.rows:
        missing = [row for row in everyone.rows if row.ticker not in holdings.weights][:8]
        owned = sum(1 for row in everyone.rows[:25] if row.ticker in longs)
        blocks.append(ui.block(
            "What does the screen rank highly that you do not hold?",
            f"You hold {owned} of its top 25.",
            ui.reference([
                (f"{row.ticker} \u00b7 {ui.display_name(PANEL.company(row.ticker).name)}",
                 f"Ranked {row.rank:,} of {len(everyone.rows):,}, "
                 f"score {fmt.score(row.score, recipe.method)}")
                for row in missing
            ]),
            "The highest-ranked companies on this screen that are not in the list you pasted.",
        ))
    write(f'<div class="as-blocks">{"".join(blocks)}</div>')


def _listed_and(names: list[str]) -> str:
    if len(names) <= 1:
        return "".join(names)
    return ", ".join(names[:-1]) + " and " + names[-1]


def _listed(names: list[str]) -> str:
    if len(names) <= 1:
        return "".join(names)
    return ", ".join(names[:-1]) + " or " + names[-1]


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
    left, right = st.columns([1.3, 4.6], gap="large")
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
        named = bool(query) and all(word in criterion.label.lower() for word in query.split())
        have, applicable = PANEL.coverage(cid)
        if criterion.origin == "upload":
            source = "Your upload"
        elif criterion.origin == "formula":
            source = "Your formula"
        else:
            source = ", ".join(sources_of(criterion, LIBRARY.derived)) or "SEC filings"
        rows.append({
            "id": criterion.id, "label": criterion.label, "better": criterion.better,
            "description": criterion.description,
            "formula": "(your uploaded column)" if criterion.origin == "upload"
            else criterion.formula,
            "source": source,
            "coverage": f"{have:,} of {applicable:,}" if applicable else fmt.MISSING,
            "named": named,
        })
    # Searching "short" used to list return on capital first, because its
    # description mentions short-term investments. The name counts first.
    rows.sort(key=lambda row: not row["named"])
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
            "Drafting from a description is not switched on here. You can "
            "still write the formula below.",
        )
        return
    except anthropic.AuthenticationError:
        st.session_state["idea_note"] = (
            "error", "Not drafted",
            "Drafting from a description is not available right now. You "
            "can still write the formula below.",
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
        return fmt.day(str(META.get(key) or "")[:10]) or "Date not recorded"

    write(ui.data_table([
        ("Financial statements", "SEC filings",
         fmt.day(str(META.get("facts_built") or "")[:10]) or fmt.MISSING),
        ("Prices and market value", "Finnhub, daily close", when("quotes_built", "quotes")),
        ("Returns, volatility, beta", "Massive, two years of daily prices",
         when("prices_built", "prices")),
        ("Dividends and splits", "Massive, the exchange record of each payment",
         fmt.day(str(META.get("dividends_built") or "")[:10]) or "Not loaded"),
        ("Short interest", "FINRA, twice a month",
         when("short_interest_built", "short_interest")),
        ("Insider buying and selling", "SEC Form 4, last twelve months",
         when("insiders_built", "insiders")),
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
        # Open, not folded away: that the figures were checked against
        # somebody else's is the first thing a reader needs to know.
        with st.expander(
            f"Checked against a second provider: {agreed:,} of {compared:,} figures agree",
            expanded=True,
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
            "not shown for utilities and oil producers. Banks, insurers and "
            "property trusts are ranked on the criteria that describe every "
            "company and on a group of their own; a bank\u2019s net interest "
            "margin and capital ratios, and an insurer\u2019s combined ratio, are "
            "not built. Prices are held for two years, so the year-ago test is "
            "one year and its quarters. The companies are today\u2019s 500: one "
            "dropped from the list is not in the test. Some "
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
elif VIEW == "Portfolio":
    # Laid out as the screen is: what you set on the left, what it
    # gives you on the right, the full width of the window.
    with st.container(key="pf"):
        view_portfolio()
        if flash:
            write(ui.status(*flash))
else:
    with st.container(key="page"):
        if flash:
            write(ui.status(*flash))
        if VIEW == "Company":
            view_company()
        elif VIEW == "Criteria":
            view_criteria()
        elif VIEW == "New criterion":
            view_new_criterion()
        elif VIEW == "Data":
            view_data()
        else:
            view_screens()

# The screen is a workspace that fills the window. Every other page is
# a document, and a document ends.
if VIEW not in ("Screen", "Portfolio"):
    write(ui.closing(
        "Asset Screener. A screening tool, not investment advice.",
        f"Filings to {DATA_DAY}",
    ))
