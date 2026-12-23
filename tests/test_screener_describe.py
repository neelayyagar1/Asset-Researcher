"""A criterion described in words: drafted by a model, checked by the parser."""

from __future__ import annotations

import pytest

from asset_screener.describe import Draft, DescribeError, draft, system_prompt

KNOWN = {"fcf", "revenue", "buybacks"}


class Model:
    """Returns the drafts it was given, in order, and keeps what it was asked."""

    def __init__(self, *drafts: Draft):
        self.drafts = list(drafts)
        self.asked: list[str] = []

    def complete_structured(self, *, system, user, output_model, effort, max_tokens):
        assert output_model is Draft
        self.asked.append(user)
        return self.drafts.pop(0)


def _draft(formula="fcf / pos(revenue)", possible=True, **more) -> Draft:
    return Draft(possible=possible, name="Cash margin", formula=formula,
                 unit="pct", better="higher",
                 explanation=more.get("explanation", "Free cash flow per dollar of sales."))


def test_a_good_draft_comes_back_as_written():
    model = Model(_draft())
    out = draft(model, "cash left over per dollar of sales", KNOWN, "sys")
    assert out.formula == "fcf / pos(revenue)" and out.unit == "pct"
    assert "cash left over per dollar of sales" in model.asked[0]


def test_a_formula_the_parser_refuses_is_sent_back_once_with_the_reason():
    model = Model(_draft("fcf / revnue"), _draft("fcf / pos(revenue)"))
    out = draft(model, "cash margin", KNOWN, "sys")
    assert out.formula == "fcf / pos(revenue)"
    assert "revnue" in model.asked[1] and "refused" in model.asked[1]


def test_two_bad_drafts_and_the_reader_is_told_in_words():
    model = Model(_draft("__import__('os')"), _draft("open('x')"))
    with pytest.raises(DescribeError, match="could not be drafted"):
        draft(model, "anything", KNOWN, "sys")
    assert len(model.asked) == 2


def test_code_in_a_draft_never_gets_past_the_parser():
    for bad in ("__import__('os').system('x')", "revenue.__class__", "revenue[0]"):
        model = Model(_draft(bad), _draft(bad))
        with pytest.raises(DescribeError):
            draft(model, "anything", KNOWN, "sys")


def test_an_idea_the_data_cannot_answer_says_what_is_missing():
    model = Model(_draft(possible=False, explanation="There are no analyst estimates here."))
    with pytest.raises(DescribeError, match="analyst estimates"):
        draft(model, "beats consensus EPS", KNOWN, "sys")


def test_an_empty_or_enormous_description_never_reaches_the_model():
    model = Model()
    with pytest.raises(DescribeError, match="sentence"):
        draft(model, "   ", KNOWN, "sys")
    with pytest.raises(DescribeError, match="under"):
        draft(model, "x" * 601, KNOWN, "sys")
    assert model.asked == []


def test_the_prompt_lists_what_can_be_used_and_says_not_to_invent():
    said = system_prompt(["revenue", "fcf"], ["roic"], ["price", "market_cap"],
                         [("pos(x)", "x if above zero")],
                         [("Net margin", "net_income / pos(revenue)", "pct")])
    assert "revenue, fcf" in said and "roic" in said and "pos(x)" in said
    assert "price, market_cap" in said
    assert "Do not invent a name" in said and "possible to false" in said
