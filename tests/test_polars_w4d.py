import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

from weather4d.polars_io.w4d import parse_w4d


def test_parse_outremer55(seeds_dir: Path) -> None:
    sails = parse_w4d(seeds_dir / "outremer 55.w4d")
    assert set(sails) == {"jib", "spin", "aspin"}
    for _label, polar in sails.items():
        assert polar.twa_axis[0] == 0.0
        assert polar.twa_axis[-1] == 180.0
        assert polar.tws_axis[0] == 0.0
        assert polar.tws_axis[-1] == 70.0
        assert len(polar.matrix) == len(polar.twa_axis)
        assert all(len(row) == len(polar.tws_axis) for row in polar.matrix)


def test_parse_jib_known_cell(seeds_dir: Path) -> None:
    sails = parse_w4d(seeds_dir / "outremer 55.w4d")
    jib = sails["jib"]
    assert jib.cell(twa=30.0, tws=4.0) == 2.41
    assert jib.cell(twa=90.0, tws=12.0) == 9.33


def test_cell_off_axis_raises_keyerror(seeds_dir: Path) -> None:
    jib = parse_w4d(seeds_dir / "outremer 55.w4d")["jib"]
    with pytest.raises(KeyError, match="TWA 31.5"):
        jib.cell(twa=31.5, tws=4.0)
    with pytest.raises(KeyError, match="TWS 3.7"):
        jib.cell(twa=30.0, tws=3.7)


def test_polar_is_immutable(seeds_dir: Path) -> None:
    jib = parse_w4d(seeds_dir / "outremer 55.w4d")["jib"]
    with pytest.raises(TypeError):
        jib.matrix[0] = (999.0,) * len(jib.tws_axis)  # type: ignore[index]


def test_parse_unexpected_member_raises(tmp_path: Path) -> None:
    bad = tmp_path / "bad.w4d"
    with zipfile.ZipFile(bad, "w") as zf:
        zf.writestr("not_a_sail.csv", "TWA/TWS,0\n0,0\n")
    with pytest.raises(ValueError, match="Unexpected member"):
        parse_w4d(bad)


def _run_cli(module: str, src: Path, dst: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", module, str(src), str(dst)],
        capture_output=True,
        text=True,
        check=False,
    )


def test_cli_converts_outremer_via_module(tmp_path: Path, seeds_dir: Path) -> None:
    out_dir = tmp_path / "outremer_55"
    src = tmp_path / "outremer 55.w4d"
    shutil.copy2(seeds_dir / "outremer 55.w4d", src)
    result = _run_cli("weather4d.polars_io.w4d", src, out_dir)
    assert result.returncode == 0
    assert result.stderr == ""
    assert str(out_dir) in result.stdout
    expected = {
        "main+jib.csv", "main+spin.csv", "main+aspin.csv", "combined.csv", "sail_winner.csv"
    }
    assert {p.name for p in out_dir.iterdir()} == expected
    assert "9.59" in (out_dir / "combined.csv").read_text(encoding="utf-8")


def test_cli_converts_outremer_via_package(tmp_path: Path, seeds_dir: Path) -> None:
    """The package-level entry (`python -m weather4d.polars_io`) is equivalent."""
    out_dir = tmp_path / "outremer_55"
    src = tmp_path / "outremer 55.w4d"
    shutil.copy2(seeds_dir / "outremer 55.w4d", src)
    result = _run_cli("weather4d.polars_io", src, out_dir)
    assert result.returncode == 0
    assert result.stderr == ""
    assert (out_dir / "combined.csv").is_file()


def test_cli_missing_source_returns_clean_error(tmp_path: Path) -> None:
    result = _run_cli("weather4d.polars_io.w4d", tmp_path / "no_such_file.w4d", tmp_path / "out")
    assert result.returncode == 2
    assert "Traceback" not in result.stderr
    assert "no_such_file.w4d" in result.stderr


def test_cli_bad_zip_returns_clean_error(tmp_path: Path) -> None:
    bad = tmp_path / "bad.w4d"
    bad.write_bytes(b"this is not a zip")
    result = _run_cli("weather4d.polars_io.w4d", bad, tmp_path / "out")
    assert result.returncode == 2
    assert "Traceback" not in result.stderr
    assert "not a valid .w4d" in result.stderr
