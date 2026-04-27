"""Combine per-sail polars into one max-speed polar + a sail-winner sister grid."""

from __future__ import annotations

from .w4d import Polar


def combine_sails(sails: dict[str, Polar]) -> tuple[Polar, list[list[str]]]:
    """Return (combined polar = elementwise max, winner-label grid).

    Tie-break order matches dict insertion order: first sail with the max wins.
    """
    if not sails:
        raise ValueError("sails is empty")
    labels = list(sails)
    ref = sails[labels[0]]
    for lbl in labels[1:]:
        s = sails[lbl]
        if s.twa_axis != ref.twa_axis or s.tws_axis != ref.tws_axis:
            raise ValueError(f"axis mismatch between {labels[0]!r} and {lbl!r}")

    n_rows, n_cols = len(ref.twa_axis), len(ref.tws_axis)
    combined: list[list[float]] = [[0.0] * n_cols for _ in range(n_rows)]
    winner: list[list[str]] = [[""] * n_cols for _ in range(n_rows)]
    for i in range(n_rows):
        for j in range(n_cols):
            best_lbl = labels[0]
            best_val = sails[best_lbl].matrix[i][j]
            for lbl in labels[1:]:
                v = sails[lbl].matrix[i][j]
                if v > best_val:
                    best_val = v
                    best_lbl = lbl
            combined[i][j] = best_val
            winner[i][j] = best_lbl
    return (
        Polar(
            twa_axis=ref.twa_axis,
            tws_axis=ref.tws_axis,
            matrix=tuple(tuple(row) for row in combined),
        ),
        winner,
    )
