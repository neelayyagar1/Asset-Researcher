"""The formula language: what it computes, and what it refuses to run.

The formulas come from a text box. The second half of this file is the
part that matters most: nothing typed there may reach the interpreter.
"""

from __future__ import annotations

import pytest

from asset_screener.formula import (
    FUNCTION_HELP, FUNCTIONS, FormulaError, Scope, names_in, parse,
)

DATA = {
    "revenue": {("now", 0): 120, ("now", 1): 100,
                ("fy", 0): 110, ("fy", 1): 100, ("fy", 2): 90, ("fy", 3): 80},
    "cost": {("now", 0): 60, ("now", 1): 55,
             ("fy", 0): 55, ("fy", 1): 52, ("fy", 2): 50, ("fy", 3): 40},
    "loss": {("now", 0): -5, ("fy", 0): -5, ("fy", 1): 4},
}


def scope(definitions=None, scalars=None):
    return Scope(
        lambda n, m, o: DATA.get(n, {}).get((m, o)),
        set(DATA), scalars if scalars is not None else {"price": 10.0},
        {k: parse(v) for k, v in (definitions or {}).items()},
    )


def run(text, **kwargs):
    return scope(**kwargs).evaluate(parse(text))


# ------------------------------------------------------------- arithmetic

def test_a_bare_name_means_now():
    assert run("revenue") == 120
    assert run("revenue - cost") == 60


def test_history_is_reached_through_functions():
    assert run("fy(revenue)") == 110
    assert run("fy(revenue, 2)") == 90
    assert run("prev(revenue)") == 100
    assert run("avg(revenue, 4)") == (110 + 100 + 90 + 80) / 4
    assert run("lo(revenue, 4)") == 80 and run("hi(revenue, 4)") == 110
    assert run("total(cost, 2)") == 107


def test_compound_growth_is_between_fiscal_years():
    assert run("cagr(revenue, 3)") == pytest.approx((110 / 80) ** (1 / 3) - 1)


def test_growth_and_change_compare_with_a_year_earlier():
    assert run("growth(revenue)") == pytest.approx(0.2)
    assert run("chg(revenue)") == 20


def test_slope_is_the_change_per_year():
    assert run("slope(revenue, 4)") == pytest.approx(10.0)


def test_an_expression_can_be_measured_over_history():
    assert run("avg((revenue - cost) / revenue, 2)") == pytest.approx(
        ((110 - 55) / 110 + (100 - 52) / 100) / 2
    )


# ---------------------------------------------------------- missing values

def test_a_missing_input_makes_the_result_missing_never_zero():
    assert run("revenue + fy(revenue, 9)") is None
    assert run("revenue / 0") is None
    assert run("avg(revenue, 5)") is None, (
        "a five-year average over four years of data is a different statistic"
    )


def test_a_ratio_on_a_negative_base_is_missing_on_purpose():
    assert run("revenue / pos(loss)") is None
    assert run("cagr(loss, 1)") is None


def test_nz_and_coalesce_are_the_only_ways_to_supply_a_default():
    assert run("nz(fy(revenue, 9))") == 0
    assert run("coalesce(fy(revenue, 9), 7)") == 7
    assert run("coalesce(na(), na())") is None


def test_unknown_is_not_treated_as_a_pass_or_a_fail():
    """Three-valued logic: an unknown input cannot satisfy a test."""
    # ...and b() does not turn it into a failed test either. It used to
    # return 0 here, which took a point off a Piotroski score for every
    # comparison the filings could not make.
    assert run("b(fy(revenue, 9) > 0)") is None
    assert run("if_(fy(revenue, 9) > 0, 1, 2)") is None
    assert run("1 if (revenue > 100 and fy(revenue, 9) > 0) else 0") is None
    assert run("1 if (revenue > 100 or fy(revenue, 9) > 0) else 0") == 1
    assert run("1 if (revenue > 500 and fy(revenue, 9) > 0) else 0") == 0


def test_tests_count_as_one_and_zero():
    assert run("b(revenue > 100) + b(cost > 100)") == 1
    assert run("revenue > 100") == 1.0
    assert run("count(revenue > 95, 4)") == 2


def test_a_value_that_exists_only_now_has_no_history():
    assert run("price * 2") == 20
    assert run("fy(price)") is None
    assert run("prev(price)") is None


# ------------------------------------------------------------ definitions

def test_a_definition_can_be_read_by_another_formula():
    assert run("margin * 100", definitions={"margin": "(revenue - cost) / revenue"}) == 50


def test_a_definition_naming_itself_reads_the_filed_line_under_it():
    assert run("revenue", definitions={"revenue": "coalesce(revenue, 0) + 1"}) == 121


def test_a_circular_definition_is_reported_not_recursed():
    with pytest.raises(FormulaError, match="Circular"):
        run("a", definitions={"a": "b + 1", "b": "a + 1"})


def test_an_unknown_name_is_named_in_the_error():
    with pytest.raises(FormulaError, match="'revnue'"):
        run("revnue / cost")


# ------------------------------------------------------------- the fence

@pytest.mark.parametrize("hostile", [
    "__import__('os').system('id')",
    "revenue.__class__",
    "revenue[0]",
    "[x for x in (1, 2)]",
    "lambda: 1",
    "'a' * 9",
    "f'{revenue}'",
    "open('/etc/passwd')",
    "eval('1')",
    "(revenue := 5)",
    "revenue if True else cost",
    "{1: 2}",
    "print(revenue)",
    "revenue @ cost",
    "~revenue",
    "revenue << 2",
    "avg(revenue, n=4)",
    "None",
])
def test_nothing_but_arithmetic_parses(hostile):
    with pytest.raises(FormulaError):
        run(hostile)


