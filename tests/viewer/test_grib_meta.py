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
    assert meta.bbox.east == -118.0
    assert meta.bbox.west == -166.0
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
