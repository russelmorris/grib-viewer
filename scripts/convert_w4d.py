"""One-off Outremer 55 .w4d -> canonical CSV polars.

Bundled here so the user has working polar files on disk before the app exists.
This logic moves to src/weather4d/polars_io/ when the app is built.
"""

from __future__ import annotations

import csv
import sys
import zipfile
from pathlib import Path


SAIL_LABELS = {
    "0Main+Jib.csv": "jib",
    "1Main+Spin.csv": "spin",
    "2Main+ASpin.csv": "aspin",
}


def parse_w4d(path: Path) -> dict[str, tuple[list[float], list[float], list[list[float]]]]:
    """Return {sail_label: (twa_axis, tws_axis, matrix)}."""
    out: dict[str, tuple[list[float], list[float], list[list[float]]]] = {}
    with zipfile.ZipFile(path) as zf:
        members = zf.namelist()
        for member in members:
            if member not in SAIL_LABELS:
                raise ValueError(f"Unexpected member in {path.name}: {member}")
            label = SAIL_LABELS[member]
            with zf.open(member) as f:
                text = f.read().decode("utf-8-sig")
            lines = [ln for ln in text.splitlines() if ln.strip()]
            header = [c.strip() for c in lines[0].split(",")]
            if header[0].upper() not in ("TWA/TWS", "TWA\\TWS"):
                raise ValueError(f"Unexpected header in {member}: {header[0]!r}")
            tws_axis = [float(c) for c in header[1:]]
            twa_axis: list[float] = []
            matrix: list[list[float]] = []
            for ln in lines[1:]:
                cells = [c.strip() for c in ln.split(",")]
                twa_axis.append(float(cells[0]))
                row = [float(c) for c in cells[1:]]
                if len(row) != len(tws_axis):
                    raise ValueError(
                        f"Row {cells[0]} in {member} has {len(row)} cells, expected {len(tws_axis)}"
                    )
                matrix.append(row)
            out[label] = (twa_axis, tws_axis, matrix)
    if set(out.keys()) != set(SAIL_LABELS.values()):
        raise ValueError(f"Missing sails. Got {set(out.keys())}")
    return out


def write_polar_csv(
    path: Path, twa_axis: list[float], tws_axis: list[float], matrix: list[list[float]]
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["twa"] + [f"tws_{int(v) if v.is_integer() else v}" for v in tws_axis])
        for twa, row in zip(twa_axis, matrix):
            twa_cell = int(twa) if twa.is_integer() else twa
            w.writerow([twa_cell] + [f"{v:.2f}" for v in row])


def write_winner_csv(
    path: Path,
    twa_axis: list[float],
    tws_axis: list[float],
    winner_matrix: list[list[str]],
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["twa"] + [f"tws_{int(v) if v.is_integer() else v}" for v in tws_axis])
        for twa, row in zip(twa_axis, winner_matrix):
            twa_cell = int(twa) if twa.is_integer() else twa
            w.writerow([twa_cell] + row)


def combine(sails: dict[str, tuple[list[float], list[float], list[list[float]]]]):
    labels = ["jib", "spin", "aspin"]
    ref_twa, ref_tws, _ = sails[labels[0]]
    for lbl in labels[1:]:
        twa, tws, _ = sails[lbl]
        if twa != ref_twa or tws != ref_tws:
            raise ValueError(f"Axis mismatch between {labels[0]} and {lbl}")

    n_rows, n_cols = len(ref_twa), len(ref_tws)
    combined = [[0.0] * n_cols for _ in range(n_rows)]
    winner = [[""] * n_cols for _ in range(n_rows)]
    for i in range(n_rows):
        for j in range(n_cols):
            best_label = labels[0]
            best_val = sails[labels[0]][2][i][j]
            for lbl in labels[1:]:
                v = sails[lbl][2][i][j]
                if v > best_val:
                    best_val = v
                    best_label = lbl
            combined[i][j] = best_val
            winner[i][j] = best_label
    return ref_twa, ref_tws, combined, winner


def main() -> int:
    if len(sys.argv) != 3:
        print("usage: convert_w4d.py <path/to/file.w4d> <output_dir>", file=sys.stderr)
        return 2

    src = Path(sys.argv[1])
    dst = Path(sys.argv[2])

    sails = parse_w4d(src)

    for label, (twa, tws, mat) in sails.items():
        write_polar_csv(dst / f"main+{label}.csv", twa, tws, mat)

    twa, tws, combined, winner = combine(sails)
    write_polar_csv(dst / "combined.csv", twa, tws, combined)
    write_winner_csv(dst / "sail_winner.csv", twa, tws, winner)

    print(f"Wrote per-sail polars + combined + sail_winner to {dst}")
    print(f"  TWA axis: {len(twa)} points, {twa[0]}..{twa[-1]} deg")
    print(f"  TWS axis: {len(tws)} points, {tws[0]}..{tws[-1]} kt")
    sample_max = max(max(r) for r in combined)
    print(f"  Combined max boat speed: {sample_max:.2f} kt")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
