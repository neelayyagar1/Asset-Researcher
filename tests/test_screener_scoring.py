"""Scoring: the arithmetic between a recipe and a ranking.

Built on a panel written out by hand, so every expected rank can be
checked by reading the numbers.
"""

from __future__ import annotations

import pytest

from asset_screener.engine import Panel
from asset_screener.library import Criterion
from asset_screener.scoring import (
    Filter, Pick, Recipe, RecipeError, percentile_ranks, score, standing,
    z_scores,
)
from asset_screener.store import CompanyRow


def panel(values: dict[str, dict[str, float | None]], sectors=None, models=None,
          better=None, not_for=None) -> Panel:
    tickers = sorted({t for col in values.values() for t in col})
    p = Panel(as_of="2026-03-01")
    p.companies = [
        CompanyRow(cik=i, ticker=t, name=f"{t} Inc",
                   sector=(sectors or {}).get(t, "Tech"),
                   statement_model=(models or {}).get(t, "standard"))
        for i, t in enumerate(tickers, 1)
    ]
    for cid, column in values.items():
        skip = set((not_for or {}).get(cid, ()))
        p.criteria[cid] = Criterion(
            id=cid, label=cid.title(), family="Quality", formula="x",
            unit="ratio", better=(better or {}).get(cid, "higher"),
        )
        p.values[cid] = {t: (None if t in skip else column.get(t)) for t in tickers}
        p.not_applicable[cid] = skip
    return p


FIVE = {"q": {"A": 10, "B": 20, "C": 30, "D": 40, "E": 50}}


def test_percentiles_are_mid_ranks_and_ties_share_one():
    ranks = percentile_ranks({"a": 1, "b": 2, "c": 2, "d": 3})
    assert ranks == {"a": 12.5, "b": 50.0, "c": 50.0, "d": 87.5}
    assert percentile_ranks({"only": 9}) == {"only": 50.0}
    assert percentile_ranks({}) == {}


def test_the_best_value_ranks_first_in_the_stated_direction():
    up = score(panel(FIVE), Recipe(picks=[Pick("q")]))
    assert [r.ticker for r in up.rows] == ["E", "D", "C", "B", "A"]
    down = score(panel(FIVE, better={"q": "lower"}), Recipe(picks=[Pick("q")]))
    assert [r.ticker for r in down.rows] == ["A", "B", "C", "D", "E"]


def test_a_recipe_can_overrule_a_criterions_direction():
    """The short screen ranks the MOST suspect first on criteria whose
    library direction is 'lower is better'."""
    result = score(panel(FIVE, better={"q": "lower"}),
                   Recipe(picks=[Pick("q", better="higher")]))
    assert result.rows[0].ticker == "E"


def test_a_neutral_criterion_needs_a_direction_before_it_ranks():
    p = panel(FIVE, better={"q": "neutral"})
    with pytest.raises(RecipeError, match="direction"):
        score(p, Recipe(picks=[Pick("q")]))
    assert score(p, Recipe(picks=[Pick("q", better="lower")])).rows[0].ticker == "A"


def test_weights_are_relative():
    values = {"x": {"A": 1, "B": 2, "C": 3}, "y": {"A": 3, "B": 2, "C": 1}}
    even = score(panel(values), Recipe(picks=[Pick("x", 1), Pick("y", 1)]))
    assert len({round(r.score, 6) for r in even.rows}) == 1
    tilted = score(panel(values), Recipe(picks=[Pick("x", 30), Pick("y", 10)]))
    assert [r.ticker for r in tilted.rows] == ["C", "B", "A"]
    same = score(panel(values), Recipe(picks=[Pick("x", 3), Pick("y", 1)]))
    assert [r.score for r in same.rows] == pytest.approx(
        [r.score for r in tilted.rows]
    )


def test_a_missing_value_is_never_a_low_score():
    """A is missing y. It is scored on x alone, renormalised, and its
    coverage says so - it is not ranked as the worst on y."""
    values = {"x": {"A": 9, "B": 1, "C": 5}, "y": {"A": None, "B": 5, "C": 9}}
    result = score(panel(values),
                   Recipe(picks=[Pick("x", 3), Pick("y", 1)], min_coverage=0.5))
    a = result.by_ticker()["A"]
    assert a.rank == 1 and a.coverage == 0.75
    assert a.parts["y"] is None


