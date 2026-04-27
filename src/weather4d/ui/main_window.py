"""Main window: left controls / right map (placeholders for now)."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFrame,
    QLabel,
    QMainWindow,
    QSplitter,
    QVBoxLayout,
    QWidget,
)


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("weather4d — GRIB Downloader")

        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.addWidget(self._build_controls_placeholder())
        splitter.addWidget(self._build_map_placeholder())
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([350, 930])
        self.setCentralWidget(splitter)

    def _build_controls_placeholder(self) -> QWidget:
        w = QWidget()
        layout = QVBoxLayout(w)
        layout.addWidget(QLabel("Controls (T15/16/17 will fill this)"))
        layout.addStretch()
        w.setMinimumWidth(300)
        return w

    def _build_map_placeholder(self) -> QWidget:
        w = QFrame()
        w.setFrameShape(QFrame.Shape.StyledPanel)
        layout = QVBoxLayout(w)
        layout.addWidget(QLabel("Map (T14 will replace this)"))
        layout.addStretch()
        return w
