from pathlib import Path

import pytest

from weather4d.sources.base import BBox, RunTime, Variable
from weather4d.sources.copernicus_cmems import CopernicusCmems


def test_list_files_marks_cmems_request(tmp_path: Path) -> None:
    src = CopernicusCmems()
    bb = BBox(-10.0, -25.0, 165.0, 145.0)
    files = src.list_files(
        bbox=bb,
        run=RunTime(2026, 4, 27, 0),
        steps_h=[0, 24, 48],
        variables=[Variable.U_CURRENT, Variable.V_CURRENT],
        out_dir=tmp_path,
    )
    # CMEMS subset is one request per (run-day, variable-set), not per step.
    assert len(files) == 1
    f = files[0]
    assert f.cmems_request is not None
    req = f.cmems_request
    assert req["dataset_id"] == "cmems_mod_glo_phy-cur_anfc_0.083deg_PT6H-i"
    # Sorted by Variable.value: u_current < v_current → uo, vo (deterministic).
    assert req["variables"] == ["uo", "vo"]
    assert req["minimum_longitude"] == bb.west
    assert req["maximum_longitude"] == bb.east
    assert req["minimum_latitude"] == bb.south
    assert req["maximum_latitude"] == bb.north
    assert f.url == "cmems://cmems_mod_glo_phy-cur_anfc_0.083deg_PT6H-i"
    assert f.target.suffix == ".nc"


def test_unsupported_var(tmp_path: Path) -> None:
    src = CopernicusCmems()
    with pytest.raises(ValueError, match="does not provide"):
        src.list_files(
            bbox=BBox(-10.0, -25.0, 165.0, 145.0),
            run=RunTime(2026, 4, 27, 0),
            steps_h=[0],
            variables=[Variable.WIND10M_U],
            out_dir=tmp_path,
        )


def test_filename_independent_of_caller_order(tmp_path: Path) -> None:
    src = CopernicusCmems()
    bb = BBox(-10.0, -25.0, 165.0, 145.0)
    run = RunTime(2026, 4, 27, 0)
    a = src.list_files(bbox=bb, run=run, steps_h=[0],
                       variables=[Variable.U_CURRENT, Variable.V_CURRENT], out_dir=tmp_path)
    b = src.list_files(bbox=bb, run=run, steps_h=[0],
                       variables=[Variable.V_CURRENT, Variable.U_CURRENT], out_dir=tmp_path)
    assert a[0].target.name == b[0].target.name


@pytest.mark.credentials
@pytest.mark.network
def test_live_subset_downloads_nc(tmp_path: Path) -> None:
    import os

    import copernicusmarine

    if not (os.environ.get("CMEMS_USERNAME") and os.environ.get("CMEMS_PASSWORD")):
        pytest.skip("set CMEMS_USERNAME/CMEMS_PASSWORD env vars")

    src = CopernicusCmems()
    rt = src.latest_run()
    bb = BBox(-10.0, -25.0, 165.0, 145.0)
    files = src.list_files(
        bbox=bb,
        run=rt,
        steps_h=[0, 6],
        variables=[Variable.U_CURRENT, Variable.V_CURRENT],
        out_dir=tmp_path,
    )
    assert files[0].cmems_request is not None
    req = dict(files[0].cmems_request)
    req["output_filename"] = files[0].target.name
    req["output_directory"] = str(files[0].target.parent)
    req["username"] = os.environ["CMEMS_USERNAME"]
    req["password"] = os.environ["CMEMS_PASSWORD"]
    files[0].target.parent.mkdir(parents=True, exist_ok=True)
    copernicusmarine.subset(**req)
    assert files[0].target.exists()
    assert files[0].target.stat().st_size > 1000
