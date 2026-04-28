"""Pure-logic tests for splitter preset sizing — no Qt required."""

from __future__ import annotations

import pytest

from weather4d.ui.viewer.splitter_presets import (
    PRESETS,
    next_preset,
    preset_sizes,
)


def test_known_presets():
    assert set(PRESETS) == {"map_full", "50_50", "chart_full"}


def test_preset_sizes_50_50():
    assert preset_sizes("50_50", total=1240) == [620, 620]


def test_preset_sizes_chart_full():
    sizes = preset_sizes("chart_full", total=1240)
    assert sizes[1] == 0
    assert sizes[0] == 1240


def test_preset_sizes_map_full():
    # Chart keeps a small minimum so user can drag back.
    sizes = preset_sizes("map_full", total=1240)
    assert sizes[0] == 200
    assert sizes[1] == 1040


def test_preset_sizes_unknown_raises():
    with pytest.raises(ValueError):
        preset_sizes("garbage", total=1000)


def test_next_preset_cycle():
    assert next_preset("map_full") == "50_50"
    assert next_preset("50_50") == "chart_full"
    assert next_preset("chart_full") == "map_full"


def test_next_preset_unknown_returns_default():
    assert next_preset("nonsense") == "50_50"