def test_a_window_must_be_a_number_written_out():
    """`avg(x, some_name)` would let a formula choose its own loop
    length from data."""
    with pytest.raises(FormulaError):
        run("avg(revenue, cost)")
    with pytest.raises(FormulaError):
        run("avg(revenue, 500)")
    with pytest.raises(FormulaError):
        run("cagr(revenue, 0)")


def test_long_and_deep_formulas_are_refused_before_evaluation():
    with pytest.raises(FormulaError):
        parse("1" + " + 1" * 400)
    with pytest.raises(FormulaError):
        parse("")
    with pytest.raises(FormulaError):
        parse("(" * 40 + "1" + ")" * 40 + " +" * 300 + " 1")


def test_arithmetic_that_blows_up_is_missing_not_an_exception():
    assert run("10 ** 5000") is None
    # Exact integer powers are unbounded, so this one would not return.
    assert run("10 ** 10 ** 10") is None
    assert run("2 ** 10") == 1024
    assert run("(0 - 8) ** 0.5") is None
    assert run("ln(0 - 1)") is None
    assert run("sqrt(0 - 1)") is None


def test_wrong_argument_counts_are_explained():
    with pytest.raises(FormulaError, match="takes"):
        run("clip(revenue, 1)")
    with pytest.raises(FormulaError):
        run("avg()")


def test_every_function_is_documented_for_the_reader():
    documented = " ".join(signature for signature, _ in FUNCTION_HELP)
    for name in FUNCTIONS - {"na", "now"}:
        assert f"{name}(" in documented, f"{name}() is not in the help"


def test_names_in_lists_inputs_and_not_functions():
    assert names_in(parse("avg(margin, 3) + price / pos(cost)")) == {
        "margin", "price", "cost",
    }


def test_a_number_too_long_to_be_a_figure_is_missing_not_a_crash():
    huge = "9" * 400
    for text in (f"{huge} / 3", f"{huge} - 0.5", f"sqrt({huge})", f"revenue * {huge}"):
        assert scope().evaluate(parse(text)) is None


# ------------------------------------------------- one period per formula

# `fees` is filed every quarter, `interest` once a year. "now" for the
# second is last year's figure standing in.
MIXED = {
    "fees": {("now", 0): 200, ("now", 1): 150, ("fy", 0): 160, ("fy", 1): 140},
    "interest": {("now", 0): 20, ("fy", 0): 20, ("fy", 1): 16},
    "debt": {("now", 0): 400, ("now", 1): 380, ("fy", 0): 390},
}
BASIS = {"fees": "TTM", "interest": "FY", "debt": "MRQ"}


def mixed_scope(definitions=None, basis=BASIS):
    def lookup(name, mode, offset):
        if mode == "year":
            mode = "now" if BASIS[name] == "MRQ" else "fy"
        return MIXED[name].get((mode, offset))
    return Scope(
        lookup, set(MIXED), {"price": 10.0},
        {k: parse(v) for k, v in (definitions or {}).items()},
        basis.get if basis else None,
    )


def test_a_ratio_is_never_twelve_months_over_a_fiscal_year():
    s = mixed_scope()
    # 200 / 20 would be this year's fees over last year's interest.
    assert s.evaluate(parse("fees / interest")) == 160 / 20
    assert s.from_year
    # Nothing mixed, nothing changed.
    assert s.evaluate(parse("fees / debt")) == 200 / 400
    assert not s.from_year


def test_the_year_is_used_through_a_definition_and_from_memory():
    s = mixed_scope({"cover": "fees / interest", "twice": "cover * 2"})
    assert s.evaluate(parse("twice")) == 16
    # `cover` is remembered now; the second reading must not forget
    # which lines it was built from.
    assert s.evaluate(parse("cover")) == 8
    assert s.from_year


def test_a_balance_and_the_price_stay_current_when_the_year_is_used():
    s = mixed_scope()
    assert s.evaluate(parse("(fees - interest) / debt * price")) == (160 - 20) / 400 * 10
    assert s.evaluate(parse("growth(fees) + 0 * interest")) == pytest.approx(160 / 140 - 1)


def test_a_line_read_only_to_decide_does_not_change_the_period():
    s = mixed_scope()
    assert s.evaluate(parse("if_(interest > 0, fees, na())")) == 200
    assert not s.from_year
    assert s.evaluate(parse("fees if interest > 0 else 0")) == 200
    # ... and one read inside fy() was never "now" to begin with.
    assert s.evaluate(parse("fees / fy(interest)")) == 10
    assert not s.from_year


def test_a_missing_annual_line_mixes_nothing():
    s = mixed_scope()
    MIXED["interest"][("now", 0)] = None
    try:
        assert s.evaluate(parse("fees + nz(interest)")) == 200
        assert not s.from_year
    finally:
        MIXED["interest"][("now", 0)] = 20


def test_without_a_basis_a_formula_is_read_as_written():
    assert mixed_scope(basis=None).evaluate(parse("fees / interest")) == 10


def test_a_growth_rate_is_not_given_across_a_recast():
    """After a spin-off the latest years are the new company and the
    base year is the old one. GE's revenue "fell 4.6% a year" from 2020
    to 2025 across a line no business crossed."""
    from asset_screener.formula import Scope, parse

    history = {0: 460.0, 5: 800.0, 3: 300.0}
    scope = Scope(
        lambda name, mode, offset: history.get(offset), {"revenue"}, {}, {},
        same_company=lambda newer, older: not (older >= 4 > newer),
    )
    assert scope.evaluate(parse("cagr(revenue, 5)")) is None
    assert scope.evaluate(parse("cagr(revenue, 3)")) == pytest.approx((460 / 300) ** (1 / 3) - 1)
