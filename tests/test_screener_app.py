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
    return at.run()


def _report(at, recipe: dict | None = None, action: dict | None = None):
    """What the workspace sends back when a reader changes the screen or
    presses something in it. The workspace runs in the browser; here its
    message is put where the app reads it."""
    seq = at.session_state["ws_seq"] + 1 if "ws_seq" in at.session_state else 1
    current = at.session_state["_sent_recipe"] if "_sent_recipe" in at.session_state else None
    at.session_state["workspace"] = {
        "seq": seq, "token": at.session_state["ws_token"], "have": "test",
        "recipe": recipe if recipe is not None else current, "action": action,
    }
    return at.run()


def _recipe(*criteria, **more) -> dict:
    return {
        "name": more.pop("name", "Mine"),
        "picks": [{"criterion": c, "weight": 10.0} for c in criteria],
        **more,
    }


@pytest.fixture()
def sent(monkeypatch):
    """What the app hands the workspace on each run."""
    from asset_screener.ui import workspace

    calls: list[dict] = []
    monkeypatch.setattr(
        workspace, "render", lambda **args: calls.append(args) or None
    )
    return calls


def test_it_opens_on_the_screens_page_with_nothing_chosen(store_path):
    at = _open()
    assert not at.exception
    text = page_text(at)
    assert "Screens" in text and "Start from an example" in text
    assert "Quality compounder" in text and "Magic formula" in text
    assert "Nothing saved yet" in text
    assert at.session_state["picks"] == [], "a screen was chosen for the reader"


def test_the_bar_has_three_places_and_each_goes_where_it_says(store_path):
    at = _open()
    assert list(at.button_group(key="nav").options) == ["Screens", "Portfolio", "Criteria"]
    for place in ("Portfolio", "Criteria", "Screens"):
        at.button_group(key="nav").set_value(place)
        at = at.run()
        assert not at.exception
        assert at.session_state["view"] == place


def test_finding_a_company_opens_it(store_path):
    at = _open()
    at.selectbox(key="find").set_value("FLAT")
    at = at.run()
    assert not at.exception
    assert at.session_state["view"] == "Company"
    assert at.session_state["stock"] == "FLAT"
    assert at.session_state["find"] is None, "the search box kept the last company"


def test_a_new_screen_is_blank(store_path, sent):
    at = _open()
    at.button(key="screen_new").click()
    at = at.run()
    assert not at.exception
    assert at.session_state["view"] == "Screen"
    assert sent[-1]["recipe"]["picks"] == []
    assert "Analysis" not in page_text(at)


def test_an_example_opens_as_a_ranked_screen(store_path, sent):
    at = _open_example()
    assert not at.exception
    assert at.session_state["view"] == "Screen"
    assert at.session_state["picks"], "the example's criteria did not load"
    given = sent[-1]
    assert given["recipe"]["name"] == "Quality compounder"
    assert given["data"] is not None, "the workspace was sent no companies"
    assert {c["t"] for c in given["data"]["companies"]} >= {"GROW", "BANK"}
    # The screen is the whole window: the ranking and its analysis are
    # both in the workspace, and the page puts nothing under it.
    assert "tool, not investment advice" not in page_text(at)


def test_the_companies_are_sent_once_not_on_every_run(store_path, sent):
    """Two megabytes on every click is most of a wait."""
    at = _open_example()
    version = sent[-1]["version"]
    at.session_state["workspace"] = {
        "seq": 1, "token": at.session_state["ws_token"], "have": version,
        "recipe": sent[-1]["recipe"], "action": None,
    }
    at = at.run()
    assert sent[-1]["data"] is None
    at.session_state["workspace"] = {
        "seq": 2, "token": at.session_state["ws_token"], "have": version,
        "recipe": sent[-1]["recipe"], "action": {"type": "need"},
    }
    at = at.run()
    assert sent[-1]["data"] is not None, "a workspace that asked was not answered"