def test_too_little_of_the_recipe_means_not_ranked_and_says_why():
    values = {"x": {"A": 9, "B": 1}, "y": {"A": None, "B": 5}, "z": {"A": None, "B": 2}}
    result = score(panel(values), Recipe(picks=[Pick("x"), Pick("y"), Pick("z")]))
    assert [r.ticker for r in result.rows] == ["B"]
    assert "33%" in result.excluded["A"]


def test_a_recipe_that_mostly_does_not_describe_a_company_cannot_rank_it():
    """The fault this was written for: a quality screen built on return
    on capital, margins and leverage has little that describes a bank, a
    bank has data for the little there is, and every bank scored "fully
    covered" on a quarter of the recipe. A credit-card lender topped the
    compounder screen."""
    values = {
        "roic": {"BANK": 5, "A": 1, "B": 2, "C": 3},
        "margin": {"BANK": 5, "A": 1, "B": 2, "C": 3},
        "leverage": {"BANK": 5, "A": 1, "B": 2, "C": 3},
        "growth": {"BANK": 99, "A": 1, "B": 2, "C": 3},
    }
    p = panel(values, not_for={c: {"BANK"} for c in ("roic", "margin", "leverage")})
    result = score(p, Recipe(picks=[Pick(c) for c in values]))
    assert "BANK" not in result.by_ticker()
    assert result.excluded["BANK"] == (
        "Only 25% of the screen applies to this kind of company"
    )


def test_two_thirds_of_three_equal_weights_is_enough():
    """0.6666... must not fall under a floor of 2/3 by rounding."""
    values = {"x": {"A": 1, "B": 2}, "y": {"A": 1, "B": 2}, "z": {"A": None, "B": 2}}
    result = score(panel(values), Recipe(picks=[Pick("x"), Pick("y"), Pick("z")]))
    assert "A" in result.by_ticker()


def test_a_filter_removes_a_company_without_moving_anyone_elses_score():
    base = score(panel(FIVE), Recipe(picks=[Pick("q")]))
    cut = score(panel(FIVE), Recipe(picks=[Pick("q")],
                                    filters=[Filter("q", ">=", 30)]))
    assert [r.ticker for r in cut.rows] == ["E", "D", "C"]
    for row in cut.rows:
        assert row.score == base.by_ticker()[row.ticker].score
    assert cut.excluded["A"] == "Fails the filter on Q"


def test_a_filter_on_a_missing_value_says_it_is_missing():
    values = {"q": {"A": 1, "B": None}}
    result = score(panel(values), Recipe(picks=[Pick("q")],
                                         filters=[Filter("q", ">", 0)]))
    assert result.excluded["B"] == "No value for Q"


def test_between_filters_are_inclusive():
    result = score(panel(FIVE), Recipe(picks=[Pick("q")],
                                       filters=[Filter("q", "between", 20, 40)]))
    assert sorted(r.ticker for r in result.rows) == ["B", "C", "D"]


def test_within_sector_ranks_each_company_against_its_own_kind():
    """Across the universe a value screen is a list of banks. Within
    sector the cheapest bank and the cheapest software company tie."""
    values = {"q": {"BK1": 10, "BK2": 12, "SW1": 30, "SW2": 50}}
    sectors = {"BK1": "Banks", "BK2": "Banks", "SW1": "Software", "SW2": "Software"}
    flat = score(panel(values, sectors, better={"q": "lower"}), Recipe(picks=[Pick("q")]))
    assert [r.ticker for r in flat.rows[:2]] == ["BK1", "BK2"]
    grouped = score(panel(values, sectors, better={"q": "lower"}),
                    Recipe(picks=[Pick("q")], within_sector=True))
    by = grouped.by_ticker()
    assert by["BK1"].score == by["SW1"].score
    assert by["BK2"].score == by["SW2"].score


