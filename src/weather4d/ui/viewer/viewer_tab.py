"""The Viewer tab — composes library + choosers + instruments + dash + map."""

from __future__ import annotations

import logging
import math
import tempfile
from datetime import UTC, datetime
from pathlib import Path

from PySide6.QtCore import QThread, Qt, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QPushButton,
    QScrollArea,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from ... import config
from ...viewer.instruments import Instruments, compute_instruments
from ...viewer.interpolation import (
    batch_sample_grib,
    interpolate_route,
    list_grib_times,
)
from ...viewer.raster_render import (
    render_pressure_isobars,
    render_scalar_heatmap,
    render_wind_barbs,
)
from ...viewer.types import ActiveSelection, GribFile, RouteFile
from ...viewer.wind_math import true_to_apparent
from .chooser_row import ChooserRow
from .instrument_strip import InstrumentStrip
from .library_panel import LibraryPanel
from .splitter_presets import preset_sizes
from .viewer_map import ViewerMap
from .wind_chart import WindChart

log = logging.getLogger(__name__)

_MS_TO_KT = 1.943844
_U_KEYS = ("10u", "u10", "UGRD")
_V_KEYS = ("10v", "v10", "VGRD")
_GUST_KEYS = ("10fg", "i10fg", "GUST")
_SWH_KEYS = ("swh", "shww", "shts", "VHM0", "HTSGW", "htsgw")
# Add NCEP gfswave conventions: dirpw (primary wave direction) and perpw
# (primary wave period) sit alongside ECMWF's mwd/mwp and CMEMS's VMDR/VTPK.
_MWD_KEYS = ("mwd", "mdww", "VMDR", "WVDIR", "DIRPW", "dirpw")
_MWP_KEYS = ("mwp", "mpww", "pp1d", "VTPK", "PERPW", "perpw")


def _build_chart_payload(weather: GribFile, route: RouteFile | None) -> dict:
    """Build the wind-chart payload using batch_sample_grib (one GRIB open).

    Pure function — no UI side-effects, no I/O beyond reading the GRIB file.
    Runs synchronously on the main thread because eccodes (cfgrib's backing
    library) is not thread-safe on Windows; running it on a QThread caused
    process-level segfaults. The 20× batch_sample_grib speedup keeps total
    refresh time at ~5s for a 14-day GFS, which is tolerable for a one-shot
    chooser change.
    """
    # Windy point-forecast NetCDFs use (waypoint, time) dims and bypass the
    # grid-sampling path. Detect by source attr or by path location.
    if (weather.path.suffix.lower() == ".nc" and
            "_windy_cache" in weather.path.as_posix()):
        return _build_windy_chart_payload(weather, route)

    times = list_grib_times(weather)
    if not times:
        return {}

    passage_start_ms: int | None = None
    passage_end_ms: int | None = None
    if route is not None:
        passage_start_ms = int(route.departure.timestamp() * 1000)
        passage_end_ms = int(route.eta.timestamp() * 1000)

    # Per-timestep metadata (lat, lon, cog, in_passage, sog) computed upfront.
    meta: list[dict] = []
    for t in times:
        in_passage = False
        lat = lon = None
        cog = 0
        sog: float | None = None
        motoring = False

        if route is not None:
            if t < route.departure:
                wp0 = route.waypoints[0]
                lat, lon, cog = wp0.lat, wp0.lon, int(wp0.cog_deg)
            elif t > route.eta:
                wpN = route.waypoints[-1]
                lat, lon, cog = wpN.lat, wpN.lon, int(wpN.cog_deg)
            else:
                in_passage = True
                wp_i = interpolate_route(route, t)
                lat, lon, cog = wp_i.lat, wp_i.lon, int(wp_i.cog_deg)
                sog = round(wp_i.bsp_kt, 2)
                motoring = wp_i.motoring
        else:
            lat = (weather.bbox.north + weather.bbox.south) / 2
            lon_raw = (weather.bbox.east + weather.bbox.west) / 2
            if weather.bbox.crosses_antimeridian:
                span = (weather.bbox.east - weather.bbox.west) % 360
                lon_raw = (weather.bbox.west + span / 2) % 360
                if lon_raw > 180:
                    lon_raw -= 360
            lon = lon_raw

        meta.append({
            "lat": lat,
            "lon": lon,
            "cog": cog,
            "in_passage": in_passage,
            "sog": sog,
            "motoring": motoring,
        })

    # ONE batch GRIB open for all timesteps — 20× faster than per-step opens.
    grib_points = [(m["lat"], m["lon"], t) for m, t in zip(meta, times, strict=True)]
    all_vals = batch_sample_grib(weather, grib_points)

    points: list[dict] = []
    for t, m, vals in zip(times, meta, all_vals, strict=True):
        ts_ms = int(t.timestamp() * 1000)
        lat = m["lat"]
        lon = m["lon"]
        cog = m["cog"]
        in_passage = m["in_passage"]
        sog = m["sog"]

        try:
            u = next((vals[k] for k in _U_KEYS if k in vals), 0.0)
            v = next((vals[k] for k in _V_KEYS if k in vals), 0.0)
            tws = math.hypot(u, v) * _MS_TO_KT
            twd = int(math.degrees(math.atan2(-u, -v)) % 360)
            twa = ((twd - cog + 540) % 360) - 180
        except Exception as e:
            log.warning("wind chart sample failed at %s: %s", t, e)
            tws = 0.0
            twd = 0
            twa = 0

        pres = 1013
        msl = next(
            (vals[k] for k in ("msl", "prmsl", "PRMSL", "MSL") if k in vals),
            None,
        )
        if msl is not None:
            pres = int(round(msl / 100))

        def _finite(v):
            """Coerce to float-or-None.  NaN (from GRIB land/missing-data
            masks) becomes None so the chart's filters skip it cleanly."""
            if v is None:
                return None
            try:
                f = float(v)
            except (TypeError, ValueError):
                return None
            return None if math.isnan(f) else f

        prate = _finite(next((vals[k] for k in ("prate", "tp", "APCP") if k in vals), None))
        precip = round(prate * 3600, 2) if prate is not None else None

        # CAPE: cfgrib sometimes can't resolve GFS surface CAPE (paramId 59,
        # discipline 0 / param category 7) against its eccodes def DB and
        # exposes it as "unknown".  Try the canonical short-names first;
        # fall back to "unknown" guarded by a plausibility range check
        # (CAPE is 0–10000 J/kg in reality; rules out e.g. an unknown
        # pressure or radiation field that may also slip through with the
        # generic name).
        cape_raw = _finite(next((vals[k] for k in ("cape", "CAPE") if k in vals), None))
        if cape_raw is None:
            unk = _finite(vals.get("unknown"))
            if unk is not None and 0.0 <= unk <= 10000.0:
                cape_raw = unk
        cape = round(cape_raw, 0) if cape_raw is not None else None

        points.append({
            "lat": lat,
            "lon": lon,
            "t": t.isoformat(),
            "ts_ms": ts_ms,
            "tws": round(tws, 1),
            "twd": twd,
            "twa": int(twa),
            "twa_abs": abs(int(twa)),
            "twa_side": "S" if twa >= 0 else "P",
            "pres": pres,
            "precip": precip,
            "cape": cape,
            "brg": cog,
            "sog": sog,
            "motoring": m["motoring"],
            "leg_nm": 0,
            "cum_nm": 0,
            "in_passage": in_passage,
        })

    return {
        "model_label": weather.label,
        "passage_start_ms": passage_start_ms,
        "passage_end_ms": passage_end_ms,
        "points": points,
    }


