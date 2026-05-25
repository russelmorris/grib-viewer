"""Time + space interpolation of GRIB data and GPX routes."""

from __future__ import annotations

import logging
from datetime import UTC, datetime

import numpy as np
import xarray as xr

from .types import GribFile, InterpolatedWaypoint, RouteFile, Waypoint
from .wind_math import bsp_from_leg

log = logging.getLogger(__name__)


def _open_grib_dataset(path) -> xr.Dataset:
    """Open a GRIB/NetCDF as a single merged Dataset.

    GRIB files often pack variables at multiple ``typeOfLevel`` values
    (10m wind at heightAboveGround, MSLP at surface, CAPE at unknown),
    which makes a naive ``xr.open_dataset(..., engine='cfgrib')`` raise
    ``DatasetBuildError: multiple values for unique key 'typeOfLevel'``.
    Open per ``typeOfLevel`` and merge the resulting datasets into one.

    For NetCDF files (``.nc``), cfgrib still drives via xarray's plugin
    machinery; the level-type fallback is only relevant when the file
    is GRIB.  We try a single open first (cheap path for clean files),
    and only fall back to per-level merging if cfgrib raises.
    """
    backend_kwargs = {"indexpath": ""}
    try:
        return xr.open_dataset(path, engine="cfgrib", backend_kwargs=backend_kwargs)
    except Exception as e:
        if "typeOfLevel" not in str(e):
            raise
        # Fall back to per-typeOfLevel open + merge.
        # Common typeOfLevel buckets in surface forecasts:
        # heightAboveGround (10m wind, 2m temp), surface (MSLP, prate),
        # unknown (CAPE), meanSea (msl alt), depthBelowLandLayer (soil).
        candidates = ["heightAboveGround", "surface", "unknown", "meanSea"]
        datasets = []
        for tol in candidates:
            kwargs = {**backend_kwargs, "filter_by_keys": {"typeOfLevel": tol}}
            try:
                ds_part = xr.open_dataset(path, engine="cfgrib", backend_kwargs=kwargs)
                datasets.append(ds_part)
            except Exception:
                # No data at this level type; skip silently.
                continue
        if not datasets:
            raise  # nothing opened — re-raise the original error
        try:
            return xr.merge(datasets, compat="override", join="outer")
        except Exception:
            # Merge can fail if dims (step vs time) collide; fall back to
            # the first dataset that has any wind components since the
            # chart prioritises u10/v10.
            for ds_part in datasets:
                if any(k in ds_part.data_vars for k in ("10u", "u10", "UGRD")):
                    log.warning("merge failed; returning wind-only dataset")
                    for other in datasets:
                        if other is not ds_part:
                            other.close()
                    return ds_part
            return datasets[0]


def batch_sample_grib(
    grib: GribFile, points: list[tuple[float, float, datetime]]
) -> list[dict[str, float]]:
    """Open the GRIB once, sample at every (lat, lon, t) point, close.

    Returns a list of dicts {shortName: float} aligned with ``points``.
    Replaces N calls to ``sample_grib`` with a single open/close cycle —
    large perf win when sampling a route across the whole forecast horizon.

    Implementation mirrors the per-call ``sample_grib`` path:
    - Opens the dataset once with cfgrib (indexpath="" to suppress sidecar)
    - Caches the lat/lon/step arrays + time-axis values once
    - For each (lat, lon, t): brackets + interpolates into the cached arrays
    - Returns list of dicts aligned with ``points``
    """
    ds = _open_grib_dataset(grib.path)
    try:
        lon_arr = ds["longitude"].values.astype("float64")
        lat_arr = ds["latitude"].values.astype("float64")

        # Time-axis layout varies by GRIB:
        # - Weather GRIBs: ``time`` is a scalar model-run anchor; ``step``
        #   is the timesteps dimension.  Variable dims = (step, lat, lon).
        # - Wave GRIBs from ECMWF: ``time`` IS the timesteps dimension
        #   (one entry per forecast step).  Variable dims = (time, lat, lon).
        # Detect which by checking whether ds["time"] is 0-d or 1-d.
        time_vals = ds["time"].values
        time_arr_ns: np.ndarray  # absolute time-axis in nanoseconds since epoch
        if np.ndim(time_vals) == 0:
            # Scalar run + step axis layout.
            base_s = int(np.datetime64(time_vals, "s").astype("int64"))
            if "step" in ds.coords:
                step_arr = ds["step"].values.astype("int64")
                time_arr_ns = base_s * 10**9 + step_arr
            else:
                time_arr_ns = np.array([base_s * 10**9], dtype="int64")
        else:
            # Multi-time layout (wave GRIBs).  Convert each datetime64 to ns.
            time_arr_ns = time_vals.astype("datetime64[ns]").astype("int64")

        # Cache raw numpy arrays for each data variable once + remember the
        # leading-axis label so we know whether arr.shape[0] is along the
        # time axis we just built or some other dim (e.g. meanSea level).
        cached: dict[str, tuple[np.ndarray, tuple[str, ...]]] = {
            name: (ds[name].values, ds[name].dims) for name in ds.data_vars
        }

        results: list[dict[str, float]] = []
        for lat, lon_in, t in points:
            lon_use = lon_in
            if lon_arr.min() >= 0 and lon_in < 0:
                lon_use = lon_in + 360.0

            t_ns = int(t.timestamp() * 10**9)

            lai0, lai1, laf = _bracket(lat_arr, lat)
            loi0, loi1, lof = _bracket(lon_arr, lon_use)

            out: dict[str, float] = {}
            for name, (arr, dims) in cached.items():
                # 3-D variable along the time/step axis.
                if arr.ndim == 3 and dims[0] in ("step", "time"):
                    if len(time_arr_ns) < 2:
                        # Single timestep — skip; nothing to interpolate.
                        continue
                    si0, si1, sf = _bracket(time_arr_ns, t_ns)
                    out[name] = _trilinear(
                        arr, si0, si1, sf, lai0, lai1, laf, loi0, loi1, lof
                    )
                elif arr.ndim == 2:
                    out[name] = _lerp(
                        _lerp(float(arr[lai0, loi0]), float(arr[lai0, loi1]), lof),
                        _lerp(float(arr[lai1, loi0]), float(arr[lai1, loi1]), lof),
                        laf,
                    )
                # scalar / unexpected shape: skip (matches sample_grib behaviour)
            results.append(out)
    finally:
        ds.close()
    return results


