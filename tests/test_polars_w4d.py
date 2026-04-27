from pathlib import Path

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
    # TWA 30, TWS 4 kt — from the source file row "30 , 0.00, 1.18, 2.41, ..."
    assert jib.cell(twa=30.0, tws=4.0) == 2.41
    # TWA 90, TWS 12 kt
    assert jib.cell(twa=90.0, tws=12.0) == 9.33


def test_parse_unexpected_member_raises(tmp_path: Path) -> None:
    import zipfile

    bad = tmp_path / "bad.w4d"
    with zipfile.ZipFile(bad, "w") as zf:
        zf.writestr("not_a_sail.csv", "TWA/TWS,0\n0,0\n")
    import pytest

    with pytest.raises(ValueError, match="Unexpected member"):
        parse_w4d(bad)
