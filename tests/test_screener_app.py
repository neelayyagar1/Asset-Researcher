"""The screen, end to end, on a small store written for the test.

No network and no real data: `SCREENER_DB` points the app at a store
built here from the factory's hand-written companies, so what a view
shows can be checked against figures in this repository.
"""

from __future__ import annotations

import pathlib

import pytest
from streamlit.testing.v1 import AppTest

from asset_screener.store import CompanyRow, Store
from tests.apptest_helpers import page_text, rendered_markup
from tests.screener_factory import growing_company, year_of_facts

APP = str(pathlib.Path(__file__).resolve().parents[1] / "screener_app.py")
PHRASE = "test-only-passphrase"

COMPANIES = {
    "GROW": dict(growth=0.12, price=60.0, sector="Technology", model="standard"),
    "STDY": dict(growth=0.04, price=30.0, sector="Technology", model="standard"),
    "FLAT": dict(growth=0.00, price=15.0, sector="Industrials", model="standard"),
    "SLOW": dict(growth=-0.03, price=9.0, sector="Industrials", model="standard"),
    "BANK": dict(growth=0.05, price=25.0, sector="Financials", model="financial"),
}


@pytest.fixture()
def store_path(tmp_path, monkeypatch):
    path = tmp_path / "screener.db"
    store = Store(path)
    for cik, (ticker, spec) in enumerate(COMPANIES.items(), 1):
        store.upsert_company(CompanyRow(
            cik=cik, ticker=ticker, name=f"{ticker} <b>Holdings</b>",
            statement_model=spec["model"], sector=spec["sector"],
            fiscal_year_end="1231",
        ))
        store.replace_facts(cik, growing_company(spec["growth"]))
        store.set_meta(f"filings_from:{cik}", "2015-01-01")
        store.set_quote(ticker, spec["price"], "2026-02-27", "test")
    store.upsert_company(CompanyRow(cik=99, ticker="NEWB", name="Newly Listed Co",
                                    sector="Technology", fiscal_year_end="1231"))
    store.replace_facts(99, year_of_facts(2025))
    store.set_quote("NEWB", 12.0, "2026-02-27", "test")
    store.set_meta("facts_built", "2026-03-01")
    store.set_meta("quotes_built", "2026-03-01")
    store.close()
    monkeypatch.setenv("SCREENER_DB", str(path))
    monkeypatch.setenv("SCREENER_SCREENS", str(tmp_path / "screens"))
    monkeypatch.delenv("DEMO_PASSPHRASE", raising=False)
    return path


def _open(view: str | None = None):
    at = AppTest.from_file(APP, default_timeout=90).run()
    if view:
        at.session_state["goto"] = (view, None)
        at = at.run()
    return at


def _open_example(index: int = 0):
    """The Screen view with one of the first page's examples loaded."""
    at = _open()
    at.button(key=f"preset_open_{index}").click()
    at = at.run()   # loads it and asks for the Screen view
    return at.run() if at.session_state["view"] != "Screen" else at


def _add(at, *criteria):
    """Choose criteria one at a time in the search box, as a reader does."""
    for cid in criteria:
        at.selectbox(key="pick_add").set_value(cid)
        at = at.run()
    return at


def test_the_search_box_adds_to_one_list_and_empties(store_path):
    """The criteria were on the page twice: as chips in the box they were
    chosen in, and again as the rows under it."""
    at = _add(_open("Screen"), "gross_margin", "revenue_cagr_5y")
    assert not at.exception
    assert at.session_state["picks"] == ["gross_margin", "revenue_cagr_5y"]
    assert at.session_state["pick_add"] is None
    assert "gross_margin" not in at.selectbox(key="pick_add").options
    assert not [m for m in at.multiselect if m.key == "picks"]
    assert rendered_markup(at).count("<b>Gross margin</b>") == 1


def test_a_criterion_is_removed_from_its_own_row(store_path):
    at = _add(_open("Screen"), "gross_margin", "revenue_cagr_5y")
    at.button(key="rm::gross_margin").click()
    at = at.run()
    assert not at.exception
    assert at.session_state["picks"] == ["revenue_cagr_5y"]
    assert "<b>Gross margin</b>" not in rendered_markup(at)


