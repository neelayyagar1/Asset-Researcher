"""The criteria library is checked as data, so a typo in it is a failed
test instead of a column of blanks a reader has to notice."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from asset_screener.concepts import load_concepts
from asset_screener.formula import FormulaError, names_in
from asset_screener.library import (
    DIRECTIONS, FAMILIES, SCALARS, UNITS, known_names, load_library,
    make_criterion, sources_of,
)
from asset_screener.sectors import all_sectors, sector_for

CONFIG = Path(__file__).resolve().parents[1] / "asset_screener" / "config"
LIBRARY = load_library()


def test_every_criterion_is_complete():
    for c in LIBRARY.criteria:
        assert c.label and c.description, f"{c.id} is missing words"
        assert c.unit in UNITS and c.better in DIRECTIONS, c.id
        assert c.family in FAMILIES, c.id
        assert c.description.endswith("."), f"{c.id}: description is not a sentence"
        assert len(c.description) < 420, f"{c.id}: description is an essay"


def test_ids_and_labels_are_unique():
    ids = [c.id for c in LIBRARY.criteria]
    labels = [c.label for c in LIBRARY.criteria]
    assert len(ids) == len(set(ids))
    assert len(labels) == len(set(labels)), "two criteria a reader cannot tell apart"


def test_every_name_in_every_formula_exists():
    known = known_names(LIBRARY.derived)
    for name, tree in LIBRARY.derived.items():
        assert names_in(tree) <= known, f"derived {name}"
    for c in LIBRARY.criteria:
        assert names_in(c.tree) <= known, c.id


def test_every_line_item_is_read_by_something():
    """A concept nothing reads is a tag list nobody will notice going
    stale."""
    used: set[str] = set()
    for tree in LIBRARY.derived.values():
        used |= names_in(tree)
    for c in LIBRARY.criteria:
        used |= names_in(c.tree)
    unused = set(load_concepts()) - used
    assert not unused, f"line items nothing reads: {sorted(unused)}"


def test_every_scalar_is_read_by_a_criterion():
    used: set[str] = set()
    for tree in LIBRARY.derived.values():
        used |= names_in(tree)
    for c in LIBRARY.criteria:
        used |= names_in(c.tree)
    assert set(SCALARS) <= used, sorted(set(SCALARS) - used)


def test_not_for_names_real_statement_models_or_sectors():
    from asset_screener.sectors import all_sectors

    models = {"standard", "financial", "reit", "energy", "biotech"}
    sectors = {name.lower() for name in all_sectors()}
    for c in LIBRARY.criteria:
        assert set(c.not_for) <= models | sectors, c.id


def test_a_criterion_can_be_withheld_from_a_sector():
    gross_margin = LIBRARY.by_id()["gross_margin"]
    assert gross_margin.applies_to("standard", "Technology")
    assert not gross_margin.applies_to("standard", "Utilities")
    assert not gross_margin.applies_to("energy", "Energy")
    assert not gross_margin.applies_to("financial", "Financials")


def test_a_bank_is_not_asked_for_things_a_bank_does_not_have():
    by_id = LIBRARY.by_id()
    for cid in ("gross_margin", "net_debt_to_ebitda", "ev_ebitda", "dso",
                "current_ratio", "altman_z", "fcf_yield", "roic"):
        assert not by_id[cid].applies_to("financial"), cid
    for cid in ("roe", "pe", "price_to_book", "equity_to_assets", "revenue_growth"):
        assert by_id[cid].applies_to("financial"), cid


def test_each_criterion_names_where_its_inputs_come_from():
    for c in LIBRARY.criteria:
        assert sources_of(c, LIBRARY.derived), f"{c.id} has no stated source"
    by_id = LIBRARY.by_id()
    assert sources_of(by_id["gross_margin"], LIBRARY.derived) == ["SEC filings"]
    assert "Quote" in sources_of(by_id["pe"], LIBRARY.derived)
    assert sources_of(by_id["momentum_12_1"], LIBRARY.derived) == ["Price history"]
    assert sources_of(by_id["insider_buyers"], LIBRARY.derived) == ["SEC Form 4"]
    assert sources_of(by_id["expectations_gap"], LIBRARY.derived) == [
        "SEC filings", "Quote",
    ], "a source named twice"


def test_the_presets_use_criteria_that_exist_and_weights_that_count():
    from asset_screener.scoring import Recipe

    presets = yaml.safe_load((CONFIG / "presets.yaml").read_text())["presets"]
    by_id = LIBRARY.by_id()
    assert len(presets) >= 5
    for raw in presets:
        recipe = Recipe.from_dict(raw)
        assert recipe.description, recipe.name
        for pick in recipe.picks:
            assert pick.criterion in by_id, f"{recipe.name}: {pick.criterion}"
            assert pick.weight > 0
            direction = pick.better or by_id[pick.criterion].better
            assert direction in ("higher", "lower"), (
                f"{recipe.name} ranks on {pick.criterion} with no direction"
            )
        for flt in recipe.filters:
            assert flt.criterion in by_id


def test_a_readers_criterion_is_validated_like_a_library_one():
    known = known_names(LIBRARY.derived)
    good = make_criterion(
        {"id": "mine", "formula": "fcf / pos(revenue)", "unit": "pct",
         "better": "higher"}, known, origin="formula",
    )
    assert good.family == "Custom" and good.origin == "formula"
    for bad in (
        {"id": "9lives", "formula": "revenue"},
        {"id": "has space", "formula": "revenue"},
        {"id": "ok", "formula": "revenue", "unit": "furlongs"},
        {"id": "ok", "formula": "revenue", "better": "sideways"},
        {"id": "ok", "formula": "not_a_thing * 2"},
        {"id": "ok", "formula": ""},
    ):
        with pytest.raises(FormulaError):
            make_criterion(bad, known)


def test_sectors_first_match_wins_and_overrides_are_honoured():
    assert sector_for("6798") == "Real Estate"
    assert sector_for("6021") == "Financials"
    assert sector_for("6324") == "Health Care", "an insurer of health, not a bank"
    assert sector_for("7372") == "Technology"
    assert sector_for("3674") == "Technology"
    assert sector_for("2834") == "Health Care"
    assert sector_for("4911") == "Utilities"
    assert sector_for("1311") == "Energy"
    assert sector_for("5331") == "Consumer Staples"
    assert sector_for("7389") == "Industrials"
    assert sector_for("7389", "V") == "Financials", "a card network is not a staffing firm"
    assert sector_for("") == "Other" and sector_for("abc") == "Other"
    assert "Other" in all_sectors()


def test_the_sector_table_never_uses_the_licensed_vocabulary():
    """GICS is licensed. This table is ours and must not borrow its
    names where they differ from plain description."""
    text = (CONFIG / "sectors.yaml").read_text()
    table = yaml.safe_load(text)
    names = {name for _, _, name in table["ranges"]}
    assert "Information Technology" not in names
    assert "Communication Services" not in names
    for low, high, _ in table["ranges"]:
        assert low <= high


def test_a_company_is_ranked_against_the_companies_it_competes_with():
    # Each of these is where its industry code alone would not put it.
    assert sector_for("3021", "NKE") == "Consumer Discretionary"   # rubber footwear
    assert sector_for("3100", "TPR") == "Consumer Discretionary"   # leather
    assert sector_for("3829", "TMO") == "Health Care"              # instruments
    assert sector_for("4922", "KMI") == "Energy"                   # gas transmission
    assert sector_for("7320", "SPGI") == "Financials"              # credit reporting
    assert sector_for("3841", "MMM") == "Industrials"
    # The code still decides for a company nobody has listed.
    assert sector_for("3021") == "Materials"


def test_return_on_capital_counts_the_leases_a_business_runs_on():
    from asset_screener.concepts import load_concepts
    from asset_screener.library import load_library
    from asset_screener.formula import names_in

    lease = load_concepts()["operating_lease_liability"]
    assert lease.kind == "stock" and lease.pick == "max"
    assert "OperatingLeaseLiabilityNoncurrent" in lease.stored_tags
    capital = load_library().derived["invested_capital"]
    assert "operating_lease_liability" in names_in(capital)