def _build_wave_payload(
    waves: GribFile, route: RouteFile | None, times: list[datetime]
) -> dict:
    """Sample a waves GRIB at the same timesteps as the wind chart so the
    x-axes line up exactly. ``times`` comes from list_grib_times(weather)
    so both charts share the same axis. Skips silently when waves doesn't
    cover all the wind times — the wave chart will just have None entries
    where waves data is missing."""
    if not times:
        return {}

    # Windy point-forecast wave NCs use (waypoint, time) dims and bypass the
    # GRIB grid-sampling path. Detect by file location.
    if (waves.path.suffix.lower() == ".nc" and
            "_windy_cache" in waves.path.as_posix()):
        return _build_windy_wave_chart_payload(waves, route, times)

    # Find the first / last route waypoints whose lat,lon return non-NaN
    # wave data, so we can use them for pre/post-passage timesteps.  The
    # route's first/last waypoints are often on land (e.g. Sunshine Coast,
    # New Zealand North Cape) and the wave model masks them out.
    pre_lat: float | None = None
    pre_lon: float | None = None
    pre_cog: int = 0
    post_lat: float | None = None
    post_lon: float | None = None
    post_cog: int = 0
    if route is not None:
        # Sample one mid-passage time at every waypoint and pick the first
        # / last that returns valid swh.  ONE batch sample for the whole
        # scan so the GRIB is opened once.
        t_probe = times[len(times) // 2]
        probe_pts = [(wp.lat, wp.lon, t_probe) for wp in route.waypoints]
        try:
            probe_vals = batch_sample_grib(waves, probe_pts)
        except Exception as e:
            log.warning("wave probe sample failed: %s", e)
            probe_vals = []
        for wp, vals in zip(route.waypoints, probe_vals, strict=False):
            swh = next((vals.get(k) for k in _SWH_KEYS if k in vals), None)
            if swh is None:
                continue
            try:
                if math.isnan(float(swh)):
                    continue
            except (TypeError, ValueError):
                continue
            if pre_lat is None:
                pre_lat, pre_lon, pre_cog = wp.lat, wp.lon, int(wp.cog_deg)
            post_lat, post_lon, post_cog = wp.lat, wp.lon, int(wp.cog_deg)

    # Per-timestep position — same logic as _build_chart_payload but only
    # the (lat, lon) we need for sampling.
    grib_points: list[tuple[float, float, datetime]] = []
    metas: list[dict] = []
    for t in times:
        in_passage = False
        if route is not None:
            if t < route.departure:
                # Pre-passage: prefer first valid-water waypoint, fall back
                # to the route's actual first waypoint if no scan hit.
                wp0 = route.waypoints[0]
                lat = pre_lat if pre_lat is not None else wp0.lat
                lon = pre_lon if pre_lon is not None else wp0.lon
                cog = pre_cog if pre_lat is not None else int(wp0.cog_deg)
            elif t > route.eta:
                wpN = route.waypoints[-1]
                lat = post_lat if post_lat is not None else wpN.lat
                lon = post_lon if post_lon is not None else wpN.lon
                cog = post_cog if post_lat is not None else int(wpN.cog_deg)
            else:
                in_passage = True
                wp_i = interpolate_route(route, t)
                lat, lon, cog = wp_i.lat, wp_i.lon, int(wp_i.cog_deg)
        else:
            lat = (waves.bbox.north + waves.bbox.south) / 2
            lon_raw = (waves.bbox.east + waves.bbox.west) / 2
            if waves.bbox.crosses_antimeridian:
                span = (waves.bbox.east - waves.bbox.west) % 360
                lon_raw = (waves.bbox.west + span / 2) % 360
                if lon_raw > 180:
                    lon_raw -= 360
            lon = lon_raw
            cog = 0
        grib_points.append((lat, lon, t))
        metas.append({"lat": lat, "lon": lon, "cog": cog, "in_passage": in_passage})

    try:
        all_vals = batch_sample_grib(waves, grib_points)
    except Exception as e:
        log.warning("wave payload sample failed: %s", e)
        return {}

    def _f(v):
        """Coerce to float-or-None, treating NaN as None.  Wave GRIBs
        return NaN at land mask points and outside the wave-grid bbox."""
        if v is None:
            return None
        try:
            f = float(v)
        except (TypeError, ValueError):
            return None
        if math.isnan(f):
            return None
        return f

    points: list[dict] = []
    for t, m, vals in zip(times, metas, all_vals, strict=True):
        swh = _f(next((vals[k] for k in _SWH_KEYS if k in vals), None))
        mwd = _f(next((vals[k] for k in _MWD_KEYS if k in vals), None))
        mwp = _f(next((vals[k] for k in _MWP_KEYS if k in vals), None))
        points.append({
            "ts_ms": int(t.timestamp() * 1000),
            "swh": round(swh, 2) if swh is not None else None,
            "mwd": int(round(mwd)) % 360 if mwd is not None else None,
            "mwp": round(mwp, 1) if mwp is not None else None,
            "cog": m["cog"],
            "in_passage": m["in_passage"],
        })

    return {
        "model_label": waves.label,
        "points": points,
    }


def _build_map_overlays(weather: GribFile, tmpdir: Path,
                         t: datetime | None = None) -> list[tuple]:
    """Render the four map raster layers at a single time and return their
    descriptors. Returns a list of (layer_name, file_uri, south, west,
    north, east).

    ``t`` defaults to the GRIB's mid-time (used at chart-refresh time).
    Pass an explicit time to render at the chart's playhead position.

    Runs on the main thread (matplotlib + cfgrib both not thread-safe).
    """
    times = list_grib_times(weather)
    if not times:
        return []
    if t is None:
        t = times[len(times) // 2]
    else:
        # Clamp to the GRIB's covered range so we never extrapolate.
        if t < times[0]:
            t = times[0]
        elif t > times[-1]:
            t = times[-1]

    results: list[tuple] = []
    # Layer order matters for visual stacking — earlier = bottom.
    # Wind-speed colour shade FIRST (bottom), barbs ON TOP, isobars highest.
    for layer_name, render_fn, kwargs in (
        ("wind_speed", render_scalar_heatmap, {"var": "wind_speed"}),
        ("precip", render_scalar_heatmap, {"var": "precip"}),
        ("wind", render_wind_barbs, {"barb_density_deg": 3.0}),
        ("pressure", render_pressure_isobars, {}),
    ):
        try:
            out = tmpdir / f"{layer_name}_{int(t.timestamp())}.png"
            bbox = render_fn(weather, t=t, out_path=out, **kwargs)
            results.append(
                (layer_name, out.as_uri(), bbox[0], bbox[1], bbox[2], bbox[3])
            )
        except Exception as e:
            log.warning("%s render failed: %s", layer_name, e)
    return results


def _passage_markers(route: RouteFile, *, max_gap_h: float
                      ) -> list[tuple[float, float, float]]:
    """Compute (lat, lon, cog_deg) tuples for breadcrumb boat icons along a
    route. Always emits one per waypoint; inserts linearly-interpolated
    intermediates whenever the elapsed time between successive waypoints
    exceeds ``max_gap_h`` hours so the user always sees a boat at least
    every ``max_gap_h`` hours."""
    out: list[tuple[float, float, float]] = []
    wps = route.waypoints
    if not wps:
        return out
    for i, wp in enumerate(wps):
        out.append((wp.lat, wp.lon, float(wp.cog_deg)))
        if i + 1 >= len(wps):
            continue
        nxt = wps[i + 1]
        dt_h = (nxt.time - wp.time).total_seconds() / 3600.0
        if dt_h <= max_gap_h:
            continue
        n_intermediates = int(dt_h // max_gap_h)
        for j in range(1, n_intermediates + 1):
            frac = (j * max_gap_h) / dt_h
            if frac >= 1.0:
                break
            lat = wp.lat + (nxt.lat - wp.lat) * frac
            lon = wp.lon + (nxt.lon - wp.lon) * frac
            out.append((lat, lon, float(wp.cog_deg)))
    return out


def _is_plain_route(route: RouteFile) -> bool:
    """A route lacks PredictWind-style baked wind data → it was parsed via the
    plain-GPX fallback. Marker: source_model is one of {Plain, Windy} OR every
    waypoint has tws_kt_baked == 0 (the default the fallback parser sets)."""
    if route.source_model.lower() in ("plain", "windy"):
        return True
    return all(wp.tws_kt_baked == 0.0 for wp in route.waypoints)


def _build_windy_chart_payload(weather: GribFile, route: RouteFile | None) -> dict:
    """Sample a Windy point-forecast NetCDF (dims: waypoint, time) onto a
    chart payload. For each NC timestep, finds the boat's interpolated
    position via the route, picks the nearest NC waypoint by great-circle
    distance, reads u10/v10/msl/prate/i10fg, computes TWS/TWD/TWA."""
    import xarray as xr

    if route is None:
        return {}

    ds = xr.open_dataset(weather.path, engine="netcdf4")
    try:
        wp_lats = ds["waypoint_lat"].values
        wp_lons = ds["waypoint_lon"].values
        time_vals = ds["time"].values
        u_arr = ds["u10"].values if "u10" in ds.data_vars else None
        v_arr = ds["v10"].values if "v10" in ds.data_vars else None
        if u_arr is None or v_arr is None:
            return {}
        msl_arr = ds["msl"].values if "msl" in ds.data_vars else None
        prate_arr = ds["prate"].values if "prate" in ds.data_vars else None
        gust_arr = ds["i10fg"].values if "i10fg" in ds.data_vars else None
    finally:
        ds.close()

    times = [datetime.fromtimestamp(int(t.astype("datetime64[s]").astype("int64")),
                                      tz=UTC) for t in time_vals]

    passage_start_ms = int(route.departure.timestamp() * 1000)
    passage_end_ms = int(route.eta.timestamp() * 1000)

    points: list[dict] = []
    for ti, t in enumerate(times):
        ts_ms = int(t.timestamp() * 1000)
        in_passage = (route.departure <= t <= route.eta)
        if t < route.departure:
            wp = route.waypoints[0]
        elif t > route.eta:
            wp = route.waypoints[-1]
        else:
            wp = interpolate_route(route, t)
        boat_lat, boat_lon = wp.lat, wp.lon
        cog = int(wp.cog_deg)
        sog = round(wp.bsp_kt, 2) if in_passage else None

        # Nearest NC waypoint by simple equirectangular distance.
        dlat = wp_lats - boat_lat
        dlon = wp_lons - boat_lon
        d2 = dlat * dlat + dlon * dlon
        wi = int(d2.argmin())

        u = float(u_arr[wi, ti])
        v = float(v_arr[wi, ti])
        if not (math.isfinite(u) and math.isfinite(v)):
            tws = 0.0; twd = 0; twa = 0
        else:
            tws = math.hypot(u, v) * _MS_TO_KT
            twd = int(math.degrees(math.atan2(-u, -v)) % 360)
            twa = ((twd - cog + 540) % 360) - 180

        pres_pa = float(msl_arr[wi, ti]) if msl_arr is not None else float("nan")
        pres_hpa = int(pres_pa / 100.0) if math.isfinite(pres_pa) else 0
        prate = float(prate_arr[wi, ti]) if prate_arr is not None else 0.0
        prate = prate if math.isfinite(prate) else 0.0
        # Compute leg distance for cum_nm
        if not points:
            cum_nm = 0.0
            leg_nm = 0.0
        else:
            prev = points[-1]
            from ...viewer.wind_math import _great_circle_nm  # internal helper
            try:
                leg_nm = _great_circle_nm(prev["lat"], prev["lon"], boat_lat, boat_lon)
            except Exception:
                leg_nm = 0.0
            cum_nm = prev["cum_nm"] + leg_nm

        points.append({
            "lat": boat_lat,
            "lon": boat_lon,
            "t": t.isoformat(),
            "ts_ms": ts_ms,
            "tws": round(tws, 1),
            "twd": twd,
            "twa": twa,
            "twa_abs": abs(twa),
            "twa_side": "P" if twa < 0 else "S",
            "pres": pres_hpa,
            "brg": cog,
            "sog": sog,
            "motoring": bool(wp.motoring) if in_passage else False,
            "leg_nm": round(leg_nm, 2),
            "cum_nm": round(cum_nm, 2),
            "in_passage": in_passage,
            "prate": prate,
        })

    return {
        "model_label": weather.label,
        "passage_start_ms": passage_start_ms,
        "passage_end_ms": passage_end_ms,
        "points": points,
    }


def _build_windy_wave_chart_payload(
    waves: GribFile, route: RouteFile | None, times: list[datetime]
) -> dict:
    """Sample a Windy ECMWF-WAM NetCDF (dims: waypoint, time) onto the wave
    chart's payload shape. Aligns with the wind chart's ``times`` axis: for
    each ``t`` in ``times``, finds the boat position via the route, picks
    the nearest NC waypoint, reads swh/mwd/mwp, returns a point with the
    same ts_ms key the regular wave path uses."""
    import xarray as xr

    if route is None:
        return {}
    ds = xr.open_dataset(waves.path, engine="netcdf4")
    try:
        wp_lats = ds["waypoint_lat"].values
        wp_lons = ds["waypoint_lon"].values
        nc_times = ds["time"].values
        swh_arr = ds["swh"].values if "swh" in ds.data_vars else None
        mwd_arr = ds["mwd"].values if "mwd" in ds.data_vars else None
        mwp_arr = ds["mwp"].values if "mwp" in ds.data_vars else None
    finally:
        ds.close()
    if swh_arr is None and mwd_arr is None and mwp_arr is None:
        return {}

    # Convert nc_times to UTC datetimes for nearest-time lookup.
    nc_times_dt = [
        datetime.fromtimestamp(int(t.astype("datetime64[s]").astype("int64")), tz=UTC)
        for t in nc_times
    ]
    nc_times_ms = [int(t.timestamp() * 1000) for t in nc_times_dt]

    points: list[dict] = []
    for t in times:
        target_ms = int(t.timestamp() * 1000)
        # Nearest NC time index
        ti = min(range(len(nc_times_ms)), key=lambda i: abs(nc_times_ms[i] - target_ms))

        in_passage = (route.departure <= t <= route.eta)
        if t < route.departure:
            wp = route.waypoints[0]
        elif t > route.eta:
            wp = route.waypoints[-1]
        else:
            wp = interpolate_route(route, t)
        boat_lat, boat_lon = wp.lat, wp.lon
        cog = int(wp.cog_deg)

        dlat = wp_lats - boat_lat
        dlon = wp_lons - boat_lon
        d2 = dlat * dlat + dlon * dlon
        wi = int(d2.argmin())

        def _at(arr):
            if arr is None:
                return None
            v = float(arr[wi, ti])
            return v if math.isfinite(v) else None

        swh = _at(swh_arr)
        mwd = _at(mwd_arr)
        mwp = _at(mwp_arr)
        points.append({
            "ts_ms": target_ms,
            "swh": round(swh, 2) if swh is not None else None,
            "mwd": int(round(mwd)) % 360 if mwd is not None else None,
            "mwp": round(mwp, 1) if mwp is not None else None,
            "cog": cog,
            "in_passage": in_passage,
        })
    return {"model_label": waves.label, "points": points}


def _merge_chart_payloads(pw: dict, windy: dict | None) -> dict:
    """Append Windy points after the PredictWind horizon, drop seam overlap.

    PredictWind ECMWF caps at hour 240 (10d).  Windy (ECMWF detail or ENS)
    may reach further.  We keep PredictWind for every timestep it covers,
    and append only Windy timestamps strictly greater than PredictWind's
    last ts_ms.  If Windy doesn't extend past PW's horizon, return PW
    unchanged.
    """
    if not windy or not windy.get("points"):
        return pw
    pw_pts = pw.get("points") or []
    if not pw_pts:
        return windy

    last_pw = max(p["ts_ms"] for p in pw_pts)
    extra = [p for p in windy["points"] if p["ts_ms"] > last_pw]
    if not extra:
        return pw

    merged = list(pw_pts) + extra
    merged.sort(key=lambda p: p["ts_ms"])
    label = f"{pw['model_label']} + {windy['model_label']}"
    return {
        **pw,
        "model_label": label,
        "points": merged,
    }


class _PassageDownloadThread(QThread):
    """Runs the multi-source GRIB download in the background. Emits
    per-event ``progress`` so the viewer can drive a status dialog without
    blocking the UI. Decouples ~3-10 minutes of network I/O from the Qt
    event loop."""

    progress = Signal(str, dict)         # (event, info)
    finished_with_paths = Signal(list)    # list[str] — written file paths
    failed = Signal(str)                  # human-readable error

    def __init__(self, route, out_root: Path, parent=None) -> None:
        super().__init__(parent)
        self._route = route
        self._out_root = out_root

    def run(self) -> None:
        from ...passage_download import download_passage

        def cb(event: str, info: dict) -> None:
            self.progress.emit(event, info)

        try:
            results = download_passage(
                self._route, self._out_root, progress_cb=cb,
            )
        except Exception as e:
            self.failed.emit(str(e))
            return

        paths: list[str] = []
        for _label, file_results in results.items():
            for fr in file_results:
                if fr.status == "ok" and fr.final_path is not None:
                    paths.append(str(fr.final_path))
        self.finished_with_paths.emit(paths)


class _WindyFetchThread(QThread):
    """Background thread that runs the Camoufox login + per-waypoint Windy
    fetch + NetCDF write. Decouples the ~50-second blocking work from the Qt
    event loop so the viewer stays responsive."""

    progress = Signal(str, str)              # (stage, message)
    finished_with_paths = Signal(list)        # list[str] — NetCDF paths written
    failed = Signal(str)                      # human-readable error

    def __init__(self, gpx_path: Path, parent=None) -> None:
        super().__init__(parent)
        self._gpx_path = gpx_path

    def run(self) -> None:
        from ...sources.windy_direct import fetch_route_to_netcdf

        def cb(stage: str, info: dict) -> None:
            if stage in ("fetch_wind", "fetch_waves") and "done" in info:
                msg = f"{stage} {info['done']}/{info['total']} (ok={info.get('ok',0)})"
            elif stage == "creds":
                msg = f"creds captured (refTime={info.get('refTime')})"
            else:
                msg = ", ".join(f"{k}={v}" for k, v in info.items())
            self.progress.emit(stage, msg)

        try:
            outs = fetch_route_to_netcdf(self._gpx_path, on_progress=cb)
        except Exception as e:
            self.failed.emit(str(e))
            return
        self.finished_with_paths.emit([str(p) for p in outs])


class ViewerTab(QWidget):
    """Top-level Viewer tab. Assembles all sub-widgets and owns the
    `ActiveSelection` state machine."""

    def __init__(self) -> None:
        super().__init__()
        self._tmpdir = Path(tempfile.mkdtemp(prefix="weather4d-rasters-"))
        self._selection = ActiveSelection(
            weather=None, waves_currents=None, route=None,
            playhead_time=datetime.now(UTC),
        )
        # Cache of the last chart payload so hover lookups don't re-open the
        # GRIB. Populated each time _refresh_from_selection completes.
        self._cached_points: list[dict] = []

        # Debounce timer: scrubbing the chart slider fires hover_changed at
        # ~60 Hz; we only want to re-render the map overlays once the user
        # pauses for ~300 ms. Single-shot QTimer that gets restarted on
        # every hover and fires _render_overlays_at_playhead when it elapses.
        from PySide6.QtCore import QTimer
        self._overlay_refresh_timer = QTimer(self)
        self._overlay_refresh_timer.setSingleShot(True)
        self._overlay_refresh_timer.setInterval(300)
        self._overlay_refresh_timer.timeout.connect(self._render_overlays_at_playhead)

        self.library_panel = LibraryPanel()
        self.library_panel.setMaximumWidth(280)
        self.library_panel.library_changed.connect(self._repopulate_choosers)

        right = QWidget()
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(0)

        self.chooser_row = ChooserRow()
        self.chooser_row.selection_changed.connect(self._refresh_from_selection)
        self.chooser_row.request_windy_fetch.connect(self._fetch_windy)
        self.chooser_row.bundle_changed.connect(self._on_bundle_changed)
        right_layout.addWidget(self.chooser_row)

        self.instrument_strip = InstrumentStrip()
        right_layout.addWidget(self.instrument_strip)

        # Chart sizing presets — buttons + keyboard shortcuts cycle/snap.
        # A QSplitter divides chart and map; a QScrollArea wraps it so the
        # content region remains reachable on short windows.
        preset_row = QWidget()
        preset_layout = QHBoxLayout(preset_row)
        preset_layout.setContentsMargins(8, 4, 8, 4)
        preset_layout.setSpacing(6)
        preset_layout.addStretch(1)

        self._cfg = config.load()
        self._splitter_preset = self._cfg.splitter_preset

        def _make_btn(label: str, key: str) -> QPushButton:
            btn = QPushButton(label)
            btn.setFlat(True)
            btn.setFixedHeight(22)
            btn.clicked.connect(lambda _checked=False, k=key: self._apply_preset(k))
            return btn

        self._btn_map_full = _make_btn("Map ▣", "map_full")
        self._btn_5050     = _make_btn("50/50", "50_50")
        self._btn_chart    = _make_btn("Chart ▣", "chart_full")
        self._btn_side     = _make_btn("◧ Side-by-side", "side_by_side")
        for b in (self._btn_map_full, self._btn_5050, self._btn_chart, self._btn_side):
            preset_layout.addWidget(b)

        # Passage save/open buttons — capture/restore the {route, weather,
        # waves, windy NC, splitter preset} bundle by name.
        preset_layout.addSpacing(16)
        self._btn_set_departure = QPushButton("📅 Set Departure")
        self._btn_set_departure.setFlat(True); self._btn_set_departure.setFixedHeight(22)
        self._btn_set_departure.setToolTip(
            "For plain GPX routes (no embedded times), set the departure "
            "datetime — used to anchor the polar simulation."
        )
        self._btn_set_departure.clicked.connect(self._set_departure)
        preset_layout.addWidget(self._btn_set_departure)

        # Boat speed model: Outremer 55 polar (uses currently-selected weather
        # GRIB or Windy NC for wind) OR a fixed user-typed kt value. Only
        # affects plain routes — PredictWind times come from the file.
        from PySide6.QtWidgets import QComboBox, QDoubleSpinBox, QLabel
        preset_layout.addSpacing(16)
        preset_layout.addWidget(QLabel("Boat speed:"))
        self._speed_mode_combo = QComboBox()
        self._speed_mode_combo.addItem("Outremer 55 polar", "polar")
        self._speed_mode_combo.addItem("Fixed", "fixed")
        self._speed_mode_combo.currentIndexChanged.connect(self._on_speed_mode_change)
        preset_layout.addWidget(self._speed_mode_combo)
        self._fixed_speed_spin = QDoubleSpinBox()
        self._fixed_speed_spin.setRange(0.1, 30.0)
        self._fixed_speed_spin.setDecimals(2)
        self._fixed_speed_spin.setSingleStep(0.5)
        self._fixed_speed_spin.setSuffix(" kt")
        self._fixed_speed_spin.setValue(6.0)
        self._fixed_speed_spin.setEnabled(False)  # only when "Fixed" is active
        self._fixed_speed_spin.editingFinished.connect(self._on_fixed_speed_change)
        preset_layout.addWidget(self._fixed_speed_spin)
        self._speed_mode = "polar"
        self._fixed_speed_kt = 6.0

        # Light-air motoring (polar mode only): when the polar predicts a boat
        # speed below "Motor below", the leg motors at the "Motor at" speed.
        self._motor_min_spin = QDoubleSpinBox()
        self._motor_min_spin.setRange(0.0, 20.0)
        self._motor_min_spin.setDecimals(1)
        self._motor_min_spin.setSingleStep(0.5)
        self._motor_min_spin.setValue(4.0)
        self._motor_min_spin.setPrefix("motor < ")
        self._motor_min_spin.setSuffix(" kt")
        self._motor_min_spin.setToolTip(
            "Motor when the polar predicts a boat speed below this. "
            "Set to 0 to never motor."
        )
        self._motor_min_spin.editingFinished.connect(self._reapply_speed_model)
        preset_layout.addWidget(self._motor_min_spin)
        self._motor_speed_spin = QDoubleSpinBox()
        self._motor_speed_spin.setRange(0.1, 30.0)
        self._motor_speed_spin.setDecimals(1)
        self._motor_speed_spin.setSingleStep(0.5)
        self._motor_speed_spin.setValue(7.5)
        self._motor_speed_spin.setPrefix("motor @ ")
        self._motor_speed_spin.setSuffix(" kt")
        self._motor_speed_spin.setToolTip(
            "Fixed boat speed used while motoring through light air."
        )
        self._motor_speed_spin.editingFinished.connect(self._reapply_speed_model)
        preset_layout.addWidget(self._motor_speed_spin)

        preset_layout.addSpacing(16)
        self._btn_download_passage = QPushButton("⬇ Download for passage")
        self._btn_download_passage.setFlat(True)
        self._btn_download_passage.setFixedHeight(22)
        self._btn_download_passage.setToolTip(
            "Download GFS atmospheric (16d) + GFS waves + CMEMS currents "
            "for the selected route's geography (bbox = route + 10°)."
        )
        self._btn_download_passage.clicked.connect(self._download_passage)
        preset_layout.addWidget(self._btn_download_passage)

        preset_layout.addSpacing(16)
        self._btn_save_passage = QPushButton("💾 Save Passage")
        self._btn_save_passage.setFlat(True); self._btn_save_passage.setFixedHeight(22)
        self._btn_save_passage.clicked.connect(self._save_passage)
        self._btn_open_passage = QPushButton("📂 Open Passage")
        self._btn_open_passage.setFlat(True); self._btn_open_passage.setFixedHeight(22)
        self._btn_open_passage.clicked.connect(self._open_passage)
        preset_layout.addWidget(self._btn_save_passage)
        preset_layout.addWidget(self._btn_open_passage)
        QShortcut(QKeySequence("Ctrl+Shift+S"), self).activated.connect(self._save_passage)
        QShortcut(QKeySequence("Ctrl+Shift+O"), self).activated.connect(self._open_passage)

        right_layout.addWidget(preset_row)

        self.wind_chart = WindChart()
        self.wind_chart.hover_changed.connect(self._on_chart_hover)
        self.wind_chart.setMinimumHeight(800)

        self.viewer_map = ViewerMap()
        self.viewer_map.setMinimumHeight(320)

        self._chart_map_splitter = QSplitter(Qt.Orientation.Vertical)
        self._chart_map_splitter.addWidget(self.wind_chart)
        self._chart_map_splitter.addWidget(self.viewer_map)
        self._chart_map_splitter.setStretchFactor(0, 1)
        self._chart_map_splitter.setStretchFactor(1, 1)

        chart_map_splitter = self._chart_map_splitter

        # Keyboard shortcuts: Ctrl+1 / Ctrl+2 / Ctrl+3 / Ctrl+4
        for seq, key in (("Ctrl+1", "map_full"), ("Ctrl+2", "50_50"),
                         ("Ctrl+3", "chart_full"), ("Ctrl+4", "side_by_side")):
            sc = QShortcut(QKeySequence(seq), self)
            sc.activated.connect(lambda k=key: self._apply_preset(k))

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setWidget(chart_map_splitter)
        right_layout.addWidget(scroll, 1)

        # Outer horizontal splitter: [LibraryPanel] | [chevron + right content]
        # The chevron lives in a tiny vertical strip on the LEFT edge of `right`
        # so it's always reachable even when the sidebar is collapsed to 0px.
        outer_right = QWidget()
        outer_right_h = QHBoxLayout(outer_right)
        outer_right_h.setContentsMargins(0, 0, 0, 0)
        outer_right_h.setSpacing(0)

        self._sidebar_toggle = QPushButton()
        self._sidebar_toggle.setFlat(True)
        self._sidebar_toggle.setFixedWidth(18)
        self._sidebar_toggle.setMinimumHeight(40)
        from PySide6.QtWidgets import QSizePolicy
        self._sidebar_toggle.setSizePolicy(
            self._sidebar_toggle.sizePolicy().horizontalPolicy(),
            QSizePolicy.Policy.Expanding,
        )
        self._sidebar_toggle.setCursor(Qt.CursorShape.PointingHandCursor)
        self._sidebar_toggle.setToolTip("Show/hide sidebar (Ctrl+B)")
        self._sidebar_toggle.clicked.connect(self._toggle_sidebar)

        outer_right_h.addWidget(self._sidebar_toggle)
        outer_right_h.addWidget(right, 1)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.addWidget(self.library_panel)
        splitter.addWidget(outer_right)
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        self._outer_splitter = splitter

        # Apply initial sidebar state from config (deferred until showEvent so
        # the widget has its real width).
        self._initial_sidebar_w = 280
        if self._cfg.sidebar_collapsed:
            splitter.setSizes([0, 1280])
        else:
            splitter.setSizes([self._initial_sidebar_w, 1000])

        # Ctrl+B shortcut
        sc = QShortcut(QKeySequence("Ctrl+B"), self)
        sc.activated.connect(self._toggle_sidebar)

        self._sidebar_collapsed = self._cfg.sidebar_collapsed
        self._update_sidebar_chevron(collapsed=self._cfg.sidebar_collapsed)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(splitter)

        self._repopulate_choosers()

    # --- internals ---

    def _repopulate_choosers(self) -> None:
        all_gribs = list(self.library_panel.library.gribs)
        windy = [
            g for g in all_gribs
            if "_windy_cache" in g.path.as_posix() or "windy" in g.label.lower()
        ]
        non_windy = [g for g in all_gribs if g not in windy]
        self.chooser_row.populate(
            gribs=non_windy,
            routes=list(self.library_panel.library.routes),
            windy_files=windy,
            bundles=list(self.library_panel.library.bundles),
        )

    def _refresh_from_selection(self) -> None:
        weather, waves, route = self.chooser_row.selected()
        self._selection.weather = weather
        self._selection.waves_currents = waves
        self._selection.route = route
        # Plain-route departure handling: silently apply a remembered value;
        # otherwise prompt the user (once per session per route).
        if route is not None and _is_plain_route(route):
            new_route = self._apply_remembered_or_prompt_departure(route)
            if new_route is not None and new_route is not route:
                route = new_route
                self._selection.route = route
        # Re-apply the speed model BEFORE building the chart payload — the
        # chart times depend on whatever simulation produces.
        if route is not None and _is_plain_route(route):
            self._reapply_speed_model()
            # _reapply_speed_model may have replaced the registered route via
            # set_route(); refresh our local reference to the latest version.
            new_routes = {r.path: r for r in self.library_panel.library.routes}
            if route.path in new_routes:
                route = new_routes[route.path]
                self._selection.route = route
        if route is not None:
            mid = route.departure + (route.eta - route.departure) / 2
            self._selection.playhead_time = mid
            latlngs = [(wp.lat, wp.lon) for wp in route.waypoints]
            self.viewer_map.set_route(latlngs)
            self.viewer_map.set_passage_markers(
                _passage_markers(route, max_gap_h=6.0)
            )

        self._refresh_instruments()

        if weather is None:
            self.viewer_map.clear_all_overlays()
            return

        # Hourglass cursor — refresh blocks for ~5s on a 14-day GRIB.
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            log.info("refresh: building chart payload")
            payload = _build_chart_payload(weather, route)
            if payload:
                # Optional Windy long-range layer.
                windy_file = self.chooser_row.selected_windy()
                if windy_file is not None:
                    log.info("refresh: building Windy chart payload (%s)", windy_file.label)
                    windy_payload = _build_chart_payload(windy_file, route)
                    payload = _merge_chart_payloads(payload, windy_payload)
                # Optional waves chart layer (P23.4) — wrapped in try/except
                # so a wave-side bug never kills the wind chart refresh.
                if waves is not None:
                    log.info("refresh: building wave chart payload (%s)", waves.label)
                    try:
                        times = list_grib_times(weather)
                        wave_payload = _build_wave_payload(waves, route, times)
                    except Exception as e:
                        log.warning("wave chart payload failed: %s", e)
                        wave_payload = {}
                    if wave_payload:
                        payload["wave_points"] = wave_payload["points"]
                        payload["wave_label"] = wave_payload["model_label"]
                n = len(payload.get("points", []))
                log.info("refresh: pushing payload to chart (%d points)", n)
                self.wind_chart.set_data(payload)
                # Cache for fast hover lookups (avoids GRIB re-open per frame)
                self._cached_points = payload["points"]
            else:
                self._cached_points = []
            # Render map raster overlays at the chart's mid-time. Wrapped in
            # a try/except because matplotlib + cfgrib has historically
            # surfaced eccodes thread-state issues here; on failure we fall
            # back to a clean map rather than crashing the refresh.
            try:
                overlays = _build_map_overlays(weather, self._tmpdir)
                self.viewer_map.clear_all_overlays()
                for layer_name, file_uri, south, west, north, east in overlays:
                    self.viewer_map.set_overlay(
                        layer_name, file_uri, south, west, north, east,
                    )
                log.info("refresh: rendered %d map overlays", len(overlays))
            except Exception as e:
                log.warning("map overlay render failed: %s", e)
                self.viewer_map.clear_all_overlays()
        finally:
            QApplication.restoreOverrideCursor()
        log.info("refresh: done")

    def _refresh_instruments(self) -> None:
        sel = self._selection
        if sel.route is None or sel.weather is None:
            self.instrument_strip.clear()
            return
        try:
            inst = compute_instruments(sel, sel.playhead_time)
        except Exception as e:
            log.warning("compute_instruments failed: %s", e)
            self.instrument_strip.clear()
            return
        self.instrument_strip.update(inst)
        self.viewer_map.set_boat(lat=inst.pos[0], lon=inst.pos[1], cog_deg=inst.cog)

    def _fetch_windy(self) -> None:
        """Spawn a background QThread that fetches Windy ECMWF point-forecasts
        for the selected route via Camoufox + httpx, parses the response, and
        writes a NetCDF under <route_dir>/_windy_cache/. Progress is reported
        on the status bar; the new file is auto-registered with the library
        on completion so the Long-range dropdown picks it up."""
        from PySide6.QtWidgets import QMessageBox

        sel = self._selection
        if sel.route is None:
            log.warning("Windy fetch requested with no route selected")
            return

        import os
        if not (os.environ.get("WINDY_USER") and os.environ.get("WINDY_PASS")):
            QMessageBox.warning(
                self, "Windy credentials not set",
                "Set WINDY_USER and WINDY_PASS environment variables to your "
                "Windy Premium login, then try again.",
            )
            return

        if getattr(self, "_windy_thread", None) is not None and self._windy_thread.isRunning():
            QMessageBox.information(
                self, "Windy fetch in progress",
                "A Windy fetch is already running. Wait for it to complete.",
            )
            return

        self._windy_thread = _WindyFetchThread(sel.route.path, parent=self)
        self._windy_thread.progress.connect(self._on_windy_progress)
        self._windy_thread.finished_with_paths.connect(self._on_windy_finished)
        self._windy_thread.failed.connect(self._on_windy_failed)
        self._windy_thread.start()
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        log.info("Windy fetch: thread started for route=%s", sel.route.path.name)

    def _on_windy_progress(self, stage: str, message: str) -> None:
        log.info("Windy fetch [%s]: %s", stage, message)

    def _on_windy_finished(self, nc_paths: list) -> None:
        QApplication.restoreOverrideCursor()
        wind_path = wave_path = None
        for s in nc_paths:
            p = Path(s)
            log.info("Windy fetch wrote %s — registering with library", p)
            self.library_panel.library.add_file(p)
            if p.name.endswith(".waves.nc"):
                wave_path = p
            else:
                wind_path = p

        # If the route is "plain" (Windy export with no embedded wind data),
        # forward-simulate it now using the freshly-fetched Windy wind NC +
        # the project's default Outremer polar — gives realistic per-waypoint
        # timestamps and baked TWS/TWD/TWA so the chart shows real numbers.
        sel_route = self._selection.route
        if (sel_route is not None and wind_path is not None
                and _is_plain_route(sel_route)):
            try:
                from ...viewer.polar_sim import (
                    simulate_plain_route, load_combined_polar,
                )
                polar = load_combined_polar()
                refined = simulate_plain_route(sel_route, wind_path, polar)
                self.library_panel.library.set_route(sel_route.path, refined)
                log.info("polar-simulated plain route %s: ETA shifted %s -> %s",
                         sel_route.path.name, sel_route.eta, refined.eta)
            except Exception as e:
                log.exception("polar simulation failed: %s", e)

        # Auto-select both new files in their respective dropdowns so the
        # chart extends without the user having to find and click them.
        self._repopulate_choosers()

        def _select_in(combo, target_path: Path | None) -> None:
            if target_path is None:
                return
            target = str(target_path)
            for i in range(combo.count()):
                item = combo.itemData(i)
                if item is not None and hasattr(item, "path") and str(item.path) == target:
                    combo.setCurrentIndex(i)
                    return

        _select_in(self.chooser_row.windy_combo, wind_path)
        _select_in(self.chooser_row.waves_combo, wave_path)

    def _on_windy_failed(self, error: str) -> None:
        from PySide6.QtWidgets import QMessageBox
        QApplication.restoreOverrideCursor()
        log.error("Windy fetch failed: %s", error)
        QMessageBox.warning(self, "Windy fetch failed", error)

    # ------------------------------------------------------------------
    # Phase A — passage download (GFS atm + GFS wave + CMEMS currents)
    # ------------------------------------------------------------------

    def _download_passage(self) -> None:
        """Spawn a background thread that downloads weather + wave + current
        GRIBs for the currently-selected route. Progress dialog is modeless
        so the viewer stays usable; on completion the new files auto-load
        into the library."""
        from PySide6.QtWidgets import QMessageBox

        sel = self._selection
        if sel.route is None:
            QMessageBox.warning(self, "Download for passage",
                                "Pick a route first.")
            return
        if getattr(self, "_dl_thread", None) is not None and self._dl_thread.isRunning():
            QMessageBox.information(
                self, "Download for passage",
                "A passage download is already in progress.",
            )
            return

        out_root = sel.route.path.parent / "_downloads"
        out_root.mkdir(parents=True, exist_ok=True)
        self._current_dl_root = out_root
        self._current_bundle_dir: Path | None = None

        self._dl_progress_dialog = self._make_download_progress_dialog()
        self._dl_thread = _PassageDownloadThread(sel.route, out_root, parent=self)
        self._dl_thread.progress.connect(self._on_dl_progress)
        self._dl_thread.finished_with_paths.connect(self._on_dl_finished)
        self._dl_thread.failed.connect(self._on_dl_failed)
        self._dl_thread.start()
        self._dl_progress_dialog.show()
        log.info("passage download: thread started for route=%s", sel.route.path.name)

    def _make_download_progress_dialog(self):
        from PySide6.QtCore import Qt as _Qt
        from PySide6.QtWidgets import (
            QDialog, QLabel, QProgressBar, QPushButton, QVBoxLayout,
        )
        dlg = QDialog(self)
        dlg.setWindowTitle("Downloading passage data")
        dlg.setModal(False)
        dlg.setMinimumWidth(450)
        layout = QVBoxLayout(dlg)
        dlg._status = QLabel("Starting…")
        layout.addWidget(dlg._status)
        dlg._bar = QProgressBar()
        dlg._bar.setRange(0, 0)  # indeterminate until first file_done
        layout.addWidget(dlg._bar)
        dlg._detail = QLabel("")
        dlg._detail.setStyleSheet("color: #666;")
        layout.addWidget(dlg._detail)
        # Close button — user can dismiss the dialog while download continues.
        btn = QPushButton("Hide")
        btn.clicked.connect(dlg.hide)
        layout.addWidget(btn)
        return dlg

    def _on_dl_progress(self, event: str, info: dict) -> None:
        dlg = getattr(self, "_dl_progress_dialog", None)
        if dlg is None:
            return
        if event == "bbox":
            log.info("download bbox: N%.1f S%.1f E%.1f W%.1f",
                     info["north"], info["south"], info["east"], info["west"])
        elif event == "bundle_dir":
            self._current_bundle_dir = Path(info["path"])
            log.info("download bundle dir: %s", info["path"])
        elif event == "source_started":
            dlg._status.setText(f"Starting: {info['label']}")
            dlg._bar.setRange(0, 0)
        elif event == "file_done":
            total = info.get("total") or 1
            dlg._bar.setRange(0, total)
            dlg._bar.setValue(info["completed"])
            dlg._status.setText(
                f"{info['label']}: {info['completed']}/{total}"
            )
            dlg._detail.setText(info.get("filename") or "")
        elif event == "source_done":
            log.info("source done: %s (%d/%d ok)",
                     info["label"], info.get("ok", 0), info.get("total", 0))
        elif event == "source_error":
            log.warning("source error %s: %s", info["label"], info.get("error"))
            dlg._status.setText(f"Error in {info['label']}: {info['error']}")

    def _on_dl_finished(self, paths: list) -> None:
        dlg = getattr(self, "_dl_progress_dialog", None)
        if dlg is not None:
            dlg._status.setText(f"Downloaded {len(paths)} files. Loading…")
            dlg._bar.setRange(0, 1)
            dlg._bar.setValue(1)
        log.info("passage download finished: %d files", len(paths))
        # Register the bundle as a single unit (the manifest groups all files
        # by source). Previously we add_file()'d every individual GRIB which
        # produced a 300-entry dropdown — now the user picks one bundle and
        # the chooser_row filters everything else by it.
        new_bundle_id: str | None = None
        bundle_dir = getattr(self, "_current_bundle_dir", None)
        if bundle_dir is not None and (bundle_dir / "bundle.json").exists():
            bundle = self.library_panel.library.add_bundle(bundle_dir)
            if bundle is not None:
                new_bundle_id = bundle.id
        else:
            # Manifest missing — fall back to scanning the whole download root
            # so anything that did land is at least visible.
            dl_root = getattr(self, "_current_dl_root", None)
            if dl_root is not None:
                self.library_panel.library.scan_for_bundles(dl_root)
        # Auto-select the newly-arrived bundle so the user sees their fresh
        # download, not a "(none)" + 300-file mess.
        if new_bundle_id:
            for i in range(self.chooser_row.bundle_combo.count()):
                d = self.chooser_row.bundle_combo.itemData(i)
                if d is not None and getattr(d, "id", None) == new_bundle_id:
                    self.chooser_row.bundle_combo.setCurrentIndex(i)
                    break
        self._repopulate_choosers()
        if dlg is not None:
            dlg.accept()

    def _on_bundle_changed(self) -> None:
        # Refilter the weather/waves/route combos against the newly-selected
        # bundle. A bundle change may also clear the active selection because
        # the prior selection isn't in the new bundle's file list.
        self._repopulate_choosers()
        self._refresh_from_selection()

    def _on_dl_failed(self, error: str) -> None:
        from PySide6.QtWidgets import QMessageBox
        dlg = getattr(self, "_dl_progress_dialog", None)
        if dlg is not None:
            dlg.reject()
        log.error("passage download failed: %s", error)
        QMessageBox.warning(self, "Download failed", error)

    # ------------------------------------------------------------------
    # Departure handling for plain routes
    # ------------------------------------------------------------------

    def _apply_remembered_or_prompt_departure(self, route):
        """Silently apply a remembered departure if one exists; otherwise
        prompt the user once per session per route. Returns the
        (possibly re-anchored) route, or the original on no change."""
        from datetime import datetime as _dt
        from datetime import timedelta as _td

        remembered_iso = self._cfg.route_departures.get(str(route.path))
        if remembered_iso:
            try:
                dep = _dt.fromisoformat(remembered_iso)
                if dep.tzinfo is None:
                    dep = dep.replace(tzinfo=UTC)
            except Exception:
                dep = None
            # Only re-anchor if the route's current departure differs from
            # the remembered one (so we don't redo work on every refresh).
            if dep is not None and dep != route.departure:
                return self._reanchor_route(route, dep)
            if dep is not None:
                return route

        # No remembered value — prompt at most once per route per session.
        if not hasattr(self, "_prompted_route_paths"):
            self._prompted_route_paths: set[str] = set()
        path_key = str(route.path)
        if path_key in self._prompted_route_paths:
            return route
        self._prompted_route_paths.add(path_key)

        default = (_dt.now(tz=UTC) + _td(days=1)).replace(
            hour=0, minute=0, second=0, microsecond=0)
        chosen = self._prompt_departure(route, prefill=default)
        if chosen is None:
            return route
        self._remember_departure(route.path, chosen)
        return self._reanchor_route(route, chosen)

    def _prompt_departure(self, route, *, prefill):
        """Show a UTC date+time picker. Returns the chosen datetime or None
        on cancel."""
        from PySide6.QtCore import QDateTime, Qt as _Qt
        from PySide6.QtWidgets import (
            QDateTimeEdit, QDialog, QDialogButtonBox, QLabel, QVBoxLayout,
        )
        dlg = QDialog(self)
        dlg.setWindowTitle("Set Departure (UTC)")
        layout = QVBoxLayout(dlg)
        layout.addWidget(QLabel(
            f"Route: {route.path.name}\nPick the departure date+time (UTC):"
        ))
        edit = QDateTimeEdit(QDateTime.fromString(
            prefill.strftime("%Y-%m-%dT%H:%M:00"), _Qt.DateFormat.ISODate))
        edit.setDisplayFormat("yyyy-MM-dd HH:mm 'UTC'")
        edit.setCalendarPopup(True)
        layout.addWidget(edit)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok
                               | QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(dlg.accept)
        bb.rejected.connect(dlg.reject)
        layout.addWidget(bb)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return None
        return edit.dateTime().toPython().replace(tzinfo=UTC)

    def _reanchor_route(self, route, departure):
        """Re-parse the GPX with the chosen departure + re-densify, register
        the result. Returns the new route. Errors fall back to the original."""
        from ...viewer.gpx_io import densify_route, parse_route
        try:
            raw = parse_route(route.path, departure=departure)
            refined = densify_route(raw, max_leg_nm=30.0)
        except Exception as e:
            log.warning("re-anchor route failed: %s", e)
            return route
        self.library_panel.library.set_route(route.path, refined)
        log.info("route %s re-anchored to %s", route.path.name, departure)
        return refined

    def _remember_departure(self, path, dep) -> None:
        self._cfg.route_departures[str(path)] = dep.isoformat()
        try:
            config.save(self._cfg)
        except OSError as e:
            log.warning("config.save failed: %s", e)

    # ------------------------------------------------------------------
    # Speed model — drives plain-route timing (polar-with-wind / fixed kt)
    # ------------------------------------------------------------------

    def _on_speed_mode_change(self) -> None:
        mode = self._speed_mode_combo.currentData()
        self._speed_mode = mode
        self._fixed_speed_spin.setEnabled(mode == "fixed")
        self._motor_min_spin.setEnabled(mode == "polar")
        self._motor_speed_spin.setEnabled(mode == "polar")
        self._reapply_speed_model()

    def _on_fixed_speed_change(self) -> None:
        self._fixed_speed_kt = float(self._fixed_speed_spin.value())
        if self._speed_mode == "fixed":
            self._reapply_speed_model()

    def _reapply_speed_model(self) -> None:
        """Re-time the currently-selected plain route using the chosen speed
        model. Called on any input change (departure, speed mode, fixed
        value, weather selection)."""
        sel = self._selection
        if sel.route is None or not _is_plain_route(sel.route):
            return  # PW routes have file-encoded times; no recompute needed.
        try:
            if self._speed_mode == "fixed":
                from ...viewer.polar_sim import simulate_with_fixed_speed
                refined = simulate_with_fixed_speed(sel.route, self._fixed_speed_kt)
                log.info("plain route timed with fixed %s kt: ETA=%s",
                         self._fixed_speed_kt, refined.eta)
            else:
                # Polar mode — pick the best wind source: prefer the Long-range
                # Windy NC (covers more time), fall back to the weather GRIB.
                from ...viewer.polar_sim import (
                    MotorConfig, simulate_with_polar, load_combined_polar,
                    windy_wind_sampler, grib_wind_sampler,
                )
                windy_file = self.chooser_row.selected_windy()
                if windy_file is not None:
                    sampler = windy_wind_sampler(windy_file.path)
                    src_label = f"Windy NC ({windy_file.label})"
                elif sel.weather is not None:
                    sampler = grib_wind_sampler(sel.weather)
                    src_label = f"GRIB ({sel.weather.label})"
                else:
                    log.info("polar speed model: no wind source — leaving route at synthesized times")
                    return
                motor_cfg = MotorConfig(
                    min_sail_kt=float(self._motor_min_spin.value()),
                    motor_kt=float(self._motor_speed_spin.value()),
                )
                refined = simulate_with_polar(
                    sel.route, sampler, load_combined_polar(), motor=motor_cfg,
                )
                log.info(
                    "plain route timed with Outremer polar (wind from %s, "
                    "motor < %.1f kt @ %.1f kt): ETA=%s",
                    src_label, motor_cfg.min_sail_kt, motor_cfg.motor_kt,
                    refined.eta,
                )
        except Exception as e:
            log.exception("re-apply speed model failed: %s", e)
            return
        self.library_panel.library.set_route(sel.route.path, refined)

    # ------------------------------------------------------------------
    # Plain-route departure-time picker
    # ------------------------------------------------------------------

    def _set_departure(self) -> None:
        """Open a date+time dialog and re-anchor the currently-selected
        plain route's timestamps. No-op for PredictWind routes (their times
        come from the file itself)."""
        from PySide6.QtCore import QDateTime, Qt as _Qt
        from PySide6.QtWidgets import (
            QDateTimeEdit, QDialog, QDialogButtonBox, QLabel, QMessageBox,
            QVBoxLayout,
        )

        sel = self._selection
        if sel.route is None:
            QMessageBox.information(self, "Set Departure", "Pick a route first.")
            return
        if not _is_plain_route(sel.route):
            QMessageBox.information(
                self, "Set Departure",
                "This route is in PredictWind format — its departure time is "
                "encoded per-waypoint in the file and can't be overridden.",
            )
            return

        dlg = QDialog(self)
        dlg.setWindowTitle("Set Departure (UTC)")
        layout = QVBoxLayout(dlg)
        layout.addWidget(QLabel(
            f"Route: {sel.route.path.name}\n"
            f"Pick the departure date+time (UTC):"
        ))
        edit = QDateTimeEdit(QDateTime.fromString(
            sel.route.departure.strftime("%Y-%m-%dT%H:%M:00"), _Qt.DateFormat.ISODate))
        edit.setDisplayFormat("yyyy-MM-dd HH:mm 'UTC'")
        edit.setCalendarPopup(True)
        layout.addWidget(edit)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok
                               | QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(dlg.accept)
        bb.rejected.connect(dlg.reject)
        layout.addWidget(bb)

        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        new_dep = edit.dateTime().toPython().replace(tzinfo=UTC)
        log.info("set_departure: %s -> %s", sel.route.departure, new_dep)

        try:
            self._reanchor_route(sel.route, new_dep)
        except Exception as e:
            QMessageBox.warning(self, "Set Departure", f"Re-parse failed: {e}")
            return
        self._remember_departure(sel.route.path, new_dep)
        # Force a full chart refresh — set_route fires library_changed which
        # only re-populates the choosers, NOT the chart payload. Drive a
        # selection_changed cycle by calling the refresh handler directly.
        self._refresh_from_selection()

    # ------------------------------------------------------------------
    # Passage save/open — bundles current selection state under a name
    # ------------------------------------------------------------------

    def _save_passage(self) -> None:
        """Capture the current chooser selections + splitter preset and save
        as a named Passage. Existing passage with the same name is overwritten."""
        from PySide6.QtWidgets import QInputDialog, QMessageBox

        from ...viewer.passages import Passage, save_passage

        sel = self._selection
        if sel.route is None:
            QMessageBox.warning(self, "Save Passage",
                                "Pick a route first — passages must reference one.")
            return

        default_name = sel.route.path.stem
        name, ok = QInputDialog.getText(self, "Save Passage",
                                         "Name for this passage:", text=default_name)
        if not ok or not name.strip():
            return
        try:
            windy_file = self.chooser_row.selected_windy()
            p = Passage(
                name=name.strip(),
                route=str(sel.route.path),
                weather=str(sel.weather.path) if sel.weather is not None else None,
                waves=(str(sel.waves_currents.path)
                       if sel.waves_currents is not None else None),
                windy_long_range=(str(windy_file.path) if windy_file is not None else None),
                splitter_preset=self._splitter_preset,
            )
            out = save_passage(p)
        except Exception as e:
            log.exception("save_passage failed")
            QMessageBox.warning(self, "Save Passage", f"Failed to save: {e}")
            return
        log.info("saved passage %r to %s", name, out)
        QMessageBox.information(self, "Save Passage",
                                f"Saved as “{name}”.")

    def _open_passage(self) -> None:
        """Pick a saved Passage and apply its selections to the chooser +
        splitter. Files that no longer exist are skipped with a warning."""
        from PySide6.QtWidgets import QInputDialog, QMessageBox

        from ...viewer.passages import list_passages, load_passage

        passages = list_passages()
        if not passages:
            QMessageBox.information(self, "Open Passage",
                                    "No saved passages yet. Use 💾 Save Passage.")
            return

        labels = [f"{p.name}   ({p.updated[:19].replace('T', ' ')})" for p in passages]
        choice, ok = QInputDialog.getItem(
            self, "Open Passage", "Pick a passage:", labels, 0, False,
        )
        if not ok:
            return
        idx = labels.index(choice)
        chosen_name = passages[idx].name
        try:
            p = load_passage(chosen_name)
        except FileNotFoundError as e:
            QMessageBox.warning(self, "Open Passage", str(e))
            return

        self._apply_passage(p)

    def _apply_passage(self, p) -> None:
        """Set chooser combos to match the Passage's referenced files. Files
        not currently in the library get registered first."""
        from PySide6.QtWidgets import QMessageBox

        missing: list[str] = []
        for path_str in (p.route, p.weather, p.waves, p.windy_long_range):
            if not path_str:
                continue
            path = Path(path_str)
            if not path.exists():
                missing.append(path_str)
                continue
            self.library_panel.library.add_file(path)
        if missing:
            QMessageBox.warning(self, "Open Passage",
                                "These files no longer exist and were skipped:\n\n"
                                + "\n".join(missing))

        # Refresh chooser combos with the latest library state.
        self._repopulate_choosers()

        def _select_by_path(combo, path_str: str | None) -> None:
            if not path_str:
                return
            target = str(Path(path_str))
            for i in range(combo.count()):
                item = combo.itemData(i)
                if item is not None and hasattr(item, "path") and str(item.path) == target:
                    combo.setCurrentIndex(i)
                    return

        _select_by_path(self.chooser_row.route_combo, p.route)
        _select_by_path(self.chooser_row.weather_combo, p.weather)
        _select_by_path(self.chooser_row.waves_combo, p.waves)
        _select_by_path(self.chooser_row.windy_combo, p.windy_long_range)

        # Apply the splitter preset.
        self._apply_preset(p.splitter_preset)
        log.info("applied passage %r", p.name)

    def _on_chart_hover(self, ts_ms: int) -> None:
        """Hover handler — fast path, NO cfgrib calls per frame.

        The chart payload (built once per chooser change) already contains
        TWS/TWD/BSP/COG/lat/lon for every timestep. On hover we just look up
        the matching cached point by ts_ms and convert to an Instruments
        record for the strip + boat marker. Mouse-move latency drops from
        ~50–100 ms (per-frame GRIB open) to <1 ms (dict lookup + format).
        """
        if not self._cached_points:
            return
        # Find the cached point with the closest ts_ms (binary-style nearest).
        # Linear scan is fine — payloads are typically <200 points.
        idx = min(
            range(len(self._cached_points)),
            key=lambda i: abs(self._cached_points[i]["ts_ms"] - ts_ms),
        )
        p = self._cached_points[idx]
        # Outside the passage window the cached point has sog=None and
        # in_passage=False; skip the strip update (BSP/AWA aren't meaningful)
        # but still move the playhead state.
        t = datetime.fromtimestamp(p["ts_ms"] / 1000, tz=UTC)
        self._selection.playhead_time = t
        # Restart the debounced map-overlay refresh. The timer fires after
        # 300 ms of no hover updates so we don't render once per scroll
        # frame. (Re-renders are sync on the main thread — ~600 ms hang.)
        self._overlay_refresh_timer.start()
        if not p.get("in_passage"):
            self.instrument_strip.clear()
            return
        # Re-derive AWS/AWA from the cached TWS/TWD/SOG/COG (same formula
        # as compute_instruments, but in-process — no GRIB open).
        inst = self._instruments_from_cached_point(p)
        self.instrument_strip.update(inst)
        self.viewer_map.set_boat(lat=inst.pos[0], lon=inst.pos[1], cog_deg=inst.cog)

    def _render_overlays_at_playhead(self) -> None:
        """Re-render the four map raster layers at the chart's current
        playhead time and push them to Leaflet. Called on a 300ms debounce
        from _on_chart_hover so we don't render storm during scrubbing."""
        weather = self._selection.weather
        if weather is None:
            return
        t = self._selection.playhead_time
        try:
            overlays = _build_map_overlays(weather, self._tmpdir, t=t)
        except Exception as e:
            log.warning("playhead overlay render failed: %s", e)
            return
        self.viewer_map.clear_all_overlays()
        for layer_name, file_uri, south, west, north, east in overlays:
            self.viewer_map.set_overlay(
                layer_name, file_uri, south, west, north, east,
            )

    def _instruments_from_cached_point(self, p: dict) -> Instruments:
        """Build an Instruments record from a cached chart payload point."""
        tws = float(p["tws"])
        twd = float(p["twd"])
        bsp = float(p["sog"]) if p.get("sog") is not None else 0.0
        cog = float(p["brg"])
        aws, awa_signed = true_to_apparent(tws=tws, twd=twd, bsp=bsp, cog=cog)
        return Instruments(
            tws=tws,
            twd=twd,
            aws=aws,
            awa=abs(awa_signed),
            tack="P" if awa_signed < 0 else "S",
            bsp=bsp,
            hs=None,  # cached payload doesn't include waves yet
            precip=None,
            cape=None,
            pos=(float(p["lat"]), float(p["lon"])),
            cog=cog,
        )

    def _toggle_sidebar(self) -> None:
        """Collapse / expand the library sidebar."""
        sp = self._outer_splitter
        sizes = sp.sizes()
        if sizes[0] > 0:
            # Collapse: remember current width.
            self._last_sidebar_w = sizes[0]
            sp.setSizes([0, sum(sizes)])
            self._sidebar_collapsed = True
            self._update_sidebar_chevron(collapsed=True)
        else:
            # Expand: restore last known width or fall back to 280.
            target = getattr(self, "_last_sidebar_w", self._initial_sidebar_w)
            total = sum(sizes)
            sp.setSizes([target, max(0, total - target)])
            self._sidebar_collapsed = False
            self._update_sidebar_chevron(collapsed=False)
        # Persist
        self._cfg.sidebar_collapsed = self._sidebar_collapsed
        try:
            config.save(self._cfg)
        except OSError as e:
            log.warning("config.save failed: %s", e)

    def _update_sidebar_chevron(self, *, collapsed: bool) -> None:
        # Single-character glyph keeps it lightweight.
        self._sidebar_toggle.setText("▶" if collapsed else "◀")

    def _apply_preset(self, preset: str) -> None:
        """Snap the chart/map splitter to a named preset and persist.

        ``side_by_side`` swaps the splitter orientation to horizontal
        (chart on the left, map on the right). The other presets stay on
        the vertical (top/bottom) layout."""
        from .splitter_presets import is_horizontal as _is_horizontal
        sp = self._chart_map_splitter
        wanted_orient = (Qt.Orientation.Horizontal if _is_horizontal(preset)
                          else Qt.Orientation.Vertical)
        flipped = (sp.orientation() != wanted_orient)
        if flipped:
            sp.setOrientation(wanted_orient)
        # Use the splitter's actual pixel extent along the new axis, not the
        # cached sizes() — those are stale right after an orientation flip.
        total = (sp.width() if wanted_orient == Qt.Orientation.Horizontal
                  else sp.height())
        if total <= 0:
            total = sum(sp.sizes()) or 1240
        sp.setSizes(preset_sizes(preset, total=total))
        # Leaflet sometimes blanks its tile canvas after a container-size
        # change; invalidateSize() forces a re-render.
        if flipped:
            self.viewer_map.invalidate_size()
        self._splitter_preset = preset
        self._cfg.splitter_preset = preset
        try:
            config.save(self._cfg)
        except OSError as e:
            log.warning("config.save failed: %s", e)

    def showEvent(self, event):  # noqa: N802 — Qt naming
        """Apply the persisted preset once the widget has its real size."""
        super().showEvent(event)
        if not getattr(self, "_preset_applied", False):
            self._apply_preset(self._splitter_preset)
            self._preset_applied = True
