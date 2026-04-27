from pathlib import Path

import pytest

from weather4d.sources.base import BBox, FileSpec, GribSource, RunTime, Variable


def test_bbox_validates_lat_lon() -> None:
    BBox(north=10.0, south=-10.0, east=20.0, west=-20.0)
    with pytest.raises(ValueError, match="north"):
        BBox(north=-10.0, south=10.0, east=0.0, west=0.0)
    # east < west is now LEGAL (antimeridian crossing); only zero-width is rejected
    with pytest.raises(ValueError, match="zero-width"):
        BBox(north=10.0, south=-10.0, east=20.0, west=20.0)
    with pytest.raises(ValueError, match="latitude"):
        BBox(north=91.0, south=0.0, east=0.0, west=0.0)
    with pytest.raises(ValueError, match="longitude"):
        BBox(north=10.0, south=-10.0, east=181.0, west=0.0)


def test_bbox_antimeridian_crossing_is_allowed() -> None:
    """PredictWind GRIBs span the Pacific via the antimeridian."""
    bb = BBox(north=-8.0, south=-51.0, east=-166.0, west=118.0)
    assert bb.crosses_antimeridian is True
    # A normal non-crossing bbox does not flag.
    bb2 = BBox(north=10.0, south=-10.0, east=20.0, west=-20.0)
    assert bb2.crosses_antimeridian is False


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


def test_bbox_folder_name_quantizes_floats() -> None:
    # A Leaflet draw rectangle commonly produces irrational-looking floats.
    # Two semantically identical bboxes must yield the same folder name.
    a = BBox(north=51.5074, south=51.0001, east=0.1278, west=-0.5)
    b = BBox(north=51.50740000000001, south=51.0001, east=0.12780000000000001, west=-0.5)
    assert a.folder_name() == b.folder_name() == "N51.5074_S51.0001_E0.1278_W-0.5"


def test_runtime_validates_at_construction() -> None:
    with pytest.raises(ValueError):
        RunTime(year=2026, month=13, day=1, hour=0)
    with pytest.raises(ValueError):
        RunTime(year=2026, month=4, day=27, hour=24)


def test_subclass_missing_attrs_raises_at_class_definition() -> None:
    with pytest.raises(TypeError, match="must define class attrs"):

        class BadSource(GribSource):  # missing all the required class attrs
            def latest_run(self) -> RunTime:
                return RunTime(2026, 4, 27, 0)

            def list_files(
                self, bbox, run, steps_h, variables, out_dir
            ) -> list[FileSpec]:
                return []


def test_subclass_with_all_attrs_can_be_defined() -> None:
    # Sanity check: a fully-specified subclass can be defined and instantiated.
    class GoodSource(GribSource):
        name = "good"
        supported_variables = frozenset({Variable.WIND10M_U})
        max_horizon_h = 24
        valid_step_intervals_h = (3,)
        valid_run_hours = (0, 12)

        def latest_run(self) -> RunTime:
            return RunTime(2026, 4, 27, 0)

        def list_files(
            self,
            bbox: BBox,
            run: RunTime,
            steps_h: list[int],
            variables: list[Variable],
            out_dir: Path,
        ) -> list[FileSpec]:
            return []

    src = GoodSource()
    assert src.name == "good"
    assert src.list_files(
        bbox=BBox(10.0, -10.0, 20.0, -20.0),
        run=RunTime(2026, 4, 27, 0),
        steps_h=[0],
        variables=[Variable.WIND10M_U],
        out_dir=Path("/tmp"),
    ) == []


def test_variables_are_lowercase() -> None:
    # Lowercase across the board avoids case-sensitivity surprises in
    # filenames on case-sensitive filesystems (Linux/CI).
    assert Variable.HS.value == "hs"
    assert Variable.MWD.value == "mwd"
    assert Variable.MWP.value == "mwp"
