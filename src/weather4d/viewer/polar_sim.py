"""Polar-driven route simulation for plain GPX routes.

Forward-simulates a passage by sampling wind from a wind source (a Windy
point-forecast NetCDF or a regular GRIB) at each leg's start, looking up
the boat speed from a polar (TWA × TWS → BSP), and advancing the time.
The result is a ``RouteFile`` with realistic per-waypoint timestamps and
baked TWS/TWD/TWA values.

Two simulation entry points:
    - ``simulate_with_polar(route, wind_sampler, polar)`` — polar-driven.
    - ``simulate_with_fixed_speed(route, bsp_kt)`` — constant boat speed.

Wind sampler is a callable ``(lat, lon, dt) -> (u_ms, v_ms) | None`` so
the simulator stays agnostic to whether the data lives in a Windy NC or
a GRIB. ``windy_wind_sampler`` and ``grib_wind_sampler`` build it.

Default polar: data/polars/outremer_55/combined.csv (TWA × TWS → BSP).
"""
from __future__ import annotations

import csv
import logging
import math
from bisect import bisect_left
from dataclasses import dataclass, replace
from datetime import timedelta
from pathlib import Path

import numpy as np
import xarray as xr

from .gpx_io import _great_circle_nm
from .types import RouteFile, Waypoint

log = logging.getLogger(__name__)

_PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent.parent
DEFAULT_POLAR_PATH = _PROJECT_ROOT / "data" / "polars" / "outremer_55" / "combined.csv"

_MS_TO_KT = 1.943844


@dataclass(frozen=True)
class CombinedPolar:
    """TWA (deg, 0–180) × TWS (kt) → BSP (kt) lookup with bilinear interp."""

    twa_axis: tuple[float, ...]   # ascending, e.g. (0, 30, 35, ..., 180)
    tws_axis: tuple[float, ...]   # ascending, e.g. (0, 2, 4, ..., 70)
    matrix: tuple[tuple[float, ...], ...]  # matrix[i_twa][i_tws] = BSP kt

    def bsp(self, twa_deg: float, tws_kt: float) -> float:
        """Bilinear-interpolated boat speed (kt) for ``|TWA|`` (deg) and TWS (kt).
        Out-of-range values clip to the nearest axis edge — extrapolating polars
        beyond their measured range is a worse approximation than clamping."""
        twa = abs(twa_deg) % 360.0
        if twa > 180.0:
            twa = 360.0 - twa
        ti0, ti1, tf = _bracket(self.twa_axis, twa)
        si0, si1, sf = _bracket(self.tws_axis, tws_kt)
        b00 = self.matrix[ti0][si0]
        b01 = self.matrix[ti0][si1]
        b10 = self.matrix[ti1][si0]
        b11 = self.matrix[ti1][si1]
        b0 = b00 * (1 - sf) + b01 * sf
        b1 = b10 * (1 - sf) + b11 * sf
        return b0 * (1 - tf) + b1 * tf


@dataclass(frozen=True)
class MotorConfig:
    """Light-air motoring model for polar simulation.

    Each leg, if the polar-predicted boat speed falls below ``min_sail_kt``
    the boat motors at the fixed ``motor_kt`` instead. A hysteresis band
    stops jittery sail/motor alternation: once motoring, the boat resumes
    sailing only when the polar speed recovers to at least
    ``min_sail_kt + recovery_margin_kt``.
    """

    min_sail_kt: float                  # polar BSP below this -> start motoring
    motor_kt: float                     # fixed motoring speed
    recovery_margin_kt: float = 1.0     # resume sailing once BSP >= min + this


def _bracket(axis: tuple[float, ...], v: float) -> tuple[int, int, float]:
    """Return (i0, i1, frac) with axis[i0] <= v <= axis[i1] and
    frac = (v - axis[i0]) / (axis[i1] - axis[i0]). Clamps outside axis."""
    if v <= axis[0]:
        return 0, 0, 0.0
    if v >= axis[-1]:
        n = len(axis) - 1
        return n, n, 0.0
    j = bisect_left(axis, v)
    i0 = j - 1
    i1 = j
    span = axis[i1] - axis[i0]
    return i0, i1, (v - axis[i0]) / span if span > 0 else 0.0


