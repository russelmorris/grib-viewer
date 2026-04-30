"""The Viewer tab — composes library + choosers + instruments + dash + map."""

from __future__ import annotations

import logging
import math
import tempfile
from datetime import UTC, datetime
from pathlib import Path

from PySide6.QtCore import Qt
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
_SWH_KEYS = ("swh", "shww", "shts", "VHM0", "HTSGW")
_MWD_KEYS = ("mwd", "mdww", "VMDR", "WVDIR")
_MWP_KEYS = ("mwp", "mpww", "pp1d", "VTPK", "PERPW")


def _build_chart_payload(weather: GribFile, route: RouteFile | None) -> dict:
    """Build the wind-chart payload using batch_sample_grib (one GRIB open).

    Pure function — no UI side-effects, no I/O beyond reading the GRIB file.
    Runs synchronously on the main thread because eccodes (cfgrib's backing
    library) is not thread-safe on Windows; running it on a QThread caused
    process-level segfaults. The 20× batch_sample_grib speedup keeps total
    refresh time at ~5s for a 14-day GFS, which is tolerable for a one-shot
    chooser change.
    """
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


def _build_map_overlays(weather: GribFile, tmpdir: Path) -> list[tuple]:
    """Render the three map raster layers and return their descriptors.

    Returns a list of (layer_name, file_uri, south, west, north, east).
    Runs on the main thread (matplotlib + cfgrib both not thread-safe).
    """
    times = list_grib_times(weather)
    if not times:
        return []
    t = times[len(times) // 2]

    results: list[tuple] = []
    for layer_name, render_fn, kwargs in (
        ("pressure", render_pressure_isobars, {}),
        ("wind", render_wind_barbs, {}),
        ("precip", render_scalar_heatmap, {"var": "precip"}),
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
        for b in (self._btn_map_full, self._btn_5050, self._btn_chart):
            preset_layout.addWidget(b)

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

        # Keyboard shortcuts: Ctrl+1 / Ctrl+2 / Ctrl+3
        for seq, key in (("Ctrl+1", "map_full"), ("Ctrl+2", "50_50"), ("Ctrl+3", "chart_full")):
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
        )

    def _refresh_from_selection(self) -> None:
        weather, waves, route = self.chooser_row.selected()
        self._selection.weather = weather
        self._selection.waves_currents = waves
        self._selection.route = route
        if route is not None:
            mid = route.departure + (route.eta - route.departure) / 2
            self._selection.playhead_time = mid
            latlngs = [(wp.lat, wp.lon) for wp in route.waypoints]
            self.viewer_map.set_route(latlngs)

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
            # Map raster overlays disabled while diagnosing the eccodes crash.
            # Chart is the primary surface; route polyline + boat marker still
            # render via Leaflet directly. Re-enable once the crash root cause
            # is found.
            log.info("refresh: skipping map overlays (debug)")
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
        """Fetch Windy ECMWF point-forecasts for the currently selected route.
        Runs synchronously with a wait cursor (typical 50-waypoint route ~13s)."""
        import os
        from datetime import UTC
        from datetime import datetime as _dt

        from ...sources.windy_point import fetch_route_forecast, write_route_forecast_nc
        from ...sources.windy_session import WindySession

        sel = self._selection
        if sel.route is None:
            log.warning("Windy fetch requested with no route selected")
            return

        user = os.environ.get("WINDY_USER")
        pwd = os.environ.get("WINDY_PASS")
        if not user or not pwd:
            log.error("WINDY_USER / WINDY_PASS env vars not set; cannot fetch")
            return

        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            run = _dt.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
            waypoints = [(wp.lat, wp.lon) for wp in sel.route.waypoints]
            with WindySession(username=user, password=pwd, headless=True) as sess:
                sess.ensure_logged_in()
                results = fetch_route_forecast(
                    session=sess, waypoints=waypoints, run=run,
                )

            cache_dir = sel.route.path.parent / "_windy_cache"
            run_tag = run.strftime("%Y%m%dT%H%MZ")
            stem = sel.route.path.stem
            out_path = cache_dir / f"{stem}_{run_tag}_ecmwf.nc"
            write_route_forecast_nc(
                out_path, waypoint_forecasts=results, run=run,
                model_label="ecmwf-ens",
            )
            log.info("Windy fetch wrote %s", out_path)

            # Re-register through the Library so the new file appears in the
            # long-range dropdown.
            self.library_panel.library.add_file(out_path)
        finally:
            QApplication.restoreOverrideCursor()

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
        if not p.get("in_passage"):
            self.instrument_strip.clear()
            return
        # Re-derive AWS/AWA from the cached TWS/TWD/SOG/COG (same formula
        # as compute_instruments, but in-process — no GRIB open).
        inst = self._instruments_from_cached_point(p)
        self.instrument_strip.update(inst)
        self.viewer_map.set_boat(lat=inst.pos[0], lon=inst.pos[1], cog_deg=inst.cog)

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
        """Snap the chart/map splitter to a named preset and persist."""
        sp = self._chart_map_splitter
        total = sum(sp.sizes()) or sp.height() or 1240
        sp.setSizes(preset_sizes(preset, total=total))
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
