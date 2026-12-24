"""The screen's view layer: what it prints, and that it escapes it."""

from __future__ import annotations

import re

from asset_screener.ui import charts, fmt, theme
from asset_screener.ui import components as ui


def test_figures_are_written_one_way():
    assert fmt.value(0.1234, "pct") == "12.3%"
    assert fmt.value(-0.332, "pct") == "\u221233.2%", "a minus sign, as the Analysis writes it"
    assert fmt.value(-0.000001, "pct") == "0.00%", "nothing has no sign"
    assert fmt.value(-0.0002, "pct") == "\u22120.02%", "a few hundredths of a percent is not 0.0%"
    assert fmt.value(18.04, "x") == "18.0x"
    assert fmt.value(4.963e12, "usd") == "$4.96T"
    assert fmt.value(-3.38e10, "usd") == "\u2212$33.8B"
    assert fmt.value(7.0, "score") == "7" and fmt.value(-2.52, "score") == "\u22122.52"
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
        ui.head(hostile, hostile, 1, hostile, (hostile, hostile)),
        ui.as_of(hostile), ui.status("error", hostile, hostile),
        ui.card(hostile, hostile, hostile), ui.families([(hostile, 50.0)]),
        ui.family(hostile), ui.stats([(hostile, hostile, hostile)]),
        ui.closing(hostile, hostile), ui.empty(hostile, hostile),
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


def test_every_form_of_the_state_suffix_comes_off_a_name():
    """EDGAR marks a filer's state, or a reused name, after a slash -
    and writes it five ways. Four of them reached the page."""
    assert ui.display_name("AMETEK INC/") == "Ametek Inc"
    assert ui.display_name("VERTEX PHARMACEUTICALS INC / MA") == "Vertex Pharmaceuticals Inc"
    assert ui.display_name("US BANCORP \\DE\\") == "US Bancorp"
    assert ui.display_name("WELLS FARGO & COMPANY/MN") == "Wells Fargo & Company"
    assert ui.display_name("INTERNATIONAL PAPER CO /NEW/") == "International Paper Co"


def test_a_name_filed_half_in_capitals_is_not_printed_shouting():
    assert ui.display_name("NEWMONT Corp /DE/") == "Newmont Corp"
    assert ui.display_name("Duke Energy CORP") == "Duke Energy Corp"
    assert ui.display_name("PROCTER & GAMBLE Co") == "Procter & Gamble Co"
    # Initials are left as the filer wrote them.
    assert ui.display_name("KKR & Co. Inc.") == "KKR & Co. Inc."
    assert ui.display_name("GE Vernova Inc.") == "GE Vernova Inc."


def test_initials_and_small_words_survive_the_change_of_case():
    assert ui.display_name("BANK OF AMERICA CORP /DE/") == "Bank of America Corp"
    assert ui.display_name("TJX COMPANIES INC /DE/") == "TJX Companies Inc"
    assert ui.display_name("AT&T INC.") == "AT&T Inc."
    assert ui.display_name("ROYAL CARIBBEAN CRUISES LTD") == "Royal Caribbean Cruises Ltd"


def test_names_no_rule_can_get_right_are_listed():
    assert ui.display_name("KLA CORP") == "KLA Corp"
    assert ui.display_name("EOG RESOURCES INC") == "EOG Resources Inc"
    assert ui.display_name("HORTON D R INC /DE/") == "D.R. Horton Inc"
    assert ui.display_name("MCDONALDS CORP") == "McDonald's Corp"
    assert ui.display_name("JPMORGAN CHASE & CO") == "JPMorgan Chase & Co"
    # A listed name is exact. One that only starts the same is not it.
    assert ui.display_name("KLA CORPORATE HOLDINGS") == "Kla Corporate Holdings"


def test_a_figure_read_from_the_fiscal_year_says_so():
    row = {"label": "Interest coverage", "family": "", "value": "29.7x",
           "universe": 60, "sector": 55, "neutral": False,
           "not_applicable": False, "yearly": True}
    assert "(last fiscal year)" in ui.profile_table([row])
    assert "(last fiscal year)" not in ui.profile_table([{**row, "yearly": False}])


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


SIZES = {"11px", "13px", "16px", "24px", "40px"}


def _rules() -> str:
    return theme._CSS


