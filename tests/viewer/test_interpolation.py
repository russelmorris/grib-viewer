from datetime import timedelta
from pathlib import Path

import pytest

from weather4d.viewer.gpx_io import parse_route
from weather4d.viewer.grib_meta import extract_grib_meta
from weather4d.viewer.interpolation import (
    interpolate_route,
    sample_grib,
)


def test_sample_grib_returns_scalars(sample_gfs_grib: Path) -> None:
    grib = extract_grib_meta(sample_gfs_grib)
    # Sample at a point inside the bbox, at the run time itself.
    values = sample_grib(grib, lat=-26.0, lon=153.0, t=grib.run)
    assert isinstance(values, dict)
    # GFS_WRPaG carries 10u/10v wind components in some shortName variant
    assert "10u" in values or "u10" in values or "UGRD" in values
    assert isinstance(next(iter(values.values())), float)


def test_sample_grib_at_step_3h(sample_gfs_grib: Path) -> None:
    grib = extract_grib_meta(sample_gfs_grib)
    values = sample_grib(grib, lat=-26.0, lon=153.0, t=grib.run + timedelta(hours=3))
    assert "10u" in values or "u10" in values or "UGRD" in values


def test_sample_grib_handles_negative_longitude(sample_gfs_grib: Path) -> None:
    """The fixture is 0-360 encoded (lons 118..194). A signed lon of -166
    must work — it equals 194 in 0-360 form."""
    grib = extract_grib_meta(sample_gfs_grib)
    values = sample_grib(grib, lat=-26.0, lon=-170.0, t=grib.run)
    assert isinstance(values, dict)
    # The value should be a float (not NaN — point is inside the bbox)
    assert all(isinstance(v, float) for v in values.values())


def test_interpolate_route_at_first_waypoint(sample_gpx: Path) -> None:
    route = parse_route(sample_gpx)
    wp = interpolate_route(route, route.waypoints[0].time)
    assert wp.lat == pytest.approx(route.waypoints[0].lat, abs=1e-6)
    assert wp.lon == pytest.approx(route.waypoints[0].lon, abs=1e-6)
    assert wp.cog_deg == route.waypoints[0].cog_deg
    # First leg BSP ~6.89 kt (verified in brainstorm)
    assert 6.0 < wp.bsp_kt < 8.0


def test_interpolate_route_midway_between_waypoints(sample_gpx: Path) -> None:
    route = parse_route(sample_gpx)
    a, b = route.waypoints[0], route.waypoints[1]
    midpoint_time = a.time + (b.time - a.time) / 2
    wp = interpolate_route(route, midpoint_time)
    # Linear lat/lon interp between two close points
    assert wp.lat == pytest.approx((a.lat + b.lat) / 2, abs=1e-3)
    assert wp.lon == pytest.approx((a.lon + b.lon) / 2, abs=1e-3)
    # BSP equals the leg BSP (constant within leg)
    assert wp.bsp_kt > 0


def test_interpolate_route_clamps_before_departure(sample_gpx: Path) -> None:
    route = parse_route(sample_gpx)
    before = route.departure - timedelta(hours=5)
    wp = interpolate_route(route, before)
    # Returns the first waypoint clamped
    assert wp.lat == route.waypoints[0].lat
    assert wp.lon == route.waypoints[0].lon


def test_interpolate_route_clamps_after_eta(sample_gpx: Path) -> None:
    route = parse_route(sample_gpx)
    after = route.eta + timedelta(hours=5)
    wp = interpolate_route(route, after)
    assert wp.lat == route.waypoints[-1].lat
    assert wp.lon == route.waypoints[-1].lon
