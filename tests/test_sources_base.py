from pathlib import Path

import pytest

from weather4d.sources.base import BBox, FileSpec, GribSource, RunTime, Variable


def test_bbox_validates_lat_lon() -> None:
    BBox(north=10.0, south=-10.0, east=20.0, west=-20.0)
    with pytest.raises(ValueError, match="north"):
        BBox(north=-10.0, south=10.0, east=0.0, west=0.0)
    with pytest.raises(ValueError, match="east"):
        BBox(north=10.0, south=-10.0, east=-20.0, west=20.0)
    with pytest.raises(ValueError, match="latitude"):
        BBox(north=91.0, south=0.0, east=0.0, west=0.0)
    with pytest.raises(ValueError, match="longitude"):
        BBox(north=10.0, south=-10.0, east=181.0, west=0.0)


def test_bbox_folder_name() -> None:
    bb = BBox(north=-10.0, south=-25.0, east=165.0, west=145.0)
    assert bb.folder_name() == "N-10_S-25_E165_W145"


def test_runtime_iso() -> None:
    rt = RunTime(year=2026, month=4, day=27, hour=12)
    assert rt.iso() == "2026-04-27T12:00Z"
    assert rt.folder() == "2026-04-27T12Z"


def test_filespec_target_path(tmp_path: Path) -> None:
    fs = FileSpec(
        url="https://example/test",
        variable=Variable.WIND10M_U,
        step_h=6,
        target=tmp_path / "wind10m_u_f006.grib2",
    )
    assert fs.target.name == "wind10m_u_f006.grib2"


def test_gribsource_is_abstract() -> None:
    with pytest.raises(TypeError):
        GribSource()  # type: ignore[abstract]
