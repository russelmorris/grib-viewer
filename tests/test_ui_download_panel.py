"""Test the non-Qt logic of DownloadPanel: folder editing, status mapping."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from weather4d.ui.download_panel import DownloadPanel


@pytest.fixture(scope="module")
def qt_app():
    app = QApplication.instance() or QApplication([])
    yield app


def test_download_panel_initial_folder_from_config(qt_app, monkeypatch, tmp_path) -> None:
    from weather4d import config as cfg_mod

    monkeypatch.setattr(cfg_mod, "_config_path", lambda: tmp_path / "config.json")
    panel = DownloadPanel()
    assert panel.folder() == cfg_mod.default_download_dir()


def test_download_panel_log_appends(qt_app) -> None:
    panel = DownloadPanel()
    panel.log.append("hello")
    panel.log.append("world")
    text = panel.log.toPlainText()
    assert "hello" in text and "world" in text


def test_request_specs_signal_fires_on_button(qt_app) -> None:
    panel = DownloadPanel()
    fired: list[bool] = []
    panel.request_specs.connect(lambda: fired.append(True))
    panel.start_btn.click()
    assert fired == [True]


def test_on_done_resets_ui(qt_app) -> None:
    panel = DownloadPanel()
    panel.start_btn.setEnabled(False)
    panel.progress.setVisible(True)
    panel._on_done("ok")
    assert panel.start_btn.isEnabled()
    assert not panel.progress.isVisible()
    assert "=== ok" in panel.log.toPlainText()


def test_folder_picker_persists_to_config(qt_app, monkeypatch, tmp_path: Path) -> None:
    """When a folder is chosen via QFileDialog, it should write to config.json."""
    from weather4d import config as cfg_mod

    monkeypatch.setattr(cfg_mod, "_config_path", lambda: tmp_path / "config.json")
    panel = DownloadPanel()
    chosen = tmp_path / "new_downloads"
    chosen.mkdir()
    monkeypatch.setattr(
        "weather4d.ui.download_panel.QFileDialog.getExistingDirectory",
        lambda *args, **kw: str(chosen),
    )
    panel._pick_folder()
    assert panel.folder() == chosen
    persisted = cfg_mod.load()
    assert persisted.download_dir == chosen
