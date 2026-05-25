"""Leaflet map widget for the viewer tab — supports named imageOverlay layers,
a route polyline, and a boat marker rotated to COG."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QUrl
from PySide6.QtWebEngineCore import QWebEngineSettings
from PySide6.QtWebEngineWidgets import QWebEngineView


class ViewerMap(QWebEngineView):
    """Embedded Leaflet for the Viewer tab. Exposes Python methods that
    push commands to JS via runJavaScript."""

    def __init__(self) -> None:
        super().__init__()
        # Allow the locally-loaded HTML page to load PNG overlays from
        # other local files (rendered into the project's tmp dir). Without
        # this, Leaflet silently fails to fetch the image and the overlay
        # never paints.
        settings = self.settings()
        settings.setAttribute(
            QWebEngineSettings.WebAttribute.LocalContentCanAccessFileUrls, True)
        settings.setAttribute(
            QWebEngineSettings.WebAttribute.LocalContentCanAccessRemoteUrls, True)
        html_path = Path(__file__).parent / "viewer_map.html"
        self.setUrl(QUrl.fromLocalFile(str(html_path)))

    def set_overlay(
        self, name: str, url: str, south: float, west: float, north: float, east: float
    ) -> None:
        self.page().runJavaScript(
            f'setOverlay("{name}", "{url}", {south}, {west}, {north}, {east});'
        )

    def clear_overlay(self, name: str) -> None:
        self.page().runJavaScript(f'clearOverlay("{name}");')

    def clear_all_overlays(self) -> None:
        self.page().runJavaScript("clearAllOverlays();")

    def set_route(self, latlngs: list[tuple[float, float]]) -> None:
        coords = "[" + ",".join(f"[{la},{lo}]" for la, lo in latlngs) + "]"
        self.page().runJavaScript(f"setRoute({coords});")

    def set_boat(self, lat: float, lon: float, cog_deg: float) -> None:
        self.page().runJavaScript(f"setBoat({lat}, {lon}, {cog_deg});")

    def set_passage_markers(
        self, markers: list[tuple[float, float, float]]
    ) -> None:
        """Plot static breadcrumb boat icons at every (lat, lon, cog) tuple.
        The markers are non-interactive so they don't intercept map clicks."""
        coords = "[" + ",".join(
            f"[{la},{lo},{cog}]" for la, lo, cog in markers
        ) + "]"
        self.page().runJavaScript(f"setPassageMarkers({coords});")

    def invalidate_size(self) -> None:
        """Tell Leaflet to recompute its container dimensions. Call after the
        widget's parent splitter changes orientation or resizes drastically;
        without this Leaflet often shows a blank tile area."""
        self.page().runJavaScript(
            "if (window.map && map.invalidateSize) map.invalidateSize(true);"
        )