def sample_grib(
    grib: GribFile, *, lat: float, lon: float, t: datetime
) -> dict[str, float]:
    """Open `grib` with cfgrib and interpolate at (t, lat, lon).

    Returns a dict of {shortName: float} for each scalar variable in the file.
    Handles 0-360 vs -180..180 longitude conventions automatically: the file's
    encoding is detected from its longitude coord, and `lon` is normalised
    to match before interpolation.

    Trilinear interpolation is performed manually to avoid a scipy dependency.

    The `t` parameter is an absolute UTC datetime. The file's internal
    model-run base (``ds['time']``) is used as the time-axis origin; this
    may differ from ``GribFile.run`` which is parsed from the filename.
    """
    ds = _open_grib_dataset(grib.path)
    try:
        # Normalise longitude to match the file's encoding.
        lon_arr = ds["longitude"].values.astype("float64")
        lon_use = lon
        if lon_arr.min() >= 0 and lon < 0:
            lon_use = lon + 360.0

        # Build a single absolute time axis in ns regardless of layout:
        # weather GRIBs use scalar `time` + `step` array; wave GRIBs may
        # use `time` directly as the timestep dimension.
        time_vals = ds["time"].values
        if np.ndim(time_vals) == 0:
            base_s = int(np.datetime64(time_vals, "s").astype("int64"))
            if "step" in ds.coords:
                step_arr = ds["step"].values.astype("int64")
                time_arr_ns = base_s * 10**9 + step_arr
            else:
                time_arr_ns = np.array([base_s * 10**9], dtype="int64")
        else:
            time_arr_ns = time_vals.astype("datetime64[ns]").astype("int64")
        t_ns = int(t.timestamp() * 10**9)

        lat_arr = ds["latitude"].values.astype("float64")

        out: dict[str, float] = {}
        for name in ds.data_vars:
            arr = ds[name].values
            dims = ds[name].dims
            if arr.ndim == 3 and dims[0] in ("step", "time"):
                if len(time_arr_ns) < 2:
                    continue
                si0, si1, sf = _bracket(time_arr_ns, t_ns)
                lai0, lai1, laf = _bracket(lat_arr, lat)
                loi0, loi1, lof = _bracket(lon_arr, lon_use)
                out[name] = _trilinear(arr, si0, si1, sf, lai0, lai1, laf, loi0, loi1, lof)
            elif arr.ndim == 2:
                # (lat, lon) — single time step, bilinear interp
                lai0, lai1, laf = _bracket(lat_arr, lat)
                loi0, loi1, lof = _bracket(lon_arr, lon_use)
                out[name] = _lerp(
                    _lerp(float(arr[lai0, loi0]), float(arr[lai0, loi1]), lof),
                    _lerp(float(arr[lai1, loi0]), float(arr[lai1, loi1]), lof),
                    laf,
                )
            else:
                # Scalar or unexpected shape — skip rather than return a misleading value
                continue
    finally:
        ds.close()
    return out


def _lerp(a: float, b: float, t: float) -> float:
    return a + t * (b - a)