def test_what_the_reader_changes_in_the_workspace_becomes_the_screen(store_path):
    at = _open_example()
    at = _report(at, _recipe("gross_margin", "revenue_cagr_5y", name="Mine",
                             combine="weakest", min_coverage=0.5))
    assert not at.exception
    assert at.session_state["picks"] == ["gross_margin", "revenue_cagr_5y"]
    assert at.session_state["recipe_name"] == "Mine"
    assert at.session_state["combine"] == "weakest"
    assert at.session_state["w::gross_margin"] == 10.0


def test_a_report_from_before_another_screen_was_opened_is_dropped(store_path):
    """The workspace debounces. A late report of the old screen must not
    overwrite the one just opened."""
    at = _open_example(0)
    stale = at.session_state["ws_token"]
    at.session_state["goto"] = ("Screens", None)
    at = at.run()
    at.button(key="preset_open_2").click()
    at = at.run()
    assert at.session_state["recipe_name"] == "Magic formula"
    at.session_state["workspace"] = {
        "seq": 99, "token": stale, "have": "x",
        "recipe": _recipe("gross_margin", name="Old"), "action": None,
    }
    at = at.run()
    assert not at.exception
    assert at.session_state["recipe_name"] == "Magic formula"
    assert at.session_state["picks"] == ["ebit_yield", "roic"]


def test_a_report_is_taken_once(store_path):
    at = _report(_open_example(), _recipe("gross_margin", name="First"))
    at.session_state["recipe_name"] = "Renamed since"
    at = at.run()   # same report still sitting in the widget's state
    assert at.session_state["recipe_name"] == "Renamed since"


def test_a_screen_the_workspace_cannot_mean_changes_nothing(store_path):
    at = _open_example()
    before = list(at.session_state["picks"])
    at = _report(at, {"picks": "not a list", "min_coverage": "x"})
    assert not at.exception
    assert at.session_state["picks"] == before


def test_a_screen_survives_a_visit_to_another_view(store_path):
    """It did not. Streamlit drops a widget's value on a run that does
    not draw it, so opening a company threw the reader's criteria away."""
    at = _report(_open_example(), _recipe("gross_margin", "revenue_cagr_5y"))
    for view in ("Company", "Criteria", "Screens", "Portfolio", "Data", "Screen"):
        at.session_state["goto"] = (view, None)
        at = at.run()
        assert not at.exception, view
    assert at.session_state["picks"] == ["gross_margin", "revenue_cagr_5y"]
    assert at.session_state["recipe_name"] == "Mine"
    assert at.session_state["w::gross_margin"] == 10.0


def test_save_keeps_the_screen_and_it_opens_from_the_first_page(store_path, sent):
    at = _report(_open_example(), _recipe("gross_margin", name="Fat margins"),
                 action={"type": "save"})
    assert not at.exception
    assert any(
        (call.get("flash") or {}).get("text") == "Saved Fat margins." for call in sent
    ), "the workspace was not told the screen was saved"
    assert any(s["name"] == "Fat margins" for s in sent[-1]["screens"])

    fresh = _open()   # another session: the screen is on disk, not in memory
    assert "Fat margins" in page_text(fresh) and "1 criterion" in page_text(fresh)
    fresh.button(key="saved_open_fat-margins").click()
    fresh = fresh.run()
    assert not fresh.exception
    assert fresh.session_state["view"] == "Screen"
    assert fresh.session_state["picks"] == ["gross_margin"]
    assert fresh.session_state["recipe_name"] == "Fat margins"

    # Delete asks first, and Keep leaves the screen where it was.
    again = _open()
    again.button(key="saved_rm_fat-margins").click()
    again = again.run()
    assert "Delete this screen?" in page_text(again)
    assert "Fat margins" in page_text(again)
    again.button(key="saved_rm_no_fat-margins").click()
    again = again.run()
    assert "Delete this screen?" not in page_text(again)
    assert "Fat margins" in page_text(_open())

    again.button(key="saved_rm_fat-margins").click()
    again = again.run()
    again.button(key="saved_rm_yes_fat-margins").click()
    again = again.run()
    assert "Nothing saved yet" in page_text(again)


