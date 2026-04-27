from pathlib import Path

import pytest

from weather4d.sources.base import BBox, RunTime, Variable
from weather4d.sources.noaa_gfswave import NoaaGfsWave


def test_list_files_url_and_target(tmp_path: Path) -> None:
    src = NoaaGfsWave()
    files = src.list_files(
        bbox=BBox(-10.0, -25.0, 165.0, 145.0),
        run=RunTime(2026, 4, 27, 12),
        steps_h=[0, 3],
        variables=[Variable.HS, Variable.MWD, Variable.MWP],
        out_dir=tmp_path,
    )
    assert len(files) == 2
    assert "filter_gfswave.pl" in files[0].url
    assert "gfswave.t12z.global.0p25.f000.grib2" in files[0].url
    assert "var_HTSGW=on" in files[0].url
    assert "var_MWDIR=on" in files[0].url
    assert "var_MWPER=on" in files[0].url
    # Sorted alphabetically: hs < mwd < mwp
    assert files[0].target.name == "hs+mwd+mwp_f000.grib2"
    assert files[0].variables == (Variable.HS, Variable.MWD, Variable.MWP)


def test_unsupported_var_raises(tmp_path: Path) -> None:
    src = NoaaGfsWave()
    with pytest.raises(ValueError, match="does not provide"):
        src.list_files(
            bbox=BBox(-10.0, -25.0, 165.0, 145.0),
            run=RunTime(2026, 4, 27, 12),
            steps_h=[0],
            variables=[Variable.WIND10M_U],
            out_dir=tmp_path,
        )


def test_filename_independent_of_caller_order(tmp_path: Path) -> None:
    src = NoaaGfsWave()
    bb = BBox(-10.0, -25.0, 165.0, 145.0)
    run = RunTime(2026, 4, 27, 12)
    a = src.list_files(bbox=bb, run=run, steps_h=[0],
                       variables=[Variable.HS, Variable.MWD, Variable.MWP], out_dir=tmp_path)
    b = src.list_files(bbox=bb, run=run, steps_h=[0],
                       variables=[Variable.MWP, Variable.HS, Variable.MWD], out_dir=tmp_path)
    assert a[0].target.name == b[0].target.name


@pytest.mark.network
def test_live_download_wave(tmp_path: Path) -> None:
    import httpx

    src = NoaaGfsWave()
    rt = src.latest_run()
    files = src.list_files(
        bbox=BBox(-10.0, -25.0, 165.0, 145.0),
        run=rt,
        steps_h=[0],
        variables=[Variable.HS],
        out_dir=tmp_path,
    )
    f = files[0]
    f.target.parent.mkdir(parents=True, exist_ok=True)
    with httpx.stream("GET", f.url, timeout=120.0, follow_redirects=True) as resp:
        resp.raise_for_status()
        f.target.write_bytes(resp.read())
    assert f.target.read_bytes()[:4] == b"GRIB"
