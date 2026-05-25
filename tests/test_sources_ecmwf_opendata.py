from pathlib import Path

import pytest

from weather4d.sources.base import BBox, RunTime, Variable
from weather4d.sources.ecmwf_opendata import EcmwfOpenData


def test_list_files_marks_post_slice(tmp_path: Path) -> None:
    src = EcmwfOpenData()
    bb = BBox(-10.0, -25.0, 165.0, 145.0)
    files = src.list_files(
        bbox=bb,
        run=RunTime(2026, 4, 27, 0),
        steps_h=[0, 3],
        variables=[Variable.WIND10M_U, Variable.WIND10M_V, Variable.GUST10M],
        out_dir=tmp_path,
    )
    assert len(files) == 2
    for f in files:
        assert f.post_slice_bbox == bb
        assert f.url.startswith("https://data.ecmwf.int/forecasts/")
        assert f.variables == (Variable.GUST10M, Variable.WIND10M_U, Variable.WIND10M_V)


def test_horizon_clamped() -> None:
    src = EcmwfOpenData()
    # ECMWF Open Data HRES IFS publishes out to 240h (10 days).
    assert src.max_horizon_h == 240


def test_unsupported_var(tmp_path: Path) -> None:
    src = EcmwfOpenData()
    with pytest.raises(ValueError, match="does not provide"):
        src.list_files(
            bbox=BBox(-10.0, -25.0, 165.0, 145.0),
            run=RunTime(2026, 4, 27, 0),
            steps_h=[0],
            variables=[Variable.HS],  # wave var — not in ECMWF Open Data atmospheric
            out_dir=tmp_path,
        )


@pytest.mark.network
def test_live_download_and_postslice(tmp_path: Path) -> None:
    import httpx
    import xarray as xr

    from weather4d.sources.ecmwf_opendata import postslice_to_netcdf

    src = EcmwfOpenData()
    rt = src.latest_run()
    bb = BBox(-10.0, -25.0, 165.0, 145.0)
    files = src.list_files(
        bbox=bb,
        run=rt,
        steps_h=[0],
        variables=[Variable.WIND10M_U, Variable.WIND10M_V],
        out_dir=tmp_path,
    )
    f = files[0]
    f.target.parent.mkdir(parents=True, exist_ok=True)
    with httpx.stream("GET", f.url, timeout=300.0, follow_redirects=True) as resp:
        resp.raise_for_status()
        f.target.write_bytes(resp.read())
    assert f.target.read_bytes()[:4] == b"GRIB"

    nc_path = postslice_to_netcdf(f.target, bb)
    assert nc_path.exists()
    assert nc_path.suffix == ".nc"
    assert not f.target.exists(), "post-slice should delete the original GRIB"
    ds = xr.open_dataset(nc_path)
    lats = ds["latitude"].values
    lons = ds["longitude"].values
    assert lats.min() >= bb.south - 0.25 and lats.max() <= bb.north + 0.25
    if lons.min() > 180:
        lons = lons - 360
    assert lons.min() >= bb.west - 0.25 and lons.max() <= bb.east + 0.25
