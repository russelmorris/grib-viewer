import os
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from weather4d.ui.viewer.viewer_tab import ViewerTab


@pytest.fixture(scope="module")
def qt_app():
    app = QApplication.instance() or QApplication([])
    yield app


@pytest.fixture(autouse=True)
def isolated_config(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Each test gets a fresh config dir so saved library_folders don't bleed."""
    from weather4d import config as cfg_mod

    monkeypatch.setattr(cfg_mod, "_config_path", lambda: tmp_path / "config.json")
    yield


@pytest.fixture()
def no_worker(monkeypatch: pytest.MonkeyPatch):
    """Replace the background worker with a no-op so tests don't crash the
    process via cfgrib/matplotlib in a non-main thread (segfault risk on Windows
    with offscreen Qt)."""
    import weather4d.ui.viewer.viewer_tab as vt_mod

    class _NullWorker(vt_mod._RefreshWorker):
        def start(self) -> None:  # noqa: D401
            # Emit nothing — tests that need the worker result handle it manually.
            pass

    monkeypatch.setattr(vt_mod, "_RefreshWorker", _NullWorker)
    yield


def test_tab_instantiates(qt_app) -> None:
    tab = ViewerTab()
    assert tab.library_panel is not None
    assert tab.chooser_row is not None
    assert tab.instrument_strip is not None
    assert tab.wind_chart is not None
    assert tab.viewer_map is not None


def test_tab_loads_predictwind_sample(qt_app, predictwind_dir: Path) -> None:
    tab = ViewerTab()
    tab.library_panel.add_folder(predictwind_dir)
    assert tab.chooser_row.weather_combo.count() >= 5  # 5 weather GRIBs + (none)
    assert tab.chooser_row.waves_combo.count() >= 2   # 1 waves + (none)
    assert tab.chooser_row.route_combo.count() >= 2   # 1 route + (none)


def test_tab_selecting_full_set_renders_instruments(
    qt_app, predictwind_dir: Path, no_worker: None
) -> None:
    tab = ViewerTab()
    tab.library_panel.add_folder(predictwind_dir)
    # Pick the first weather + waves + route
    tab.chooser_row.weather_combo.setCurrentIndex(1)
    tab.chooser_row.waves_combo.setCurrentIndex(1)
    tab.chooser_row.route_combo.setCurrentIndex(1)
    tab._refresh_from_selection()

    # _refresh_instruments is synchronous; instrument strip is already updated.
    text = tab.instrument_strip.dump_text()
    assert "TWS" in text
    # If selection was complete, TWS should be a number not a dash
    assert "TWS —" not in text
