from datetime import UTC, datetime
from pathlib import Path

import pytest

from weather4d.viewer.gpx_io import GpxParseError, parse_route


def test_parse_predictwind_route(sample_gpx: Path) -> None:
    route = parse_route(sample_gpx)
    assert route.source_model == "GFS"
    assert len(route.waypoints) == 59
    assert route.departure == datetime(2026, 5, 2, 1, 51, tzinfo=UTC)
    assert route.eta == datetime(2026, 5, 9, 1, 24, tzinfo=UTC)
    # Total nm verified manually in brainstorm: ~1276 nm
    assert 1270 <= route.total_nm <= 1285


def test_first_waypoint_fields(sample_gpx: Path) -> None:
    route = parse_route(sample_gpx)
    wp0 = route.waypoints[0]
    assert wp0.lat == pytest.approx(-26.15979, abs=1e-5)
    assert wp0.lon == pytest.approx(153.23733, abs=1e-5)
    assert wp0.time == datetime(2026, 5, 2, 1, 51, tzinfo=UTC)
    assert wp0.cog_deg == 137.0
    assert wp0.twd_deg == 171.0
    assert wp0.tws_kt_baked == 11.6
    assert wp0.twa_baked == "34S"
    assert wp0.pres_hpa_baked == 1017.0


def test_last_waypoint_fields(sample_gpx: Path) -> None:
    route = parse_route(sample_gpx)
    wpN = route.waypoints[-1]
    assert wpN.time == datetime(2026, 5, 9, 1, 24, tzinfo=UTC)
    assert wpN.cog_deg == 0.0  # last leg's bearing is 0 (per the fixture)


def test_label_format(sample_gpx: Path) -> None:
    route = parse_route(sample_gpx)
    # Label format is implementation-flexible — just verify it's informative
    assert route.label.startswith("Offshore") or "GFS" in route.label or "02 May" in route.label
    assert isinstance(route.label, str) and len(route.label) > 5


def test_unparseable_file_raises(tmp_path: Path) -> None:
    bad = tmp_path / "bad.gpx"
    bad.write_text("<gpx><not-a-route/></gpx>")
    with pytest.raises(GpxParseError):
        parse_route(bad)
