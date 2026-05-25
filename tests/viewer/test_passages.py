"""Round-trip tests for the Passages save/load module."""
from __future__ import annotations

from pathlib import Path

import pytest

from weather4d.viewer.passages import (
    Passage, delete_passage, list_passages, load_passage, save_passage, slugify,
)


def test_slugify_strips_unsafe_chars():
    assert slugify("Mooloolaba → Russell offshore!") == "Mooloolaba-Russell-offshore"
    assert slugify("   spaced   ") == "spaced"
    assert slugify("/ ! ?") == "passage"  # all-unsafe falls back to default


def test_round_trip(tmp_path: Path):
    p = Passage(
        name="Test passage",
        route=str(tmp_path / "route.gpx"),
        weather=str(tmp_path / "wx.grib2"),
        windy_long_range=str(tmp_path / "windy.nc"),
        splitter_preset="fifty_fifty",
        notes="hello",
    )
    out = save_passage(p, dir_override=tmp_path)
    assert out.exists()
    loaded = load_passage("Test passage", dir_override=tmp_path)
    assert loaded.name == "Test passage"
    assert loaded.route == p.route
    assert loaded.weather == p.weather
    assert loaded.windy_long_range == p.windy_long_range
    assert loaded.splitter_preset == "fifty_fifty"
    assert loaded.notes == "hello"


def test_save_updates_updated_timestamp(tmp_path: Path):
    p = Passage(name="t1", route=str(tmp_path / "r.gpx"))
    out1 = save_passage(p, dir_override=tmp_path)
    first_updated = p.updated
    # Mutate something and re-save
    p.notes = "changed"
    save_passage(p, dir_override=tmp_path)
    assert p.updated >= first_updated


def test_list_passages_sorted_newest_first(tmp_path: Path):
    p1 = Passage(name="alpha", route=str(tmp_path / "a.gpx"))
    p2 = Passage(name="bravo", route=str(tmp_path / "b.gpx"))
    save_passage(p1, dir_override=tmp_path)
    # bump bravo's updated to be later
    save_passage(p2, dir_override=tmp_path)
    p2.notes = "x"
    save_passage(p2, dir_override=tmp_path)
    listing = list_passages(dir_override=tmp_path)
    assert [p.name for p in listing][0] == "bravo"


def test_delete_returns_true_when_present(tmp_path: Path):
    p = Passage(name="killme", route=str(tmp_path / "k.gpx"))
    save_passage(p, dir_override=tmp_path)
    assert delete_passage("killme", dir_override=tmp_path) is True
    assert delete_passage("killme", dir_override=tmp_path) is False


def test_load_missing_raises(tmp_path: Path):
    with pytest.raises(FileNotFoundError):
        load_passage("never-saved", dir_override=tmp_path)


def test_invalid_preset_rejected(tmp_path: Path):
    with pytest.raises(ValueError):
        Passage(name="x", route=str(tmp_path / "r.gpx"),
                splitter_preset="bogus")


def test_empty_name_rejected(tmp_path: Path):
    with pytest.raises(ValueError):
        Passage(name="   ", route=str(tmp_path / "r.gpx"))


def test_corrupt_file_skipped_in_listing(tmp_path: Path):
    p = Passage(name="ok", route=str(tmp_path / "r.gpx"))
    save_passage(p, dir_override=tmp_path)
    (tmp_path / "broken.json").write_text("not json", encoding="utf-8")
    listing = list_passages(dir_override=tmp_path)
    assert len(listing) == 1
    assert listing[0].name == "ok"
