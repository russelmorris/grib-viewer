from datetime import UTC, datetime
from pathlib import Path

import pytest

from weather4d.viewer.grib_meta import (
    GribMetaError,
    extract_grib_meta,
    parse_predictwind_filename,
)


def test_parse_gfs_filename() -> None:
    name = "20260427_0120_GFS_WRPaG_100k_15d_3h_-8N_-51S_-166E_118W.grb"
    meta = parse_predictwind_filename(name)
    assert meta.model == "GFS"
    assert meta.kind == "weather"
    assert meta.run == datetime(2026, 4, 27, 1, 20, tzinfo=UTC)
    assert meta.bbox.north == -8.0
    assert meta.bbox.south == -51.0
    # PredictWind's bbox crosses the antimeridian: east edge at -166°
    # (= 194° in 0-360), west edge at +118°. Verified against cfgrib data.
    assert meta.bbox.east == -166.0
    assert meta.bbox.west == 118.0
    assert meta.bbox.crosses_antimeridian is True
    assert meta.horizon_h == 360  # 15 days
    assert meta.step_h == 3


def test_parse_ecmwf_wave_filename() -> None:
    name = "20260427_0150_ECMWF_Wave_100k_15d_3h_-8N_-51S_-166E_118W.grb"
    meta = parse_predictwind_filename(name)
    assert meta.model == "ECMWF_Wave"
    assert meta.kind == "waves"


def test_parse_pwg_filename() -> None:
    name = "20260427_0000_PWG_WRP_100k_15d_3h_-8N_-51S_-166E_118W.grb"
    meta = parse_predictwind_filename(name)
    assert meta.model == "PWG"
    assert meta.kind == "weather"


def test_parse_filename_with_dedupe_suffix() -> None:
    """PredictWind downloads sometimes have ` (2)` etc. suffixes."""
    name = "20260427_0120_GFS_WRPaG_100k_15d_3h_-8N_-51S_-166E_118W (3).grb"
    meta = parse_predictwind_filename(name)
    assert meta.model == "GFS"


def test_parse_unknown_filename_raises() -> None:
    with pytest.raises(GribMetaError, match="does not match"):
        parse_predictwind_filename("some_random_file.grb")


def test_extract_grib_meta_from_predictwind_file(sample_gfs_grib: Path) -> None:
    grib = extract_grib_meta(sample_gfs_grib)
    assert grib.path == sample_gfs_grib
    assert grib.model == "GFS"
    assert grib.kind == "weather"
    assert grib.label.startswith("GFS")
    assert "01:20" in grib.label  # run time appears in label


def test_extract_grib_meta_label_format(sample_ecmwf_wave_grib: Path) -> None:
    grib = extract_grib_meta(sample_ecmwf_wave_grib)
    assert grib.kind == "waves"
    assert "ECMWF_Wave" in grib.label


def test_cfgrib_fallback_handles_0_360_longitudes(sample_gfs_grib: Path) -> None:
    """The fallback path opens a GRIB and infers metadata. PredictWind files
    use 0-360 longitudes that span the antimeridian (e.g. min=118, max=194).
    The fallback must reconstruct the antimeridian-crossing BBox correctly."""
    from weather4d.viewer.grib_meta import _extract_via_cfgrib

    grib = _extract_via_cfgrib(sample_gfs_grib)
    # The cfgrib path doesn't see the filename — it has to infer crossing
    # from the data itself. With raw lons [118, ..., 194], normalising 194
    # → -166 gives signed [118, ..., 180, -180, ..., -166]. The min(=-180
    # or near it) and max(=180 or near it) of that range tell us the
    # bounds INCLUDING the antimeridian span — the eastern edge is the
    # value with smallest absolute distance from -180 (i.e. closest to the
    # eastern stretch), and the western edge is the value with smallest
    # distance from +180.
    assert grib.bbox.crosses_antimeridian is True
    # Western edge ≈ 118 (the smallest positive lon)
    assert grib.bbox.west == pytest.approx(118.0, abs=0.5)
    # Eastern edge ≈ -166 (the largest negative lon, i.e. closest to 0 from below)
    assert grib.bbox.east == pytest.approx(-166.0, abs=0.5)
    assert grib.bbox.north > grib.bbox.south
    # cfgrib path infers kind from variable shortNames present
    assert grib.kind in {"weather", "waves", "currents", "mixed"}


def test_cfgrib_fallback_does_not_leave_idx_sidecar(
    tmp_path: Path, sample_gfs_grib: Path
) -> None:
    """`xr.open_dataset(..., engine="cfgrib")` writes a .{hash}.idx sidecar
    by default. We pass indexpath="" to suppress it so the GRIB directory
    stays clean for the library scanner."""
    import shutil

    from weather4d.viewer.grib_meta import _extract_via_cfgrib

    target = tmp_path / sample_gfs_grib.name
    shutil.copy2(sample_gfs_grib, target)
    _extract_via_cfgrib(target)
    sidecars = list(tmp_path.glob("*.idx"))
    assert sidecars == [], f"unexpected sidecars: {sidecars}"
