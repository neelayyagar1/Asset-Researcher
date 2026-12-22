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
    monkeypatch.delenv("DEMO_PASSPHRASE", raising=False)
    return path


def _open(view: str | None = None):
    at = AppTest.from_file(APP, default_timeout=90).run()
    if view:
        at.session_state["goto"] = (view, None)
        at = at.run()
    return at


def test_it_opens_on_a_working_screen_not_a_blank_grid(store_path):
    """A reader who opens an empty weight grid builds nothing. The first
    screen is a preset already ranked."""
    at = _open()
    assert not at.exception
    text = page_text(at)
    assert "Every criterion, weighted your way" in text
    assert "Quality compounder" in text
    assert "GROW" in text, "no ranking was rendered"
    assert at.session_state["picks"], "no criteria were preselected"


def test_every_view_renders(store_path):
    for view in ("Company", "Portfolio", "Library", "Your criteria", "Data"):
        at = _open(view)
        assert not at.exception, f"{view}: {[e.value for e in at.exception]}"
        assert len(rendered_markup(at)) > 400, f"{view} rendered nearly nothing"


def test_company_names_from_the_sec_are_escaped_everywhere(store_path):
    """The fixture's company names carry markup. A name is data, and
    data from the SEC is printed, never rendered."""
    for view in (None, "Company", "Data"):
        markup = rendered_markup(_open(view))
        assert "<b>Holdings</b>" not in markup
    assert "&lt;b&gt;Holdings&lt;/b&gt;" in rendered_markup(_open())


def test_a_bank_is_left_out_of_a_recipe_that_does_not_describe_it(store_path):
    at = _open()
    assert "of the recipe applies to this kind of company" in page_text(at)
    tables = [b for b in rendered_markup(at).split('<div class="as-wrap">')
              if "vs equal" in b]
    assert len(tables) == 1, "expected exactly one ranking table"
    assert '<td class="tk">GROW</td>' in tables[0]
    assert '<td class="tk">BANK</td>' not in tables[0], (
        "a bank was ranked on a quality recipe that does not describe it"
    )
    assert "companies not ranked" in " ".join(e.label for e in at.expander)


def test_loading_a_preset_replaces_the_recipe(store_path):
    at = _open()
    at.selectbox(key="preset_choice").set_value("Magic formula")
    at = at.run()
    at.button(key="preset_load").click()
    at = at.run()
    assert not at.exception
    assert at.session_state["picks"] == ["ebit_yield", "roic"]
    assert at.session_state["recipe_name"] == "Magic formula"
    assert "Magic formula" in page_text(at)


def test_a_criterion_with_no_direction_asks_for_one_instead_of_failing(store_path):
    at = _open()
    at.session_state["picks"] = ["rd_intensity"]
    at.session_state["d::rd_intensity"] = None
    at = at.run()
    assert not at.exception
    assert "Say whether higher or lower is better" in page_text(at)


def test_an_empty_recipe_says_what_to_do(store_path):
    at = _open()
    at.session_state["picks"] = []
    at = at.run()
    assert not at.exception
    assert "Pick at least one criterion" in page_text(at)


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


def test_a_short_history_is_explained_rather_than_shown_as_blanks(store_path):
    at = _open("Company")
    at.selectbox(key="stock").set_value("NEWB")
    at = at.run()
    assert not at.exception
    assert "Only 1 fiscal years are on file" in page_text(at)


def test_holdings_are_read_against_the_recipe(store_path):
    at = _open("Portfolio")
    at.text_area(key="holdings").set_value("GROW 60\nFLAT 40\nZZZZ 5\n<x> 1")
    at = at.run()
    assert not at.exception
    text = page_text(at)
    assert "Portfolio score" in text
    assert "ZZZZ" in text and "Not in the universe" in text
    assert "Not tickers" in text
    assert "<x>" not in rendered_markup(at)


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


def test_the_data_view_says_what_is_not_loaded(store_path):
    text = page_text(_open("Data"))
    assert "Price history" in text and "Not loaded" in text
    assert "MASSIVE_API_KEY" in text
    assert "not GICS" in text
    assert "point-in-time" in text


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


def test_the_app_never_calls_a_model():
    """A screen that cost money per click would be used once."""
    import ast

    root = pathlib.Path(APP).parent
    offenders = []
    for path in [pathlib.Path(APP), *(root / "asset_screener").rglob("*.py")]:
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            names = []
            if isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom):
                names = [node.module or ""]
            if any(n.startswith(("anthropic", "asset_researcher.llm")) for n in names):
                offenders.append(path.name)
    assert not offenders, f"model imports in {offenders}"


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
    at = _open()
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
    at = _open()
    at.session_state["picks"] = ["revenue_cagr_5y"]
    at.session_state["filters"] = [
        {"criterion": "revenue_cagr_5y", "op": ">", "value": 0.03, "upper": None},
    ]
    at = at.run()
    assert not at.exception
    table = next(b for b in rendered_markup(at).split('<div class="as-wrap">')
                 if "vs equal" in b)
    assert '<td class="tk">GROW</td>' in table and '<td class="tk">STDY</td>' in table
    assert '<td class="tk">FLAT</td>' not in table
    assert "Fails the filter on Revenue growth, 5-year" in page_text(at)
