"""End-to-end live network test — requires WINDY_USER + WINDY_PASS env vars
and an active Windy Premium subscription.  Skips gracefully when env vars
are missing.  Marked ``network`` so the default pytest filter (which excludes
network tests) skips it."""

from __future__ import annotations

import os
from datetime import UTC, datetime

import pytest

from weather4d.sources.windy_point import fetch_route_forecast
from weather4d.sources.windy_session import WindySession

pytestmark = pytest.mark.network


@pytest.fixture
def creds():
    user = os.environ.get("WINDY_USER")
    pwd = os.environ.get("WINDY_PASS")
    if not user or not pwd:
        pytest.skip("WINDY_USER / WINDY_PASS not set")
    return user, pwd


def test_login_and_fetch_three_waypoints(creds, tmp_path):
    user, pwd = creds
    with WindySession(
        username=user, password=pwd,
        headless=True, cookies_path=tmp_path / "cookies.json",
    ) as sess:
        sess.ensure_logged_in()
        assert sess.token2, "token2 not captured"

        # Use today's 00z run (or yesterday's 12z if before 06z).  Windy
        # accepts a recent refTime and serves whichever cycle it has.
        now = datetime.now(UTC)
        run = now.replace(hour=0, minute=0, second=0, microsecond=0)

        wps = [(-31.95, 115.86), (-32.0, 116.0), (-32.05, 116.1)]
        results = fetch_route_forecast(
            session=sess, waypoints=wps, run=run,
        )

    assert len(results) == 3
    for lat, lon, pf in results:
        assert pf.times, f"no times for ({lat}, {lon})"
        # ECMWF response should include both wind components.
        assert "u10" in pf.variables, f"no u10 for ({lat}, {lon})"
        assert "v10" in pf.variables, f"no v10 for ({lat}, {lon})"
        assert len(pf.variables["u10"]) == len(pf.times)
