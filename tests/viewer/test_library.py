import shutil
from pathlib import Path

from weather4d.viewer.library import Library


def test_scan_predictwind_dir(predictwind_dir: Path) -> None:
    lib = Library()
    lib.scan_folder(predictwind_dir)
    assert len(lib.gribs) >= 6
    assert len(lib.routes) >= 1
    # All discovered GRIBs are PredictWind models
    models = {g.model for g in lib.gribs}
    assert {"GFS", "ECMWF", "ECMWF_Wave", "PWG", "PWE", "PWA"} <= models


def test_scan_handles_unknown_files(tmp_path: Path, sample_gpx: Path) -> None:
    """Unrecognised files in the folder should be skipped without crashing."""
    (tmp_path / "junk.txt").write_text("not a grib")
    shutil.copy2(sample_gpx, tmp_path / "Offshore_Route_GFS_20260502_0151Z.gpx")
    lib = Library()
    lib.scan_folder(tmp_path)
    assert len(lib.routes) == 1
    assert len(lib.gribs) == 0  # no GRIBs in tmp_path


def test_filter_gribs_by_kind(predictwind_dir: Path) -> None:
    lib = Library()
    lib.scan_folder(predictwind_dir)
    weather_files = [g for g in lib.gribs if g.kind == "weather"]
    wave_files = [g for g in lib.gribs if g.kind == "waves"]
    assert len(weather_files) >= 4  # GFS, ECMWF, PWG, PWE, PWA all weather
    assert len(wave_files) >= 1  # ECMWF_Wave


def test_add_file_explicitly(tmp_path: Path, sample_gpx: Path) -> None:
    target = tmp_path / "Offshore_Route_GFS_20260502_0151Z.gpx"
    shutil.copy2(sample_gpx, target)
    lib = Library()
    kind = lib.add_file(target)
    assert kind == "route"
    assert len(lib.routes) == 1
    assert lib.routes[0].path == target


def test_add_file_unknown_extension_ignored(tmp_path: Path) -> None:
    bad = tmp_path / "ignore.txt"
    bad.write_text("nothing")
    lib = Library()
    kind = lib.add_file(bad)
    assert kind is None
    assert len(lib.gribs) == 0
    assert len(lib.routes) == 0


def test_signal_emitted_on_add(tmp_path: Path, sample_gpx: Path) -> None:
    """The library emits a signal-like callback when its inventory changes,
    so the GUI can refresh dropdowns."""
    target = tmp_path / "Offshore_Route_GFS_20260502_0151Z.gpx"
    shutil.copy2(sample_gpx, target)
    lib = Library()
    fired: list[str] = []
    lib.on_change(lambda: fired.append("changed"))
    lib.add_file(target)
    assert fired == ["changed"]
