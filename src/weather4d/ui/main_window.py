"""Main window: left controls / right map."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QMainWindow, QSplitter, QVBoxLayout, QWidget


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("weather4d")

        from PySide6.QtWidgets import QTabWidget

        from .. import config
        from .download_panel import DownloadPanel
        from .map_view import MapView
        from .source_panel import SourcePanel
        from .viewer.viewer_tab import ViewerTab

        self._cfg = config.load()

        # --- Downloader tab (Phase 1) ---
        self.source_panel = SourcePanel()
        self.map_view = MapView()
        self.download_panel = DownloadPanel()
        self.source_panel.bbox_edited.connect(self.map_view.set_bbox)
        self.map_view.bbox_changed.connect(self.source_panel.set_bbox)
        self.download_panel.request_specs.connect(self._begin_download)

        controls = QWidget()
        controls_layout = QVBoxLayout(controls)
        controls_layout.addWidget(self.source_panel, 1)
        controls_layout.addWidget(self.download_panel, 1)

        downloader_tab = QWidget()
        downloader_layout = QVBoxLayout(downloader_tab)
        downloader_layout.setContentsMargins(0, 0, 0, 0)
        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.addWidget(controls)
        splitter.addWidget(self.map_view)
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([400, 880])
        downloader_layout.addWidget(splitter)

        # --- Viewer tab (Phase 2) ---
        self.viewer_tab = ViewerTab()

        # --- Tab container as central widget ---
        tabs = QTabWidget()
        tabs.addTab(downloader_tab, "Downloader")
        tabs.addTab(self.viewer_tab, "Viewer")
        self.setCentralWidget(tabs)

        self._build_menu()

    def _build_menu(self) -> None:
        from .credentials_dialog import CredentialsDialog

        menubar = self.menuBar()
        settings = menubar.addMenu("Settings")
        creds = settings.addAction("CMEMS Credentials…")
        creds.triggered.connect(lambda: CredentialsDialog().exec())

    def _begin_download(self) -> None:
        bbox = self.source_panel.selected_bbox()
        variables = self.source_panel.selected_variables()
        if bbox is None or not variables:
            self.download_panel.log.append("Need bbox + at least one variable")
            return
        try:
            interval = self.source_panel.selected_step_interval_h()
        except ValueError as e:
            self.download_panel.log.append(f"Error: {e}")
            return
        SrcCls = self.source_panel.selected_source_class()
        src = SrcCls()
        try:
            run = src.latest_run()
        except Exception as e:
            self.download_panel.log.append(f"Could not resolve latest run: {e}")
            return
        horizon = self.source_panel.selected_horizon_h()
        steps_h = list(range(0, horizon + 1, interval))
        out_dir = self.download_panel.folder()
        try:
            specs = src.list_files(
                bbox=bbox, run=run, steps_h=steps_h,
                variables=variables, out_dir=out_dir,
            )
        except ValueError as e:
            self.download_panel.log.append(f"Error: {e}")
            return
        self.download_panel.start(
            source_name=src.name,
            run=run,
            bbox=bbox,
            variables=variables,
            steps_h=steps_h,
            specs=specs,
            concurrency=self._cfg.concurrency,
        )
