"""Tests for the polar-driven plain-route simulator."""
from __future__ import annotations

import csv
from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np
import pytest
import xarray as xr

from weather4d.viewer.polar_sim import (
    CombinedPolar, MotorConfig, load_combined_polar, simulate_plain_route,
    simulate_with_polar, DEFAULT_POLAR_PATH,
)
from weather4d.viewer.types import RouteFile, Waypoint


def _identity_polar() -> CombinedPolar:
    """A polar whose BSP equals the TWS, regardless of TWA — lets a test
    drive the boat speed directly via the wind sampler."""
    return CombinedPolar(
        twa_axis=(0.0, 180.0),
        tws_axis=(0.0, 100.0),
        matrix=((0.0, 100.0), (0.0, 100.0)),
    )


def _route(tmp_path: Path, n_legs: int) -> RouteFile:
    """A west-to-east route at the equator, one degree of longitude per leg
    (~60 nm each)."""
    departure = datetime(2026, 5, 8, tzinfo=UTC)
    wps = tuple(
        Waypoint(lat=0.0, lon=float(i), time=departure,
                 cog_deg=90.0, twd_deg=0.0, tws_kt_baked=0.0,
                 twa_baked="0S", pres_hpa_baked=0.0)
        for i in range(n_legs + 1)
    )
    return RouteFile(path=tmp_path / "r.gpx", label="r", source_model="Plain",
                     departure=departure, eta=departure + timedelta(hours=1),
                     total_nm=0.0, waypoints=wps)


def _wind_by_lon(tws_for_lon: dict[int, float]):
    """Wind sampler returning a TWS that depends on the integer longitude of
    the sample point — lets a test give each leg a different wind."""
    def sample(lat: float, lon: float, t):
        return tws_for_lon[int(round(lon))], 0.0
    return sample


def test_motoring_kicks_in_in_light_air(tmp_path: Path):
    """With wind too light for the polar to make the min sailing speed,
    every leg motors at the fixed motoring speed."""
    route = _route(tmp_path, n_legs=3)
    motor = MotorConfig(min_sail_kt=4.0, motor_kt=7.5)
    # Identity polar + 2 kt wind -> BSP = 2 kt < 4 kt min -> motor every leg.
    result = simulate_with_polar(
        route, _wind_by_lon({0: 2.0, 1: 2.0, 2: 2.0, 3: 2.0}),
        _identity_polar(), motor=motor,
    )
    assert result.waypoints[0].motoring is False
    assert all(wp.motoring for wp in result.waypoints[1:])
    # Three ~60 nm legs at 7.5 kt -> ~24 h. Polar BSP of 2 kt would be ~90 h.
    leg_h = (result.eta - result.departure).total_seconds() / 3600
    assert 22 < leg_h < 26, f"expected ~24 h motoring, got {leg_h:.1f} h"


def test_default_polar_loads():
    p = load_combined_polar()
    assert isinstance(p, CombinedPolar)
    assert p.twa_axis[0] == 0
    assert p.twa_axis[-1] == 180
    assert p.tws_axis[0] == 0
    # Outremer 55 polar has TWA=60 deg @ TWS=10 kt around 8.5 kt.
    bsp = p.bsp(60.0, 10.0)
    assert 7.5 < bsp < 9.5, f"unexpected BSP at TWA=60 TWS=10: {bsp}"


def test_polar_clamps_outside_range(tmp_path):
    p = load_combined_polar()
    # 200 kt TWS clamps to top of axis
    bsp_clamped = p.bsp(90.0, 200.0)
    bsp_max = p.bsp(90.0, p.tws_axis[-1])
    assert bsp_clamped == pytest.approx(bsp_max)