def _bracket(arr: np.ndarray, val: float) -> tuple[int, int, float]:
    """Return (idx_lo, idx_hi, fraction) for linear interpolation in a
    sorted 1-D array. Clamps to the array's valid range."""
    idx = int(np.searchsorted(arr, val))
    idx = max(1, min(idx, len(arr) - 1))
    lo, hi = idx - 1, idx
    denom = float(arr[hi]) - float(arr[lo])
    frac = (val - float(arr[lo])) / denom if denom != 0.0 else 0.0
    frac = max(0.0, min(1.0, frac))
    return lo, hi, frac


def _trilinear(
    arr: np.ndarray,
    si0: int,
    si1: int,
    sf: float,
    lai0: int,
    lai1: int,
    laf: float,
    loi0: int,
    loi1: int,
    lof: float,
) -> float:
    """Trilinear interpolation over a (step, lat, lon) array.

    Accepts pre-computed bracket indices and fractions from ``_bracket``
    so callers can reuse them across multiple variables.
    """
    def v(si: int, lai: int, loi: int) -> float:
        return float(arr[si, lai, loi])

    # Interpolate along longitude first, then latitude, then step.
    v_s0 = _lerp(
        _lerp(v(si0, lai0, loi0), v(si0, lai0, loi1), lof),
        _lerp(v(si0, lai1, loi0), v(si0, lai1, loi1), lof),
        laf,
    )
    v_s1 = _lerp(
        _lerp(v(si1, lai0, loi0), v(si1, lai0, loi1), lof),
        _lerp(v(si1, lai1, loi0), v(si1, lai1, loi1), lof),
        laf,
    )
    return _lerp(v_s0, v_s1, sf)


def interpolate_route(route: RouteFile, t: datetime) -> InterpolatedWaypoint:
    """Linearly interpolate position + COG along the route at time `t`.

    Outside [departure, eta], returns the nearest endpoint clamped (with the
    leg's BSP from the adjacent leg). BSP is the mean speed across the leg
    containing `t` — not interpolated, since it's a leg-level quantity.
    """
    wps = route.waypoints
    if t <= wps[0].time:
        return _from_waypoint_with_bsp(wps[0], wps[0], wps[1])
    if t >= wps[-1].time:
        return _from_waypoint_with_bsp(wps[-1], wps[-2], wps[-1])

    for i in range(len(wps) - 1):
        a, b = wps[i], wps[i + 1]
        if a.time <= t <= b.time:
            frac = _fraction(a.time, b.time, t)
            lat = a.lat + frac * (b.lat - a.lat)
            lon = a.lon + frac * (b.lon - a.lon)
            cog = a.cog_deg  # COG is leg-constant
            twd = a.twd_deg + frac * (b.twd_deg - a.twd_deg)
            bsp = bsp_from_leg(
                lat1=a.lat, lon1=a.lon, lat2=b.lat, lon2=b.lon,
                t1=a.time, t2=b.time,
            )
            return InterpolatedWaypoint(
                lat=lat, lon=lon, time=t, cog_deg=cog, twd_deg=twd, bsp_kt=bsp,
                motoring=b.motoring,
            )
    raise RuntimeError("interpolate_route: failed to bracket time")


def _from_waypoint_with_bsp(
    wp: Waypoint, leg_a: Waypoint, leg_b: Waypoint
) -> InterpolatedWaypoint:
    """Build an InterpolatedWaypoint at `wp`'s coords with BSP from a given leg."""
    bsp = bsp_from_leg(
        lat1=leg_a.lat, lon1=leg_a.lon, lat2=leg_b.lat, lon2=leg_b.lon,
        t1=leg_a.time, t2=leg_b.time,
    )
    return InterpolatedWaypoint(
        lat=wp.lat, lon=wp.lon, time=wp.time,
        cog_deg=wp.cog_deg, twd_deg=wp.twd_deg, bsp_kt=bsp,
        motoring=leg_b.motoring,
    )


def _fraction(t0: datetime, t1: datetime, t: datetime) -> float:
    span = (t1 - t0).total_seconds()
    return ((t - t0).total_seconds() / span) if span > 0 else 0.0


def list_grib_times(grib: GribFile) -> list[datetime]:
    """Return the list of valid_time / time values present in the GRIB.

    Used by the viewer tab to build a time-series X-axis matching the
    file's actual data instead of `GribFile.run + step_h` (which may
    differ by hours when `GribFile.run` is parsed from the PredictWind
    filename — see T6 review).
    """
    ds = _open_grib_dataset(grib.path)
    try:
        if "valid_time" in ds.coords:
            raw = ds["valid_time"].values
        elif "time" in ds.coords:
            raw = ds["time"].values
        else:
            return []
        raw_arr = np.atleast_1d(raw)
        return [
            datetime.fromtimestamp(
                np.datetime64(t, "s").astype("int64"), tz=UTC
            )
            for t in raw_arr
        ]
    finally:
        ds.close()
