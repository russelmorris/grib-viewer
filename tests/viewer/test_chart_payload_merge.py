"""Verify that Windy points are appended after the PredictWind horizon
without time duplication at the seam."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from weather4d.ui.viewer.viewer_tab import _merge_chart_payloads


def _payload(start: datetime, n: int, hours_step: int = 3, label: str = "src") -> dict:
    pts = []
    for i in range(n):
        ts = start + timedelta(hours=i * hours_step)
        pts.append({
            "ts_ms": int(ts.timestamp() * 1000),
            "tws": float(i), "twd": 0,
            "twa": 0, "twa_abs": 0, "twa_side": "S",
            "pres": 1013, "precip": None, "cape": None,
            "lat": 0.0, "lon": 0.0, "brg": 0,
            "sog": None, "leg_nm": 0, "cum_nm": 0, "in_passage": False,
            "t": ts.isoformat(),
        })
    return {
        "model_label": label,
        "passage_start_ms": None,
        "passage_end_ms": None,
        "points": pts,
    }


def test_pure_predictwind_unchanged_when_no_windy():
    pw = _payload(datetime(2026, 5, 1, 0, 0, tzinfo=UTC), 80, label="GFS")
    out = _merge_chart_payloads(pw, None)
    assert out is pw


def test_pure_predictwind_unchanged_when_windy_empty_dict():
    pw = _payload(datetime(2026, 5, 1, 0, 0, tzinfo=UTC), 80, label="GFS")
    out = _merge_chart_payloads(pw, {})
    assert out is pw


def test_windy_appended_past_predictwind_horizon():
    start = datetime(2026, 5, 1, 0, 0, tzinfo=UTC)
    pw = _payload(start, 80, label="GFS-10d")  # 80 * 3h = 240h coverage
    # Windy starts at the same run but extends to 14 days.
    windy = _payload(start, 112, label="ECMWF-ENS-14d")  # 112 * 3h = 336h
    out = _merge_chart_payloads(pw, windy)
    pts = out["points"]
    # Length: 80 PW points + (112 - 80) Windy points beyond the seam.
    assert len(pts) == 80 + 32
    # No duplicate timestamps.
    ts = [p["ts_ms"] for p in pts]
    assert len(set(ts)) == len(ts)
    # Times monotonically increase.
    assert ts == sorted(ts)
    # Last point comes from Windy (label preserved on payload).
    assert "ECMWF-ENS-14d" in out["model_label"]


def test_returns_pw_when_windy_fully_inside_pw_horizon():
    """If Windy doesn't extend past PW's last ts, return PW unchanged."""
    start = datetime(2026, 5, 1, 0, 0, tzinfo=UTC)
    pw = _payload(start, 80, label="GFS")  # 240h
    windy = _payload(start, 40, label="ECMWF-6d")  # 120h - fully inside
    out = _merge_chart_payloads(pw, windy)
    assert out is pw
