import os
from datetime import UTC, datetime, timedelta

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from weather4d.ui.viewer.time_series_dash import TimeSeriesDash


@pytest.fixture(scope="module")
def qt_app():
    app = QApplication.instance() or QApplication([])
    yield app


def test_dash_instantiates(qt_app) -> None:
    dash = TimeSeriesDash()
    assert dash.playhead_time is not None


def test_dash_set_wind_series(qt_app) -> None:
    dash = TimeSeriesDash()
    base = datetime(2026, 5, 2, 0, 0, tzinfo=UTC)
    times = [base + timedelta(hours=i * 3) for i in range(20)]
    wind = [10 + i * 0.1 for i in range(20)]
    gust = [w + 5 for w in wind]
    dash.set_wind_series(times=times, wind_kt=wind, gust_kt=gust)
    assert dash._wind_curve is not None
    assert dash._gust_curve is not None


def test_dash_passage_window(qt_app) -> None:
    dash = TimeSeriesDash()
    base = datetime(2026, 5, 2, 0, 0, tzinfo=UTC)
    dash.set_passage_window(base + timedelta(hours=6), base + timedelta(hours=120))
    assert dash._passage_start_line is not None
    assert dash._passage_end_line is not None


def test_dash_playhead_emits_signal(qt_app) -> None:
    dash = TimeSeriesDash()
    base = datetime(2026, 5, 2, 0, 0, tzinfo=UTC)
    captured: list[datetime] = []
    dash.playhead_changed.connect(captured.append)
    dash.set_playhead(base + timedelta(hours=12))
    assert captured and captured[-1] == base + timedelta(hours=12)