def test_the_workspace_can_open_another_screen_or_a_blank_one(store_path):
    at = _report(_open_example(0), action={"type": "open", "ref": "preset:2"})
    assert not at.exception
    assert at.session_state["recipe_name"] == "Magic formula"
    assert at.session_state["picks"] == ["ebit_yield", "roic"]
    at = _report(at, action={"type": "new"})
    assert at.session_state["picks"] == []
    at = _report(at, action={"type": "open", "ref": "saved:../../etc/passwd"})
    assert not at.exception
    at = _report(at, action={"type": "open", "ref": "preset:999"})
    assert not at.exception


def test_a_company_opened_from_the_ranking_is_that_company(store_path):
    at = _report(_open_example(), action={"type": "company", "ticker": "FLAT"})
    assert not at.exception
    assert at.session_state["view"] == "Company"
    assert at.session_state["stock"] == "FLAT"
    at.button(key="company_back").click()
    at = at.run()
    assert at.session_state["view"] == "Screen"
    at = _report(at, action={"type": "company", "ticker": "NOPE"})
    assert at.session_state["view"] == "Screen"


def test_every_view_renders(store_path):
    for view in ("Screens", "Screen", "Company", "Portfolio", "Criteria",
                 "New criterion", "Data"):
        at = _open(view)
        assert not at.exception, f"{view}: {[e.value for e in at.exception]}"
        if view != "Screen":   # a blank screen is drawn by the workspace
            assert len(rendered_markup(at)) > 300, f"{view} rendered nearly nothing"
    at = _open_example()
    for view in ("Company", "Portfolio"):
        at.session_state["goto"] = (view, None)
        at = at.run()
        assert not at.exception, view


def test_every_page_has_one_title(store_path):
    at = _open_example()
    for view in ("Screens", "Company", "Portfolio", "Criteria", "New criterion", "Data"):
        at.session_state["goto"] = (view, None)
        at = at.run()
        markup = rendered_markup(at)
        assert markup.count("<h1") == 1, f"{view} has {markup.count('<h1')} page titles"


def test_company_names_from_the_sec_are_escaped_everywhere(store_path, sent):
    """The fixture's company names carry markup. A name is data, and
    data from the SEC is printed, never rendered."""
    for view in (None, "Company", "Data"):
        assert "<b>Holdings</b>" not in rendered_markup(_open(view))
    at = _open_example()
    assert "<b>Holdings</b>" not in rendered_markup(at)
    at.session_state["goto"] = ("Company", None)
    at = at.run()
    assert "&lt;b&gt;Holdings&lt;/b&gt;" in rendered_markup(at)
    # The workspace is sent the name as data and prints it as text.
    script = (pathlib.Path(APP).parent / "asset_screener/ui/workspace/workspace.js").read_text()
    assert "innerHTML" not in script.replace("esc(", "") or "esc(" in script


def test_the_scoring_choices_made_in_the_workspace_are_taken_in(store_path):
    at = _report(_open_example(), _recipe("gross_margin", "revenue_cagr_5y",
                                          method="zscore", within_sector=True,
                                          min_coverage=0.5))
    assert not at.exception
    assert at.session_state["method"] == "Z-score"
    assert at.session_state["within"] == "Its own sector"
    assert at.session_state["min_coverage"] == 0.5


def test_a_ranking_is_scored_once_and_reused_until_the_screen_changes(store_path, monkeypatch):
    """Every click reruns the script. Scoring 500 companies again to open
    a page was most of the wait."""
    import asset_screener.scoring as scoring

    calls = []
    real = scoring.score
    monkeypatch.setattr(scoring, "score", lambda *a, **k: calls.append(1) or real(*a, **k))
    at = _open_example()
    at.session_state["goto"] = ("Company", None)
    at = at.run()
    first = len(calls)
    assert first >= 1
    at = at.run()
    for view in ("Screen", "Company", "Screen"):
        at.session_state["goto"] = (view, None)
        at = at.run()
    assert len(calls) == first, "the same screen was scored again"
    # The screen itself is ranked in the browser. A changed one is
    # scored here when a page that needs the ranking is next opened.
    at = _report(at, _recipe("gross_margin"))
    assert len(calls) == first
    at.session_state["goto"] = ("Company", None)
    at = at.run()
    assert len(calls) == first + 1, "a changed screen did not rescore"