def test_a_share_is_shown_only_when_the_weights_do_not_add_to_100(store_path):
    at = _open_example()   # the example's weights add to 100
    assert "as-share" not in rendered_markup(at).split("</style>")[-1]
    at.number_input(key=at.number_input[0].key).set_value(75.0)
    at = at.run()
    body = rendered_markup(at).split("</style>")[-1]
    assert "as-share" in body and "The weights add to 150" in page_text(at)


def test_it_opens_on_a_first_page_that_says_where_to_go(store_path):
    at = _open()
    assert not at.exception
    text = page_text(at)
    assert "Every criterion, weighted your way" in text
    for way_in in ("Build a screen", "Check a portfolio", "The criteria library"):
        assert way_in in text
    assert "Nothing saved yet" in text
    assert "Quality compounder" in text and "Magic formula" in text
    assert at.session_state["picks"] == [], "a screen was chosen for the reader"


def test_a_way_in_goes_where_it_says(store_path):
    for view in ("Screen", "Portfolio", "Library"):
        at = _open()
        at.button(key=f"home_{view}").click()
        at = at.run()
        assert not at.exception
        assert at.session_state["view"] == view


def test_a_new_screen_is_blank_and_says_how_to_start(store_path):
    at = _open("Screen")
    assert not at.exception
    assert "Pick at least one criterion" in page_text(at)
    assert "vs equal" not in rendered_markup(at)


def test_an_example_opens_as_a_ranked_screen(store_path):
    at = _open_example()
    assert not at.exception
    assert at.session_state["view"] == "Screen"
    text = page_text(at)
    assert "Quality compounder" in text and "GROW" in text
    assert at.session_state["picks"], "the example's criteria did not load"


def test_a_screen_survives_a_visit_to_another_view(store_path):
    """It did not. Streamlit drops a widget's value on a run that does
    not draw it, so opening a company threw the reader's criteria away
    and the next visit put the first example back in their place."""
    at = _add(_open("Screen"), "gross_margin", "revenue_cagr_5y")
    at.text_input(key="recipe_name").set_value("Mine")
    at.number_input(key="w::gross_margin").set_value(35.0)
    at = at.run()
    for view in ("Company", "Library", "Home", "Screen"):
        at.session_state["goto"] = (view, None)
        at = at.run()
        assert not at.exception
    assert at.session_state["picks"] == ["gross_margin", "revenue_cagr_5y"]
    assert at.session_state["recipe_name"] == "Mine"
    assert at.session_state["w::gross_margin"] == 35.0
    assert "Mine" in page_text(at)


def test_a_saved_screen_is_on_the_first_page_and_opens_from_it(store_path):
    at = _add(_open("Screen"), "gross_margin")
    at.text_input(key="recipe_name").set_value("Fat margins")
    at = at.run()
    at.button(key="screen_save").click()
    at = at.run()
    assert not at.exception and "Fat margins is on the Home page" in page_text(at)

    fresh = _open()   # another session: the screen is on disk, not in memory
    assert "Fat margins" in page_text(fresh) and "1 criteria" in page_text(fresh)
    fresh.button(key="saved_open_fat-margins").click()
    fresh = fresh.run()
    assert not fresh.exception
    assert fresh.session_state["picks"] == ["gross_margin"]
    assert fresh.session_state["recipe_name"] == "Fat margins"

    again = _open()
    again.button(key="saved_rm_fat-margins").click()
    again = again.run()
    assert "Nothing saved yet" in page_text(again)


def test_clear_empties_the_screen(store_path):
    at = _open_example()
    at.button(key="screen_clear").click()
    at = at.run()
    assert not at.exception
    assert at.session_state["picks"] == []
    assert "Pick at least one criterion" in page_text(at)


def test_criteria_ticked_in_the_browse_list_become_the_screen(store_path):
    at = _open("Screen")
    at.session_state["pending_picks"] = ["roic", "not_a_criterion", "gross_margin"]
    at = at.run()
    assert not at.exception
    assert at.session_state["picks"] == ["roic", "gross_margin"]


def test_the_weakest_criterion_can_decide_the_score(store_path):
    at = _open("Screen")
    at.session_state["picks"] = ["gross_margin", "revenue_cagr_5y"]
    at.session_state["min_coverage"] = 50
    at = at.run()
    average = page_text(at)
    at.selectbox(key="combine").set_value("weakest")
    at = at.run()
    assert not at.exception
    assert "A company scores its worst mark" in page_text(at)
    assert page_text(at) != average
    assert at.session_state["combine"] == "weakest"


