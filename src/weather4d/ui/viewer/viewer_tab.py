"""The Viewer tab — composes library + choosers + instruments + dash + map."""

from __future__ import annotations

import logging
import math
import tempfile
from datetime import UTC, datetime
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QSplitter, QVBoxLayout, QWidget

from ...viewer.instruments import compute_instruments
from ...viewer.interpolation import (
    interpolate_route,
    list_grib_times,
    sample_grib,
)
from ...viewer.raster_render import (
    render_pressure_isobars,
    render_scalar_heatmap,
    render_wind_barbs,
)
from ...viewer.types import ActiveSelection
from .chooser_row import ChooserRow
from .instrument_strip import InstrumentStrip
from .library_panel import LibraryPanel
from .viewer_map import ViewerMap
from .wind_chart import WindChart

log = logging.getLogger(__name__)

_MS_TO_KT = 1.943844
_U_KEYS = ("10u", "u10", "UGRD")
_V_KEYS = ("10v", "v10", "VGRD")
_GUST_KEYS = ("10fg", "i10fg", "GUST")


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

        # Library tray (left) + main pane (right) split
        self.library_panel = LibraryPanel()
        self.library_panel.setMaximumWidth(280)
        self.library_panel.library_changed.connect(self._repopulate_choosers)

        right = QWidget()
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(0, 0, 0, 0)

        self.chooser_row = ChooserRow()
        self.chooser_row.selection_changed.connect(self._refresh_from_selection)
        right_layout.addWidget(self.chooser_row)

        self.instrument_strip = InstrumentStrip()
        right_layout.addWidget(self.instrument_strip)

        self.wind_chart = WindChart()
        self.wind_chart.hover_changed.connect(self._on_chart_hover)
        right_layout.addWidget(self.wind_chart, 2)  # ~20%

        self.viewer_map = ViewerMap()
        right_layout.addWidget(self.viewer_map, 8)  # ~80%

        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.addWidget(self.library_panel)
        splitter.addWidget(right)
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([280, 1000])

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(splitter)

        # If LibraryPanel restored folders from config on startup, choosers
        # need to be populated from that initial scan.
        self._repopulate_choosers()

    # --- internals ---

    def _repopulate_choosers(self) -> None:
        self.chooser_row.populate(
            gribs=list(self.library_panel.library.gribs),
            routes=list(self.library_panel.library.routes),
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
        self._refresh_map_overlays()
        self._refresh_wind_chart()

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

    def _on_chart_hover(self, ts_ms: int) -> None:
        """Handler for the WindChart hover signal — keeps the InstrumentStrip
        and map boat marker in sync with the cursor on the chart."""
        t = datetime.fromtimestamp(ts_ms / 1000, tz=UTC)
        self._selection.playhead_time = t
        sel = self._selection
        if sel.weather is None or sel.route is None:
            return
        # Only update instruments + boat marker when the cursor is inside the
        # passage (BSP and AWA are only meaningful at route waypoints).
        if t < sel.route.departure or t > sel.route.eta:
            self.instrument_strip.clear()
            return
        try:
            inst = compute_instruments(sel, t)
        except Exception as e:
            log.warning("compute_instruments failed in hover: %s", e)
            self.instrument_strip.clear()
            return
        self.instrument_strip.update(inst)
        self.viewer_map.set_boat(lat=inst.pos[0], lon=inst.pos[1], cog_deg=inst.cog)

    def _refresh_map_overlays(self) -> None:
        sel = self._selection
        self.viewer_map.clear_all_overlays()
        if sel.weather is None:
            return
        t = sel.playhead_time
        for layer_name, render_fn, kwargs in (
            ("pressure", render_pressure_isobars, {}),
            ("wind", render_wind_barbs, {}),
            ("precip", render_scalar_heatmap, {"var": "precip"}),
        ):
            try:
                out = self._tmpdir / f"{layer_name}_{int(t.timestamp())}.png"
                bbox = render_fn(sel.weather, t=t, out_path=out, **kwargs)
                self.viewer_map.set_overlay(
                    layer_name, out.as_uri(), bbox[0], bbox[1], bbox[2], bbox[3]
                )
            except Exception as e:
                log.warning("%s render failed: %s", layer_name, e)

    def _refresh_wind_chart(self) -> None:
        """Build the chart payload from active selection and push to the HTML chart.

        Time domain spans the full GRIB forecast horizon. For times before the
        route's departure, sample wind at the first waypoint's position; for
        times after the route's ETA, sample at the last waypoint. In-passage
        times use the interpolated route position. Boat icons only show when
        in_passage is True.

        When no route is active, samples at the GRIB bounding-box centre for
        every GRIB timestep, marking all points as not in-passage.
        """
        sel = self._selection
        if sel.weather is None:
            return

        times = list_grib_times(sel.weather)
        if not times:
            return

        points: list[dict] = []
        passage_start_ms: int | None = None
        passage_end_ms: int | None = None

        if sel.route is not None:
            passage_start_ms = int(sel.route.departure.timestamp() * 1000)
            passage_end_ms = int(sel.route.eta.timestamp() * 1000)

        for t in times:
            ts_ms = int(t.timestamp() * 1000)
            in_passage = False
            lat = lon = None
            cog = 0
            if sel.route is not None:
                if t < sel.route.departure:
                    wp0 = sel.route.waypoints[0]
                    lat, lon, cog = wp0.lat, wp0.lon, int(wp0.cog_deg)
                elif t > sel.route.eta:
                    wpN = sel.route.waypoints[-1]
                    lat, lon, cog = wpN.lat, wpN.lon, int(wpN.cog_deg)
                else:
                    in_passage = True
                    wp_i = interpolate_route(sel.route, t)
                    lat, lon, cog = wp_i.lat, wp_i.lon, int(wp_i.cog_deg)
            else:
                # No route — sample at the GRIB bbox centre
                lat = (sel.weather.bbox.north + sel.weather.bbox.south) / 2
                lon_raw = (sel.weather.bbox.east + sel.weather.bbox.west) / 2
                if sel.weather.bbox.crosses_antimeridian:
                    span = (sel.weather.bbox.east - sel.weather.bbox.west) % 360
                    lon_raw = (sel.weather.bbox.west + span / 2) % 360
                    if lon_raw > 180:
                        lon_raw -= 360
                lon = lon_raw

            try:
                vals = sample_grib(sel.weather, lat=lat, lon=lon, t=t)
                u = next((vals[k] for k in _U_KEYS if k in vals), 0.0)
                v = next((vals[k] for k in _V_KEYS if k in vals), 0.0)
                tws = math.hypot(u, v) * _MS_TO_KT
                # Met convention: TWD is the direction wind blows FROM
                twd = int(math.degrees(math.atan2(-u, -v)) % 360)
                # TWA = TWD - COG, signed in [-180, 180]
                twa = ((twd - cog + 540) % 360) - 180
            except Exception as e:
                log.warning("wind chart sample failed at %s: %s", t, e)
                tws = 0.0
                twd = 0
                twa = 0

            # SOG: in-passage uses the leg BSP from interpolate_route
            sog: float | None = None
            if in_passage and sel.route is not None:
                wp_i = interpolate_route(sel.route, t)
                sog = round(wp_i.bsp_kt, 2)

            # Pressure (hPa): from msl if present
            pres = 1013
            try:
                vals_p = sample_grib(sel.weather, lat=lat, lon=lon, t=t)
                msl = next(
                    (vals_p[k] for k in ("msl", "prmsl", "PRMSL", "MSL") if k in vals_p),
                    None,
                )
                if msl is not None:
                    pres = int(round(msl / 100))
            except Exception:
                pass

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
                "brg": cog,
                "sog": sog,
                "leg_nm": 0,  # JS recomputes from positions
                "cum_nm": 0,  # JS recomputes
                "in_passage": in_passage,
            })

        payload = {
            "model_label": sel.weather.label,
            "passage_start_ms": passage_start_ms,
            "passage_end_ms": passage_end_ms,
            "points": points,
        }
        self.wind_chart.set_data(payload)
