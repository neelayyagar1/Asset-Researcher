"""Saved screens: files beside the store, listed on the first page."""

from __future__ import annotations

import json
from datetime import datetime

import pytest

from asset_screener import saved


def _payload(name="Cash machines", n=3):
    return {"name": name, "picks": [{"criterion": f"c{i}", "weight": 1} for i in range(n)]}


def test_a_saved_screen_is_listed_with_its_name_size_and_time(tmp_path):
    saved.save(tmp_path, _payload(), now=datetime(2026, 12, 22, 9, 30))
    (only,) = saved.listing(tmp_path)
    assert (only.slug, only.name, only.criteria) == ("cash-machines", "Cash machines", 3)
    assert only.saved_at == "2026-12-22T09:30"


def test_saving_under_the_same_name_replaces_it(tmp_path):
    saved.save(tmp_path, _payload(n=3))
    saved.save(tmp_path, _payload(n=5))
    assert [s.criteria for s in saved.listing(tmp_path)] == [5]


def test_the_newest_is_first(tmp_path):
    saved.save(tmp_path, _payload("Old"), now=datetime(2026, 1, 1))
    saved.save(tmp_path, _payload("New"), now=datetime(2026, 6, 1))
    assert [s.name for s in saved.listing(tmp_path)] == ["New", "Old"]


def test_what_is_read_back_is_what_was_saved(tmp_path):
    saved.save(tmp_path, _payload())
    assert json.loads(saved.read(tmp_path, "cash-machines"))["picks"][0]["criterion"] == "c0"


def test_a_name_cannot_reach_outside_the_folder(tmp_path):
    for bad in ("../secrets", "a/b", "", ".hidden", "A"):
        with pytest.raises(ValueError):
            saved.read(tmp_path, bad)
        with pytest.raises(ValueError):
            saved.delete(tmp_path, bad)
    assert saved.slug_for("../../etc/passwd") == "etc-passwd"


def test_a_file_that_is_not_a_screen_is_skipped_not_fatal(tmp_path):
    (tmp_path / "broken.json").write_text("{not json")
    (tmp_path / "list.json").write_text("[1, 2]")
    saved.save(tmp_path, _payload())
    assert [s.slug for s in saved.listing(tmp_path)] == ["cash-machines"]


def test_a_deleted_screen_is_gone_and_deleting_twice_is_quiet(tmp_path):
    saved.save(tmp_path, _payload())
    saved.delete(tmp_path, "cash-machines")
    saved.delete(tmp_path, "cash-machines")
    assert saved.listing(tmp_path) == []


def test_no_folder_yet_is_an_empty_list(tmp_path):
    assert saved.listing(tmp_path / "nowhere") == []


def test_there_is_a_ceiling_on_how_many_are_kept(tmp_path, monkeypatch):
    monkeypatch.setattr(saved, "MAX_SAVED", 2)
    saved.save(tmp_path, _payload("One"))
    saved.save(tmp_path, _payload("Two"))
    with pytest.raises(ValueError, match="Delete one"):
        saved.save(tmp_path, _payload("Three"))
    saved.save(tmp_path, _payload("Two", n=9))  # replacing is still allowed
