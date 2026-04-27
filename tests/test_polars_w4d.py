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
