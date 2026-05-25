"""matplotlib-based raster generation for Leaflet imageOverlay layers.

Each render function:
1. Opens the GRIB with cfgrib
2. Slices the requested variable at the requested time (linear blend
   between bracketing steps; first/last step clamped)
3. Rasterises with matplotlib (no axes, no title, transparent background)
4. Saves PNG to `out_path`
5. Returns (south, west, north, east) for L.imageOverlay bounds
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Literal

import matplotlib

matplotlib.use("Agg")  # headless — no Qt clash
import matplotlib.pyplot as plt
import numpy as np
import xarray as xr

from .interpolation import _open_grib_dataset
from .types import GribFile

ScalarVar = Literal["precip", "cape", "Hs", "current_speed", "wind_speed"]

# cfgrib shortName aliases (keep in sync with instruments.py).
_U_KEYS = ("10u", "u10", "UGRD")
_V_KEYS = ("10v", "v10", "VGRD")
_PRESSURE_KEYS = ("msl", "prmsl", "PRMSL", "MSL")
_PRECIP_RATE_KEYS = ("prate",)
_PRECIP_ACC_KEYS = ("tp", "APCP")
_CAPE_KEYS = ("cape", "CAPE")
_HS_KEYS = ("swh", "HTSGW")
_UCURR_KEYS = ("uo", "UOGRD")
_VCURR_KEYS = ("vo", "VOGRD")

_MS_TO_KT = 1.943844


def render_wind_barbs(
    grib: GribFile,
    *,
    t: datetime,
    out_path: Path,
    barb_density_deg: float = 1.5,
) -> tuple[float, float, float, float]:
    """Render wind barbs at the given time as a transparent PNG."""
    ds = _open_grib_dataset(grib.path)
    try:
        u_name = _first_present_var(ds, _U_KEYS)
        v_name = _first_present_var(ds, _V_KEYS)
        if u_name is None or v_name is None:
            raise ValueError(f"wind components missing in {grib.path.name}")
        u_arr = _slice_at_time(ds, u_name, t)
        v_arr = _slice_at_time(ds, v_name, t)
        if u_arr is None or v_arr is None:
            raise ValueError(f"wind components missing in {grib.path.name}")
        lats = ds["latitude"].values.copy()
        lons = _normalize_lons(ds["longitude"].values.copy())
        # Sort lat ascending and reorder data to match (matplotlib expects ascending)
        if lats[0] > lats[-1]:
            lats = lats[::-1]
            u_arr = u_arr[::-1, :]
            v_arr = v_arr[::-1, :]
        # Sort lon ascending (0-360 normalisation may produce a wrap)
        lon_order = np.argsort(lons)
        lons = lons[lon_order]
        u_arr = u_arr[:, lon_order]
        v_arr = v_arr[:, lon_order]
        # Subsample for barb density
        lat_step = max(1, int(barb_density_deg / max(abs(lats[1] - lats[0]), 1e-6)))
        lon_step = max(1, int(barb_density_deg / max(abs(lons[1] - lons[0]), 1e-6)))
        lat_grid, lon_grid = np.meshgrid(lats[::lat_step], lons[::lon_step], indexing="ij")
        u_sub = u_arr[::lat_step, ::lon_step] * _MS_TO_KT
        v_sub = v_arr[::lat_step, ::lon_step] * _MS_TO_KT

        bbox = _bbox_of(lats, lons)
        fig = _fig_for_bbox(bbox)
        ax = fig.add_axes((0, 0, 1, 1))
        ax.set_xlim(bbox[1], bbox[3])
        ax.set_ylim(bbox[0], bbox[2])
        ax.barbs(lon_grid, lat_grid, u_sub, v_sub, length=5, linewidth=0.7, color="#222")
        ax.set_axis_off()
        fig.savefig(out_path, dpi=120, transparent=True, pad_inches=0)
        plt.close(fig)
        return bbox
    finally:
        ds.close()


def render_scalar_heatmap(
    grib: GribFile,
    *,
    var: ScalarVar,
    t: datetime,
    out_path: Path,
) -> tuple[float, float, float, float]:
    """Render one scalar variable as a color heatmap (alpha 0.45)."""
    ds = _open_grib_dataset(grib.path)
    try:
        data = _scalar_for(ds, var, t)
        if data is None:
            raise ValueError(f"variable {var} not in {grib.path.name}")
        lats = ds["latitude"].values.copy()
        lons = _normalize_lons(ds["longitude"].values.copy())
        if lats[0] > lats[-1]:
            lats = lats[::-1]
            data = data[::-1, :]
        lon_order = np.argsort(lons)
        lons = lons[lon_order]
        data = data[:, lon_order]
        bbox = _bbox_of(lats, lons)
        fig = _fig_for_bbox(bbox)
        ax = fig.add_axes((0, 0, 1, 1))
        ax.set_xlim(bbox[1], bbox[3])
        ax.set_ylim(bbox[0], bbox[2])
        cmap = _cmap_for(var)
        ax.pcolormesh(lons, lats, data, cmap=cmap, alpha=0.45, shading="auto")
        ax.set_axis_off()
        fig.savefig(out_path, dpi=120, transparent=True, pad_inches=0)
        plt.close(fig)
        return bbox
    finally:
        ds.close()


def render_pressure_isobars(
    grib: GribFile,
    *,
    t: datetime,
    out_path: Path,
) -> tuple[float, float, float, float]:
    """Render pressure as faded gray contour lines."""
    ds = _open_grib_dataset(grib.path)
    try:
        lats = ds["latitude"].values.copy()
        lons = _normalize_lons(ds["longitude"].values.copy())
        # Sort lat ascending
        lat_asc = lats[0] < lats[-1]
        if not lat_asc:
            lats = lats[::-1]
        lon_order = np.argsort(lons)
        lons_sorted = lons[lon_order]
        bbox = _bbox_of(lats, lons_sorted)
        fig = _fig_for_bbox(bbox)

        p_name = _first_present_var(ds, _PRESSURE_KEYS)
        if p_name is None:
            # No pressure in this file — write a transparent placeholder so
            # the caller still gets a valid PNG + bbox to overlay.
            fig.savefig(out_path, dpi=120, transparent=True, pad_inches=0)
            plt.close(fig)
            return bbox

        p_arr = _slice_at_time(ds, p_name, t)
        if p_arr is None:
            fig.savefig(out_path, dpi=120, transparent=True, pad_inches=0)
            plt.close(fig)
            return bbox

        if not lat_asc:
            p_arr = p_arr[::-1, :]
        p_arr = p_arr[:, lon_order]

        ax = fig.add_axes((0, 0, 1, 1))
        ax.set_xlim(bbox[1], bbox[3])
        ax.set_ylim(bbox[0], bbox[2])
        # Use a strong contrast (near-black, full-opacity-ish) and wider
        # lines so isobars read clearly through the wind-speed colour fill.
        cs = ax.contour(
            lons_sorted, lats, p_arr / 100.0,
            levels=20, colors="#1c1c1c", linewidths=1.0, alpha=0.85,
        )
        # Inline pressure-value labels every other contour for orientation.
        ax.clabel(cs, cs.levels[::2], inline=True, fontsize=8,
                  fmt="%d", colors="#1c1c1c")
        ax.set_axis_off()
        fig.savefig(out_path, dpi=120, transparent=True, pad_inches=0)
        plt.close(fig)
        return bbox
    finally:
        ds.close()


# ---- helpers ----

def _first_present_var(ds: xr.Dataset, keys: tuple[str, ...]) -> str | None:
    for k in keys:
        if k in ds.data_vars:
            return k
    return None


def _slice_at_time(ds: xr.Dataset, var_name: str | None, t: datetime) -> np.ndarray | None:
    """Return the 2D (lat, lon) slice at time t with linear-in-time blending.

    The GFS GRIBs opened by cfgrib have ``step`` (timedelta) as the time
    dimension; ``valid_time`` is a coordinate *over* that dimension containing
    datetime64 values.  We resolve the target time against ``valid_time`` and
    index via the ``step`` positional axis.

    Single-step files (var has no time dim) return the array as-is.
    Times outside the file's range clamp to the nearest endpoint.
    """
    if var_name is None:
        return None
    da = ds[var_name]

    # Detect the time dimension name (step or valid_time or time).
    time_dim: str | None = None
    for candidate in ("step", "valid_time", "time"):
        if candidate in da.dims:
            time_dim = candidate
            break

    if time_dim is None:
        # 2-D static field — no time axis.
        return da.values

    # Resolve the target as numpy datetime64.
    target = np.datetime64(t.replace(tzinfo=None), "ns")

    # Build the datetime64 time axis from whatever coordinate is available.
    if "valid_time" in ds.coords and "valid_time" not in da.dims:
        # valid_time is a coordinate over 'step' — use it for time arithmetic.
        times = ds["valid_time"].values.astype("datetime64[ns]")
    elif time_dim in ds.coords:
        raw = ds[time_dim].values
        if raw.dtype.kind == "m":
            # timedelta — compute valid_time from model run + step.
            base_val = ds["time"].values if "time" in ds.coords else np.datetime64("NaT")
            base = np.datetime64(base_val, "ns")
            times = base + raw.astype("timedelta64[ns]")
        else:
            times = raw.astype("datetime64[ns]")
    else:
        return da.values  # Can't resolve time — return first step.

    if target <= times[0]:
        return da.isel({time_dim: 0}).values
    if target >= times[-1]:
        return da.isel({time_dim: -1}).values

    idx = int(np.searchsorted(times, target))
    t0, t1 = times[idx - 1], times[idx]
    # Compute fraction — both are datetime64[ns], subtraction gives timedelta64[ns].
    dt_total = (t1 - t0).astype("float64")
    dt_offset = (target - t0).astype("float64")
    frac = dt_offset / dt_total if dt_total != 0 else 0.0

    a = da.isel({time_dim: idx - 1}).values.astype("float64")
    b = da.isel({time_dim: idx}).values.astype("float64")
    return a + frac * (b - a)


def _normalize_lons(lons: np.ndarray) -> np.ndarray:
    """Convert 0..360 to -180..180 if needed."""
    if lons.min() >= 0 and lons.max() > 180:
        return np.where(lons > 180, lons - 360, lons)
    return lons


def _bbox_of(lats: np.ndarray, lons: np.ndarray) -> tuple[float, float, float, float]:
    return (float(lats.min()), float(lons.min()), float(lats.max()), float(lons.max()))


def _fig_for_bbox(bbox: tuple[float, float, float, float]):
    south, west, north, east = bbox
    h = max(north - south, 1e-3)
    w = max(east - west, 1e-3)
    aspect = w / h
    return plt.figure(figsize=(8 * aspect, 8), dpi=120, frameon=False)


def _scalar_for(ds: xr.Dataset, var: ScalarVar, t: datetime) -> np.ndarray | None:
    if var == "current_speed":
        u_name = _first_present_var(ds, _UCURR_KEYS)
        v_name = _first_present_var(ds, _VCURR_KEYS)
        if u_name is None or v_name is None:
            return None
        u = _slice_at_time(ds, u_name, t)
        v = _slice_at_time(ds, v_name, t)
        if u is None or v is None:
            return None
        return np.hypot(u, v)
    if var == "wind_speed":
        u_name = _first_present_var(ds, _U_KEYS)
        v_name = _first_present_var(ds, _V_KEYS)
        if u_name is None or v_name is None:
            return None
        u = _slice_at_time(ds, u_name, t)
        v = _slice_at_time(ds, v_name, t)
        if u is None or v is None:
            return None
        # Convert to knots — colour ramps look natural over 0..40 kt.
        return np.hypot(u, v) * _MS_TO_KT
    keymap: dict[str, tuple[str, ...]] = {
        "precip": _PRECIP_RATE_KEYS + _PRECIP_ACC_KEYS,
        "cape": _CAPE_KEYS,
        "Hs": _HS_KEYS,
    }
    name = _first_present_var(ds, keymap.get(var, ()))
    if name is None:
        return None
    return _slice_at_time(ds, name, t)


def _cmap_for(var: ScalarVar) -> str:
    return {
        "precip": "Blues",
        "cape": "YlOrRd",
        "Hs": "viridis_r",
        "current_speed": "viridis",
        # Sailing convention: light = blue/green, mid = yellow, strong = red.
        # 'turbo' or 'jet' both work; 'turbo' is more colour-blind friendly.
        "wind_speed": "turbo",
    }[var]