def test_every_view_renders(store_path):
    for view in ("Screen", "Company", "Portfolio", "Library", "Your criteria", "Data"):
        at = _open(view)
        assert not at.exception, f"{view}: {[e.value for e in at.exception]}"
        assert len(rendered_markup(at)) > 400, f"{view} rendered nearly nothing"


def test_company_names_from_the_sec_are_escaped_everywhere(store_path):
    """The fixture's company names carry markup. A name is data, and
    data from the SEC is printed, never rendered."""
    for view in (None, "Company", "Data"):
        markup = rendered_markup(_open(view))
        assert "<b>Holdings</b>" not in markup
    ranked = rendered_markup(_open_example())
    assert "<b>Holdings</b>" not in ranked
    assert "&lt;b&gt;Holdings&lt;/b&gt;" in ranked


def test_a_bank_is_left_out_of_a_screen_that_does_not_describe_it(store_path):
    at = _open_example()
    assert "of the screen applies to this kind of company" in page_text(at)
    tables = [b for b in rendered_markup(at).split('<div class="as-wrap"')
              if "vs equal" in b]
    assert len(tables) == 1, "expected exactly one ranking table"
    assert '<td class="tk">GROW</td>' in tables[0]
    assert '<td class="tk">BANK</td>' not in tables[0], (
        "a bank was ranked on a quality screen that does not describe it"
    )
    assert "companies not ranked" in " ".join(e.label for e in at.expander)


def test_opening_another_example_replaces_the_screen(store_path):
    at = _open_example(0)
    at.session_state["goto"] = ("Home", None)
    at = at.run()
    at.button(key="preset_open_2").click()
    at = at.run()
    assert not at.exception
    assert at.session_state["picks"] == ["ebit_yield", "roic"]
    assert at.session_state["recipe_name"] == "Magic formula"


def test_a_criterion_with_no_direction_asks_for_one_instead_of_failing(store_path):
    at = _open("Screen")
    at.session_state["picks"] = ["rd_intensity"]
    at.session_state["d::rd_intensity"] = None
    at = at.run()
    assert not at.exception
    assert "Say whether higher or lower is better" in page_text(at)


def test_the_company_view_shows_filed_figures_and_standings(store_path):
    at = _open("Company")
    at.selectbox(key="stock").set_value("GROW")
    at = at.run()
    text = page_text(at)
    assert not at.exception
    assert "Gross margin" in text and "40.0%" in text
    assert "The filed record" in text and "FY2025" in text
    markup = rendered_markup(at)
    assert "as-strip" in markup and "<svg" in markup


def test_the_company_view_colours_and_orders_what_stands_out(store_path):
    at = _open("Company")
    at.selectbox(key="stock").set_value("GROW")
    at = at.run()
    markup = rendered_markup(at)
    assert "as-standouts" in markup and "Strongest" in page_text(at)
    assert 'class="as-strip good"' in markup, "nothing was marked strong"
    by_family = markup
    at.radio(key="profile_order").set_value("Strongest first")
    at = at.run()
    assert not at.exception
    ordered = rendered_markup(at)
    assert ordered != by_family
    table = next(b for b in ordered.split('<div class="as-wrap"') if "In its sector" in b)
    marks = [m for m in ("as-strip good", "as-strip bad") if m in table]
    assert table.index("as-strip good") < table.index("as-strip bad") if len(marks) == 2 else True
    assert "asset-researcher.streamlit.app" in ordered


def test_a_short_history_is_explained_rather_than_shown_as_blanks(store_path):
    at = _open("Company")
    at.selectbox(key="stock").set_value("NEWB")
    at = at.run()
    assert not at.exception
    assert "Only 1 fiscal years are on file" in page_text(at)


def _portfolio():
    at = _open_example()
    at.session_state["goto"] = ("Portfolio", None)
    return at.run()


def _score(at, holdings: str, sizes: str | None = None):
    at.text_area(key="holdings").set_value(holdings)
    if sizes:
        at.radio(key="holding_sizes").set_value(sizes)
    next(b for b in at.button if b.label == "Score holdings").click()
    return at.run()


