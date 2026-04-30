"""Three dropdowns above the charts: Weather / Waves+Currents / Route + Long-range Windy."""

from __future__ import annotations

import os

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QLabel, QWidget

from ...viewer.types import GribFile, RouteFile

_WINDY_FETCH = "__fetch_now__"
_WINDY_NONE = "__none__"


class ChooserRow(QWidget):
    """Four combo boxes for the active selection. Holds GribFile/RouteFile
    objects in the userData of each item; the index 0 entry of each combo
    is always 'None' (the user can intentionally clear)."""

    selection_changed = Signal()
    request_windy_fetch = Signal()  # emitted when user picks "Fetch now"

    def __init__(self) -> None:
        super().__init__()
        layout = QHBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)

        layout.addWidget(QLabel("Weather:"))
        self.weather_combo = QComboBox()
        layout.addWidget(self.weather_combo, 1)

        layout.addWidget(QLabel("Waves/Currents:"))
        self.waves_combo = QComboBox()
        layout.addWidget(self.waves_combo, 1)

        layout.addWidget(QLabel("Route:"))
        self.route_combo = QComboBox()
        layout.addWidget(self.route_combo, 1)

        self.windy_label = QLabel("Long-range:")
        self.windy_label.setVisible(False)
        layout.addWidget(self.windy_label)
        self.windy_combo = QComboBox()
        self.windy_combo.setVisible(False)
        layout.addWidget(self.windy_combo, 1)

        for combo in (self.weather_combo, self.waves_combo, self.route_combo):
            combo.currentIndexChanged.connect(lambda _: self.selection_changed.emit())
        self.windy_combo.currentIndexChanged.connect(self._on_windy_change)

    def populate(
        self,
        *,
        gribs: list[GribFile],
        routes: list[RouteFile],
        windy_files: list[GribFile] | None = None,
    ) -> None:
        def _mtime(item):
            try:
                return item.path.stat().st_mtime
            except OSError:
                return 0.0
        gribs = sorted(gribs, key=_mtime, reverse=True)
        routes = sorted(routes, key=_mtime, reverse=True)
        windy_files = sorted(windy_files or [], key=_mtime, reverse=True)

        weather = [g for g in gribs if g.kind == "weather"]
        waves_currents = [g for g in gribs if g.kind in ("waves", "currents", "mixed")]
        self._reload(self.weather_combo, weather)
        self._reload(self.waves_combo, waves_currents)
        self._reload(self.route_combo, routes)

        windy_enabled = os.environ.get("WEATHER4D_WINDY_BETA") == "1"
        self.windy_label.setVisible(windy_enabled)
        self.windy_combo.setVisible(windy_enabled)

        self.windy_combo.blockSignals(True)
        self.windy_combo.clear()
        self.windy_combo.addItem("(none)", userData=_WINDY_NONE)
        for w in windy_files:
            self.windy_combo.addItem(w.label, userData=w)
        self.windy_combo.addItem("⟳ Fetch now (Windy ECMWF)", userData=_WINDY_FETCH)
        self.windy_combo.blockSignals(False)

    def selected(self) -> tuple[GribFile | None, GribFile | None, RouteFile | None]:
        return (
            self.weather_combo.currentData(),
            self.waves_combo.currentData(),
            self.route_combo.currentData(),
        )

    def selected_windy(self) -> GribFile | None:
        d = self.windy_combo.currentData()
        return d if isinstance(d, GribFile) else None

    def _on_windy_change(self) -> None:
        d = self.windy_combo.currentData()
        if d == _WINDY_FETCH:
            self.request_windy_fetch.emit()
            # Snap back to (none) until the fetch completes; the parent will
            # re-populate with the new cached entry.
            self.windy_combo.blockSignals(True)
            self.windy_combo.setCurrentIndex(0)
            self.windy_combo.blockSignals(False)
        else:
            self.selection_changed.emit()

    def _reload(self, combo: QComboBox, items: list) -> None:
        combo.blockSignals(True)
        combo.clear()
        combo.addItem("(none)", userData=None)
        for it in items:
            combo.addItem(it.label, userData=it)
        combo.blockSignals(False)
