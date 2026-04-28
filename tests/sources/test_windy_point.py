"""Tests for parse_point_forecast — runs against the real captured fixture.

The Windy node-API response is base64-encoded JSON; the parser handles both
raw-dict input (after caller decodes) and bytes/str input (auto-decodes).
"""

from __future__ import annotations

import base64
import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from weather4d.sources.windy_point import parse_point_forecast


_FIX = Path(__file__).resolve().parents[1] / "fixtures" / "windy" / "point_forecast_sample.json"


def _load_raw_bytes() -> bytes:
    if not _FIX.exists():
        pytest.skip("Windy point-forecast fixture not present")
    return _FIX.read_bytes().strip()


def _load_decoded_dict() -> dict:
    raw = _load_raw_bytes()
    pad = b"=" * (-len(raw) % 4)
    return json.loads(base64.b64decode(raw + pad))


def test_parse_accepts_base64_bytes_directly():
    """Parser auto-decodes the base64-wrapped response."""
    raw = _load_raw_bytes()
    pf = parse_point_forecast(raw)
    assert len(pf.times) == 48


def test_parse_accepts_decoded_dict():
    """If the caller already decoded, pass the dict through."""
    pf = parse_point_forecast(_load_decoded_dict())
    assert len(pf.times) == 48


def test_times_are_utc_datetimes_in_increasing_order():
    pf = parse_point_forecast(_load_decoded_dict())
    assert all(isinstance(t, datetime) for t in pf.times)
    assert all(t.tzinfo is UTC for t in pf.times)
    for a, b in zip(pf.times[:-1], pf.times[1:]):
        assert a < b


def test_wind_components_derived_from_speed_and_direction():
    """Wind u/v are computed from `wind` (m/s speed) and `windDir` (FROM, deg).
    Meteorological convention: u = -speed*sin(rad(dir)), v = -speed*cos(rad(dir))."""
    pf = parse_point_forecast(_load_decoded_dict())
    assert "u10" in pf.variables
    assert "v10" in pf.variables
    assert len(pf.variables["u10"]) == 48
    # First sample: wind=8.3 m/s, dir=142° (per fixture inspection)
    import math
    expected_u = -8.3 * math.sin(math.radians(142))
    expected_v = -8.3 * math.cos(math.radians(142))
    assert pf.variables["u10"][0] == pytest.approx(expected_u, abs=0.01)
    assert pf.variables["v10"][0] == pytest.approx(expected_v, abs=0.01)


def test_pressure_in_pa():
    """The parser preserves Pa units (matches GRIB `msl` convention)."""
    pf = parse_point_forecast(_load_decoded_dict())
    assert "msl" in pf.variables
    # Sample first value should be order-of-magnitude 1e5 Pa.
    assert 90_000 <= pf.variables["msl"][0] <= 110_000


def test_prate_converted_to_kg_per_m2_per_s():
    """`mm` is per-3h accumulation; convert to instantaneous-equivalent rate
    so the existing chart payload code treats it as a GRIB `prate` field."""
    pf = parse_point_forecast(_load_decoded_dict())
    assert "prate" in pf.variables
    # All values are non-negative.
    assert all(v >= 0 for v in pf.variables["prate"])


def test_run_metadata_extracted_from_header():
    """The parser exposes the model run time + model name from the header."""
    pf = parse_point_forecast(_load_decoded_dict())
    assert pf.run is not None
    assert pf.run.tzinfo is UTC
    assert pf.model == "ECMWF"
