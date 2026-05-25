import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from weather4d.ui.viewer.wind_chart import WindChart


@pytest.fixture(scope="module")
def qt_app():
    app = QApplication.instance() or QApplication([])
    yield app


def test_wind_chart_instantiates(qt_app) -> None:
    chart = WindChart()
    assert chart.url().toString().endswith("wind_chart.html")


def test_set_data_does_not_raise(qt_app) -> None:
    chart = WindChart()
    payload = {
        "model_label": "test",
        "passage_start_ms": 1777686660000,
        "passage_end_ms": 1778289840000,
        "points": [
            {
                "lat": -26.0, "lon": 153.0,
                "t": "2026-05-02T01:51:00",
                "ts_ms": 1777686660000,
                "tws": 11.6, "twd": 171, "twa": 34, "twa_abs": 34, "twa_side": "S",
                "pres": 1017, "brg": 137, "sog": None,
                "leg_nm": 0, "cum_nm": 0,
                "in_passage": True,
            },
        ],
    }
    chart.set_data(payload)  # Must not raise (queues until loadFinished)


def test_set_data_before_load_finished_is_emitted_after(qt_app) -> None:
    """Regression: prior code checked url().isEmpty() to decide whether the
    page was loaded. Since setUrl() populates url() immediately, an early
    set_data() would emit dataReady before JS had registered the listener
    and the payload was silently dropped (visible as a blank chart on slow
    page loads, e.g. RDP)."""
    chart = WindChart()
    captured: list[str] = []
    chart._bridge.dataReady.connect(captured.append)

    payload = {"model_label": "x", "passage_start_ms": 0, "passage_end_ms": 0, "points": []}
    chart.set_data(payload)
    # Page hasn't finished loading yet — must not have emitted.
    assert captured == []

    chart._on_load_finished(True)
    # Now the held payload should have flushed exactly once.
    assert len(captured) == 1
    assert "model_label" in captured[0]


def test_wind_chart_exposes_hover_changed_signal(qt_app) -> None:
    chart = WindChart()
    assert hasattr(chart, "hover_changed")
    # Connect a handler to verify the signal is emittable
    captured: list[int] = []
    chart.hover_changed.connect(captured.append)
    # Manually trigger the bridge to simulate a JS callback
    chart._bridge.notifyHover(1777686660000)
    assert captured == [1777686660000]
