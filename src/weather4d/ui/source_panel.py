"""Left-side controls: source, variables, run, horizon, step interval, bbox."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QGroupBox,
    QLabel,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from ..sources.base import BBox, Variable
from ..sources.copernicus_cmems import CopernicusCmems
from ..sources.ecmwf_opendata import EcmwfOpenData
from ..sources.noaa_gfs import NoaaGfs
from ..sources.noaa_gfswave import NoaaGfsWave

_SOURCES: dict[str, type] = {
    "ECMWF Open Data": EcmwfOpenData,
    "NOAA GFS": NoaaGfs,
    "NOAA GFS-Wave": NoaaGfsWave,
    "Copernicus CMEMS (currents)": CopernicusCmems,
}


class SourcePanel(QWidget):
    bbox_edited = Signal(float, float, float, float)  # n, s, e, w (from numeric edits)

    def __init__(self) -> None:
        super().__init__()
        layout = QVBoxLayout(self)

        # Source dropdown
        self.source_combo = QComboBox()
        for label in _SOURCES:
            self.source_combo.addItem(label)
        layout.addWidget(QLabel("Source"))
        layout.addWidget(self.source_combo)

        # Variables checklist
        self.vars_group = QGroupBox("Variables")
        self.vars_layout = QVBoxLayout(self.vars_group)
        self.var_checks: dict[Variable, QCheckBox] = {}
        layout.addWidget(self.vars_group)

        # Run dropdown — placeholder until live-resolved
        self.run_combo = QComboBox()
        layout.addWidget(QLabel("Run"))
        layout.addWidget(self.run_combo)

        # Horizon and step controls
        form = QFormLayout()
        self.horizon = QSlider(Qt.Orientation.Horizontal)
        self.horizon.setRange(0, 384)
        self.horizon.setValue(48)
        self.horizon_label = QLabel("48 h")
        self.horizon.valueChanged.connect(lambda v: self.horizon_label.setText(f"{v} h"))
        form.addRow(QLabel("Forecast horizon"), self.horizon)
        form.addRow("", self.horizon_label)

        self.step_combo = QComboBox()
        form.addRow(QLabel("Step interval"), self.step_combo)
        layout.addLayout(form)

        # BBox numeric fields
        bb_box = QGroupBox("Bounding box")
        bb_form = QFormLayout(bb_box)
        self.north = self._spin(-90.0, 90.0)
        self.south = self._spin(-90.0, 90.0)
        self.east = self._spin(-180.0, 180.0)
        self.west = self._spin(-180.0, 180.0)
        bb_form.addRow("North", self.north)
        bb_form.addRow("South", self.south)
        bb_form.addRow("East", self.east)
        bb_form.addRow("West", self.west)
        for sb in (self.north, self.south, self.east, self.west):
            sb.valueChanged.connect(self._emit_bbox)
        layout.addWidget(bb_box)

        layout.addStretch()
        self.source_combo.currentTextChanged.connect(self._reload_for_source)
        self._reload_for_source(self.source_combo.currentText())

    def _spin(self, lo: float, hi: float) -> QDoubleSpinBox:
        sb = QDoubleSpinBox()
        sb.setRange(lo, hi)
        sb.setDecimals(2)
        sb.setSingleStep(0.25)
        return sb

    def _reload_for_source(self, source_label: str) -> None:
        cls = _SOURCES[source_label]
        src = cls()
        # Variables checklist
        while self.vars_layout.count():
            item = self.vars_layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()
        self.var_checks.clear()
        for var in sorted(src.supported_variables, key=lambda v: v.value):
            cb = QCheckBox(var.value)
            self.var_checks[var] = cb
            self.vars_layout.addWidget(cb)
        # Horizon clamp
        self.horizon.setMaximum(src.max_horizon_h)
        if self.horizon.value() > src.max_horizon_h:
            self.horizon.setValue(src.max_horizon_h)
        # Step intervals
        self.step_combo.clear()
        for iv in src.valid_step_intervals_h:
            self.step_combo.addItem(f"{iv} h")
        # Run dropdown — placeholder
        self.run_combo.clear()
        self.run_combo.addItem("(use latest)")

    def selected_variables(self) -> list[Variable]:
        return [v for v, cb in self.var_checks.items() if cb.isChecked()]

    def selected_step_interval_h(self) -> int:
        text = self.step_combo.currentText()
        if not text:
            raise ValueError("no step interval selected")
        return int(text.split()[0])

    def selected_horizon_h(self) -> int:
        return self.horizon.value()

    def selected_source_class(self) -> type:
        return _SOURCES[self.source_combo.currentText()]

    def selected_bbox(self) -> BBox | None:
        try:
            return BBox(
                north=self.north.value(),
                south=self.south.value(),
                east=self.east.value(),
                west=self.west.value(),
            )
        except ValueError:
            return None

    def set_bbox(self, n: float, s: float, e: float, w: float) -> None:
        for sb, val in ((self.north, n), (self.south, s), (self.east, e), (self.west, w)):
            sb.blockSignals(True)
            sb.setValue(val)
            sb.blockSignals(False)
        self._emit_bbox()

    def _emit_bbox(self) -> None:
        self.bbox_edited.emit(
            self.north.value(), self.south.value(), self.east.value(), self.west.value()
        )