def load_combined_polar(path: Path | None = None) -> CombinedPolar:
    """Read a `twa,tws_<v>,tws_<v>,...` CSV. Header column 0 is "twa"
    (lowercase), subsequent columns are tws_<float>. This format is what
    ``polars_io.write_polar_csv`` writes."""
    p = path or DEFAULT_POLAR_PATH
    with p.open(newline="", encoding="utf-8") as f:
        reader = csv.reader(f)
        header = next(reader)
        if header[0].strip().lower() != "twa":
            raise ValueError(f"unexpected header in {p}: {header[0]!r}")
        tws_axis: list[float] = []
        for col in header[1:]:
            col = col.strip()
            if not col.lower().startswith("tws_"):
                raise ValueError(f"bad TWS column header in {p}: {col!r}")
            tws_axis.append(float(col[4:]))
        twa_axis: list[float] = []
        matrix: list[tuple[float, ...]] = []
        for row in reader:
            if not row:
                continue
            twa_axis.append(float(row[0]))
            matrix.append(tuple(float(c) for c in row[1:]))
    return CombinedPolar(
        twa_axis=tuple(twa_axis),
        tws_axis=tuple(tws_axis),
        matrix=tuple(matrix),
    )


def _bearing_deg(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    phi1 = math.radians(lat1); phi2 = math.radians(lat2)
    dlon = math.radians(lon2 - lon1)
    y = math.sin(dlon) * math.cos(phi2)
    x = (math.cos(phi1) * math.sin(phi2)
         - math.sin(phi1) * math.cos(phi2) * math.cos(dlon))
    return (math.degrees(math.atan2(y, x)) + 360.0) % 360.0


WindSampler = "callable"  # (lat, lon, datetime) -> (tws_kt, twd_deg)


def windy_wind_sampler(windy_nc_path: Path):
    """Build a wind sampler closure that reads u10/v10 from a Windy
    point-forecast NetCDF (waypoint × time)."""
    ds = xr.open_dataset(windy_nc_path, engine="netcdf4")
    wp_lats = ds["waypoint_lat"].values
    wp_lons = ds["waypoint_lon"].values
    nc_times = ds["time"].values
    nc_times_ms = [
        int(t.astype("datetime64[s]").astype("int64")) * 1000
        for t in nc_times
    ]
    u_arr = ds["u10"].values
    v_arr = ds["v10"].values
    ds.close()

    def sample(lat: float, lon: float, t):
        t_ms = int(t.timestamp() * 1000)
        dlat = wp_lats - lat
        dlon = wp_lons - lon
        wi = int((dlat * dlat + dlon * dlon).argmin())
        ti = min(range(len(nc_times_ms)), key=lambda i: abs(nc_times_ms[i] - t_ms))
        u = float(u_arr[wi, ti])
        v = float(v_arr[wi, ti])
        if not (math.isfinite(u) and math.isfinite(v)):
            return 0.0, 0.0
        return math.hypot(u, v) * _MS_TO_KT, math.degrees(math.atan2(-u, -v)) % 360.0

    return sample


def grib_wind_sampler(grib):
    """Build a wind sampler from a regular weather GRIB. Pre-loads u10/v10
    plus the lat/lon/time axes into memory ONCE so the per-call cost is
    just an O(N+T) bracket+interp — about 1ms per query. Otherwise the
    polar simulation reopens the GRIB once per leg (~1-2 s × 80 legs =
    a 2-minute UI hang)."""
    from bisect import bisect_left
    import numpy as _np
    from .interpolation import _open_grib_dataset

    _U_KEYS = ("10u", "u10", "UGRD")
    _V_KEYS = ("10v", "v10", "VGRD")

    ds = _open_grib_dataset(grib.path)
    try:
        u_name = next((k for k in _U_KEYS if k in ds.data_vars), None)
        v_name = next((k for k in _V_KEYS if k in ds.data_vars), None)
        if not u_name or not v_name:
            ds.close()
            def _zero(*_a, **_kw): return 0.0, 0.0
            return _zero
        lat_arr = ds["latitude"].values.astype("float64")
        lon_arr = ds["longitude"].values.astype("float64")
        # Time-axis layout: scalar run + step axis OR multi-time index.
        time_vals = ds["time"].values
        if _np.ndim(time_vals) == 0:
            base_s = int(_np.datetime64(time_vals, "s").astype("int64"))
            if "step" in ds.coords:
                step_arr = ds["step"].values.astype("int64")
                time_arr_ns = base_s * 10**9 + step_arr
            else:
                time_arr_ns = _np.array([base_s * 10**9], dtype="int64")
        else:
            time_arr_ns = time_vals.astype("datetime64[ns]").astype("int64")
        u_data = ds[u_name].values
        v_data = ds[v_name].values
        u_dims = ds[u_name].dims
        v_dims = ds[v_name].dims
    finally:
        ds.close()

    # Reduce data to (T, lat, lon). Common dim layouts:
    #   ("step", "latitude", "longitude")   ← weather GRIBs (most common)
    #   ("time", "latitude", "longitude")   ← wave GRIBs
    def _reorder(arr, dims):
        if len(dims) == 3:
            return arr  # assume the leading axis is time/step
        return arr  # 2D (single-step) — handled below

    u_data = _reorder(u_data, u_dims)
    v_data = _reorder(v_data, v_dims)

    lat_asc = lat_arr[0] <= lat_arr[-1]
    lon_min = float(lon_arr.min())

    def _bracket(axis, v):
        if v <= axis[0]:
            return 0, 0, 0.0
        if v >= axis[-1]:
            n = len(axis) - 1
            return n, n, 0.0
        j = bisect_left(axis, v)
        i0 = j - 1
        span = axis[j] - axis[i0]
        return i0, j, (v - axis[i0]) / span if span > 0 else 0.0

    def sample(lat: float, lon: float, t):
        lon_use = lon
        if lon_min >= 0 and lon < 0:
            lon_use = lon + 360.0
        t_ns = int(t.timestamp() * 10**9)

        # Bracket + bilinear-interp lat/lon
        if lat_asc:
            li0, li1, lf = _bracket(lat_arr, lat)
        else:
            # Reverse-iter brackets
            rev = lat_arr[::-1]
            ri0, ri1, lf = _bracket(rev, lat)
            li0 = len(lat_arr) - 1 - ri0
            li1 = len(lat_arr) - 1 - ri1
        oi0, oi1, of = _bracket(lon_arr, lon_use)

        # Time bracket
        if u_data.ndim == 3 and len(time_arr_ns) > 1:
            ti0, ti1, tf = _bracket(time_arr_ns, t_ns)
        else:
            ti0 = ti1 = 0; tf = 0.0

        def _interp(arr):
            if arr.ndim == 3:
                v00a = arr[ti0, li0, oi0]; v01a = arr[ti0, li0, oi1]
                v10a = arr[ti0, li1, oi0]; v11a = arr[ti0, li1, oi1]
                v00b = arr[ti1, li0, oi0]; v01b = arr[ti1, li0, oi1]
                v10b = arr[ti1, li1, oi0]; v11b = arr[ti1, li1, oi1]
                a = (v00a * (1 - of) + v01a * of) * (1 - lf) + (v10a * (1 - of) + v11a * of) * lf
                b = (v00b * (1 - of) + v01b * of) * (1 - lf) + (v10b * (1 - of) + v11b * of) * lf
                return float(a * (1 - tf) + b * tf)
            else:  # 2D (lat, lon)
                v00 = arr[li0, oi0]; v01 = arr[li0, oi1]
                v10 = arr[li1, oi0]; v11 = arr[li1, oi1]
                return float((v00 * (1 - of) + v01 * of) * (1 - lf)
                             + (v10 * (1 - of) + v11 * of) * lf)

        try:
            u = _interp(u_data); v = _interp(v_data)
        except Exception:
            return 0.0, 0.0
        if not (math.isfinite(u) and math.isfinite(v)):
            return 0.0, 0.0
        return math.hypot(u, v) * _MS_TO_KT, math.degrees(math.atan2(-u, -v)) % 360.0

    return sample


def simulate_with_polar(route: RouteFile, wind_sampler,
                         polar: CombinedPolar | None = None,
                         *, motor: MotorConfig | None = None) -> RouteFile:
    """Forward-simulate the route using ``wind_sampler(lat, lon, datetime)``
    for wind and ``polar`` for boat speed. Returns a new RouteFile with
    refined per-waypoint timestamps + baked TWS/TWD/TWA values.

    When ``motor`` is given, each leg whose polar-predicted boat speed is too
    low motors at the fixed motoring speed instead (see ``MotorConfig``); such
    legs are flagged ``motoring=True`` on their destination waypoint. With
    ``motor=None`` the boat always sails — behaviour is unchanged.
    """
    polar = polar or load_combined_polar()
    if len(route.waypoints) < 2:
        return route

    new_waypoints: list[Waypoint] = []
    cur_t = route.departure
    wp0 = route.waypoints[0]
    tws0, twd0 = wind_sampler(wp0.lat, wp0.lon, cur_t)
    cog0 = _bearing_deg(wp0.lat, wp0.lon,
                        route.waypoints[1].lat, route.waypoints[1].lon)
    twa0 = ((twd0 - cog0 + 540) % 360) - 180
    new_waypoints.append(replace(wp0,
        time=cur_t, cog_deg=round(cog0),
        twd_deg=round(twd0), tws_kt_baked=round(tws0, 1),
        twa_baked=f"{int(round(abs(twa0)))}{'P' if twa0 < 0 else 'S'}",
        motoring=False,
    ))

    motoring = False  # sail/motor state, carried leg to leg for hysteresis
    for i in range(1, len(route.waypoints)):
        a = route.waypoints[i - 1]
        b = route.waypoints[i]
        cog = _bearing_deg(a.lat, a.lon, b.lat, b.lon)
        leg_nm = _great_circle_nm(a.lat, a.lon, b.lat, b.lon)
        tws, twd = wind_sampler(a.lat, a.lon, cur_t)
        twa_signed = ((twd - cog + 540) % 360) - 180
        polar_bsp = polar.bsp(abs(twa_signed), tws)
        if motor is None:
            motoring = False
        elif motoring:
            # Resume sailing only once the polar speed clears the recovery band.
            motoring = polar_bsp < motor.min_sail_kt + motor.recovery_margin_kt
        else:
            motoring = polar_bsp < motor.min_sail_kt
        bsp = motor.motor_kt if (motor is not None and motoring) \
            else max(polar_bsp, 0.5)
        leg_h = leg_nm / bsp
        cur_t = cur_t + timedelta(hours=leg_h)
        tws_b, twd_b = wind_sampler(b.lat, b.lon, cur_t)
        twa_b_signed = ((twd_b - cog + 540) % 360) - 180
        new_waypoints.append(replace(b,
            time=cur_t, cog_deg=round(cog),
            twd_deg=round(twd_b), tws_kt_baked=round(tws_b, 1),
            twa_baked=f"{int(round(abs(twa_b_signed)))}{'P' if twa_b_signed < 0 else 'S'}",
            motoring=motoring,
        ))
        log.debug("leg %d: cog=%.0f tws=%.1f twa=%.0f bsp=%.1f motoring=%s -> %.1fh",
                  i, cog, tws, twa_signed, bsp, motoring, leg_h)

    new_total_nm = sum(
        _great_circle_nm(a.lat, a.lon, b.lat, b.lon)
        for a, b in zip(new_waypoints[:-1], new_waypoints[1:], strict=True)
    )
    return replace(route,
        waypoints=tuple(new_waypoints),
        departure=new_waypoints[0].time,
        eta=new_waypoints[-1].time,
        total_nm=new_total_nm,
    )


def simulate_with_fixed_speed(route: RouteFile, bsp_kt: float) -> RouteFile:
    """Recompute timestamps assuming constant boat speed ``bsp_kt``.
    Leaves lat/lon untouched and sets baked wind data to zeros."""
    if len(route.waypoints) < 2 or bsp_kt <= 0:
        return route
    new_waypoints: list[Waypoint] = []
    cur_t = route.departure
    new_waypoints.append(replace(route.waypoints[0], time=cur_t,
                                   tws_kt_baked=0.0, twa_baked="0S",
                                   twd_deg=0.0))
    for i in range(1, len(route.waypoints)):
        a = route.waypoints[i - 1]
        b = route.waypoints[i]
        cog = _bearing_deg(a.lat, a.lon, b.lat, b.lon)
        leg_nm = _great_circle_nm(a.lat, a.lon, b.lat, b.lon)
        cur_t = cur_t + timedelta(hours=leg_nm / bsp_kt)
        new_waypoints.append(replace(b, time=cur_t, cog_deg=round(cog),
                                      tws_kt_baked=0.0, twa_baked="0S",
                                      twd_deg=0.0))
    return replace(route,
        waypoints=tuple(new_waypoints),
        departure=new_waypoints[0].time,
        eta=new_waypoints[-1].time,
    )


# Back-compat alias — old callsites referred to simulate_plain_route.
def simulate_plain_route(route: RouteFile, windy_nc_path: Path,
                          polar: CombinedPolar | None = None) -> RouteFile:
    if len(route.waypoints) < 2:
        return route
    return simulate_with_polar(route, windy_wind_sampler(windy_nc_path), polar)
