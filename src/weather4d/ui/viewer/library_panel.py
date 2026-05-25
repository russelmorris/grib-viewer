"""Library tray: shows loaded GRIBs + routes with folder add/scan + persistence."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFileDialog,
    QHBoxLayout,
    QListWidget,
    QListWidgetItem,
    QMenu,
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

        # Add-folder button
        row = QHBoxLayout()
        add_btn = QPushButton("Add folder…")
        add_btn.clicked.connect(self._pick_folder)
        row.addWidget(add_btn)
        layout.addLayout(row)

        # Watched folders list (compact; right-click or Delete to remove).
        self.folders_list = QListWidget()
        self.folders_list.setMaximumHeight(110)
        self.folders_list.setSelectionMode(
            QAbstractItemView.SelectionMode.ExtendedSelection
        )
        self.folders_list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.folders_list.customContextMenuRequested.connect(self._folder_menu)
        # Delete shortcut
        del_action = QAction(self.folders_list)
        del_action.setShortcut(QKeySequence.StandardKey.Delete)
        del_action.triggered.connect(self._remove_selected_folders)
        self.folders_list.addAction(del_action)
        layout.addWidget(self.folders_list)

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
        self._refresh_folders_list()

    # --- public API ---

    def add_folder(self, folder: Path) -> None:
        self.library.scan_folder(folder)
        # Pick up any previously-completed passage downloads (bundle.json
        # manifests) sitting in `<folder>/_downloads/`. The walk in scan_folder
        # deliberately skips _downloads to avoid registering 300 raw files;
        # the bundle scanner registers them as one logical unit instead.
        downloads = folder / "_downloads"
        if downloads.exists():
            self.library.scan_for_bundles(downloads)
        cfg = config.load()
        if folder not in cfg.library_folders:
            cfg.library_folders = [*cfg.library_folders, folder]
            config.save(cfg)
        self._refresh_folders_list()
        self._refresh_lists()

    def remove_folder(self, folder: Path) -> None:
        n = self.library.remove_folder(folder)
        cfg = config.load()
        cfg.library_folders = [p for p in cfg.library_folders if p != folder]
        config.save(cfg)
        self._refresh_folders_list()
        # remove_folder fires _notify only when n > 0; explicit refresh covers
        # the empty-folder case (folder watched but contained no recognised files).
        if n == 0:
            self._refresh_lists()

    # --- internals ---

    def _pick_folder(self) -> None:
        chosen = QFileDialog.getExistingDirectory(self, "Add library folder")
        if chosen:
            self.add_folder(Path(chosen))

    def _folder_menu(self, point) -> None:
        item = self.folders_list.itemAt(point)
        if item is None:
            return
        menu = QMenu(self.folders_list)
        act = QAction("Remove from library", self.folders_list)
        act.triggered.connect(self._remove_selected_folders)
        menu.addAction(act)
        menu.exec(self.folders_list.mapToGlobal(point))

    def _remove_selected_folders(self) -> None:
        items = self.folders_list.selectedItems()
        if not items:
            return
        for it in items:
            folder = Path(it.data(Qt.ItemDataRole.UserRole))
            self.remove_folder(folder)

    def _refresh_folders_list(self) -> None:
        self.folders_list.clear()
        cfg = config.load()
        for folder in cfg.library_folders:
            label = folder.name or str(folder)
            item = QListWidgetItem(label)
            item.setToolTip(str(folder))
            item.setData(Qt.ItemDataRole.UserRole, str(folder))
            self.folders_list.addItem(item)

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
