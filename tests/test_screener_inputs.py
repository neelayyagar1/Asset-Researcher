"""What a reader pastes or uploads: holdings, data files, the passphrase.

All three arrive from a box on a page, so all three are read as if
somebody were trying to break them.
"""

from __future__ import annotations

import math

import pytest

from asset_screener import gate
from asset_screener.portfolio import (
    normalise_ticker, parse_holdings, read_portfolio,
)
from asset_screener.scoring import Pick, Recipe
from asset_screener.uploads import MAX_BYTES, read_columns, slug
from tests.test_screener_scoring import panel

UNIVERSE = {"AAPL", "MSFT", "JPM", "BRK-B"}


def test_holdings_with_sizes_are_normalised_to_weights():
    out = parse_holdings("AAPL 30\nMSFT, 10\nJPM\t10", UNIVERSE)
    assert out.weights == {"AAPL": 0.6, "MSFT": 0.2, "JPM": 0.2}


def test_a_bare_list_is_equally_weighted():
    out = parse_holdings("AAPL, MSFT, JPM", UNIVERSE)
    assert list(out.weights.values()) == pytest.approx([1 / 3] * 3)


def test_sizes_on_only_some_lines_are_not_guessed_at():
    out = parse_holdings("AAPL 50\nMSFT\nJPM", UNIVERSE)
    assert list(out.weights.values()) == pytest.approx([1 / 3] * 3)


def test_share_classes_are_read_however_they_are_written():
    for written in ("BRK.B", "BRK-B", "BRK/B", "brk.b", "$BRK.B"):
        assert normalise_ticker(written) == "BRK-B"
    assert "BRK-B" in parse_holdings("BRK.B 5", UNIVERSE).weights


def test_percent_signs_dollars_and_thousands_are_sizes():
    out = parse_holdings("AAPL,75%\nMSFT,$1,000", UNIVERSE)
    assert out.weights["AAPL"] == pytest.approx(75 / 1075)


def test_a_whole_portfolio_on_one_line_is_every_position_not_the_first():
    """Typed the way a person types one. Read line by line, this was one
    holding of Apple and four names discarded without a word."""
    out = parse_holdings("AAPL 20, MSFT 15, JPM 10, BRK.B 5", UNIVERSE)
    assert out.weights == {"AAPL": 0.4, "MSFT": 0.3, "JPM": 0.2, "BRK-B": 0.1}
    spaced = parse_holdings("AAPL 20 MSFT 15 JPM 15", UNIVERSE)
    assert spaced.weights == {"AAPL": 0.4, "MSFT": 0.3, "JPM": 0.3}


def test_a_comma_inside_a_number_does_not_start_a_new_position():
    out = parse_holdings("AAPL 1,250\nMSFT 3,750", UNIVERSE)
    assert out.weights == {"AAPL": 0.25, "MSFT": 0.75}
    assert out.rejected == []


def test_a_name_on_two_lines_is_one_position():
    out = parse_holdings("AAPL 10\nAAPL 30\nJPM 40", UNIVERSE)
    assert out.weights == {"AAPL": 0.5, "JPM": 0.5}


def test_names_outside_the_universe_are_reported_not_dropped_silently():
    out = parse_holdings("AAPL 1\nZZZZ 1\n<script> 1", UNIVERSE)
    assert out.unknown == ["ZZZZ"]
    assert out.rejected == ["<script>"]
    assert list(out.weights) == ["AAPL"]


def test_a_header_row_and_blank_lines_are_ignored():
    out = parse_holdings("ticker,weight\n\nAAPL,1\n\n", UNIVERSE)
    assert list(out.weights) == ["AAPL"] and not out.rejected


def test_nothing_usable_is_an_empty_portfolio_not_an_error():
    assert parse_holdings("", UNIVERSE).weights == {}
    assert parse_holdings("???\n!!!", UNIVERSE).weights == {}


def test_a_portfolio_is_scored_against_the_market_not_against_itself():
    p = panel({"q": {"A": 10, "B": 20, "C": 30, "D": 40, "E": 50}})
    holdings = parse_holdings("A 1\nE 3", {"A", "B", "C", "D", "E"})
    reading = read_portfolio(p, Recipe(picks=[Pick("q")]), holdings)
    rows = reading.result.by_ticker()
    assert rows["E"].score == 90.0 and rows["A"].score == 10.0
    assert reading.score == pytest.approx(0.25 * 10 + 0.75 * 90)
    assert reading.exposures["q"] == pytest.approx(70.0)
    assert reading.weakest == [], "two holdings have no weakest fifth"


def test_the_weakest_fifth_is_named_once_there_are_five():
    values = {"q": {t: i for i, t in enumerate("ABCDEFGHIJ")}}
    p = panel(values)
    holdings = parse_holdings(" ".join("ABCDEFGHIJ"), set("ABCDEFGHIJ"))
    reading = read_portfolio(p, Recipe(picks=[Pick("q")]), holdings)
    assert reading.weakest == ["A", "B"]


# ----------------------------------------------------------------- uploads

def test_each_numeric_column_becomes_a_column_of_values():
    raw = b"ticker,My Score,Note\nAAPL,7.5,good\nMSFT,3,bad\nNOPE,9,x\n"
    columns, problems = read_columns(raw, UNIVERSE)
    assert columns == {"My Score": {"AAPL": 7.5, "MSFT": 3.0}}
    assert any("outside the universe" in p for p in problems)


def test_a_byte_order_mark_and_formatting_do_not_break_the_read():
    raw = "\ufeffticker,pct,usd\nBRK.B,12%,\"$1,250\"\n".encode("utf-8")
    columns, _ = read_columns(raw, UNIVERSE)
    assert columns == {"pct": {"BRK-B": 12.0}, "usd": {"BRK-B": 1250.0}}