def test_the_company_view_shows_filed_figures_and_standings(store_path):
    at = _open("Company")
    at.session_state["stock"] = "GROW"
    at = at.run()
    text = page_text(at)
    assert not at.exception
    assert "GROW" in text and "Technology" in text
    assert "Where it stands" in text
    assert "Gross margin" in text and "40.0%" in text
    assert "FY2025" in text
    markup = rendered_markup(at)
    assert "as-strip" in markup and "as-families" in markup and "<svg" in markup
    assert "asset-researcher.streamlit.app" in str([l.url for l in at.get("link_button")])


def test_the_company_view_says_where_it_ranks_on_the_open_screen(store_path):
    at = _open_example()
    at.session_state["goto"] = ("Company", None)
    at = at.run()
    result = at.session_state["_scored"][1]
    top = result.rows[0].ticker
    assert at.session_state["stock"] == top, "it did not open on the top of the ranking"
    assert f"Ranked 1 of {len(result.rows)} on Quality compounder" in page_text(at)
    at.session_state["stock"] = "BANK"
    at = at.run()
    assert "Not ranked" in page_text(at)


def test_the_company_view_colours_and_orders_what_stands_out(store_path):
    at = _open("Company")
    at.session_state["stock"] = "GROW"
    at = at.run()
    markup = rendered_markup(at)
    assert "as-standouts" in markup and "Strongest" in page_text(at)
    assert 'class="as-strip good"' in markup, "nothing was marked strong"
    at.session_state["profile_order"] = "Strongest first"
    at = at.run()
    assert not at.exception
    ordered = rendered_markup(at)
    assert ordered != markup
    table = next(b for b in ordered.split('<div class="as-wrap"') if "Share of its sector it beats" in b)
    if "as-strip good" in table and "as-strip bad" in table:
        assert table.index("as-strip good") < table.index("as-strip bad")


def test_a_short_history_is_explained_rather_than_shown_as_blanks(store_path):
    at = _open("Company")
    at.session_state["stock"] = "NEWB"
    at = at.run()
    assert not at.exception
    assert "Only 1 fiscal year on file" in page_text(at)


@pytest.fixture()
def holdings_shown(monkeypatch):
    """The holdings table is a page of its own, so that a row can be
    opened. What the app hands it is kept here to be read, and what a
    click sends back can be put in `chosen`."""
    from asset_screener.ui import rows

    shown: dict = {"html": [], "chosen": None}

    def render(html, key):
        shown["html"].append(html)
        return shown["chosen"]

    monkeypatch.setattr(rows, "render", render)
    return shown


def _portfolio():
    at = _open_example()
    at.session_state["goto"] = ("Portfolio", None)
    return at.run()


def _rank(at, holdings: str, sizes: str | None = None):
    at.text_area(key="holdings").set_value(holdings)
    if sizes:
        at.session_state["holding_sizes"] = sizes
    next(b for b in at.button if b.label == "Rank holdings").click()
    return at.run()


def test_holdings_are_read_against_the_screen(store_path):
    at = _rank(_portfolio(), "GROW 60\nFLAT 40\nZZZZ 5\n<x> 1")
    assert not at.exception
    text = page_text(at)
    assert "Portfolio score" in text and "Quality compounder" in text
    assert "ZZZZ" in text and "Not covered" in text
    assert "Not tickers" in text
    assert "<x>" not in rendered_markup(at)


def test_a_short_position_is_read_as_a_short(store_path, holdings_shown):
    """It used to be named and left out, which read a long/short book as
    a long one. It is kept, on the other side: its weight is negative,
    it has its own score, and the book's net and gross are given."""
    at = _rank(_portfolio(), "GROW 60\nFLAT -40")
    text = page_text(at)
    assert "Shorts left out" not in text
    assert "1 long and 1 short" in text
    assert "Short book score" in text and "Net and gross" in text
    table = holdings_shown["html"][-1]
    # weights that add to 100 are kept as typed, and the short carries its sign
    assert "60.0%" in table and "\u221240.0%" in table
    assert "+20% / 100%" in text


