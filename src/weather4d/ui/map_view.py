"""Leaflet inside a QWebEngineView with a QWebChannel bridge."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QObject, QUrl, Signal, Slot
from PySide6.QtWebChannel import QWebChannel
from PySide6.QtWebEngineWidgets import QWebEngineView


class _Bridge(QObject):
    bbox_changed_signal = Signal(float, float, float, float)  # n, s, e, w

    @Slot(float, float, float, float)
    def bbox_changed(self, n: float, s: float, e: float, w: float) -> None:
        self.bbox_changed_signal.emit(n, s, e, w)


class MapView(QWebEngineView):
    """Embedded Leaflet map with rectangle-draw bbox selection.

    Emits `bbox_changed(n, s, e, w)` whenever the user finishes drawing a
    new rectangle. Call `set_bbox(n, s, e, w)` to programmatically place a
    rectangle on the map (e.g. when the user edits the numeric fields).
    """

    bbox_changed = Signal(float, float, float, float)

    def __init__(self) -> None:
        super().__init__()
        self._bridge = _Bridge()
        self._bridge.bbox_changed_signal.connect(self.bbox_changed.emit)
        channel = QWebChannel(self.page())
        channel.registerObject("bridge", self._bridge)
        self.page().setWebChannel(channel)
        html_path = Path(__file__).parent / "map.html"
        self.setUrl(QUrl.fromLocalFile(str(html_path)))

    def set_bbox(self, n: float, s: float, e: float, w: float) -> None:
        self.page().runJavaScript(f"setBbox({n},{s},{e},{w});")
