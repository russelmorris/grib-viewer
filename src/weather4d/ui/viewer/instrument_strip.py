"""One-row read-only display of the current instrument readout."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QHBoxLayout, QLabel, QWidget

from ...viewer.instruments import Instruments

_LABELS = (
    "TWS", "TWD", "AWS", "AWA", "BSP",
    "Hs", "Precip", "CAPE", "Pos", "COG",
)
_UNITS = {
    "TWS": "kt", "TWD": "°", "AWS": "kt", "AWA": "°", "BSP": "kt",
    "Hs": "m", "Precip": "mm/h", "CAPE": "J/kg", "Pos": "", "COG": "°",
}


class InstrumentStrip(QWidget):
    """One-row, monospace readout strip across the top of the viewer."""

    def __init__(self) -> None:
        super().__init__()
        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 4, 8, 4)
        layout.setSpacing(16)
        font = QFont("Consolas")
        font.setStyleHint(QFont.StyleHint.Monospace)
        font.setPointSize(10)
        self._labels: dict[str, QLabel] = {}
        for key in _LABELS:
            box = QLabel()
            box.setFont(font)
            box.setAlignment(Qt.AlignmentFlag.AlignCenter)
            box.setText(self._format(key, None))
            layout.addWidget(box)
            self._labels[key] = box
        layout.addStretch()

    def update(self, inst: Instruments) -> None:  # noqa: A003 - QWidget.update shadowed deliberately
        self._labels["TWS"].setText(self._format("TWS", inst.tws))
        self._labels["TWD"].setText(self._format("TWD", inst.twd))
        self._labels["AWS"].setText(self._format("AWS", inst.aws))
        self._labels["AWA"].setText(f"AWA {inst.awa:.0f}°{inst.tack}")
        self._labels["BSP"].setText(self._format("BSP", inst.bsp))
        self._labels["Hs"].setText(self._format("Hs", inst.hs))
        self._labels["Precip"].setText(self._format("Precip", inst.precip))
        self._labels["CAPE"].setText(self._format("CAPE", inst.cape))
        self._labels["Pos"].setText(f"Pos {inst.pos[0]:.2f},{inst.pos[1]:.2f}")
        self._labels["COG"].setText(self._format("COG", inst.cog))

    def clear(self) -> None:
        for key, label in self._labels.items():
            label.setText(self._format(key, None))

    def _format(self, key: str, value: float | None) -> str:
        unit = _UNITS[key]
        if value is None:
            return f"{key} —" + (f" {unit}" if unit else "")
        if key in ("TWD", "COG"):
            return f"{key} {value:.0f}°"
        return f"{key} {value:.1f} {unit}".rstrip()

    def dump_text(self) -> str:
        return " | ".join(label.text() for label in self._labels.values())
