"""Leaflet map widget for the viewer tab — supports named imageOverlay layers,
a route polyline, and a boat marker rotated to COG."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QUrl
from PySide6.QtWebEngineWidgets import QWebEngineView


class ViewerMap(QWebEngineView):
    """Embedded Leaflet for the Viewer tab. Exposes Python methods that
    push commands to JS via runJavaScript."""

    def __init__(self) -> None:
        super().__init__()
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
