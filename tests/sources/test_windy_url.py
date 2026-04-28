"""Tests for the windy node-API URL builder.

The path segments after the host are base64url-encoded; the query string is
NOT plaintext at the URL level — it lives inside the 4th encoded segment.
"""

from __future__ import annotations

from datetime import UTC, datetime

from weather4d.sources.windy_point import (
    build_point_forecast_url,
    decode_obfuscated_path,
)


def test_known_url_round_trips():
    """Encoded path round-trips through decode_obfuscated_path."""
    lat = -31.190
    lon = 112.344
    run = datetime(2026, 4, 27, 18, 0, tzinfo=UTC)
    token2 = "JWT.STUB.SIG"
    url = build_point_forecast_url(
        lat=lat, lon=lon, model_segment="ecmwf", version="v2.9",
        run=run, token2=token2,
    )
    # Host should be node.windy.com.
    assert url.startswith("https://node.windy.com/")
    # Decoded path must contain the human-readable original.
    decoded = decode_obfuscated_path(url)
    assert "forecast/ecmwf/point/ecmwf/v2.9/-31.190/112.344" in decoded
    # The 4th segment decodes to the query string.
    assert f"token2={token2}" in decoded
    assert "extended=true" in decoded
    assert "refTime=2026-04-27T18:00:00Z" in decoded


def test_lat_lon_three_decimal_format():
    """Windy uses three decimal places in path; builder must match."""
    url = build_point_forecast_url(
        lat=-1.0, lon=2.0, model_segment="ecmwf", version="v2.9",
        run=datetime(2026, 1, 1, 0, 0, tzinfo=UTC), token2="t",
    )
    decoded = decode_obfuscated_path(url)
    # Expect 3-decimal formatting matching the captured live request.
    assert "/-1.000/2.000" in decoded


def test_model_segment_swap():
    url = build_point_forecast_url(
        lat=0.0, lon=0.0, model_segment="ecmwfEns", version="v2.9",
        run=datetime(2026, 1, 1, 0, 0, tzinfo=UTC), token2="t",
    )
    decoded = decode_obfuscated_path(url)
    assert "/ecmwfEns/" in decoded