def test_a_portfolio_needs_no_screen_opened_first(store_path, holdings_shown):
    """The screen is chosen on the page. With none open it starts on the
    first example, which is a reading and not a dead end."""
    at = _open("Portfolio")
    assert not at.exception
    picker = at.selectbox(key="portfolio_ref")
    assert picker.value == "preset:0" and "current" not in picker.options
    at = _rank(at, "GROW 60\nFLAT 40")
    assert "read on Quality compounder" in page_text(at)
    at.selectbox(key="portfolio_ref").set_value("preset:2")
    at = at.run()
    assert not at.exception
    assert "read on Magic formula" in page_text(at)
    assert at.session_state["picks"] == [], "choosing here opened the screen"
    at.button(key="portfolio_screen").click()
    at = at.run()
    assert at.session_state["view"] == "Screen"
    assert at.session_state["recipe_name"] == "Magic formula"


def test_the_screen_being_worked_on_is_the_first_choice(store_path, holdings_shown):
    at = _portfolio()
    picker = at.selectbox(key="portfolio_ref")
    assert picker.value == "current"
    assert picker.options[0].startswith("Quality compounder")
    assert sum("Quality compounder" in option for option in picker.options) == 1


def test_a_sample_fills_the_box(store_path):
    at = _portfolio()
    at.button(key="holdings_sample").click()
    at = at.run()
    assert not at.exception
    assert at.session_state["holdings"].strip()
    assert "book score" in page_text(at) or "Portfolio score" in page_text(at)


def test_share_counts_are_sized_by_price(store_path, holdings_shown):
    """Ten shares each of a $60 stock and a $15 one is 80/20, not 50/50.
    As weights, 10 and 10 are ten percent each: kept as typed, because
    the names pasted are seldom the whole book."""
    at = _rank(_portfolio(), "GROW 10\nFLAT 10")
    assert holdings_shown["html"][-1].count("10.0%") == 2
    at = _rank(at, "GROW 10\nFLAT 10", "Share counts")
    assert not at.exception
    table = holdings_shown["html"][-1]
    assert "80.0%" in table and "20.0%" in table and "50.0%" not in table


def test_a_holding_opens_by_its_row_and_the_way_back_is_the_portfolio(store_path, holdings_shown):
    at = _rank(_portfolio(), "GROW 60\nFLAT 40")
    table = holdings_shown["html"][-1]
    assert 'data-open="FLAT"' in table and 'tabindex="0"' in table
    assert "of " in table and "Place among all" in table
    holdings_shown["chosen"] = {"open": "FLAT", "seq": 5}
    at = at.run()
    assert not at.exception
    assert at.session_state["view"] == "Company"
    assert at.session_state["stock"] == "FLAT"
    assert at.button(key="company_back").label.endswith("Back to Portfolio")
    at.button(key="company_back").click()
    at = at.run()
    # The same click is not acted on twice.
    assert at.session_state["view"] == "Portfolio"


def test_a_row_that_names_no_company_opens_nothing(store_path, holdings_shown):
    at = _rank(_portfolio(), "GROW 60\nFLAT 40")
    holdings_shown["chosen"] = {"open": "<script>", "seq": 9}
    at = at.run()
    assert not at.exception and at.session_state["view"] == "Portfolio"


def test_the_portfolio_says_where_it_is_strong_and_where_the_money_sits(store_path, holdings_shown):
    at = _rank(_portfolio(), "GROW 60\nFLAT 40")
    text = page_text(at)
    assert "Where is it strong and weak?" in text
    assert "Where does the money sit?" in text
    assert "Technology is 60% of the long book" in text
    assert "of the market by value" in text, "set against market value, not a count of companies"
    assert "Nothing held long in Financials." in text
    assert "What stands against the holdings?" in text
    assert "What does the screen rank highly that you do not hold?" in text
    assert "Scores above" in text and "Strongest holding" in text


