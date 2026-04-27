import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from weather4d.ui.viewer.instrument_strip import InstrumentStrip
from weather4d.viewer.instruments import Instruments


@pytest.fixture(scope="module")
def qt_app():
    app = QApplication.instance() or QApplication([])
    yield app


def test_strip_renders_all_fields(qt_app) -> None:
    strip = InstrumentStrip()
    inst = Instruments(
        tws=11.6, twd=171, aws=14.2, awa=34, tack="S",
        bsp=7.7, hs=1.8, precip=0.0, cape=312,
        pos=(-26.16, 153.24), cog=137,
    )
    strip.update(inst)
    text = strip.dump_text()
    assert "TWS" in text and "11.6" in text
    assert "TWD" in text and "171" in text
    assert "AWS" in text and "14.2" in text
    assert "AWA" in text and "34" in text and "S" in text
    assert "BSP" in text and "7.7" in text
    assert "Hs" in text and "1.8" in text
    assert "COG" in text and "137" in text


def test_strip_handles_none_values(qt_app) -> None:
    strip = InstrumentStrip()
    inst = Instruments(
        tws=11.6, twd=171, aws=14.2, awa=34, tack="S",
        bsp=7.7, hs=None, precip=None, cape=None,
        pos=(-26.16, 153.24), cog=137,
    )
    strip.update(inst)
    text = strip.dump_text()
    # None values render as "—" (em-dash)
    assert "—" in text


def test_strip_clears_on_blank(qt_app) -> None:
    strip = InstrumentStrip()
    strip.clear()
    text = strip.dump_text()
    assert "—" in text  # all readouts default to em-dash
