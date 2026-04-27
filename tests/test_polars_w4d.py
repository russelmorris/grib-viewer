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


def test_cli_converts_outremer(tmp_path: Path, seeds_dir: Path) -> None:
    out_dir = tmp_path / "outremer_55"
    src = tmp_path / "outremer 55.w4d"
    shutil.copy2(seeds_dir / "outremer 55.w4d", src)
    result = subprocess.run(
        [sys.executable, "-m", "weather4d.polars_io.w4d", str(src), str(out_dir)],
        capture_output=True,
        text=True,
        check=True,
    )
    assert "main+jib.csv" not in result.stderr
    expected = {
        "main+jib.csv", "main+spin.csv", "main+aspin.csv", "combined.csv", "sail_winner.csv"
    }
    assert {p.name for p in out_dir.iterdir()} == expected
    text = (out_dir / "combined.csv").read_text(encoding="utf-8")
    assert "9.59" in text
