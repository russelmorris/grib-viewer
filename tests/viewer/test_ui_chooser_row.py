import os
from datetime import UTC, datetime
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from weather4d.sources.base import BBox, Variable
from weather4d.ui.viewer.chooser_row import ChooserRow
from weather4d.viewer.types import GribFile, RouteFile


@pytest.fixture(scope="module")
def qt_app():
    app = QApplication.instance() or QApplication([])
    yield app


def _make_grib(model: str, kind: str) -> GribFile:
    return GribFile(
        path=Path(f"/tmp/{model}.grb"),
        label=f"{model} test",
        model=model,
        kind=kind,
        run=datetime(2026, 4, 27, 0, 0, tzinfo=UTC),
        bbox=BBox(north=-8.0, south=-51.0, east=-118.0, west=-166.0),
        horizon_h=360,
        step_h=3,
        variables=frozenset({Variable.WIND10M_U}),
    )


def _make_route() -> RouteFile:
    return RouteFile(
        path=Path("/tmp/r.gpx"),
        label="test route",
        source_model="GFS",
        departure=datetime(2026, 5, 2, 0, 0, tzinfo=UTC),
        eta=datetime(2026, 5, 5, 0, 0, tzinfo=UTC),
        total_nm=500,
        waypoints=(),
    )


def test_populates_dropdowns_by_kind(qt_app) -> None:
    row = ChooserRow()
    gribs = [
        _make_grib("GFS", "weather"),
        _make_grib("ECMWF", "weather"),
        _make_grib("ECMWF_Wave", "waves"),
    ]
    routes = [_make_route()]
    row.populate(gribs=gribs, routes=routes)

    # Weather dropdown has 2 items + "(none)"
    assert row.weather_combo.count() == 3
    # Waves/currents dropdown has 1 + "(none)"
    assert row.waves_combo.count() == 2
    # Route dropdown has 1 + "(none)"
    assert row.route_combo.count() == 2


def test_emits_selection_change(qt_app) -> None:
    row = ChooserRow()
    gribs = [_make_grib("GFS", "weather")]
    row.populate(gribs=gribs, routes=[])
    fired: list[str] = []
    row.selection_changed.connect(lambda: fired.append("changed"))
    row.weather_combo.setCurrentIndex(1)  # pick the GFS one
    assert fired == ["changed"]


def test_selected_returns_files(qt_app) -> None:
    row = ChooserRow()
    g = _make_grib("GFS", "weather")
    w = _make_grib("ECMWF_Wave", "waves")
    r = _make_route()
    row.populate(gribs=[g, w], routes=[r])
    row.weather_combo.setCurrentIndex(1)
    row.waves_combo.setCurrentIndex(1)
    row.route_combo.setCurrentIndex(1)
    weather, waves, route = row.selected()
    assert weather is g
    assert waves is w
    assert route is r


def test_none_selection(qt_app) -> None:
    row = ChooserRow()
    row.populate(gribs=[], routes=[])
    weather, waves, route = row.selected()
    assert weather is None
    assert waves is None
    assert route is None
