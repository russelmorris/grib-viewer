"""Tests for densify_route — recursive bisection of long GPX legs."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from weather4d.viewer.gpx_io import densify_route, parse_route
from weather4d.viewer.types import RouteFile, Waypoint


def _wp(lat: float, lon: float, t: datetime, **kw) -> Waypoint:
    """Concise Waypoint constructor for tests."""
    return Waypoint(
        lat=lat, lon=lon, time=t,
        cog_deg=kw.get("cog", 90.0),
        twd_deg=kw.get("twd", 180.0),
        tws_kt_baked=kw.get("tws", 12.0),
        twa_baked=kw.get("twa", "30S"),
        pres_hpa_baked=kw.get("pres", 1015.0),
        synthetic=kw.get("synthetic", False),
    )


def _route(*wps: Waypoint) -> RouteFile:
    """Build a RouteFile from a tuple of waypoints."""
    return RouteFile(
        path=Path("test.gpx"), label="test", source_model="GFS",
        departure=wps[0].time, eta=wps[-1].time,
        total_nm=0.0,  # not relevant to densification tests
        waypoints=tuple(wps),
    )


_T0 = datetime(2026, 5, 1, 0, 0, tzinfo=UTC)


def test_no_change_when_legs_short():
    """A route whose legs are already <30 nm should be returned unchanged."""
    # 0.1 deg lat ≈ 6 nm; well under threshold
    r = _route(
        _wp(0.0, 0.0, _T0),
        _wp(0.1, 0.0, _T0 + timedelta(hours=1)),
        _wp(0.2, 0.0, _T0 + timedelta(hours=2)),
    )
    out = densify_route(r, max_leg_nm=30.0)
    assert len(out.waypoints) == 3
    assert all(not wp.synthetic for wp in out.waypoints)


def test_single_long_leg_bisects():
    """A 60 nm leg gets one inserted midpoint; both halves are ≤30 nm."""
    # 1 deg lat = 60 nm
    r = _route(
        _wp(0.0, 0.0, _T0),
        _wp(1.0, 0.0, _T0 + timedelta(hours=10)),
    )
    out = densify_route(r, max_leg_nm=31.0)  # 1deg lat = 60.04nm; halves are 30.02nm
    assert len(out.waypoints) == 3
    assert out.waypoints[0].synthetic is False
    assert out.waypoints[1].synthetic is True
    assert out.waypoints[-1].synthetic is False
    # midpoint position = halfway in lat, time
    mid = out.waypoints[1]
    assert abs(mid.lat - 0.5) < 1e-9
    assert abs(mid.lon - 0.0) < 1e-9
    assert mid.time == _T0 + timedelta(hours=5)


def test_recursive_bisect_until_under_threshold():
    """A 95 nm leg should split into 4 equal sub-legs (~24 nm each)."""
    # ~95 nm lat span
    r = _route(
        _wp(0.0, 0.0, _T0),
        _wp(95 / 60.0, 0.0, _T0 + timedelta(hours=20)),
    )
    out = densify_route(r, max_leg_nm=30.0)
    # Recursive bisection on a single 95 nm leg: 1 split → two ~47.5 nm halves,
    # each split again → 4 sub-legs → 5 total waypoints.
    assert len(out.waypoints) == 5
    # First and last are originals.
    assert not out.waypoints[0].synthetic
    assert not out.waypoints[-1].synthetic
    # Middles are synthetic.
    for wp in out.waypoints[1:-1]:
        assert wp.synthetic
    # Times monotonically increase.
    for a, b in zip(out.waypoints[:-1], out.waypoints[1:]):
        assert a.time < b.time


def test_endpoints_preserved_exactly():
    """The first and last waypoint must remain bit-identical (lat/lon/time)."""
    r = _route(
        _wp(10.0, 20.0, _T0),
        _wp(15.0, 25.0, _T0 + timedelta(hours=50)),  # ~415 nm — many splits
    )
    out = densify_route(r, max_leg_nm=30.0)
    assert out.waypoints[0].lat == 10.0
    assert out.waypoints[0].lon == 20.0
    assert out.waypoints[0].time == _T0
    assert out.waypoints[-1].lat == 15.0
    assert out.waypoints[-1].lon == 25.0
    assert out.waypoints[-1].time == _T0 + timedelta(hours=50)


def test_route_metadata_preserved():
    """Densification must keep label, source_model, path, departure, eta."""
    r = _route(
        _wp(0.0, 0.0, _T0),
        _wp(2.0, 0.0, _T0 + timedelta(hours=20)),
    )
    out = densify_route(r, max_leg_nm=30.0)
    assert out.label == "test"
    assert out.source_model == "GFS"
    assert out.path == Path("test.gpx")
    assert out.departure == _T0
    assert out.eta == _T0 + timedelta(hours=20)


def test_real_predictwind_gpx_has_no_long_legs_after_densify():
    """End-to-end against the committed PredictWind sample."""
    sample = Path(__file__).resolve().parents[1] / "fixtures" / "predictwind"
    gpx = next(sample.glob("*.gpx"), None)
    if gpx is None:
        pytest.skip("PredictWind GPX fixture not present")
    route = parse_route(gpx)
    dense = densify_route(route, max_leg_nm=30.0)
    # Compute leg distances and assert all ≤30 nm with a tiny tolerance.
    from weather4d.viewer.gpx_io import _great_circle_nm
    for a, b in zip(dense.waypoints[:-1], dense.waypoints[1:]):
        d = _great_circle_nm(a.lat, a.lon, b.lat, b.lon)
        assert d <= 30.0 + 1e-6, f"leg too long: {d} nm"
    # Original waypoints (synthetic=False) must be a subsequence of dense.
    originals = [wp for wp in dense.waypoints if not wp.synthetic]
    assert len(originals) == len(route.waypoints)
    for a, b in zip(originals, route.waypoints):
        assert a.lat == b.lat and a.lon == b.lon and a.time == b.time


def test_library_densifies_on_add(tmp_path):
    """Library.add_file must store a densified RouteFile, not the raw parse."""
    from weather4d.viewer.library import Library
    # The PredictWind GPX shipped at the project root (note "preditcWind" typo).
    project_root = Path(__file__).resolve().parents[2]
    gpx_candidates = list((project_root / "preditcWind").glob("*.gpx"))
    if not gpx_candidates:
        # Fall back to the canonical fixture path just in case it gets relocated.
        gpx_candidates = list(
            (Path(__file__).resolve().parents[1] / "fixtures" / "predictwind").glob("*.gpx")
        )
    if not gpx_candidates:
        pytest.skip("No PredictWind GPX fixture available")
    gpx = gpx_candidates[0]
    lib = Library()
    kind = lib.add_file(gpx)
    assert kind == "route"
    [stored] = lib.routes
    # Densified routes always contain at least one synthetic waypoint on the
    # 14-day Pacific passage sample (≥1000 nm has many >30 nm legs).
    assert any(wp.synthetic for wp in stored.waypoints)
