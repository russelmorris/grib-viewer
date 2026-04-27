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
from .time_series_dash import TimeSeriesDash
from .viewer_map import ViewerMap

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

        self.time_series_dash = TimeSeriesDash()
        self.time_series_dash.playhead_changed.connect(self._on_playhead_moved)
        right_layout.addWidget(self.time_series_dash, 2)  # ~20%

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
            self.time_series_dash.set_passage_window(route.departure, route.eta)
            self.time_series_dash.set_playhead(mid)
            latlngs = [(wp.lat, wp.lon) for wp in route.waypoints]
            self.viewer_map.set_route(latlngs)

        self._refresh_instruments()
        self._refresh_map_overlays()
        self._refresh_time_series()

    def _on_playhead_moved(self, t: datetime) -> None:
        self._selection.playhead_time = t
        self._refresh_instruments()
        self._refresh_map_overlays()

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

    def _refresh_time_series(self) -> None:
        """Sample the active weather GRIB at the route position+time for each
        ACTUAL grib timestep. Uses list_grib_times so the X-axis matches
        cfgrib's actual times, not GribFile.run + step_h offsets (which may
        differ when GribFile.run was parsed from a PredictWind filename)."""
        sel = self._selection
        if sel.route is None or sel.weather is None:
            return
        times = list_grib_times(sel.weather)
        if not times:
            return
        wind_kt: list[float] = []
        gust_kt: list[float] = []
        for t in times:
            try:
                wp = interpolate_route(sel.route, t)
                vals = sample_grib(sel.weather, lat=wp.lat, lon=wp.lon, t=t)
                u = next((vals[k] for k in _U_KEYS if k in vals), 0.0)
                v = next((vals[k] for k in _V_KEYS if k in vals), 0.0)
                gust = next((vals[k] for k in _GUST_KEYS if k in vals), 0.0)
                wind_kt.append(math.hypot(u, v) * _MS_TO_KT)
                gust_kt.append(gust * _MS_TO_KT)
            except Exception as e:
                log.warning("time-series sample failed at %s: %s", t, e)
                wind_kt.append(0.0)
                gust_kt.append(0.0)
        self.time_series_dash.set_wind_series(times=times, wind_kt=wind_kt, gust_kt=gust_kt)
