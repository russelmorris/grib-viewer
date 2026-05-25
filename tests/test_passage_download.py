"""Tests for passage_download — bbox math + label inventory.

The actual network downloads are out of scope (covered by the
network-marked tests for individual sources)."""
from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest

from weather4d.passage_download import (
    compute_route_bbox, list_job_labels, _gfs_atm_steps,
)
from weather4d.viewer.types import RouteFile, Waypoint


def _route(coords: list[tuple[float, float]]) -> RouteFile:
    """Synthetic route from a list of (lat, lon) tuples."""
    departure = datetime(2026, 5, 5, 0, 0, 0, tzinfo=UTC)
    wps = tuple(
        Waypoint(lat=la, lon=lo, time=departure, cog_deg=0, twd_deg=0,
                  tws_kt_baked=0, twa_baked="0S", pres_hpa_baked=0)
        for la, lo in coords
    )
    return RouteFile(
        path=Path("/tmp/test.gpx"), label="t", source_model="x",
        departure=departure, eta=departure, total_nm=0,
        waypoints=wps,
    )


def test_bbox_simple_route():
    """Brisbane-to-Fiji-like (no antimeridian crossing): bbox = ext + 10°."""
    r = _route([(-28.0, 153.0), (-29.0, 158.0), (-18.0, 177.0)])
    bb = compute_route_bbox(r, margin_deg=10.0)
    assert bb.south == pytest.approx(-39.0)
    assert bb.north == pytest.approx(-8.0)
    assert bb.west == pytest.approx(143.0)
    assert bb.east == pytest.approx(187.0) or bb.east == pytest.approx(180.0)
    # The east boundary may clamp at 180 since 187 isn't a valid signed lon.
    # That's the expected behaviour: bbox sits at the edge of the [-180,180]
    # range; antimeridian wrap only kicks in for >180° spans.


def test_bbox_clamps_lat_to_pole():
    r = _route([(85.0, 0.0), (88.0, 50.0)])
    bb = compute_route_bbox(r, margin_deg=10.0)
    assert bb.north == pytest.approx(90.0)


def test_bbox_antimeridian_crossing():
    """Fiji (177E) to Hawaii (-157E ≈ 203E going east): the route's signed
    lon goes from 177 to -157, span = 334°, which is > 180 → recognise as
    antimeridian crossing → BBox.crosses_antimeridian is True."""
    r = _route([(-18.0, 177.0), (-7.0, -179.0), (15.0, -157.0)])
    bb = compute_route_bbox(r, margin_deg=10.0)
    assert bb.crosses_antimeridian, f"expected wrap, got west={bb.west} east={bb.east}"


def test_bbox_single_point_route():
    r = _route([(0.0, 0.0)])
    bb = compute_route_bbox(r, margin_deg=10.0)
    # Should be a 20° × 20° box with non-zero width.
    assert bb.north > bb.south
    assert bb.east != bb.west


def test_job_labels():
    labels = list_job_labels()
    assert any("GFS" in l for l in labels)
    assert any("CMEMS" in l for l in labels)
    assert any("waves" in l.lower() for l in labels)


def test_gfs_atm_steps_caps_at_384():
    steps = _gfs_atm_steps(384)
    assert steps[0] == 0
    assert steps[-1] == 384 or steps[-1] == 381
    # 3h cadence throughout
    deltas = {steps[i + 1] - steps[i] for i in range(len(steps) - 1)}
    assert deltas == {3}