def test_holdings_are_read_against_the_screen(store_path):
    at = _score(_portfolio(), "GROW 60\nFLAT 40\nZZZZ 5\n<x> 1")
    assert not at.exception
    text = page_text(at)
    assert "Portfolio score" in text and "Quality compounder" in text
    assert "ZZZZ" in text and "Not in the universe" in text
    assert "Not tickers" in text
    assert "<x>" not in rendered_markup(at)


def test_a_portfolio_with_no_screen_says_to_build_one(store_path):
    at = _open("Portfolio")
    assert not at.exception
    assert "no screen to read a portfolio on yet" in page_text(at)


def test_share_counts_are_sized_by_price(store_path):
    """Ten shares each of a $60 stock and a $15 one is 80/20, not 50/50."""
    at = _score(_portfolio(), "GROW 10\nFLAT 10")
    assert "50.0%" in page_text(at)
    at = _score(at, "GROW 10\nFLAT 10", "Share counts")
    assert not at.exception
    text = page_text(at)
    assert "80.0%" in text and "20.0%" in text and "50.0%" not in text


def test_a_holding_opens_as_a_company(store_path):
    at = _score(_portfolio(), "GROW 60\nFLAT 40")
    at.selectbox(key="holding_open").set_value("FLAT")
    at = at.run()
    at.button(key="holding_go").click()
    at = at.run()
    assert not at.exception
    assert at.session_state["view"] == "Company"
    assert at.session_state["stock"] == "FLAT"


def test_a_formula_of_the_readers_own_joins_the_library(store_path):
    at = _open("Your criteria")
    at.text_input(key="formula_name").set_value("Cash margin")
    at.text_area(key="formula_text").set_value("fcf / pos(revenue)")
    next(b for b in at.button if b.label == "Add criterion").click()
    at = at.run()
    assert not at.exception
    text = page_text(at)
    assert "Cash margin has a value for" in text
    assert "16.0%" in text, "the preview should show the factory's 16% cash margin"
    assert "cash_margin" in at.session_state["panel"].own_ids()


def test_a_formula_that_cannot_run_is_refused_in_words(store_path):
    for formula, words in (
        ("__import__('os')", "not a function"),
        ("revnue / 2", "not a line item"),
        ("", "empty"),
    ):
        at = _open("Your criteria")
        at.text_input(key="formula_name").set_value("Broken")
        at.text_area(key="formula_text").set_value(formula)
        next(b for b in at.button if b.label == "Add criterion").click()
        at = at.run()
        assert not at.exception, formula
        assert "Not added" in page_text(at) and words in page_text(at)
        assert at.session_state["panel"].own_ids() == []


def test_the_library_lists_coverage_and_a_source_for_everything(store_path):
    at = _open("Library")
    text = page_text(at)
    assert "criteria. Coverage is companies with a value" in text
    assert "SEC filings" in text and "Higher is better" in text
    at.text_input(key="lib_query").set_value("zzzznothing")
    at = at.run()
    assert "Nothing in the library matches that" in page_text(at)


def test_the_data_view_is_sources_and_what_is_not_loaded(store_path):
    at = _open("Data")
    text = page_text(at)
    assert "Where the numbers come from" in text
    assert "SEC filings" in text and "Not loaded" in text
    assert "not GICS" in text
    assert "trusting" not in text, "the page is arguing for itself again"


def test_no_store_is_a_setup_message_not_a_traceback(tmp_path, monkeypatch):
    monkeypatch.setenv("SCREENER_DB", str(tmp_path / "absent.db"))
    monkeypatch.delenv("DEMO_PASSPHRASE", raising=False)
    at = AppTest.from_file(APP, default_timeout=60).run()
    assert not at.exception
    assert "build-screener-data.py" in page_text(at)


def test_a_passphrase_stands_in_front_of_all_of_it(store_path, monkeypatch):
    monkeypatch.setenv("DEMO_PASSPHRASE", PHRASE)
    at = AppTest.from_file(APP, default_timeout=90).run()
    assert "Enter the passphrase you were sent" in page_text(at)
    assert "GROW" not in page_text(at), "the screen rendered behind the gate"
    at.text_input(key="gate_input").set_value("not it")
    at = at.button[0].click().run()
    assert "That passphrase is not right" in page_text(at)
    assert "GROW" not in page_text(at)
    at.text_input(key="gate_input").set_value(PHRASE)
    at = at.button[0].click().run()
    assert "Every criterion, weighted your way" in page_text(at)


