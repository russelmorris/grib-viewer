"""pyqtgraph-based time-series dashboard with draggable playhead.

Displays wind + gust as line charts with passage-start, passage-end, and
draggable playhead vertical green lines. Time axis spans full forecast
horizon; passage window is rendered as a subtle band.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import UTC, datetime

import pyqtgraph as pg
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QVBoxLayout, QWidget


def _ts(dt: datetime) -> float:
    return dt.timestamp()


def _from_ts(ts: float) -> datetime:
    return datetime.fromtimestamp(ts, tz=UTC)


class _DateAxis(pg.AxisItem):
    def tickStrings(self, values, scale, spacing):
        return [_from_ts(v).strftime("%d %b\n%H:%M") for v in values]


class TimeSeriesDash(QWidget):
    """The 20% strip with wind/gust line + draggable playhead."""

    playhead_changed = Signal(datetime)

    def __init__(self) -> None:
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        pg.setConfigOptions(antialias=True, background="#0e1421", foreground="#cfd8e3")
        self._plot = pg.PlotWidget(axisItems={"bottom": _DateAxis(orientation="bottom")})
        self._plot.showGrid(x=True, y=True, alpha=0.15)
        self._plot.setLabel("left", "Wind / Gust", units="kt", color="#cfd8e3")
        layout.addWidget(self._plot)

        self._wind_curve: pg.PlotDataItem | None = None
        self._gust_curve: pg.PlotDataItem | None = None
        self._passage_start_line: pg.InfiniteLine | None = None
        self._passage_end_line: pg.InfiniteLine | None = None
        self._playhead_line = pg.InfiniteLine(
            pos=_ts(datetime.now(UTC)),
            angle=90,
            movable=True,
            pen=pg.mkPen("#7fff7f", style=Qt.PenStyle.DashLine, width=1.2),
        )
        self._plot.addItem(self._playhead_line)
        self._playhead_line.sigPositionChanged.connect(self._on_playhead_moved)
        self.playhead_time: datetime = datetime.now(UTC)

    # --- public API ---

    def set_wind_series(
        self,
        *,
        times: Iterable[datetime],
        wind_kt: Iterable[float],
        gust_kt: Iterable[float],
    ) -> None:
        x = [_ts(t) for t in times]
        wind_vals = list(wind_kt)
        gust_vals = list(gust_kt)
        if self._wind_curve is None:
            self._wind_curve = self._plot.plot(
                x, wind_vals, pen=pg.mkPen("#4fc3f7", width=2), name="Wind"
            )
            self._gust_curve = self._plot.plot(
                x, gust_vals, pen=pg.mkPen("#1565c0", width=2), name="Gust"
            )
        else:
            self._wind_curve.setData(x, wind_vals)
            self._gust_curve.setData(x, gust_vals)

    def set_passage_window(self, start: datetime, end: datetime) -> None:
        if self._passage_start_line is not None:
            self._plot.removeItem(self._passage_start_line)
        if self._passage_end_line is not None:
            self._plot.removeItem(self._passage_end_line)
        pen = pg.mkPen("#2bc25b", style=Qt.PenStyle.DotLine, width=1.5)
        self._passage_start_line = pg.InfiniteLine(pos=_ts(start), angle=90, pen=pen)
        self._passage_end_line = pg.InfiniteLine(pos=_ts(end), angle=90, pen=pen)
        self._plot.addItem(self._passage_start_line)
        self._plot.addItem(self._passage_end_line)

    def set_playhead(self, t: datetime) -> None:
        self._playhead_line.blockSignals(True)
        self._playhead_line.setPos(_ts(t))
        self._playhead_line.blockSignals(False)
        self.playhead_time = t
        self.playhead_changed.emit(t)

    # --- handlers ---

    def _on_playhead_moved(self) -> None:
        t = _from_ts(self._playhead_line.value())
        self.playhead_time = t
        self.playhead_changed.emit(t)
