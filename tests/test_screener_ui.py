"""The screen's view layer: what it prints, and that it escapes it."""

from __future__ import annotations

import re

from asset_screener.ui import charts, fmt, theme
from asset_screener.ui import components as ui


def test_figures_follow_published_research_conventions():
    assert fmt.value(0.1234, "pct") == "12.3%"
    assert fmt.value(-0.332, "pct") == "(33.2%)", "negatives in parentheses"
    assert fmt.value(18.04, "x") == "18.0x"
    assert fmt.value(4.963e12, "usd") == "$4.96T"
    assert fmt.value(-3.38e10, "usd") == "($33.8B)"
    assert fmt.value(7.0, "score") == "7" and fmt.value(-2.52, "score") == "(2.52)"
    assert fmt.value(36.5, "days") == "36" or fmt.value(36.5, "days") == "37"
    assert fmt.value(3, "count") == "3"


def test_an_absent_value_is_a_dash_never_a_word_from_the_interpreter():
    for nothing in (None, float("nan"), float("inf"), "text"):
        assert fmt.value(nothing, "pct") == fmt.MISSING
    assert fmt.score(None) == fmt.MISSING and fmt.share(None) == fmt.MISSING
    assert "nan" not in fmt.value(float("nan"), "x").lower()


def test_a_typed_filter_threshold_is_converted_to_the_panels_units():
    assert fmt.to_filter_value(15, "pct") == 0.15
    assert fmt.to_filter_value(2, "usd") == 2e9
    assert fmt.to_filter_value(3.5, "x") == 3.5


def test_everything_printed_is_escaped():
    hostile = '<script>alert(1)</script>"&'
    for markup in (
        ui.topbar(hostile), ui.head(hostile, hostile, hostile),
        ui.family(hostile), ui.stats([(hostile, hostile, hostile)]),
        ui.closing([hostile]), ui.empty(hostile),
        ui.reference([(hostile, hostile)]),
        ui.library_table([{"label": hostile, "better": "higher",
                           "description": hostile, "formula": hostile,
                           "source": hostile, "coverage": hostile}]),
        ui.data_table([(hostile, hostile, hostile)]),
        ui.history_table([hostile], [(hostile, [hostile])]),
        ui.figure("<svg></svg>", hostile),
    ):
        assert "<script>" not in markup, markup[:120]
        assert "&lt;script&gt;" in markup


def test_control_characters_do_not_reach_the_page():
    assert "\x00" not in ui.head("a\x00b\x1fc") and "abc" in ui.head("a\x00b\x1fc")


def test_edgar_names_are_made_fit_to_print():
    assert ui.display_name("COSTCO WHOLESALE CORP /NEW") == "Costco Wholesale Corp"
    assert ui.display_name("Apple Inc.") == "Apple Inc."
    assert ui.display_name("FERGUSON ENTERPRISES INC. /DE/") == "Ferguson Enterprises Inc."


def test_markup_is_one_line_so_markdown_cannot_read_it_as_code():
    markup = ui.stats([("A", "1", "x"), ("B", "2", "")])
    assert "\n" not in markup


def test_every_chart_carries_a_title_and_a_description():
    """A chart with neither is an unlabeled image to a screen reader."""
    made = [
        charts.histogram([10, 20, 30, 90], {"AAPL": 55}),
        charts.bars([("Tech", 40.0), ("Banks", 10.0)], "By sector", reference=25),
        charts.columns([("FY2024", 5.0), ("FY2025", -2.0)], "Revenue"),
        charts.scatter([("A", 10, 90), ("B", 50, 50)], "Value", "Quality", {"A"}),
    ]
    for svg in made:
        assert svg.startswith("<svg") and svg.endswith("</svg>")
        assert "<title>" in svg and "<desc>" in svg
        assert 'role="img"' in svg


def test_charts_with_nothing_to_draw_draw_nothing():
    assert charts.histogram([]) == ""
    assert charts.bars([], "x") == ""
    assert charts.columns([], "x") == ""
    assert charts.scatter([], "x", "y") == ""
    assert "empty" in charts.strip(None)


