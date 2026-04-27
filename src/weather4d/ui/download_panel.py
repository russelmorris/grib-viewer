"""Download panel: folder picker, button, progress + log."""

from __future__ import annotations

import asyncio
from pathlib import Path

from PySide6.QtCore import QThread, Signal
from PySide6.QtWidgets import (
    QFileDialog,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QProgressBar,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
)

from .. import config
from ..downloader import DownloadOrchestrator
from ..sources.base import BBox, FileSpec, RunTime, Variable


class _DownloadWorker(QThread):
    progress = Signal(str)
    finished_with = Signal(str)  # "ok" | "failed: <reason>" | "pending: <count>"

    def __init__(
        self,
        *,
        source_name: str,
        run: RunTime,
        bbox: BBox,
        variables: list[Variable],
        steps_h: list[int],
        specs: list[FileSpec],
        concurrency: int,
    ) -> None:
        super().__init__()
        self.source_name = source_name
        self.run = run
        self.bbox = bbox
        self.variables = variables
        self.steps_h = steps_h
        self.specs = specs
        self.concurrency = concurrency

    def run(self) -> None:  # noqa: D401 - QThread.run override
        loop = asyncio.new_event_loop()
        try:
            def _cb(spec: FileSpec, written: int, total: int | None) -> None:
                self.progress.emit(
                    f"{spec.target.name}: {written:,} / {total or '?'} bytes"
                )

            orch = DownloadOrchestrator(concurrency=self.concurrency, progress_cb=_cb)
            results = loop.run_until_complete(
                orch.run(
                    source_name=self.source_name,
                    run=self.run,
                    bbox=self.bbox,
                    variables=self.variables,
                    steps_h=self.steps_h,
                    specs=self.specs,
                )
            )
        except Exception as e:
            self.finished_with.emit(f"failed: {e!r}")
            return
        finally:
            loop.close()

        n_total = len(results)
        n_ok = sum(1 for r in results if r.status == "ok")
        n_pending = sum(1 for r in results if r.status == "pending")
        n_failed = sum(1 for r in results if r.status == "failed")
        if n_ok == n_total:
            self.finished_with.emit("ok")
        elif n_failed:
            self.finished_with.emit(f"failed: {n_failed} of {n_total} files")
        else:
            self.finished_with.emit(f"pending: {n_pending} of {n_total} not yet posted")


class DownloadPanel(QGroupBox):
    request_specs = Signal()  # emitted to ask MainWindow to compute FileSpecs

    def __init__(self) -> None:
        super().__init__("Download")
        layout = QVBoxLayout(self)
        cfg = config.load()

        row = QHBoxLayout()
        self.folder_edit = QLineEdit(str(cfg.download_dir))
        browse = QPushButton("Browse…")
        browse.clicked.connect(self._pick_folder)
        row.addWidget(QLabel("Folder"))
        row.addWidget(self.folder_edit, 1)
        row.addWidget(browse)
        layout.addLayout(row)

        self.start_btn = QPushButton("Download")
        self.start_btn.clicked.connect(self.request_specs.emit)
        layout.addWidget(self.start_btn)

        self.progress = QProgressBar()
        self.progress.setRange(0, 0)
        self.progress.setVisible(False)
        layout.addWidget(self.progress)

        self.log = QTextEdit()
        self.log.setReadOnly(True)
        self.log.setMinimumHeight(150)
        layout.addWidget(self.log)

        self._worker: _DownloadWorker | None = None

    def folder(self) -> Path:
        return Path(self.folder_edit.text())

    def _pick_folder(self) -> None:
        chosen = QFileDialog.getExistingDirectory(
            self, "Download folder", self.folder_edit.text()
        )
        if chosen:
            self.folder_edit.setText(chosen)
            cfg = config.load()
            cfg.download_dir = Path(chosen)
            config.save(cfg)

    def start(
        self,
        *,
        source_name: str,
        run: RunTime,
        bbox: BBox,
        variables: list[Variable],
        steps_h: list[int],
        specs: list[FileSpec],
        concurrency: int,
    ) -> None:
        self.start_btn.setEnabled(False)
        self.progress.setVisible(True)
        self.log.append(f"Starting {source_name} run={run.iso()} files={len(specs)}")
        self._worker = _DownloadWorker(
            source_name=source_name,
            run=run,
            bbox=bbox,
            variables=variables,
            steps_h=steps_h,
            specs=specs,
            concurrency=concurrency,
        )
        self._worker.progress.connect(self.log.append)
        self._worker.finished_with.connect(self._on_done)
        self._worker.start()

    def _on_done(self, status: str) -> None:
        self.log.append(f"=== {status}")
        self.progress.setVisible(False)
        self.start_btn.setEnabled(True)