def test_only_drafting_a_formula_can_reach_a_model():
    """A screen that cost money per click would be used once. Nothing in
    the screening package imports a model, and the app does so only
    inside the two functions behind "Draft a formula"."""
    import ast

    def model_imports(nodes):
        found = []
        for node in nodes:
            names = []
            if isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom):
                names = [node.module or ""]
            found += [n for n in names if n.startswith(("anthropic", "asset_researcher.llm"))]
        return found

    root = pathlib.Path(APP).parent
    for path in (root / "asset_screener").rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        assert not model_imports(ast.walk(tree)), f"model import in {path.name}"
    app = ast.parse(pathlib.Path(APP).read_text(encoding="utf-8"))
    assert not model_imports(app.body), "the app imports a model at start-up"
    where = {
        fn.name for fn in ast.walk(app) if isinstance(fn, ast.FunctionDef)
        and model_imports(ast.walk(fn))
    }
    assert where == {"_model", "_draft_from_words"}


class _Drafter:
    """Stands in for the model: says what it was told to say."""

    reply = None

    def __init__(self, settings=None):
        pass

    def complete_structured(self, **_):
        return type(self).reply


def _describe(monkeypatch, reply, idea="cash left per dollar of sales"):
    import asset_researcher.llm.claude as claude

    _Drafter.reply = reply
    monkeypatch.setattr(claude, "ClaudeProvider", _Drafter)
    at = _open("Your criteria")
    at.text_area(key="idea_text").set_value(idea)
    next(b for b in at.button if b.label == "Draft a formula").click()
    return at.run()


def test_an_idea_in_words_becomes_a_formula_to_check_not_a_criterion(store_path, monkeypatch):
    from asset_screener.describe import Draft

    at = _describe(monkeypatch, Draft(
        possible=True, name="Cash margin", formula="fcf / pos(revenue)",
        unit="pct", better="higher", explanation="Free cash flow per dollar of sales.",
    ))
    assert not at.exception
    assert "Free cash flow per dollar of sales." in page_text(at)
    assert at.session_state["formula_text"] == "fcf / pos(revenue)"
    assert at.session_state["formula_name"] == "Cash margin"
    assert at.session_state["panel"].own_ids() == [], "it was added without being asked"
    next(b for b in at.button if b.label == "Add criterion").click()
    at = at.run()
    assert "cash_margin" in at.session_state["panel"].own_ids()


def test_drafting_does_not_put_a_gate_up_in_the_middle_of_a_session(store_path, monkeypatch):
    """It did, on a local run. Building the model reads the settings,
    which loads .env, which holds the passphrase as well as the key: the
    next click met a passphrase screen and the criterion was never added."""
    import os

    import asset_researcher.config as config
    from asset_screener.describe import Draft

    def settings_that_load_a_passphrase():
        os.environ["DEMO_PASSPHRASE"] = "from-dot-env"
        return object()

    monkeypatch.setattr(config, "get_settings", settings_that_load_a_passphrase)
    import streamlit

    streamlit.cache_resource.clear()
    try:
        at = _describe(monkeypatch, Draft(
            possible=True, name="Cash margin", formula="fcf / pos(revenue)",
            unit="pct", better="higher", explanation="Cash per dollar of sales.",
        ))
        assert "DEMO_PASSPHRASE" not in os.environ
        at = at.run()
        assert "Enter the passphrase" not in page_text(at)
        assert "Criteria of your own" in page_text(at)
    finally:
        os.environ.pop("DEMO_PASSPHRASE", None)
        streamlit.cache_resource.clear()


def test_an_idea_the_data_cannot_answer_is_said_so(store_path, monkeypatch):
    from asset_screener.describe import Draft

    at = _describe(monkeypatch, Draft(
        possible=False, name="", formula="", unit="ratio", better="neutral",
        explanation="There are no analyst estimates in this data.",
    ), idea="beats consensus")
    assert not at.exception
    assert "Not drafted" in page_text(at) and "analyst estimates" in page_text(at)
    assert at.session_state["panel"].own_ids() == []


