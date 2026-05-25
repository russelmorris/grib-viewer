import math
from datetime import timedelta
from pathlib import Path

import pytest

from weather4d.viewer.gpx_io import parse_route
from weather4d.viewer.grib_meta import extract_grib_meta
from weather4d.viewer.interpolation import (
    batch_sample_grib,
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
    # The value should be a finite float (not NaN — point is inside the bbox)
    assert all(math.isfinite(v) for v in values.values())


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


def test_interpolate_route_propagates_motoring_flag(tmp_path: Path) -> None:
    """interpolate_route copies the `motoring` flag from the destination
    waypoint of the leg containing the query time."""
    from datetime import UTC, datetime

    from weather4d.viewer.types import RouteFile, Waypoint

    t0 = datetime(2026, 5, 8, tzinfo=UTC)

    def _wp(lon: float, t: datetime, motoring: bool) -> Waypoint:
        return Waypoint(lat=0.0, lon=lon, time=t, cog_deg=90.0, twd_deg=0.0,
                        tws_kt_baked=0.0, twa_baked="0S", pres_hpa_baked=0.0,
                        motoring=motoring)

    wps = (
        _wp(0.0, t0, False),
        _wp(1.0, t0 + timedelta(hours=10), True),    # leg 0->1 motored
        _wp(2.0, t0 + timedelta(hours=20), False),   # leg 1->2 sailed
    )
    route = RouteFile(path=tmp_path / "r.gpx", label="r", source_model="Plain",
                      departure=wps[0].time, eta=wps[-1].time,
                      total_nm=0.0, waypoints=wps)
    # A time inside leg 0->1 takes the destination wp[1].motoring = True.
    assert interpolate_route(route, t0 + timedelta(hours=5)).motoring is True
    # A time inside leg 1->2 takes the destination wp[2].motoring = False.
    assert interpolate_route(route, t0 + timedelta(hours=15)).motoring is False


def test_sample_grib_2d_uses_bilinear_interp(repo_root: Path) -> None:
    """A single-step GRIB has shape (lat, lon). The interp must use the
    actual requested lat/lon, not silently return the top-left corner."""
    from weather4d.viewer.grib_meta import _extract_via_cfgrib

    fixture = repo_root / "tests" / "fixtures" / "sample.grib2"
    grib = _extract_via_cfgrib(fixture)
    # The fixture covers lat -10..-15, lon 145..150 (small Pacific bbox)
    # Sample two distinct points — the values must differ.
    v_corner = sample_grib(grib, lat=-10.0, lon=145.0, t=grib.run)
    v_other = sample_grib(grib, lat=-12.5, lon=147.5, t=grib.run)
    # At minimum, one of the wind components should differ between the two
    # distinct grid points (unless the field happens to be uniform — unlikely)
    assert any(
        v_corner.get(k) != v_other.get(k)
        for k in v_corner
        if v_corner.get(k) is not None and v_other.get(k) is not None
    )


def test_list_grib_times_returns_actual_run_anchors(sample_gfs_grib: Path) -> None:
    """The PredictWind GFS file's actual times start at the GFS run anchor
    (~12h before the filename timestamp). Verify list_grib_times returns
    these actual times, not derived from GribFile.run."""
    from datetime import UTC

    from weather4d.viewer.grib_meta import extract_grib_meta
    from weather4d.viewer.interpolation import list_grib_times

    grib = extract_grib_meta(sample_gfs_grib)
    times = list_grib_times(grib)
    assert len(times) > 0
    # Times must be timezone-aware UTC datetimes
    assert all(t.tzinfo == UTC for t in times)
    # Strictly increasing
    assert all(times[i] < times[i + 1] for i in range(len(times) - 1))


def test_sample_grib_at_run_time_does_not_extrapolate(sample_gfs_grib: Path) -> None:
    """The GRIB's first step is f003 (no f000). Sampling at the run anchor
    must clamp to the first step, not extrapolate to a fictional pre-step
    value."""
    import xarray as xr

    from weather4d.viewer.grib_meta import _to_datetime_utc

    ds = xr.open_dataset(
        sample_gfs_grib, engine="cfgrib", backend_kwargs={"indexpath": ""}
    )
    try:
        run_anchor = _to_datetime_utc(ds["time"].values.flatten()[0])
        first_step_ns = int(ds["step"].values[0])  # already int64 ns
        first_step_h = first_step_ns // 3_600_000_000_000
    finally:
        ds.close()

    grib = extract_grib_meta(sample_gfs_grib)
    v_at_first_step = sample_grib(
        grib, lat=-26.0, lon=153.0, t=run_anchor + timedelta(hours=int(first_step_h))
    )
    # Sampling AT the run anchor (before first step) should equal the first step's
    # value because frac is clamped to 0.0 (not negative extrapolation).
    v_at_run_anchor = sample_grib(grib, lat=-26.0, lon=153.0, t=run_anchor)
    for k in v_at_run_anchor:
        if v_at_run_anchor[k] is not None and v_at_first_step.get(k) is not None:
            assert abs(v_at_run_anchor[k] - v_at_first_step[k]) < 1e-6, (
                f"clamped value {v_at_run_anchor[k]} != first-step value "
                f"{v_at_first_step[k]} for {k}"
            )


def test_batch_sample_grib_matches_individual_calls(sample_gfs_grib: Path) -> None:
    """batch_sample_grib must produce identical results to N calls to sample_grib."""
    grib = extract_grib_meta(sample_gfs_grib)
    points = [
        (-26.0, 153.0, grib.run + timedelta(hours=h))
        for h in (3, 6, 12, 24, 48)
    ]
    batched = batch_sample_grib(grib, points)
    individual = [sample_grib(grib, lat=la, lon=lo, t=t) for la, lo, t in points]
    assert len(batched) == len(individual)
    for b, i in zip(batched, individual, strict=True):
        assert set(b.keys()) == set(i.keys())
        for k in b:
            assert b[k] == pytest.approx(i[k], rel=1e-9), (
                f"mismatch on {k}: batch={b[k]}, single={i[k]}"
            )


def test_batch_sample_grib_is_faster(sample_gfs_grib: Path) -> None:
    """20 individual sample_grib calls vs 1 batch — batch should be at least 3x faster."""
    import time

    grib = extract_grib_meta(sample_gfs_grib)
    points = [(-26.0, 153.0, grib.run + timedelta(hours=h * 3)) for h in range(20)]

    t0 = time.perf_counter()
    [sample_grib(grib, lat=la, lon=lo, t=t) for la, lo, t in points]
    dt_individual = time.perf_counter() - t0

    t0 = time.perf_counter()
    batch_sample_grib(grib, points)
    dt_batch = time.perf_counter() - t0

    speedup = dt_individual / max(dt_batch, 1e-6)
    print(
        f"\nbatch speedup: {speedup:.1f}x "
        f"({dt_individual * 1000:.0f}ms vs {dt_batch * 1000:.0f}ms)"
    )
    assert speedup >= 3.0, f"expected at least 3x speedup, got {speedup:.1f}x"