def test_chart_labels_are_escaped():
    svg = charts.bars([("<b>x</b>", 5.0)], "<i>t</i>")
    assert "<b>" not in svg and "<i>" not in svg


def test_a_standing_stays_on_its_track():
    assert "left:100.0%" in charts.strip(250)
    assert "left:0.0%" in charts.strip(-5)


def test_the_screen_declares_no_colours_or_fonts_of_its_own():
    """It wears the shared shell. A hex colour or a font family here
    would be the start of a second design system."""
    css = theme.stylesheet()
    assert not re.findall(r"#[0-9a-fA-F]{3,8}\b", css), "a colour that is not a token"
    assert "rgb(" not in css and "hsl(" not in css
    families = {
        f.replace("!important", "").strip()
        for f in re.findall(r"font-family:\s*([^;]+);", css)
    }
    assert families <= {"var(--sans)", "var(--mono)", "var(--shell-display)"}
    assert css.startswith("<style>") and css.endswith("</style>")
    assert "<link" not in css, "the host's sanitiser drops a sheet that carries one"


def test_the_stylesheet_uses_only_tokens_the_shell_defines():
    from asset_researcher.ui import theme as shell

    declared = set(re.findall(r"(--[a-z0-9-]+)\s*:", shell.stylesheet()))
    used = set(re.findall(r"var\((--[a-z0-9-]+)\)", theme.stylesheet()))
    assert used <= declared, sorted(used - declared)


def test_the_ranking_table_marks_what_does_not_apply():
    from asset_screener.scoring import Pick, Recipe, score
    from tests.test_screener_scoring import panel

    p = panel({"q": {"A": 1, "B": 2, "C": 3}, "m": {"A": 5, "B": 6, "C": 7}},
              not_for={"m": {"A"}})
    result = score(p, Recipe(picks=[Pick("q", 3), Pick("m", 1)], min_coverage=0.5))
    markup = ui.rank_table(p, result)
    assert markup.count("<tr>") == 4  # a header row and three companies
    assert "n/a" in markup and "75% weight" in markup
    assert 'scope="col"' in markup and "<caption>" in markup
    assert ui.excluded_table(p, result).count("<tr>") == 1


def test_a_standing_is_printed_as_a_number_beside_its_mark():
    """Position on a track and a colour were the only reading. The figure
    is there now, so neither has to be judged by eye."""
    row = {"label": "Margin", "family": "", "value": "12.0%", "universe": 91.0,
           "sector": 20.0, "neutral": False, "not_applicable": False}
    html = ui.profile_table([row])
    assert '<span class="as-at good">91</span>' in html
    assert '<span class="as-at bad">20</span>' in html
    neutral = ui.profile_table([{**row, "neutral": True}])
    assert "as-at good" not in neutral and '<span class="as-at ">91</span>' in neutral


def test_a_table_that_scrolls_can_be_reached_from_the_keyboard():
    html = ui.profile_table([])
    assert 'class="as-wrap" tabindex="0" role="region" aria-label=' in html


def test_a_heading_carries_no_label_above_it():
    html = ui.head("Results", note="Ranked on your screen")
    assert "ar-brow" not in html and "<h2>Results</h2>" in html
    assert "<h1>Results</h1>" in ui.head("Results", level=1)


def test_the_scatter_names_the_companies_it_marks():
    svg = charts.scatter([("AAA", 90, 80), ("BBB", 10, 20)], "Growth", "Margin", {"AAA"})
    assert '<text class="mark-label"' in svg and ">AAA</text>" in svg
    assert ">BBB</text>" not in svg
    assert "Growth, standing (better" in svg and ">100</text>" in svg


def test_a_meter_in_the_ranking_takes_the_same_two_colours():
    assert 'class="as-meter good"' in ui._meter(80.0, "percentile")
    assert 'class="as-meter bad"' in ui._meter(10.0, "percentile")
    assert 'class="as-meter"' in ui._meter(50.0, "percentile")
    assert 'class="as-meter"' in ui._meter(2.5, "zscore"), "a z-score is not a standing"
