from pathlib import Path

import pytest

from weather4d.polars_io.combine import combine_sails
from weather4d.polars_io.w4d import Polar, parse_w4d


def test_combine_returns_max_per_cell(seeds_dir: Path) -> None:
    sails = parse_w4d(seeds_dir / "outremer 55.w4d")
    combined, winner = combine_sails(sails)
    assert combined.twa_axis == sails["jib"].twa_axis
    assert combined.tws_axis == sails["jib"].tws_axis
    for i in range(len(combined.twa_axis)):
        for j in range(len(combined.tws_axis)):
            triple = (
                sails["jib"].matrix[i][j],
                sails["spin"].matrix[i][j],
                sails["aspin"].matrix[i][j],
            )
            assert combined.matrix[i][j] == max(triple)
            assert winner[i][j] in {"jib", "spin", "aspin"}
            assert sails[winner[i][j]].matrix[i][j] == combined.matrix[i][j]


def test_combine_axis_mismatch_raises() -> None:
    a = Polar(twa_axis=(0.0, 30.0), tws_axis=(0.0, 10.0), matrix=((0.0, 1.0), (0.0, 5.0)))
    b = Polar(twa_axis=(0.0, 45.0), tws_axis=(0.0, 10.0), matrix=((0.0, 1.0), (0.0, 5.0)))
    c = Polar(twa_axis=(0.0, 30.0), tws_axis=(0.0, 10.0), matrix=((0.0, 1.0), (0.0, 5.0)))
    with pytest.raises(ValueError, match="axis mismatch"):
        combine_sails({"jib": a, "spin": b, "aspin": c})


def test_combine_known_outremer_cell(seeds_dir: Path) -> None:
    sails = parse_w4d(seeds_dir / "outremer 55.w4d")
    combined, winner = combine_sails(sails)
    # TWA 90 / TWS 12 kt — verified previously: spin wins at 9.59 kt
    i = combined.twa_axis.index(90.0)
    j = combined.tws_axis.index(12.0)
    assert combined.matrix[i][j] == 9.59
    assert winner[i][j] == "spin"


def test_combine_empty_raises() -> None:
    with pytest.raises(ValueError, match="empty"):
        combine_sails({})


def test_combine_single_sail_warns(seeds_dir: Path) -> None:
    sails = parse_w4d(seeds_dir / "outremer 55.w4d")
    one_sail = {"jib": sails["jib"]}
    with pytest.warns(UserWarning, match="only one sail"):
        combined, winner = combine_sails(one_sail)
    assert combined.matrix == sails["jib"].matrix
    assert all(cell == "jib" for row in winner for cell in row)


def test_axis_mismatch_message_names_axis() -> None:
    a = Polar(twa_axis=(0.0, 30.0), tws_axis=(0.0, 10.0), matrix=((0.0, 1.0), (0.0, 5.0)))
    b = Polar(twa_axis=(0.0, 45.0), tws_axis=(0.0, 10.0), matrix=((0.0, 1.0), (0.0, 5.0)))
    with pytest.raises(ValueError, match="twa_axis mismatch"):
        combine_sails({"jib": a, "spin": b})

    c = Polar(twa_axis=(0.0, 30.0), tws_axis=(0.0, 12.0), matrix=((0.0, 1.0), (0.0, 5.0)))
    with pytest.raises(ValueError, match="tws_axis mismatch"):
        combine_sails({"jib": a, "spin": c})