def test_simulate_writes_corrected_timestamps(tmp_path: Path):
    """Build a tiny synthetic route + wind NC, run simulator, verify
    timestamps advance using polar BSP."""
    # Route: 2 waypoints, ~60 nm apart at lat=0, going east.
    departure = datetime(2026, 5, 8, 0, 0, 0, tzinfo=UTC)
    eta_placeholder = departure + timedelta(hours=10)
    wps = (
        Waypoint(lat=0.0, lon=0.0, time=departure,
                 cog_deg=90.0, twd_deg=0.0,
                 tws_kt_baked=0.0, twa_baked="0S", pres_hpa_baked=0.0),
        Waypoint(lat=0.0, lon=1.0, time=eta_placeholder,
                 cog_deg=90.0, twd_deg=0.0,
                 tws_kt_baked=0.0, twa_baked="0S", pres_hpa_baked=0.0),
    )
    route = RouteFile(
        path=tmp_path / "test.gpx",
        label="Test", source_model="Plain",
        departure=departure, eta=eta_placeholder, total_nm=60.0,
        waypoints=wps,
    )

    # Synthetic wind NC: 2 waypoints x 24 timesteps, 10 m/s westerly wind
    # (i.e. wind FROM 270, blowing east → tailwind for our east-bound boat).
    n_t = 24
    times = np.array([np.datetime64(departure + timedelta(hours=h), "ns")
                       for h in range(n_t)])
    n_w = 2
    # 10 m/s east-flowing wind: u=+10, v=0 (vector points east)
    # Wind FROM dir = atan2(-u, -v) = atan2(-10, 0) = -90 -> 270 deg
    u = np.full((n_w, n_t), 10.0, dtype="float32")
    v = np.zeros((n_w, n_t), dtype="float32")
    ds = xr.Dataset(
        data_vars={
            "u10": (("waypoint", "time"), u),
            "v10": (("waypoint", "time"), v),
        },
        coords={
            "time": times,
            "waypoint_lat": ("waypoint", np.array([0.0, 0.0])),
            "waypoint_lon": ("waypoint", np.array([0.0, 1.0])),
        },
        attrs={"source": "windy.com node-API point-forecast",
               "model": "ECMWF",
               "run": departure.strftime("%Y-%m-%dT%H:%M:%SZ")},
    )
    nc_path = tmp_path / "wind.nc"
    ds.to_netcdf(nc_path)
    ds.close()

    # Simulate
    new_route = simulate_plain_route(route, nc_path)

    # Departure unchanged, ETA should now be polar-derived.
    assert new_route.departure == departure
    assert new_route.eta != eta_placeholder
    # ~60 nm leg with 10 m/s (~19 kt) tailwind on Outremer should take
    # significantly less than the 10-hour placeholder (probably ~6-8 hours).
    leg_h = (new_route.eta - new_route.departure).total_seconds() / 3600
    assert 4 < leg_h < 12, f"unexpected leg duration: {leg_h:.1f} h"
    # Baked wind data on 2nd waypoint should reflect the 10 m/s wind.
    wp1 = new_route.waypoints[1]
    assert 18 < wp1.tws_kt_baked < 21, f"baked TWS off: {wp1.tws_kt_baked}"
    # COG ~ 90 (east). TWD ~270 (from west). TWA should be ~180 (dead downwind).
    assert wp1.cog_deg == 90 or wp1.cog_deg == 89  # bearing of equator-east ≈ 90
    assert 260 <= wp1.twd_deg <= 280


def test_strong_wind_never_motors(tmp_path: Path):
    """In good breeze the polar always beats the min sailing speed, so no
    leg motors and timing comes from the polar."""
    route = _route(tmp_path, n_legs=3)
    motor = MotorConfig(min_sail_kt=4.0, motor_kt=7.5)
    # Identity polar + 20 kt wind -> BSP = 20 kt, well above the 4 kt min.
    result = simulate_with_polar(
        route, _wind_by_lon({0: 20.0, 1: 20.0, 2: 20.0, 3: 20.0}),
        _identity_polar(), motor=motor,
    )
    assert all(wp.motoring is False for wp in result.waypoints)
    # Three ~60 nm legs at 20 kt -> ~9 h. Motoring at 7.5 kt would be ~24 h.
    leg_h = (result.eta - result.departure).total_seconds() / 3600
    assert 7 < leg_h < 11, f"expected ~9 h sailing, got {leg_h:.1f} h"


def test_hysteresis_band_keeps_motoring_until_recovery(tmp_path: Path):
    """Once motoring, the boat keeps motoring through a leg whose polar speed
    is above the min but below the recovery threshold; it resumes sailing
    only once the polar speed clears the band."""
    route = _route(tmp_path, n_legs=3)
    motor = MotorConfig(min_sail_kt=4.0, motor_kt=7.5, recovery_margin_kt=1.0)
    result = simulate_with_polar(
        route, _wind_by_lon({0: 3.0, 1: 4.5, 2: 6.0, 3: 6.0}),
        _identity_polar(), motor=motor,
    )
    # Leg 1: BSP 3 < 4 min -> motoring starts.
    assert result.waypoints[1].motoring is True
    # Leg 2: BSP 4.5 is above the min (4) but below recovery (5) -> stays motoring.
    assert result.waypoints[2].motoring is True
    # Leg 3: BSP 6 clears the recovery threshold (5) -> sailing resumes.
    assert result.waypoints[3].motoring is False


def test_motor_none_leaves_simulation_unchanged(tmp_path: Path):
    """With no MotorConfig the boat always sails — slow polar speeds are kept
    and no waypoint is flagged motoring."""
    route = _route(tmp_path, n_legs=3)
    result = simulate_with_polar(
        route, _wind_by_lon({0: 2.0, 1: 2.0, 2: 2.0, 3: 2.0}),
        _identity_polar(),
    )
    assert all(wp.motoring is False for wp in result.waypoints)
    # 2 kt polar BSP over three ~60 nm legs -> ~90 h, not the ~24 h of motoring.
    leg_h = (result.eta - result.departure).total_seconds() / 3600
    assert 85 < leg_h < 95, f"expected ~90 h on polar speed, got {leg_h:.1f} h"


def test_simulate_short_circuits_lt_2_waypoints(tmp_path):
    wp = Waypoint(lat=0, lon=0, time=datetime.now(tz=UTC), cog_deg=0,
                   twd_deg=0, tws_kt_baked=0, twa_baked="0S", pres_hpa_baked=0)
    r = RouteFile(path=tmp_path/"x.gpx", label="x", source_model="Plain",
                   departure=datetime.now(tz=UTC), eta=datetime.now(tz=UTC),
                   total_nm=0, waypoints=(wp,))
    assert simulate_plain_route(r, tmp_path / "no.nc") is r
