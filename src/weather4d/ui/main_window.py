"""Main window — hosts the Viewer as its central widget.

The previous "Downloader" tab (SourcePanel + MapView + DownloadPanel) was
collapsed into the Viewer's `⬇ Download for passage` button, which drives
all the same sources via `passage_download`. The orphaned widgets
(download_panel.py, source_panel.py, map_view.py) and their tests stay in
the tree as historical reference; deletion can be a follow-up cleanup.
"""

from __future__ import annotations

from PySide6.QtWidgets import QMainWindow


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("weather4d")

        from .. import config
        from .viewer.viewer_tab import ViewerTab

        self._cfg = config.load()
        self.viewer_tab = ViewerTab()
        self.setCentralWidget(self.viewer_tab)

        self._build_menu()

    def _build_menu(self) -> None:
        from .credentials_dialog import CredentialsDialog

        menubar = self.menuBar()
        settings = menubar.addMenu("Settings")
        creds = settings.addAction("CMEMS Credentials…")
        creds.triggered.connect(lambda: CredentialsDialog().exec())
