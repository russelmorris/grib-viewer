import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from weather4d.ui.viewer.viewer_map import ViewerMap


@pytest.fixture(scope="module")
def qt_app():
    app = QApplication.instance() or QApplication([])
    yield app


def test_viewer_map_instantiates(qt_app) -> None:
    m = ViewerMap()
    assert m.url().toString().endswith("viewer_map.html")


def test_viewer_map_methods_do_not_raise(qt_app) -> None:
    """The JS commands aren't actually executed in offscreen mode without a
    real page load, but the Python wrappers should accept the calls without
    raising on argument formatting."""
    m = ViewerMap()
    m.set_overlay("wind", "file:///tmp/x.png", -10, 145, -8, 150)
    m.clear_overlay("wind")
    m.clear_all_overlays()
    m.set_route([(-10, 145), (-8, 150)])
    m.set_boat(-9, 147, 90)
