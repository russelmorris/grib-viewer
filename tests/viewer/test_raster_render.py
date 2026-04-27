from datetime import timedelta
from pathlib import Path

from weather4d.viewer.grib_meta import extract_grib_meta
from weather4d.viewer.raster_render import (
    render_pressure_isobars,
    render_scalar_heatmap,
    render_wind_barbs,
)


def test_render_wind_barbs_produces_png(tmp_path: Path, sample_gfs_grib: Path) -> None:
    grib = extract_grib_meta(sample_gfs_grib)
    out = tmp_path / "barbs.png"
    bbox = render_wind_barbs(grib, t=grib.run, out_path=out)
    assert out.exists()
    assert out.stat().st_size > 1000
    assert out.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"
    assert len(bbox) == 4
    south, west, north, east = bbox
    assert south < north
    # bbox values should be valid lat/lon
    assert -90 <= south <= 90 and -90 <= north <= 90


def test_render_scalar_heatmap_precip(tmp_path: Path, sample_gfs_grib: Path) -> None:
    grib = extract_grib_meta(sample_gfs_grib)
    out = tmp_path / "precip.png"
    bbox = render_scalar_heatmap(grib, var="precip", t=grib.run, out_path=out)
    assert out.exists()
    assert out.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"
    assert len(bbox) == 4


def test_render_pressure_isobars(tmp_path: Path, sample_gfs_grib: Path) -> None:
    grib = extract_grib_meta(sample_gfs_grib)
    out = tmp_path / "pressure.png"
    render_pressure_isobars(grib, t=grib.run, out_path=out)
    assert out.exists()
    assert out.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"


def test_render_at_later_time(tmp_path: Path, sample_gfs_grib: Path) -> None:
    """Renders at f024 (the spec says interpolate, so any in-range time works)."""
    grib = extract_grib_meta(sample_gfs_grib)
    out = tmp_path / "barbs_24h.png"
    render_wind_barbs(grib, t=grib.run + timedelta(hours=24), out_path=out)
    assert out.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"
