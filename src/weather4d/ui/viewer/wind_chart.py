"""HTML/SVG wind chart embedded via QWebEngineView with QWebChannel data feed."""

from __future__ import annotations

import json
from pathlib import Path

from PySide6.QtCore import QObject, QUrl, Signal, Slot
from PySide6.QtWebChannel import QWebChannel
from PySide6.QtWebEngineWidgets import QWebEngineView


class _Bridge(QObject):
    """JS↔Python bridge.

    - Python -> JS: emit `dataReady` with a JSON payload; JS connects to it.
    - JS -> Python: JS calls `bridge.notifyHover(ts_ms)`; we re-emit as `hover`
      to the WindChart widget which exposes it as `hover_changed`.
    """

    dataReady = Signal(str)  # JSON-serialised payload
    hover = Signal("long long")  # ts_ms (UTC milliseconds since epoch)

    @Slot("long long")
    def notifyHover(self, ts_ms: int) -> None:
        self.hover.emit(ts_ms)


class WindChart(QWebEngineView):
    """Embedded HTML/SVG wind chart. Call set_data(payload) to feed it.

    Emits `hover_changed(ts_ms)` whenever the user moves the cursor over
    the chart. Listeners can use this to drive other widgets (e.g. an
    instrument strip) in sync with the chart's readout.
    """

    hover_changed = Signal("long long")  # ts_ms (UTC ms since epoch)

    def __init__(self) -> None:
        super().__init__()
        self._bridge = _Bridge()
        self._bridge.hover.connect(self.hover_changed.emit)
        channel = QWebChannel(self.page())
        channel.registerObject("bridge", self._bridge)
        self.page().setWebChannel(channel)
        html_path = Path(__file__).parent / "wind_chart.html"
        self.setUrl(QUrl.fromLocalFile(str(html_path)))
        self._pending_payload: dict | None = None
        # If set_data is called before the page finishes loading, we hold
        # the payload and emit on loadFinished.
        self.loadFinished.connect(self._on_load_finished)

    def set_data(self, payload: dict) -> None:
        """Push a new dataset to the chart. Payload shape:
        {
            "model_label": "GFS 27 Apr 01:20Z",
            "passage_start_ms": int (ms since epoch UTC),
            "passage_end_ms": int,
            "points": [
                {
                    "lat": float, "lon": float,
                    "t": "ISO8601 string",
                    "ts_ms": int,
                    "tws": float,  // kt
                    "twd": int,    // deg
                    "twa": int,    // signed deg
                    "twa_abs": int,
                    "twa_side": "P" | "S",
                    "pres": int,   // hPa
                    "brg": int,    // COG deg
                    "sog": float | None,
                    "leg_nm": float,
                    "cum_nm": float,
                    "in_passage": bool
                }, ...
            ]
        }
        """
        self._pending_payload = payload
        # If page already loaded, emit now; otherwise wait for loadFinished.
        if not self.page().url().isEmpty():
            self._emit()

    def _on_load_finished(self, ok: bool) -> None:
        if ok and self._pending_payload is not None:
            self._emit()

    def _emit(self) -> None:
        if self._pending_payload is None:
            return
        self._bridge.dataReady.emit(json.dumps(self._pending_payload))
        self._pending_payload = None
