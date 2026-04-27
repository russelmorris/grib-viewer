import os
import shutil
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from weather4d.ui.viewer.library_panel import LibraryPanel


@pytest.fixture(scope="module")
def qt_app():
    app = QApplication.instance() or QApplication([])
    yield app


def test_panel_lists_loaded_files(
    qt_app, predictwind_dir: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Use a fresh config dir per test so previous runs' folders don't bleed in."""
    from weather4d import config as cfg_mod

    monkeypatch.setattr(cfg_mod, "_config_path", lambda: tmp_path / "config.json")
    panel = LibraryPanel()
    panel.add_folder(predictwind_dir)
    assert panel.grib_list.count() >= 6
    assert panel.route_list.count() >= 1


def test_panel_emits_change_signal(
    qt_app, tmp_path: Path, sample_gpx: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from weather4d import config as cfg_mod

    monkeypatch.setattr(cfg_mod, "_config_path", lambda: tmp_path / "config.json")
    panel = LibraryPanel()
    fired: list[bool] = []
    panel.library_changed.connect(lambda: fired.append(True))
    target = tmp_path / "Offshore_Route_GFS_20260502_0151Z.gpx"
    shutil.copy2(sample_gpx, target)
    panel.add_folder(tmp_path)
    assert fired