@pytest.mark.parametrize("raw, words", [
    (b"", "empty"),
    (b"ticker\nAAPL\n", "at least one column"),
    (b"\xff\xfe\x00bad", "UTF-8"),
    (b"x" * (MAX_BYTES + 1), "larger"),
])
def test_unreadable_files_are_refused_in_words(raw, words):
    columns, problems = read_columns(raw, UNIVERSE)
    assert columns == {} and any(words in p for p in problems)


def test_cells_that_are_not_finite_numbers_are_skipped():
    raw = b"ticker,v\nAAPL,nan\nMSFT,inf\nJPM,=1+1\nBRK-B,4\n"
    columns, _ = read_columns(raw, UNIVERSE)
    assert columns == {"v": {"BRK-B": 4.0}}


def test_a_column_name_becomes_a_safe_identifier():
    assert slug("My Score (2026)!") == "my_score_2026"
    assert slug("9 lives") == "c_9_lives"
    assert slug("<script>alert(1)</script>") == "script_alert_1_script"
    assert slug("   ") == ""
    assert len(slug("x" * 200)) == 40
    assert slug("__import__").isidentifier()


# -------------------------------------------------------------------- gate

def test_the_passphrase_is_compared_whatever_characters_arrive():
    assert gate.matches("open-sesame", "open-sesame")
    assert gate.matches("  open\u2013sesame ", "open-sesame"), "a mail client's dash"
    assert not gate.matches("open-sesam", "open-sesame")
    assert not gate.matches("caf\u00e9", "open-sesame"), "no exception on an accent"
    assert not gate.matches("", "open-sesame")


def test_the_delay_doubles_and_stops_at_a_ceiling():
    assert [gate.delay_for(n) for n in range(6)] == [0, 0, 0, 1, 2, 4]
    assert gate.delay_for(40) == gate.MAX_DELAY


def test_the_url_token_is_a_digest_and_not_the_passphrase():
    token = gate.unlock_token("open-sesame")
    assert len(token) == 32 and "open" not in token
    assert token != gate.unlock_token("open-sesamf")
    assert gate.unlock_token("") == ""


def test_the_two_products_gates_do_not_open_each_other():
    """One passphrase, two apps: a token lifted from one URL must not be
    a key to the other."""
    import hmac

    researcher = hmac.new(b"open-sesame", b"asset-researcher-gate-v1",
                          "sha256").hexdigest()[:32]
    assert gate.unlock_token("open-sesame") != researcher


def test_commas_between_columns_are_not_thousands_separators():
    """Ticker, shares, price. "5,340" was joined into 5,340 shares, which
    made a small position 98% of the book."""
    out = parse_holdings("AAPL,5,340\nMSFT,100,70", UNIVERSE)
    assert out.weights["AAPL"] == pytest.approx(5 / 105)
    spaced = parse_holdings("AAPL 1,250, MSFT 3,750", UNIVERSE)
    assert spaced.weights["AAPL"] == pytest.approx(0.25)
    quoted = parse_holdings('AAPL,"1,250"\nMSFT,"3,750"', UNIVERSE)
    assert quoted.weights["AAPL"] == pytest.approx(0.25)


def test_a_share_class_after_a_space_is_one_ticker():
    out = parse_holdings("BRK B 10\nAAPL 10", UNIVERSE | {"BRK-B"})
    assert out.weights == {"BRK-B": 0.5, "AAPL": 0.5}
    assert out.unknown == []


def test_a_short_is_a_short_not_a_smaller_long_and_not_left_out():
    """Read as 50 it scored a book as owning what it was betting
    against; left out, a long/short book read as a long one."""
    out = parse_holdings("AAPL -50\nMSFT 100", UNIVERSE)
    assert out.weights == {"AAPL": -1 / 3, "MSFT": 2 / 3}
    assert out.short == ["AAPL"]
    assert out.long == {"MSFT": 2 / 3} and out.shorts == {"AAPL": 1 / 3}
    assert math.isclose(out.gross, 1.0) and math.isclose(out.net, 1 / 3)


def test_weights_that_add_to_a_hundred_or_less_are_kept_as_typed():
    """An 8% position is 8%, not 22.9% of the six names pasted."""
    out = parse_holdings("AAPL 8\nMSFT 6\nJPM -4", UNIVERSE, percentages=True)
    assert out.stated
    assert out.weights == {"AAPL": 0.08, "MSFT": 0.06, "JPM": -0.04}
    assert math.isclose(out.gross, 0.18) and math.isclose(out.net, 0.10)
    # dollar values, or numbers past 100, are positions relative to each other
    assert not parse_holdings("AAPL 800\nMSFT 600", UNIVERSE, percentages=True).stated
    assert not parse_holdings("AAPL 8\nMSFT 6", UNIVERSE).stated


def test_a_long_and_a_short_of_one_name_net_off():
    out = parse_holdings("AAPL 10\nAAPL -4\nMSFT 6", UNIVERSE)
    assert out.weights == {"AAPL": 0.5, "MSFT": 0.5}
    assert parse_holdings("AAPL 5\nAAPL -5\nMSFT 6", UNIVERSE).weights == {"MSFT": 1.0}


def test_a_position_of_zero_is_not_a_holding():
    """It was read as unsized, which made every position equal."""
    out = parse_holdings("AAPL 0\nMSFT 5\nJPM 15", UNIVERSE)
    assert out.weights == {"MSFT": 0.25, "JPM": 0.75}