def test_choosing_sectors_lists_only_those_and_keeps_the_comparison_wide():
    values = {"q": {"A": 10, "B": 20, "C": 30, "D": 40}}
    sectors = {"A": "X", "B": "X", "C": "Y", "D": "Y"}
    result = score(panel(values, sectors), Recipe(picks=[Pick("q")], sectors=["X"]))
    assert [r.ticker for r in result.rows] == ["B", "A"]
    assert result.by_ticker()["B"].score == 37.5, "still ranked against all four"


def test_a_listing_can_be_narrowed_to_a_portfolio():
    result = score(panel(FIVE), Recipe(picks=[Pick("q")]), only=["A", "E"])
    assert [r.ticker for r in result.rows] == ["E", "A"]
    assert result.by_ticker()["E"].score == 90.0


def test_the_equal_weight_rank_shows_what_the_weights_did():
    values = {"x": {"A": 1, "B": 2, "C": 3}, "y": {"A": 3, "B": 1, "C": 2}}
    result = score(panel(values), Recipe(picks=[Pick("x", 1), Pick("y", 9)]))
    by = result.by_ticker()
    assert by["A"].rank == 1 and by["A"].equal_weight_rank == 2


def test_criteria_that_rank_alike_are_reported():
    tickers = [f"T{i:02d}" for i in range(30)]
    values = {
        "a": {t: i for i, t in enumerate(tickers)},
        "b": {t: i * 2 + 1 for i, t in enumerate(tickers)},
        "c": {t: -i for i, t in enumerate(tickers)},
    }
    result = score(panel(values), Recipe(picks=[Pick("a"), Pick("b"), Pick("c")]))
    rho = {(a, b): r for a, b, r in result.correlations}
    assert rho[("a", "b")] == pytest.approx(1.0)
    assert rho[("a", "c")] == pytest.approx(-1.0)


def test_z_scores_pull_in_the_extreme_and_cap_the_rest():
    values = {f"t{i}": float(i) for i in range(200)}
    values["wild"] = 1e9
    z = z_scores(values)
    assert max(z.values()) <= 3.0 and min(z.values()) >= -3.0
    assert z["wild"] == max(z.values())
    assert z_scores({"a": 5.0, "b": 5.0, "c": 5.0}) == {"a": 0.0, "b": 0.0, "c": 0.0}


def test_the_zscore_method_ranks_the_same_way_round():
    result = score(panel(FIVE), Recipe(picks=[Pick("q")], method="zscore"))
    assert [r.ticker for r in result.rows] == ["E", "D", "C", "B", "A"]


def test_recipes_that_cannot_be_scored_explain_themselves():
    p = panel(FIVE)
    for recipe, words in (
        (Recipe(), "at least one"),
        (Recipe(picks=[Pick("q", 0)]), "at least one"),
        (Recipe(picks=[Pick("nope")]), "not a criterion"),
        (Recipe(picks=[Pick("q"), Pick("q")]), "twice"),
        (Recipe(picks=[Pick("q")], filters=[Filter("nope", ">", 1)]), "filter"),
        (Recipe(picks=[Pick("q")], method="vibes"), "method"),
    ):
        with pytest.raises(RecipeError, match=words):
            score(p, recipe)


def test_a_saved_screen_round_trips():
    recipe = Recipe(
        name="Mine", picks=[Pick("q", 3, "lower")],
        filters=[Filter("q", "between", 1, 9)], sectors=["Tech"],
        within_sector=True, method="zscore", min_coverage=0.8,
    )
    again = Recipe.from_dict(recipe.to_dict())
    assert again == recipe


@pytest.mark.parametrize("bad", [
    "not a dict",
    {"picks": [{"weight": 1}]},
    {"picks": [{"criterion": "q", "weight": "heavy"}]},
    {"picks": [{"criterion": "q", "weight": -1}]},
    {"picks": [{"criterion": "q", "weight": float("nan")}]},
    {"picks": [{"criterion": "q", "better": "sideways"}]},
    {"filters": [{"criterion": "q", "op": "~=", "value": 1}]},
    {"method": "vibes"},
    {"version": 99},
])
def test_a_hand_edited_file_is_refused_in_words(bad):
    """The file comes from an upload box."""
    with pytest.raises(RecipeError):
        Recipe.from_dict(bad)


