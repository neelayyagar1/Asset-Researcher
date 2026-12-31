"""Why a figure is blank.

A dash cannot tell a company whose earnings fell from one that pays no
dividend from one the data does not reach. Each blank now carries the
first thing that left it without a value, as a sentence.
"""

from __future__ import annotations

from asset_screener import why
from asset_screener.concepts import load_concepts
from asset_screener.formula import Scope, parse

C = load_concepts()
LABELS = {name: concept.label for name, concept in C.items()}


def _scope(history: dict, scalars: dict | None = None, definitions: dict | None = None,
           same_company=None) -> Scope:
    """`history[name]` is a list of fiscal-year values, newest first; the
    first is also the trailing figure."""
    def lookup(name, mode, offset):
        held = history.get(name) or []
        return held[offset] if offset < len(held) else None

    return Scope(lookup, frozenset(C), scalars or {}, definitions or {},
                 same_company=same_company)


def _why(formula: str, scope: Scope, definitions: dict | None = None, name: str = "") -> str:
    tree = parse(formula)
    assert scope.evaluate(tree) is None, "the test is of a blank"
    return why.say(why.cause(scope, tree, definitions or {}, frozenset(C), name), LABELS)


def test_a_line_the_company_does_not_file_is_named():
    scope = _scope({"revenue": [100.0]})
    assert _why("capex / revenue", scope) == "Capital expenditure is not filed under a standard tag"


def test_a_line_a_company_has_none_of_says_so_and_not_that_data_is_missing():
    scope = _scope({"revenue": [100.0], "net_income": [10.0]})
    assert _why("net_income / pos(dividends_paid)", scope) == "Pays no dividend"
    assert _why("rd_expense / revenue", scope) == "Reports no research and development spending"
    assert _why("inventory / revenue", scope) == "Carries no inventory"


def test_a_loss_is_a_loss_and_not_a_gap():
    scope = _scope({"net_income": [-5.0], "revenue": [100.0]})
    assert _why("revenue / pos(net_income)", scope) == "Net income is zero or negative"


def test_earnings_that_fell_are_not_called_negative():
    """Apple's PEG is blank because its EPS fell, and "EPS is negative"
    would be false of a profitable company."""
    scope = _scope({"eps_diluted": [5.0, 5.5, 6.0, 6.5], "net_income": [50.0]})
    said = _why("net_income / pos(cagr(eps_diluted, 3) * 100)", scope)
    assert said == "Diluted EPS has not grown over the period"


def test_a_growth_rate_from_a_loss_says_where_the_loss_was():
    scope = _scope({"eps_diluted": [5.0, 4.0, 3.0, -1.0]})
    assert _why("cagr(eps_diluted, 3)", scope) == "Diluted EPS was zero or negative at the start"


def test_too_few_years_says_how_many_are_needed():
    scope = _scope({"revenue": [100.0, 90.0, 80.0]})
    assert _why("cagr(revenue, 5)", scope) == "Fewer than 6 fiscal years of revenue on file"
    assert _why("avg(revenue, 5)", scope) == "Fewer than 5 fiscal years of revenue on file"


def test_a_recast_is_said_to_be_one():
    scope = _scope({"revenue": [100.0] * 8}, same_company=lambda newer, older: False)
    assert _why("cagr(revenue, 5)", scope).startswith("Recast after a spin-off")


def test_a_guard_speaks_for_the_definition_it_sits_in():
    definitions = {
        "sound_equity": parse("if_(total_equity > 0.05 * total_assets, total_equity, na())"),
    }
    scope = _scope({"total_equity": [1.0], "total_assets": [100.0]}, definitions=definitions)
    said = _why("total_assets / sound_equity", scope, definitions)
    assert said == "Equity is under a twentieth of its assets, too little to divide by"


def test_a_criterion_that_is_only_a_derived_item_of_the_same_name_is_followed_into_it():
    """`dio` the criterion is the formula `dio`, the derived item. Read
    as its own name it explained nothing."""
    definitions = {"dio": parse("inventory / pos(cogs) * 365")}
    scope = _scope({"cogs": [50.0]}, definitions=definitions)
    assert _why("dio", scope, definitions, name="dio") == "Carries no inventory"


def test_a_price_figure_without_history_says_so():
    scope = _scope({}, scalars={"ret_12m": None})
    assert _why("ret_12m", scope) == "Too little price history"


def test_every_blank_gets_a_sentence():
    """Whatever the cause, the page never prints an empty reason."""
    for found in [("number",), ("guard", "nothing_known"), ("scalar", "x"), ("zero", None),
                  ("base", None), ("history", None, 3), ("absent", "revenue")]:
        assert why.say(found, LABELS).strip()