def test_every_colour_is_declared_once_in_the_tokens():
    """One white, one black, one blue, a green and a red. A hex value in
    a rule is a colour nobody decided on."""
    assert not re.findall(r"#[0-9a-fA-F]{3,8}\b", _rules())
    assert not re.findall(r"rgba?\(", _rules())
    declared = set(re.findall(r"(--[a-z0-9-]+)\s*:", theme.TOKENS))
    used = set(re.findall(r"var\((--[a-z0-9-]+)\)", _rules()))
    assert used <= declared, f"undeclared tokens: {sorted(used - declared)}"


def test_text_comes_in_five_sizes_and_two_families():
    sizes = set(re.findall(r"--t\d:\s*(\d+px)", theme.TOKENS))
    assert sizes == SIZES
    used = {v.replace(" !important", "").strip()
            for v in re.findall(r"font-size:\s*([^;]+);", _rules())}
    assert all(re.fullmatch(r"var\(--t[1-5]\)", v) for v in used), used
    families = set(re.findall(r"font-family:\s*([^;]+);", _rules()))
    assert families <= {"var(--ui)", "var(--display)"}


def test_the_workspace_uses_the_same_palette_and_scale():
    """The ranking is drawn in the browser from its own stylesheet. Two
    sheets that drift apart are two products."""
    import pathlib

    sheet = (pathlib.Path(theme.__file__).parent / "workspace" / "workspace.css").read_text()
    for token in ("--bg", "--ink", "--ink2", "--line", "--accent", "--good", "--bad"):
        ours = re.search(rf"{token}:\s*(#[0-9a-fA-F]+)", theme.TOKENS).group(1)
        theirs = re.search(rf"{token}:\s*(#[0-9a-fA-F]+)", sheet).group(1)
        assert _hex(ours) == _hex(theirs), token
    assert set(re.findall(r"font-size:\s*(\d+px)", sheet)) <= SIZES


def _hex(value: str) -> str:
    value = value.lstrip("#").lower()
    return "".join(c * 2 for c in value) if len(value) == 3 else value


def test_nothing_is_rounder_than_a_button_and_only_floating_things_cast_a_shadow():
    radii = set(re.findall(r"border-radius:\s*([^;]+);", _rules()))
    assert radii <= {"var(--r)", "var(--r-field)", "0", "2px", "1px",
                     "var(--r-field) !important", "var(--r) !important",
                     "0 !important"}, radii
    shadows = set(re.findall(r"box-shadow:\s*([^;]+);", _rules()))
    assert all(
        s.startswith(("none", "var(--float)", "inset 0 -2px 0")) for s in shadows
    ), shadows


def test_the_stylesheet_is_one_style_element_with_no_link():
    """The host drops a sheet that carries a <link>, and the page then
    renders unstyled with every test still green."""
    sheet = theme.stylesheet()
    assert sheet.startswith("<style>") and sheet.endswith("</style>")
    assert "<link" not in sheet and sheet.count("<style") == 1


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
    assert '<span class="as-at good">91%</span>' in html
    # The sector reading is a bar out from the middle, never a colour:
    # twenty of a hundred is thirty short of the middle, to the left.
    assert '<i style="left:20.0%;width:30.0%"></i></span><span class="as-at">20%</span>' in html
    assert "behind the middle" in html and "as-vs good" not in html
    ahead = ui.profile_table([{**row, "sector": 80.0}])
    assert '<i style="left:50.0%;width:30.0%"></i>' in ahead and "ahead of the middle" in ahead
    neutral = ui.profile_table([{**row, "neutral": True}])
    assert "as-at good" not in neutral and '<span class="as-at ">91%</span>' in neutral
    # Which way is better is said beside the name, or 27% reads as a mistake.
    assert "higher is better" in ui.profile_table([{**row, "better": "higher"}])
    assert "lower is better" in ui.profile_table([{**row, "better": "lower"}])
    assert "Share of all companies it beats" in html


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


def test_a_date_is_written_the_way_a_reader_writes_one():
    assert fmt.day("2026-12-22") == "22 Dec 2026"
    assert fmt.day("2026-03-01T09:30:00") == "1 Mar 2026"
    for junk in (None, "", "soon", "2026-13-01", "2026-00-10", "20261222"):
        assert fmt.day(junk) == "", junk


def test_a_score_is_shown_to_one_decimal_like_the_ranking():
    assert fmt.score(76.449) == "76.4"
    assert fmt.score(-1.234, "zscore") == "-1.23"


def test_a_group_score_with_no_data_is_a_dash_not_a_zero():
    html = ui.families([("Quality", 81.4), ("Insiders", None)])
    assert ">81%<" in html and 'class="none"' in html and ">0<" not in html