def test_standing_is_always_further_right_is_better():
    values = {"A": 1.0, "B": 2.0, "C": 3.0, "D": None}
    assert standing(values, "C", True) > standing(values, "A", True)
    assert standing(values, "A", False) > standing(values, "C", False)
    assert standing(values, "D", True) is None
    assert standing(values, "A", True, among={"A"}) == 50.0


def test_a_screen_file_cannot_carry_an_unbounded_list():
    with pytest.raises(RecipeError, match="more picks"):
        Recipe.from_dict({"picks": [{"criterion": "q"}] * 5000})
    with pytest.raises(RecipeError):
        Recipe.from_dict({"picks": "q"})


# --- How the criteria become one score ---

LOPSIDED = {
    # A is brilliant on x and poor on y. B is good on both.
    "x": {"A": 100, "B": 60, "C": 40, "D": 20, "E": 10},
    "y": {"A": 15, "B": 60, "C": 40, "D": 20, "E": 10},
}


def _order(combine: str, method: str = "percentile") -> list[str]:
    recipe = Recipe(picks=[Pick("x", 3), Pick("y", 1)], combine=combine, method=method)
    return [r.ticker for r in score(panel(LOPSIDED), recipe).rows]


def test_an_average_lets_one_strength_carry_a_weakness():
    assert _order("average")[0] == "A"


def test_the_weakest_mark_decides_when_asked_to():
    result = score(panel(LOPSIDED), Recipe(
        picks=[Pick("x", 3), Pick("y", 1)], combine="weakest"))
    assert result.rows[0].ticker == "B"
    by = result.by_ticker()
    assert by["A"].score == pytest.approx(min(by["A"].parts.values()))


def test_a_geometric_mean_sits_between_the_average_and_the_weakest():
    scores = {}
    for combine in ("average", "geometric", "weakest"):
        result = score(panel(LOPSIDED), Recipe(
            picks=[Pick("x", 1), Pick("y", 1)], combine=combine))
        scores[combine] = result.by_ticker()["A"].score
    assert scores["weakest"] < scores["geometric"] < scores["average"]


def test_the_default_is_the_weighted_average_and_old_screens_still_open():
    assert Recipe().combine == "average"
    opened = Recipe.from_dict({"picks": [{"criterion": "x", "weight": 1}]})
    assert opened.combine == "average"
    assert Recipe.from_dict(Recipe(combine="weakest").to_dict()).combine == "weakest"


def test_a_geometric_mean_of_z_scores_is_refused_in_words():
    with pytest.raises(RecipeError, match="percentile"):
        _order("geometric", method="zscore")
    with pytest.raises(RecipeError):
        Recipe.from_dict({"combine": "geometric", "method": "zscore"})
    with pytest.raises(RecipeError):
        Recipe.from_dict({"combine": "product"})


def test_a_coverage_floor_that_is_not_a_number_is_refused():
    """NaN survives a clamp, and then switches the floor off."""
    for bad in (float("nan"), float("inf"), "nan"):
        with pytest.raises(RecipeError):
            Recipe.from_dict({"picks": [], "min_coverage": bad})
    with pytest.raises(RecipeError):
        Recipe.from_dict({"filters": [
            {"criterion": "x", "op": ">", "value": float("nan")}]})


@pytest.mark.parametrize("version", ["1", None, True, [1]])
def test_a_screen_file_with_a_version_that_is_not_a_number_is_refused(version):
    with pytest.raises(RecipeError):
        Recipe.from_dict({"version": version, "picks": []})


def test_a_share_is_printed_with_halves_rounded_up_like_the_browser_does():
    from asset_screener.scoring import _percent

    assert [_percent(x) for x in (1 / 8, 5 / 8, 2 / 3, 0.2)] == ["13%", "63%", "67%", "20%"]