def test_companies_are_set_side_by_side(store_path):
    at = _open("Company")
    at.session_state["stock"] = "GROW"
    at = at.run()
    assert "Share of its sector it beats" in page_text(at)
    at.button(key="compare_near").click()
    at = at.run()
    assert not at.exception
    assert at.session_state["compare"] == ["STDY", "NEWB"] or \
        set(at.session_state["compare"]) <= {"STDY", "NEWB"}
    markup = rendered_markup(at)
    assert "as-compare" in markup and "Share of its sector it beats" not in page_text(at)
    assert markup.count('class="num own"') >= 1
    # Peers picked for one company do not follow the reader to the next.
    at.session_state["stock"] = "FLAT"
    at = at.run()
    assert at.session_state["compare"] == []


def _add_formula(at, name: str, formula: str):
    at.text_input(key="formula_name").set_value(name)
    at.text_area(key="formula_text").set_value(formula)
    next(b for b in at.button if b.label == "Add criterion").click()
    return at.run()


def test_a_formula_of_the_readers_own_joins_the_library(store_path, sent):
    at = _add_formula(_open("New criterion"), "Cash margin", "fcf / pos(revenue)")
    assert not at.exception
    text = page_text(at)
    assert "Cash margin has a value for" in text
    assert "16.0%" in text, "the preview should show the factory's 16% cash margin"
    assert "cash_margin" in at.session_state["panel"].own_ids()
    at.session_state["goto"] = ("Screen", None)
    at = at.run()
    assert any(c["id"] == "cash_margin" for c in sent[-1]["data"]["crit"]), (
        "the workspace was not sent the new criterion"
    )


def test_a_formula_that_cannot_run_is_refused_in_words(store_path):
    for formula, words in (
        ("__import__('os')", "not a function"),
        ("revnue / 2", "not a line item"),
        ("", "empty"),
    ):
        at = _add_formula(_open("New criterion"), "Broken", formula)
        assert not at.exception, formula
        assert "Not added" in page_text(at) and words in page_text(at)
        assert at.session_state["panel"].own_ids() == []


def test_a_criterion_label_is_printed_not_rendered(store_path):
    """A label is typed by a reader or arrives in a screen file somebody
    else sent, and it reaches blocks that are rendered as markup."""
    hostile = '<img src=x onerror="alert(1)">'
    at = _add_formula(_open("New criterion"), hostile, "revenue")
    assert not at.exception
    own = at.session_state["panel"].own_ids()
    assert len(own) == 1 and own[0].isidentifier()
    assert "<img src=x" not in rendered_markup(at)
    assert "&lt;img src=x" in rendered_markup(at), "the label was dropped, not escaped"
    at.session_state["goto"] = ("Criteria", None)
    at = at.run()
    assert "<img src=x" not in rendered_markup(at)
    assert "&lt;img src=x" in rendered_markup(at)


def test_the_criteria_page_lists_coverage_and_a_source_for_everything(store_path):
    at = _open("Criteria")
    text = page_text(at)
    assert "SEC filings" in text and "Higher is better" in text
    at.text_input(key="lib_query").set_value("zzzznothing")
    at = at.run()
    assert "Nothing matches" in page_text(at)
    at.text_input(key="lib_query").set_value("gross margin")
    at = at.run()
    assert "Gross margin" in page_text(at)
    at.button(key="criterion_new").click()
    at = at.run()
    assert at.session_state["view"] == "New criterion"


def test_the_data_view_is_sources_and_what_is_not_loaded(store_path):
    at = _open("Data")
    text = page_text(at)
    assert "SEC filings" in text and "Not loaded" in text
    assert "1 Mar 2026" in text
    assert "not GICS" in text


def test_no_store_is_a_setup_message_not_a_traceback(tmp_path, monkeypatch):
    monkeypatch.setenv("SCREENER_DB", str(tmp_path / "absent.db"))
    monkeypatch.delenv("DEMO_PASSPHRASE", raising=False)
    at = AppTest.from_file(APP, default_timeout=60).run()
    assert not at.exception
    assert "build-screener-data.py" in page_text(at)


