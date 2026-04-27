"""Weather4D .w4d (ZIP-of-CSVs) polar parsing and writing."""

from __future__ import annotations

import csv
import zipfile
from dataclasses import dataclass
from pathlib import Path

SAIL_LABELS: dict[str, str] = {
    "0Main+Jib.csv": "jib",
    "1Main+Spin.csv": "spin",
    "2Main+ASpin.csv": "aspin",
}


@dataclass(frozen=True)
class Polar:
    """Boat-speed (kt) on a TWA (deg) x TWS (kt) grid.

    Axes and matrix are tuples so the dataclass is genuinely immutable —
    `frozen=True` blocks attribute reassignment but does not stop in-place
    list mutation, so storing tuples is the only way to make `Polar`
    safe to share between consumers.
    """

    twa_axis: tuple[float, ...]
    tws_axis: tuple[float, ...]
    matrix: tuple[tuple[float, ...], ...]

    def cell(self, twa: float, tws: float) -> float:
        if twa not in self.twa_axis:
            raise KeyError(f"TWA {twa} not on axis {list(self.twa_axis)}")
        if tws not in self.tws_axis:
            raise KeyError(f"TWS {tws} not on axis {list(self.tws_axis)}")
        return self.matrix[self.twa_axis.index(twa)][self.tws_axis.index(tws)]


def parse_w4d(path: Path) -> dict[str, Polar]:
    """Parse a .w4d file into one Polar per sail config."""
    out: dict[str, Polar] = {}
    with zipfile.ZipFile(path) as zf:
        for member in zf.namelist():
            if member not in SAIL_LABELS:
                raise ValueError(f"Unexpected member in {path.name}: {member}")
            label = SAIL_LABELS[member]
            with zf.open(member) as f:
                text = f.read().decode("utf-8-sig")
            out[label] = _parse_csv_text(text, source=member)
    missing = set(SAIL_LABELS.values()) - set(out)
    if missing:
        raise ValueError(f"Missing sails in {path.name}: {sorted(missing)}")
    return out


def _parse_csv_text(text: str, source: str) -> Polar:
    lines = [ln for ln in text.splitlines() if ln.strip()]
    header = [c.strip() for c in lines[0].split(",")]
    if header[0].upper() not in ("TWA/TWS", "TWA\\TWS"):
        raise ValueError(f"Unexpected header in {source}: {header[0]!r}")
    tws_axis = [float(c) for c in header[1:]]
    twa_axis: list[float] = []
    matrix: list[list[float]] = []
    for ln in lines[1:]:
        cells = [c.strip() for c in ln.split(",")]
        twa_axis.append(float(cells[0]))
        row = [float(c) for c in cells[1:]]
        if len(row) != len(tws_axis):
            raise ValueError(
                f"Row {cells[0]} in {source} has {len(row)} cells, expected {len(tws_axis)}"
            )
        matrix.append(row)
    return Polar(
        twa_axis=tuple(twa_axis),
        tws_axis=tuple(tws_axis),
        matrix=tuple(tuple(row) for row in matrix),
    )


def write_polar_csv(path: Path, polar: Polar) -> None:
    """Write a single polar as `twa,tws_<v>,...` CSV with 2dp boat speeds."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["twa"] + [_axis_label("tws", v) for v in polar.tws_axis])
        for twa, row in zip(polar.twa_axis, polar.matrix, strict=True):
            w.writerow([_int_if_whole(twa)] + [f"{v:.2f}" for v in row])


def write_winner_csv(
    path: Path,
    twa_axis: tuple[float, ...] | list[float],
    tws_axis: tuple[float, ...] | list[float],
    winner: list[list[str]],
) -> None:
    """Write the sail-winner sister CSV (cells contain sail labels)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["twa"] + [_axis_label("tws", v) for v in tws_axis])
        for twa, row in zip(twa_axis, winner, strict=True):
            w.writerow([_int_if_whole(twa)] + row)


def _axis_label(prefix: str, v: float) -> str:
    return f"{prefix}_{int(v) if v.is_integer() else v}"


def _int_if_whole(v: float) -> float | int:
    return int(v) if v.is_integer() else v


def convert_w4d_file(src: Path, dst_dir: Path) -> None:
    """Read a .w4d, write per-sail + combined + winner CSVs into dst_dir."""
    # Lazy import: combine.py imports Polar from this module; a top-level
    # import here would create a partially-initialised module cycle.
    from .combine import combine_sails

    sails = parse_w4d(src)
    for label, polar in sails.items():
        write_polar_csv(dst_dir / f"main+{label}.csv", polar)
    combined, winner = combine_sails(sails)
    write_polar_csv(dst_dir / "combined.csv", combined)
    write_winner_csv(dst_dir / "sail_winner.csv", combined.twa_axis, combined.tws_axis, winner)


if __name__ == "__main__":
    from .__main__ import main as _cli

    raise SystemExit(_cli())
