"""Test the non-Qt logic of SourcePanel: variable selection, source switching."""

from __future__ import annotations

import os

import pytest

# QtWebEngineWidgets needs an offscreen platform when running headless.
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from weather4d.sources.base import Variable
from weather4d.sources.noaa_gfs import NoaaGfs
from weather4d.sources.noaa_gfswave import NoaaGfsWave
from weather4d.ui.source_panel import SourcePanel


@pytest.fixture(scope="module")
def qt_app():
    app = QApplication.instance() or QApplication([])
    yield app


def test_source_switch_repopulates_variables(qt_app) -> None:
    panel = SourcePanel()
    # Default source is the first in _SOURCES (ECMWF Open Data) — has wind/gust/precip/cape
    panel.source_combo.setCurrentText("NOAA GFS")
    assert set(panel.var_checks.keys()) == NoaaGfs.supported_variables
    panel.source_combo.setCurrentText("NOAA GFS-Wave")
    assert set(panel.var_checks.keys()) == NoaaGfsWave.supported_variables


def test_horizon_clamps_when_source_changes(qt_app) -> None:
    panel = SourcePanel()
    panel.source_combo.setCurrentText("NOAA GFS")  # max=384
    panel.horizon.setValue(300)
    panel.source_combo.setCurrentText("ECMWF Open Data")  # max=144
    assert panel.horizon.value() == 144
    assert panel.horizon.maximum() == 144


def test_selected_bbox_returns_none_for_invalid(qt_app) -> None:
    panel = SourcePanel()
    panel.north.setValue(-10.0)
    panel.south.setValue(10.0)  # north < south → invalid
    panel.east.setValue(20.0)
    panel.west.setValue(-20.0)
    assert panel.selected_bbox() is None


def test_selected_bbox_returns_valid_bbox(qt_app) -> None:
    panel = SourcePanel()
    panel.north.setValue(-10.0)
    panel.south.setValue(-25.0)
    panel.east.setValue(165.0)
    panel.west.setValue(145.0)
    bb = panel.selected_bbox()
    assert bb is not None
    assert (bb.north, bb.south, bb.east, bb.west) == (-10.0, -25.0, 165.0, 145.0)


def test_set_bbox_emits_bbox_edited(qt_app) -> None:
    panel = SourcePanel()
    captured: list[tuple[float, float, float, float]] = []
    panel.bbox_edited.connect(lambda n, s, e, w: captured.append((n, s, e, w)))
    panel.set_bbox(10.0, -10.0, 20.0, -20.0)
    assert (10.0, -10.0, 20.0, -20.0) in captured


def test_selected_variables_only_includes_checked(qt_app) -> None:
    panel = SourcePanel()
    panel.source_combo.setCurrentText("NOAA GFS")
    # Check just one
    panel.var_checks[Variable.WIND10M_U].setChecked(True)
    panel.var_checks[Variable.WIND10M_V].setChecked(False)
    selected = panel.selected_variables()
    assert Variable.WIND10M_U in selected
    assert Variable.WIND10M_V not in selected
