from pathlib import Path

import pytest

from weather4d.sources.base import BBox, RunTime, Variable
from weather4d.sources.noaa_rtofs import NoaaRtofs


def test_list_files_url(tmp_path: Path) -> None:
    src = NoaaRtofs()
    files = src.list_files(
        bbox=BBox(-10.0, -25.0, 165.0, 145.0),
        run=RunTime(2026, 4, 27, 0),
        steps_h=[0, 3, 6],
        variables=[Variable.U_CURRENT, Variable.V_CURRENT],
        out_dir=tmp_path,
    )
    assert len(files) == 3
    assert "filter_rtofs_2dgrib.pl" in files[0].url
    assert "rtofs_glo_2ds_f000_prog.grib2" in files[0].url
    assert "var_UOGRD=on" in files[0].url
    assert "var_VOGRD=on" in files[0].url
    assert "lev_1_m_below_sea_level=on" in files[0].url
    assert files[0].target.name == "u_current+v_current_f000.grib2"
    assert files[0].variables == (Variable.U_CURRENT, Variable.V_CURRENT)


def test_only_00z_run() -> None:
    src = NoaaRtofs()
    assert src.valid_run_hours == (0,)


def test_unsupported_var(tmp_path: Path) -> None:
    src = NoaaRtofs()
    with pytest.raises(ValueError, match="does not provide"):
        src.list_files(
            bbox=BBox(-10.0, -25.0, 165.0, 145.0),
            run=RunTime(2026, 4, 27, 0),
            steps_h=[0],
            variables=[Variable.WIND10M_U],
            out_dir=tmp_path,
        )


def test_filename_independent_of_caller_order(tmp_path: Path) -> None:
    src = NoaaRtofs()
    bb = BBox(-10.0, -25.0, 165.0, 145.0)
    run = RunTime(2026, 4, 27, 0)
    a = src.list_files(bbox=bb, run=run, steps_h=[0],
                       variables=[Variable.U_CURRENT, Variable.V_CURRENT], out_dir=tmp_path)
    b = src.list_files(bbox=bb, run=run, steps_h=[0],
                       variables=[Variable.V_CURRENT, Variable.U_CURRENT], out_dir=tmp_path)
    assert a[0].target.name == b[0].target.name


@pytest.mark.network
def test_live_download_currents(tmp_path: Path) -> None:
    import httpx

    src = NoaaRtofs()
    rt = src.latest_run()
    files = src.list_files(
        bbox=BBox(-10.0, -25.0, 165.0, 145.0),
        run=rt,
        steps_h=[0],
        variables=[Variable.U_CURRENT, Variable.V_CURRENT],
        out_dir=tmp_path,
    )
    f = files[0]
    f.target.parent.mkdir(parents=True, exist_ok=True)
    with httpx.stream("GET", f.url, timeout=180.0, follow_redirects=True) as resp:
        resp.raise_for_status()
        f.target.write_bytes(resp.read())
    assert f.target.read_bytes()[:4] == b"GRIB"
