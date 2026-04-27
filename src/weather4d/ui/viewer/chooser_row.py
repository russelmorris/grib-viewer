"""Three dropdowns above the charts: Weather / Waves+Currents / Route."""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QLabel, QWidget

from ...viewer.types import GribFile, RouteFile


class ChooserRow(QWidget):
    """Three combo boxes for the active selection. Holds GribFile/RouteFile
    objects in the userData of each item; the index 0 entry is always
    'None' (the user can intentionally clear)."""

    selection_changed = Signal()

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

        for combo in (self.weather_combo, self.waves_combo, self.route_combo):
            combo.currentIndexChanged.connect(lambda _: self.selection_changed.emit())

    def populate(
        self,
        *,
        gribs: list[GribFile],
        routes: list[RouteFile],
    ) -> None:
        weather = [g for g in gribs if g.kind == "weather"]
        waves_currents = [g for g in gribs if g.kind in ("waves", "currents", "mixed")]
        self._reload(self.weather_combo, weather)
        self._reload(self.waves_combo, waves_currents)
        self._reload(self.route_combo, routes)

    def selected(self) -> tuple[GribFile | None, GribFile | None, RouteFile | None]:
        return (
            self.weather_combo.currentData(),
            self.waves_combo.currentData(),
            self.route_combo.currentData(),
        )

    def _reload(self, combo: QComboBox, items: list) -> None:
        combo.blockSignals(True)
        combo.clear()
        combo.addItem("(none)", userData=None)
        for it in items:
            combo.addItem(it.label, userData=it)
        combo.blockSignals(False)