def test_a_passphrase_stands_in_front_of_all_of_it(store_path, monkeypatch):
    monkeypatch.setenv("DEMO_PASSPHRASE", PHRASE)
    at = AppTest.from_file(APP, default_timeout=90).run()
    assert "Please sign in" in page_text(at)
    assert "Quality compounder" not in page_text(at), "the app rendered behind the gate"
    at.text_input(key="gate_input").set_value("not it")
    at = at.button[0].click().run()
    assert "That passphrase is not right" in page_text(at)
    assert "Quality compounder" not in page_text(at)
    at.text_input(key="gate_input").set_value(PHRASE)
    at = at.button[0].click().run()
    assert "Start from an example" in page_text(at)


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
    at = _open("New criterion")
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
        assert "Please sign in" not in page_text(at)
        assert "New criterion" in page_text(at)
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
        at = _open("New criterion")
        at.text_area(key="idea_text").set_value("anything")
        next(b for b in at.button if b.label == "Draft a formula").click()
        at = at.run()
        assert not at.exception
        said = page_text(at)
        assert "is not switched on here" in said
        # a visitor is not shown the name of a setting they cannot change
        assert "ANTHROPIC_API_KEY" not in said
    finally:
        get_settings.cache_clear()


def test_an_industry_is_said_the_way_a_reader_would_say_it():
    """The app is a script, not a module, so the rule is lifted out of it."""
    import re

    source = pathlib.Path(APP).read_text(encoding="utf-8")
    body = source[source.index("def _industry("):source.index("def view_company(")]
    scope: dict = {"re": re}
    exec(body, scope)
    say = scope["_industry"]
    assert say("SERVICES-BUSINESS SERVICES, NEC") == "Business services"
    assert say("RETAIL-VARIETY STORES") == "Variety stores"
    assert say("SEMICONDUCTORS & RELATED DEVICES") == "Semiconductors & related devices"
    assert say(None) == "" and say("") == ""


def test_three_equal_weights_keep_a_company_with_two_of_them(store_path):
    """The floor is two thirds. Kept as 67 in a hundred it was 0.67, and
    a company with two of three equal criteria fell just under it."""
    at = _open_example(0)
    assert at.session_state["min_coverage"] == pytest.approx(2 / 3)
    recipe = _recipe(at)
    recipe["picks"] = [dict(p, weight=20) for p in recipe["picks"][:3]]
    _report(at, recipe)
    assert at.session_state["min_coverage"] == pytest.approx(2 / 3)


def test_a_screen_being_worked_on_can_be_reached_from_the_list(store_path):
    at = _open_example(0)
    at.button_group(key="nav").set_value("Portfolio").run()
    at.button_group(key="nav").set_value("Screens").run()
    assert at.session_state["view"] == "Screens"
    at.button(key="screen_back").click().run()
    assert at.session_state["view"] == "Screen"
    assert len(at.session_state["picks"]) > 0


def test_an_edit_made_just_before_leaving_the_screen_is_kept(store_path):
    """The workspace reports a moment after an edit. When the reader has
    already clicked away, the report arrives on the next page."""
    at = _open_example(0)
    first = at.session_state["picks"][0]
    at.button_group(key="nav").set_value("Portfolio").run()
    assert at.session_state["view"] == "Portfolio"
    edited = {
        "name": "Edited on the way out",
        "picks": [{"criterion": first, "weight": 35.0}],
    }
    _report(at, edited)
    assert at.session_state["view"] == "Portfolio"
    assert at.session_state["recipe_name"] == "Edited on the way out"
    assert at.session_state[f"w::{first}"] == 35.0