def test_drafting_without_a_key_says_so_and_leaves_the_form_working(store_path, monkeypatch):
    import streamlit

    monkeypatch.setenv("ANTHROPIC_API_KEY", "")
    from asset_researcher.config import get_settings

    get_settings.cache_clear()
    streamlit.cache_resource.clear()   # a provider an earlier test built
    try:
        at = _open("Your criteria")
        at.text_area(key="idea_text").set_value("anything")
        next(b for b in at.button if b.label == "Draft a formula").click()
        at = at.run()
        assert not at.exception
        assert "needs ANTHROPIC_API_KEY" in page_text(at)
    finally:
        get_settings.cache_clear()


def test_a_criterion_label_is_printed_not_rendered(store_path):
    """A label is typed by a reader or arrives in a screen file somebody
    else sent, and it reaches two blocks that are rendered as markup:
    the weight rows and the list of the session's own criteria."""
    hostile = '<img src=x onerror="alert(1)">'
    at = _open("Your criteria")
    at.text_input(key="formula_name").set_value(hostile)
    at.text_area(key="formula_text").set_value("revenue")
    next(b for b in at.button if b.label == "Add criterion").click()
    at = at.run()
    assert not at.exception
    own = at.session_state["panel"].own_ids()
    assert len(own) == 1 and own[0].isidentifier()
    assert "<img src=x" not in rendered_markup(at)
    assert "&lt;img src=x" in rendered_markup(at), "the label was dropped, not escaped"

    at.session_state["picks"] = own
    at.session_state["goto"] = ("Screen", None)
    at = at.run()
    assert not at.exception
    assert "<img src=x" not in rendered_markup(at)
    assert "&lt;img src=x" in rendered_markup(at)


def test_the_other_scoring_choices_render_too(store_path):
    """Z-scores and within-sector ranking take different paths through
    the results view - no histogram, a different caption - and a path
    nobody opened is a path nobody checked."""
    at = _open("Screen")
    at.session_state["picks"] = ["gross_margin", "revenue_cagr_5y"]
    at.session_state["method"] = "Z-score"
    at.session_state["within"] = "Its own sector"
    at.session_state["min_coverage"] = 50
    at = at.run()
    assert not at.exception
    text = page_text(at)
    assert "weighted mean z-score" in text
    assert "against its sector" in text
    assert "GROW" in text


def test_a_filter_narrows_the_list_and_says_who_it_removed(store_path):
    at = _open("Screen")
    at.session_state["picks"] = ["revenue_cagr_5y"]
    at.session_state["filters"] = [
        {"criterion": "revenue_cagr_5y", "op": ">", "value": 0.03, "upper": None},
    ]
    at = at.run()
    assert not at.exception
    table = next(b for b in rendered_markup(at).split('<div class="as-wrap"')
                 if "vs equal" in b)
    assert '<td class="tk">GROW</td>' in table and '<td class="tk">STDY</td>' in table
    assert '<td class="tk">FLAT</td>' not in table
    assert "Fails the filter on Revenue growth, 5-year" in page_text(at)


def test_a_ranking_is_scored_once_and_reused_until_the_screen_changes(store_path, monkeypatch):
    """Every click reruns the script. Scoring 500 companies again to open
    a drawer was most of the wait."""
    import asset_screener.scoring as scoring

    calls = []
    real = scoring.score
    monkeypatch.setattr(scoring, "score", lambda *a, **k: calls.append(1) or real(*a, **k))
    at = _open_example()
    first = len(calls)
    assert first >= 1
    at = at.run()
    at.session_state["goto"] = ("Company", None)
    at = at.run()
    at.session_state["goto"] = ("Screen", None)
    at = at.run()
    assert len(calls) == first, "the same screen was scored again"
    at.number_input(key=at.number_input[0].key).set_value(40.0)
    at = at.run()
    assert len(calls) == first + 1, "a changed weight did not rescore"


def test_every_view_has_one_page_title_and_no_label_over_a_heading(store_path):
    at = _open_example()
    for view in ("Home", "Screen", "Company", "Portfolio", "Library", "Your criteria", "Data"):
        at.session_state["goto"] = (view, None)
        at = at.run()
        markup = rendered_markup(at)
        assert markup.count("<h1") == 1, f"{view} has {markup.count('<h1')} page titles"
        assert "ar-brow" not in markup, view


def test_the_company_view_opens_on_the_top_of_the_ranking(store_path):
    at = _open_example()
    top = at.session_state["_scored"][1].rows[0].ticker
    at.session_state["goto"] = ("Company", None)
    at = at.run()
    assert at.session_state["stock"] == top
