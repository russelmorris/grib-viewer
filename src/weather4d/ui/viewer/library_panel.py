"""Library tray: shows loaded GRIBs + routes with folder add/scan + persistence."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QFileDialog,
    QHBoxLayout,
    QListWidget,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ... import config
from ...viewer.library import Library


class LibraryPanel(QWidget):
    """Left tray showing loaded GRIBs + routes with folder add/scan."""

    library_changed = Signal()

    def __init__(self) -> None:
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)

        self.library = Library()
        self.library.on_change(self.library_changed.emit)

        # Add-folder row
        row = QHBoxLayout()
        add_btn = QPushButton("Add folder…")
        add_btn.clicked.connect(self._pick_folder)
        row.addWidget(add_btn)
        layout.addLayout(row)

        self.grib_list = QListWidget()
        self.route_list = QListWidget()
        layout.addWidget(self.grib_list, 2)
        layout.addWidget(self.route_list, 1)

        self.library_changed.connect(self._refresh_lists)

        # Restore previously-watched folders from config
        cfg = config.load()
        for folder in cfg.library_folders:
            if folder.exists():
                self.add_folder(folder)

    def add_folder(self, folder: Path) -> None:
        self.library.scan_folder(folder)
        cfg = config.load()
        if folder not in cfg.library_folders:
            cfg.library_folders = [*cfg.library_folders, folder]
            config.save(cfg)
        self._refresh_lists()

    def _pick_folder(self) -> None:
        chosen = QFileDialog.getExistingDirectory(self, "Add library folder")
        if chosen:
            self.add_folder(Path(chosen))

    def _refresh_lists(self) -> None:
        self.grib_list.clear()
        self.route_list.clear()
        # Sort by path mtime descending (most recent first).  Files that no
        # longer exist on disk fall to the end (mtime = 0).
        def _mtime(p):
            try:
                return p.path.stat().st_mtime
            except OSError:
                return 0.0
        for g in sorted(self.library.gribs, key=_mtime, reverse=True):
            self.grib_list.addItem(f"{g.label}  ({g.kind})")
        for r in sorted(self.library.routes, key=_mtime, reverse=True):
            self.route_list.addItem(r.label)