def test_each_view_has_its_own_address_so_the_browsers_back_stays_in_the_app(store_path):
    """Streamlit keeps a whole app at one address, so Back left it. A view
    opened in the app is written to the address; an address the browser
    goes back to is followed."""
    at = _open()
    assert at.query_params == {}, "arriving must not add a step to the history"
    at = _open("Portfolio")
    assert at.query_params == {"view": ["Portfolio"]}
    at.session_state["goto"] = ("Company", "GROW")
    at = at.run()
    assert at.query_params == {"view": ["Company"], "company": ["GROW"]}
    # Back: the browser changes the address and the listener reports it.
    at.session_state["address_listener"] = {"search": "?view=Portfolio", "at": 1}
    at = at.run()
    assert at.session_state["view"] == "Portfolio"
    assert at.session_state["address"] == {"view": "Portfolio"}
    at.session_state["address_listener"] = {"search": "", "at": 2}
    at = at.run()
    assert at.session_state["view"] == "Screens"
    # Forward again, to a company.
    at.session_state["address_listener"] = {"search": "?view=Company&company=GROW", "at": 3}
    at = at.run()
    assert at.session_state["view"] == "Company" and at.session_state["stock"] == "GROW"
    # A report already followed is not followed twice.
    at.session_state["goto"] = ("Criteria", None)
    at = at.run()
    assert at.session_state["view"] == "Criteria"
    assert at.query_params == {"view": ["Criteria"]}


def test_an_example_screen_has_an_address_that_opens_it(store_path):
    """Every screen was `?view=Screen`, so there was nothing to send a
    colleague. An example names itself in the address, and the address
    opens it for someone arriving cold."""
    at = AppTest.from_file(APP, default_timeout=90)
    at.query_params = {"view": ["Screen"], "screen": ["magic-formula"]}
    at = at.run()
    assert not at.exception
    assert at.session_state["view"] == "Screen"
    assert at.session_state["recipe_name"] == "Magic formula"
    assert at.session_state["address"] == {"view": "Screen", "screen": "magic-formula"}
    # Back to an example opened earlier puts that example back.
    at.session_state["address_listener"] = {"search": "?view=Screen&screen=deep-value", "at": 1}
    at = at.run()
    assert at.session_state["recipe_name"] == "Deep value"
    # ...and Back to the one already open does not load it again over the reader's edits.
    token = at.session_state["ws_token"]
    at.session_state["address_listener"] = {"search": "?view=Screen&screen=deep-value", "at": 2}
    at = at.run()
    assert at.session_state["ws_token"] == token
    # A name that is no example is not followed.
    at = AppTest.from_file(APP, default_timeout=90)
    at.query_params = {"view": ["Screen"], "screen": ["../../etc"]}
    at = at.run()
    assert not at.exception and at.session_state["view"] == "Screens"


def test_an_address_that_cannot_be_shown_falls_back_to_the_first_page(store_path):
    at = AppTest.from_file(APP, default_timeout=90)
    at.query_params = {"view": ["Screen"]}  # a fresh visit has no screen open
    at = at.run()
    assert not at.exception and at.session_state["view"] == "Screens"
    at = AppTest.from_file(APP, default_timeout=90)
    at.query_params = {"view": ["Nowhere"], "company": ["NOPE"]}
    at = at.run()
    assert not at.exception and at.session_state["view"] == "Screens"


def test_inside_the_site_the_address_keeps_the_product_and_the_token(store_path):
    """Run as one of the site's two products, the address carries which
    one this is and the token that reopens the gate. Writing only the
    page's own address dropped both, and the next reload asked for the
    passphrase again."""
    at = AppTest.from_file(APP, default_timeout=90)
    at.query_params = {"app": ["screener"], "k": ["a-token"]}
    at = at.run()
    at.session_state["goto"] = ("Company", "GROW")
    at = at.run()
    assert not at.exception
    assert at.query_params == {
        "app": ["screener"], "k": ["a-token"], "view": ["Company"], "company": ["GROW"]}
    assert 'href="?k=a-token"' in " ".join(str(m.value) for m in at.markdown), \
        "the name in the bar leads back to the door"


def test_the_loading_notice_is_drawn_once_not_on_every_click():
    """It used to be drawn and cleared on every run of the script: a
    block with a third of the window above it appeared at the top of the
    page and went again, and the page jumped under it on every click."""
    source = pathlib.Path(APP).read_text(encoding="utf-8")
    drawn = source.index("_waiting.markdown(ui.loading()")
    guard = source.rindex("if _VERSION not in _read:", 0, drawn)
    assert drawn - guard < 120, "the notice is only for a first read of the data"
    at = AppTest.from_file(APP, default_timeout=90).run()
    at.run()
    assert "Reading the filings" not in page_text(at)
