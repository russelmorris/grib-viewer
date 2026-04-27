from datetime import UTC, datetime

import pytest

from weather4d.viewer.wind_math import bsp_from_leg, true_to_apparent


def test_dead_into_wind() -> None:
    """Boat heading 0° (N), wind from 0° (N) at 10 kt, BSP=5: AWS=15, AWA=0."""
    aws, awa = true_to_apparent(tws=10.0, twd=0.0, bsp=5.0, cog=0.0)
    assert aws == pytest.approx(15.0, abs=1e-9)
    assert awa == pytest.approx(0.0, abs=1e-9)


def test_dead_down_wind() -> None:
    """Boat 0°, wind from 180° at 10 kt, BSP=5: wind from astern, apparent
    is 10 - 5 = 5 kt from astern; AWA = 180."""
    aws, awa = true_to_apparent(tws=10.0, twd=180.0, bsp=5.0, cog=0.0)
    assert aws == pytest.approx(5.0, abs=1e-9)
    assert abs(awa) == pytest.approx(180.0, abs=1e-9)


def test_beam_reach_starboard() -> None:
    """Boat 0°, wind from 90° (E) at 10 kt, BSP=5: beam-reach pulled forward."""
    aws, awa = true_to_apparent(tws=10.0, twd=90.0, bsp=5.0, cog=0.0)
    assert aws == pytest.approx((10**2 + 5**2) ** 0.5, abs=1e-9)  # ~11.18
    # Wind on starboard, pulled forward — AWA between 0 and 90, positive sign.
    assert 0 < awa < 90
    assert awa == pytest.approx(63.4349, abs=1e-3)


def test_beam_reach_port() -> None:
    """Wind from 270° (W), boat heading 0°: same magnitude, opposite tack."""
    aws, awa = true_to_apparent(tws=10.0, twd=270.0, bsp=5.0, cog=0.0)
    assert aws == pytest.approx((10**2 + 5**2) ** 0.5, abs=1e-9)
    assert -90 < awa < 0
    assert awa == pytest.approx(-63.4349, abs=1e-3)


def test_no_wind_creates_apparent_from_motion() -> None:
    """Boat moving at 5 kt N, no wind: AWS=5 from the bow, AWA=0."""
    aws, awa = true_to_apparent(tws=0.0, twd=0.0, bsp=5.0, cog=0.0)
    assert aws == pytest.approx(5.0, abs=1e-9)
    assert awa == pytest.approx(0.0, abs=1e-9)


def test_at_anchor_apparent_equals_true() -> None:
    """BSP=0: AWS=TWS, AWA computed from TWD-COG."""
    aws, awa = true_to_apparent(tws=12.0, twd=45.0, bsp=0.0, cog=0.0)
    assert aws == pytest.approx(12.0, abs=1e-9)
    assert awa == pytest.approx(45.0, abs=1e-3)


def test_bsp_from_leg_meridian() -> None:
    """1° latitude north at the equator ≈ 60 nm. 1 hour → 60 kt."""
    t1 = datetime(2026, 5, 2, 0, 0, tzinfo=UTC)
    t2 = datetime(2026, 5, 2, 1, 0, tzinfo=UTC)
    bsp = bsp_from_leg(lat1=0.0, lon1=0.0, lat2=1.0, lon2=0.0, t1=t1, t2=t2)
    assert bsp == pytest.approx(60.04, abs=0.5)


def test_bsp_from_leg_zero_dt_raises() -> None:
    t = datetime(2026, 5, 2, 0, 0, tzinfo=UTC)
    with pytest.raises(ValueError, match="zero duration"):
        bsp_from_leg(lat1=0.0, lon1=0.0, lat2=1.0, lon2=0.0, t1=t, t2=t)


def test_bsp_from_leg_predictwind_first_leg() -> None:
    """Verify against the actual PredictWind sample first leg.

    From conftest sample_gpx, first two waypoints:
    -26.15979,153.23733 at 2026-05-02 01:51 → -26.37344,153.46339 at 2026-05-02 04:25
    Computed in brainstorm: ~17.7 nm in 2.57 h = ~6.89 kt.
    """
    t1 = datetime(2026, 5, 2, 1, 51, tzinfo=UTC)
    t2 = datetime(2026, 5, 2, 4, 25, tzinfo=UTC)
    bsp = bsp_from_leg(
        lat1=-26.15979, lon1=153.23733,
        lat2=-26.37344, lon2=153.46339,
        t1=t1, t2=t2,
    )
    assert 6.5 < bsp < 7.5  # range around 6.89
