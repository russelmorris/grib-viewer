"""Main window: left controls / right map."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QMainWindow, QSplitter


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("weather4d — GRIB Downloader")

        from .map_view import MapView
        from .source_panel import SourcePanel

        self.source_panel = SourcePanel()
        self.map_view = MapView()
        self.source_panel.bbox_edited.connect(self.map_view.set_bbox)
        self.map_view.bbox_changed.connect(self.source_panel.set_bbox)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.addWidget(self.source_panel)
        splitter.addWidget(self.map_view)
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([350, 930])
        self.setCentralWidget(splitter)
