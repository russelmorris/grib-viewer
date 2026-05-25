"""Pure-logic helpers for the chart/map splitter presets.

The Qt widget consumes these to call ``QSplitter.setSizes()`` and to cycle
through presets on a keyboard shortcut. Keeping the logic out of the widget
makes it unit-testable without instantiating a QApplication.
"""

from __future__ import annotations

PRESETS: tuple[str, ...] = ("map_full", "50_50", "chart_full", "side_by_side")
_DEFAULT = "50_50"

# Minimum chart height when "map_full" is active so the user can still see
# the chart titlebar and grab the splitter handle.
_CHART_MIN_PX = 200


def preset_sizes(preset: str, *, total: int) -> list[int]:
    """Return ``[chart, map]`` sizes that sum to ``total`` for the given preset.

    The ``side_by_side`` preset returns 50/50 sizes — its semantics differ
    only in the splitter ORIENTATION, which the widget swaps separately."""
    if preset in ("50_50", "side_by_side"):
        half = total // 2
        return [half, total - half]
    if preset == "chart_full":
        return [total, 0]
    if preset == "map_full":
        return [_CHART_MIN_PX, max(0, total - _CHART_MIN_PX)]
    raise ValueError(f"unknown preset: {preset!r}")


def is_horizontal(preset: str) -> bool:
    """Whether the preset wants a left/right (horizontal) splitter rather
    than the default top/bottom (vertical) layout."""
    return preset == "side_by_side"


def next_preset(current: str) -> str:
    """Cycle: map_full → 50_50 → chart_full → side_by_side → map_full."""
    if current not in PRESETS:
        return _DEFAULT
    i = PRESETS.index(current)
    return PRESETS[(i + 1) % len(PRESETS)]
