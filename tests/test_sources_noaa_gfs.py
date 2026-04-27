from datetime import UTC, datetime
from pathlib import Path

import pytest

from weather4d.sources.base import BBox, RunTime, Variable
from weather4d.sources.noaa_gfs import NoaaGfs, valid_steps_for_horizon


def test_valid_steps_for_horizon_under_120() -> None:
    expected_1h = [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12]
    assert valid_steps_for_horizon(horizon_h=12, interval_h=1) == expected_1h
    assert valid_steps_for_horizon(horizon_h=12, interval_h=3) == [0, 3, 6, 9, 12]


def test_valid_steps_crosses_120() -> None:
    steps = valid_steps_for_horizon(horizon_h=126, interval_h=3)
    assert steps[-1] == 126
    assert 120 in steps
    assert 123 in steps


def test_valid_steps_rejects_1h_past_120() -> None:
    with pytest.raises(ValueError, match="1h cadence"):
        valid_steps_for_horizon(horizon_h=130, interval_h=1)


def test_valid_steps_rejects_6h_past_120() -> None:
    with pytest.raises(ValueError, match="6h cadence"):
        valid_steps_for_horizon(horizon_h=130, interval_h=6)


def test_valid_steps_3h_to_max_horizon() -> None:
    steps = valid_steps_for_horizon(horizon_h=384, interval_h=3)
    assert steps[0] == 0
    assert steps[-1] == 384
    assert all((b - a) == 3 for a, b in zip(steps[:-1], steps[1:], strict=True))


def test_list_files_builds_g2sub_urls(tmp_path: Path) -> None:
    src = NoaaGfs()
    bb = BBox(north=-10.0, south=-25.0, east=165.0, west=145.0)
    run = RunTime(2026, 4, 27, 12)
    files = src.list_files(
        bbox=bb,
        run=run,
        steps_h=[0, 3, 6],
        variables=[Variable.WIND10M_U, Variable.WIND10M_V, Variable.GUST10M],
        out_dir=tmp_path,
    )
    # 3 steps, all variables grouped into one g2sub call per step = 3 files
    assert len(files) == 3
    f0 = files[0]
    assert "filter_gfs_0p25.pl" in f0.url
    assert "file=gfs.t12z.pgrb2.0p25.f000" in f0.url
    assert "var_UGRD=on" in f0.url and "var_VGRD=on" in f0.url and "var_GUST=on" in f0.url
    assert "leftlon=145" in f0.url and "rightlon=165" in f0.url
    assert "toplat=-10" in f0.url and "bottomlat=-25" in f0.url
    # Variables sorted alphabetically in label so caller-order doesn't change filename.
    assert f0.target.name == "gust10m+wind10m_u+wind10m_v_f000.grib2"
    assert f0.variables == (Variable.GUST10M, Variable.WIND10M_U, Variable.WIND10M_V)
    assert f0.variable == Variable.GUST10M  # primary = first sorted


def test_list_files_filename_independent_of_caller_order(tmp_path: Path) -> None:
    """Two callers requesting the same vars in different orders get the same files."""
    src = NoaaGfs()
    bb = BBox(north=-10.0, south=-25.0, east=165.0, west=145.0)
    run = RunTime(2026, 4, 27, 12)
    forward = src.list_files(
        bbox=bb, run=run, steps_h=[0],
        variables=[Variable.WIND10M_U, Variable.WIND10M_V, Variable.GUST10M],
        out_dir=tmp_path,
    )
    reverse = src.list_files(
        bbox=bb, run=run, steps_h=[0],
        variables=[Variable.GUST10M, Variable.WIND10M_V, Variable.WIND10M_U],
        out_dir=tmp_path,
    )
    assert forward[0].target.name == reverse[0].target.name


def test_list_files_uses_quantized_coords(tmp_path: Path) -> None:
    """Sub-4dp float noise must not produce different URLs/folders for same bbox."""
    src = NoaaGfs()
    a = src.list_files(
        bbox=BBox(north=-10.0, south=-25.00000000001, east=165.0, west=145.0),
        run=RunTime(2026, 4, 27, 12), steps_h=[0],
        variables=[Variable.WIND10M_U], out_dir=tmp_path,
    )
    b = src.list_files(
        bbox=BBox(north=-10.0, south=-25.0, east=165.0, west=145.0),
        run=RunTime(2026, 4, 27, 12), steps_h=[0],
        variables=[Variable.WIND10M_U], out_dir=tmp_path,
    )
    assert a[0].url == b[0].url
    assert a[0].target == b[0].target


def test_unsupported_var_raises(tmp_path: Path) -> None:
    src = NoaaGfs()
    with pytest.raises(ValueError, match="does not provide"):
        src.list_files(
            bbox=BBox(-10.0, -25.0, 165.0, 145.0),
            run=RunTime(2026, 4, 27, 12),
            steps_h=[0],
            variables=[Variable.HS],  # Hs is a wave var, not in GFS atmospheric
            out_dir=tmp_path,
        )


@pytest.mark.network
def test_live_latest_run_is_recent() -> None:
    src = NoaaGfs()
    rt = src.latest_run()
    age_h = (datetime.now(UTC) - rt.to_datetime()).total_seconds() / 3600
    assert 0 <= age_h <= 12, f"latest run unexpectedly stale: {rt.iso()}"


@pytest.mark.network
def test_live_download_one_file(tmp_path: Path) -> None:
    import httpx

    src = NoaaGfs()
    rt = src.latest_run()
    files = src.list_files(
        bbox=BBox(-10.0, -25.0, 165.0, 145.0),
        run=rt,
        steps_h=[0],
        variables=[Variable.WIND10M_U, Variable.WIND10M_V],
        out_dir=tmp_path,
    )
    f = files[0]
    f.target.parent.mkdir(parents=True, exist_ok=True)
    with httpx.stream("GET", f.url, timeout=120.0, follow_redirects=True) as resp:
        resp.raise_for_status()
        f.target.write_bytes(resp.read())
    assert f.target.stat().st_size > 1000
    assert f.target.read_bytes()[:4] == b"GRIB"
