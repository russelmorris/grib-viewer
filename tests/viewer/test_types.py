from datetime import UTC, datetime
from pathlib import Path

from weather4d.sources.base import BBox, Variable
from weather4d.viewer.types import (
    ActiveSelection,
    GribFile,
    InterpolatedWaypoint,
    RouteFile,
    Waypoint,
)


def test_grib_file_construction() -> None:
    f = GribFile(
        path=Path("/tmp/x.grb"),
        label="GFS 27 Apr 01:20Z",
        model="GFS",
        kind="weather",
        run=datetime(2026, 4, 27, 1, 20, tzinfo=UTC),
        bbox=BBox(north=-8.0, south=-51.0, east=-118.0, west=-166.0),
        horizon_h=360,
        step_h=3,
        variables=frozenset({Variable.WIND10M_U, Variable.WIND10M_V}),
    )
    assert f.kind == "weather"
    assert f.label == "GFS 27 Apr 01:20Z"


def test_waypoint_construction() -> None:
    wp = Waypoint(
        lat=-26.16,
        lon=153.24,
        time=datetime(2026, 5, 2, 1, 51, tzinfo=UTC),
        cog_deg=137.0,
        twd_deg=171.0,
        tws_kt_baked=11.6,
        twa_baked="34S",
        pres_hpa_baked=1017.0,
    )
    assert wp.lat == -26.16
    assert wp.tws_kt_baked == 11.6


def test_route_file_total_nm_field() -> None:
    rf = RouteFile(
        path=Path("/tmp/r.gpx"),
        label="test",
        source_model="GFS",
        departure=datetime(2026, 5, 2, 1, 51, tzinfo=UTC),
        eta=datetime(2026, 5, 9, 1, 24, tzinfo=UTC),
        total_nm=1276.0,
        waypoints=(),
    )
    assert rf.total_nm == 1276.0


def test_interpolated_waypoint_carries_bsp() -> None:
    iw = InterpolatedWaypoint(
        lat=-26.16,
        lon=153.24,
        time=datetime(2026, 5, 2, 1, 51, tzinfo=UTC),
        cog_deg=137.0,
        twd_deg=171.0,
        bsp_kt=7.7,
    )
    assert iw.bsp_kt == 7.7


def test_active_selection_defaults_none() -> None:
    sel = ActiveSelection(
        weather=None,
        waves_currents=None,
        route=None,
        playhead_time=datetime(2026, 4, 27, 0, 0, tzinfo=UTC),
    )
    assert sel.weather is None
    assert sel.waves_currents is None
    assert sel.route is None
