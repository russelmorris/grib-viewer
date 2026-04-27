# Weather4D-GRIB Phase 1 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Ship a desktop GUI that lets a sailor draw a bbox on a map, pick a forecast source/run/variables/horizon, and download server-side-clipped GRIBs to disk with a manifest.

**Architecture:** Python 3.11+ with PySide6 GUI. Map is Leaflet inside a `QWebEngineView` with a `QWebChannel` bridge for bbox state. Five sources behind a common `GribSource` ABC: NOAA GFS, NOAA GFS-Wave, NOAA RTOFS via NOMADS `g2sub`; ECMWF Open Data via `ecmwf-opendata` (post-sliced locally with `cfgrib`); Copernicus CMEMS via `copernicusmarine`. An async `httpx` orchestrator runs 4 concurrent downloads with range-resume, sha256 sidecars, and a per-run `manifest.json`. No fallbacks — failures surface explicitly.

**Tech Stack:** Python 3.11+, `uv`, PySide6 (Qt 6), Leaflet 1.9 + Leaflet.draw (CDN), `httpx[http2]`, `cfgrib`, `xarray`, `eccodes`, `ecmwf-opendata`, `copernicusmarine`, `keyring`, `pytest`, `pytest-asyncio`, `aiohttp` (test server only).

**Spec:** `docs/superpowers/specs/2026-04-27-weather4d-grib-design.md`

---

## File Structure (created across tasks)

```
pyproject.toml                                  # T1
.python-version                                 # T1
README.md                                       # T1
src/weather4d/__init__.py                       # T1
src/weather4d/__main__.py                       # T13
src/weather4d/app.py                            # T13
src/weather4d/config.py                         # T12
src/weather4d/polars_io/__init__.py             # T2
src/weather4d/polars_io/w4d.py                  # T2 (parser), T4 (CLI)
src/weather4d/polars_io/combine.py              # T3
src/weather4d/sources/__init__.py               # T5
src/weather4d/sources/base.py                   # T5
src/weather4d/sources/noaa_gfs.py               # T6
src/weather4d/sources/noaa_gfswave.py           # T7
src/weather4d/sources/noaa_rtofs.py             # T8
src/weather4d/sources/ecmwf_opendata.py         # T9
src/weather4d/sources/copernicus_cmems.py       # T10
src/weather4d/downloader.py                     # T11
src/weather4d/ui/__init__.py                    # T13
src/weather4d/ui/main_window.py                 # T13
src/weather4d/ui/map_view.py                    # T14
src/weather4d/ui/map.html                       # T14
src/weather4d/ui/source_panel.py                # T15
src/weather4d/ui/download_panel.py              # T16
src/weather4d/ui/credentials_dialog.py          # T17
tests/conftest.py                               # T1, extended in T2/T11
tests/fixtures/tiny_gfs.grib2                   # T11 (real bytes, generated once)
tests/test_polars_w4d.py                        # T2
tests/test_polars_combine.py                    # T3
tests/test_sources_base.py                      # T5
tests/test_sources_noaa_gfs.py                  # T6
tests/test_sources_noaa_gfswave.py              # T7
tests/test_sources_noaa_rtofs.py                # T8
tests/test_sources_ecmwf_opendata.py            # T9
tests/test_sources_copernicus_cmems.py          # T10
tests/test_downloader.py                        # T11
tests/test_config.py                            # T12
```

Existing `scripts/convert_w4d.py` is **deleted** in T4 once `python -m weather4d.polars_io.w4d` replaces it.

---

## Task 1: Project scaffolding (uv + pyproject + pytest)

**Files:**
- Create: `pyproject.toml`
- Create: `.python-version`
- Create: `README.md`
- Create: `src/weather4d/__init__.py`
- Create: `tests/__init__.py`
- Create: `tests/conftest.py`
- Create: `tests/test_smoke.py`

- [ ] **Step 1: Write `.python-version`**

```
3.11
```

- [ ] **Step 2: Write `pyproject.toml`**

```toml
[project]
name = "weather4d"
version = "0.1.0"
description = "Desktop GRIB downloader with bbox map selection (Phase 1)"
requires-python = ">=3.11"
dependencies = [
    "PySide6>=6.6",
    "httpx[http2]>=0.27",
    "cfgrib>=0.9.10",
    "xarray>=2024.3",
    "eccodes>=2.34",
    "ecmwf-opendata>=0.3.13",
    "copernicusmarine>=2.0",
    "keyring>=25",
    "platformdirs>=4.2",
]

[project.optional-dependencies]
dev = [
    "pytest>=8",
    "pytest-asyncio>=0.23",
    "aiohttp>=3.9",
    "ruff>=0.4",
]

[project.scripts]
weather4d = "weather4d.__main__:main"

[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"

[tool.hatch.build.targets.wheel]
packages = ["src/weather4d"]

[tool.pytest.ini_options]
asyncio_mode = "auto"
markers = [
    "network: requires internet to a public weather data endpoint",
    "credentials: requires Copernicus credentials in keyring",
]
addopts = "-ra"
testpaths = ["tests"]

[tool.ruff]
line-length = 100
target-version = "py311"
```

- [ ] **Step 3: Write `src/weather4d/__init__.py`**

```python
"""weather4d: desktop GRIB downloader with bbox map selection."""
__version__ = "0.1.0"
```

- [ ] **Step 4: Write `tests/__init__.py`**

```python
```

- [ ] **Step 5: Write `tests/conftest.py`**

```python
"""Shared pytest configuration."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
SEEDS_DIR = REPO_ROOT / "seeds"
DATA_DIR = REPO_ROOT / "data"


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    """Skip @pytest.mark.network when WEATHER4D_NO_NET=1."""
    if os.environ.get("WEATHER4D_NO_NET") == "1":
        skip_net = pytest.mark.skip(reason="WEATHER4D_NO_NET=1")
        for item in items:
            if "network" in item.keywords:
                item.add_marker(skip_net)


@pytest.fixture(scope="session")
def repo_root() -> Path:
    return REPO_ROOT


@pytest.fixture(scope="session")
def seeds_dir() -> Path:
    return SEEDS_DIR


@pytest.fixture(scope="session")
def data_dir() -> Path:
    return DATA_DIR
```

- [ ] **Step 6: Write `tests/test_smoke.py`**

```python
def test_import_package() -> None:
    import weather4d
    assert weather4d.__version__ == "0.1.0"


def test_seed_polar_present(seeds_dir):
    assert (seeds_dir / "outremer 55.w4d").is_file()
```

- [ ] **Step 7: Write `README.md`**

```markdown
# Weather4D-GRIB

Desktop GRIB downloader with bbox map selection. Phase 1: download wind/gusts/precip/CAPE/waves/currents from ECMWF Open Data, NOAA GFS / GFS-Wave / RTOFS, and Copernicus CMEMS.

See `docs/superpowers/specs/` for the design spec.

## Develop

```bash
uv sync --all-extras
uv run pytest -m "not network and not credentials"
uv run python -m weather4d
```

## Tests

- Unit + offline tests: `uv run pytest -m "not network and not credentials"`
- Live network tests (hit real weather servers): `uv run pytest -m network`
- CMEMS tests (need creds in keyring): `uv run pytest -m credentials`
```

- [ ] **Step 8: Sync env and run smoke test**

Run: `uv sync --all-extras`
Run: `uv run pytest tests/test_smoke.py -v`
Expected: 2 passed.

- [ ] **Step 9: Commit**

```bash
git add pyproject.toml .python-version README.md src tests
git commit -m "scaffold: pyproject (uv), package skeleton, smoke tests"
```

---

## Task 2: Polar parser module (`polars_io/w4d.py`)

Move the parser logic from `scripts/convert_w4d.py` into the package, with proper tests against the seed file.

**Files:**
- Create: `src/weather4d/polars_io/__init__.py`
- Create: `src/weather4d/polars_io/w4d.py`
- Create: `tests/test_polars_w4d.py`

- [ ] **Step 1: Write the failing test**

`tests/test_polars_w4d.py`:
```python
from pathlib import Path

from weather4d.polars_io.w4d import parse_w4d


def test_parse_outremer55(seeds_dir: Path) -> None:
    sails = parse_w4d(seeds_dir / "outremer 55.w4d")
    assert set(sails) == {"jib", "spin", "aspin"}
    for label, polar in sails.items():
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
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/test_polars_w4d.py -v`
Expected: FAIL with `ModuleNotFoundError: weather4d.polars_io`

- [ ] **Step 3: Write `src/weather4d/polars_io/__init__.py`**

```python
"""Polar I/O: read .w4d, write canonical CSV polars, combine sails."""
```

- [ ] **Step 4: Implement `src/weather4d/polars_io/w4d.py`**

```python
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
    """Boat-speed (kt) on a TWA (deg) x TWS (kt) grid."""

    twa_axis: list[float]
    tws_axis: list[float]
    matrix: list[list[float]]

    def cell(self, twa: float, tws: float) -> float:
        i = self.twa_axis.index(twa)
        j = self.tws_axis.index(tws)
        return self.matrix[i][j]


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
    return Polar(twa_axis=twa_axis, tws_axis=tws_axis, matrix=matrix)


def write_polar_csv(path: Path, polar: Polar) -> None:
    """Write a single polar as `twa,tws_<v>,...` CSV with 2dp boat speeds."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["twa"] + [_axis_label("tws", v) for v in polar.tws_axis])
        for twa, row in zip(polar.twa_axis, polar.matrix, strict=True):
            w.writerow([_int_if_whole(twa)] + [f"{v:.2f}" for v in row])


def write_winner_csv(
    path: Path, twa_axis: list[float], tws_axis: list[float], winner: list[list[str]]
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
```

- [ ] **Step 5: Run test to verify it passes**

Run: `uv run pytest tests/test_polars_w4d.py -v`
Expected: 3 passed.

- [ ] **Step 6: Commit**

```bash
git add src/weather4d/polars_io tests/test_polars_w4d.py
git commit -m "polars: w4d parser with Polar dataclass and CSV writers"
```

---

## Task 3: Polar combiner (`polars_io/combine.py`)

**Files:**
- Create: `src/weather4d/polars_io/combine.py`
- Create: `tests/test_polars_combine.py`

- [ ] **Step 1: Write the failing test**

`tests/test_polars_combine.py`:
```python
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
            triple = (sails["jib"].matrix[i][j], sails["spin"].matrix[i][j], sails["aspin"].matrix[i][j])
            assert combined.matrix[i][j] == max(triple)
            assert winner[i][j] in {"jib", "spin", "aspin"}
            assert sails[winner[i][j]].matrix[i][j] == combined.matrix[i][j]


def test_combine_axis_mismatch_raises() -> None:
    a = Polar(twa_axis=[0.0, 30.0], tws_axis=[0.0, 10.0], matrix=[[0.0, 1.0], [0.0, 5.0]])
    b = Polar(twa_axis=[0.0, 45.0], tws_axis=[0.0, 10.0], matrix=[[0.0, 1.0], [0.0, 5.0]])
    c = Polar(twa_axis=[0.0, 30.0], tws_axis=[0.0, 10.0], matrix=[[0.0, 1.0], [0.0, 5.0]])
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
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/test_polars_combine.py -v`
Expected: FAIL with `ModuleNotFoundError: weather4d.polars_io.combine`

- [ ] **Step 3: Implement `src/weather4d/polars_io/combine.py`**

```python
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
    combined = [[0.0] * n_cols for _ in range(n_rows)]
    winner = [[""] * n_cols for _ in range(n_rows)]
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
        Polar(twa_axis=ref.twa_axis, tws_axis=ref.tws_axis, matrix=combined),
        winner,
    )
```

- [ ] **Step 4: Run test to verify it passes**

Run: `uv run pytest tests/test_polars_combine.py -v`
Expected: 3 passed.

- [ ] **Step 5: Commit**

```bash
git add src/weather4d/polars_io/combine.py tests/test_polars_combine.py
git commit -m "polars: combine_sails computes max-speed polar + sail winner"
```

---

## Task 4: Polar CLI (`python -m weather4d.polars_io.w4d`) and remove throwaway script

**Files:**
- Modify: `src/weather4d/polars_io/w4d.py` (add `__main__` block + `convert_w4d_file` helper)
- Create: `src/weather4d/polars_io/__main__.py`
- Modify: `tests/test_polars_w4d.py` (add CLI test)
- Delete: `scripts/convert_w4d.py`

- [ ] **Step 1: Write the failing CLI test**

Append to `tests/test_polars_w4d.py`:
```python
import shutil
import subprocess
import sys


def test_cli_converts_outremer(tmp_path, seeds_dir):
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
    expected = {"main+jib.csv", "main+spin.csv", "main+aspin.csv", "combined.csv", "sail_winner.csv"}
    assert {p.name for p in out_dir.iterdir()} == expected
    # combined.csv must contain the known cell
    text = (out_dir / "combined.csv").read_text(encoding="utf-8")
    assert "9.59" in text
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/test_polars_w4d.py::test_cli_converts_outremer -v`
Expected: FAIL with `No module named weather4d.polars_io.__main__` or non-zero exit.

- [ ] **Step 3: Add `convert_w4d_file` to `w4d.py`**

Append to `src/weather4d/polars_io/w4d.py`:
```python
def convert_w4d_file(src: Path, dst_dir: Path) -> None:
    """Read a .w4d, write per-sail + combined + winner CSVs into dst_dir."""
    from .combine import combine_sails

    sails = parse_w4d(src)
    for label, polar in sails.items():
        write_polar_csv(dst_dir / f"main+{label}.csv", polar)
    combined, winner = combine_sails(sails)
    write_polar_csv(dst_dir / "combined.csv", combined)
    write_winner_csv(dst_dir / "sail_winner.csv", combined.twa_axis, combined.tws_axis, winner)
```

- [ ] **Step 4: Create `src/weather4d/polars_io/__main__.py`**

```python
"""CLI entry: python -m weather4d.polars_io.w4d <src.w4d> <dst_dir>."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .w4d import convert_w4d_file


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="weather4d.polars_io.w4d")
    p.add_argument("src", type=Path, help="path to .w4d file")
    p.add_argument("dst", type=Path, help="output directory")
    args = p.parse_args(argv)
    convert_w4d_file(args.src, args.dst)
    print(f"wrote per-sail + combined + sail_winner to {args.dst}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
```

- [ ] **Step 5: Wire `python -m weather4d.polars_io.w4d` to call this**

Append to `src/weather4d/polars_io/w4d.py`:
```python
if __name__ == "__main__":
    from .__main__ import main as _cli

    raise SystemExit(_cli())
```

- [ ] **Step 6: Run test to verify it passes**

Run: `uv run pytest tests/test_polars_w4d.py -v`
Expected: 4 passed.

- [ ] **Step 7: Delete the throwaway script and re-create the canonical outputs**

```bash
rm scripts/convert_w4d.py
rmdir scripts 2>/dev/null || true
uv run python -m weather4d.polars_io.w4d "seeds/outremer 55.w4d" data/polars/outremer_55
git diff --stat data/polars/outremer_55/
```

The diff should be empty (the canonical outputs are byte-identical to what's already committed). If it isn't, the parser drifted — investigate before continuing.

- [ ] **Step 8: Commit**

```bash
git add -u src tests scripts 2>/dev/null
git add src/weather4d/polars_io/__main__.py
git commit -m "polars: CLI entry; retire scripts/convert_w4d.py"
```

---

## Task 5: GribSource ABC and shared types (`sources/base.py`)

**Files:**
- Create: `src/weather4d/sources/__init__.py`
- Create: `src/weather4d/sources/base.py`
- Create: `tests/test_sources_base.py`

- [ ] **Step 1: Write the failing test**

`tests/test_sources_base.py`:
```python
import pytest

from weather4d.sources.base import BBox, FileSpec, GribSource, RunTime, Variable


def test_bbox_validates_lat_lon() -> None:
    BBox(north=10.0, south=-10.0, east=20.0, west=-20.0)
    with pytest.raises(ValueError, match="north"):
        BBox(north=-10.0, south=10.0, east=0.0, west=0.0)
    with pytest.raises(ValueError, match="east"):
        BBox(north=10.0, south=-10.0, east=-20.0, west=20.0)
    with pytest.raises(ValueError, match="latitude"):
        BBox(north=91.0, south=0.0, east=0.0, west=0.0)
    with pytest.raises(ValueError, match="longitude"):
        BBox(north=10.0, south=-10.0, east=181.0, west=0.0)


def test_bbox_folder_name() -> None:
    bb = BBox(north=-10.0, south=-25.0, east=165.0, west=145.0)
    assert bb.folder_name() == "N-10_S-25_E165_W145"


def test_runtime_iso() -> None:
    rt = RunTime(year=2026, month=4, day=27, hour=12)
    assert rt.iso() == "2026-04-27T12:00Z"
    assert rt.folder() == "2026-04-27T12Z"


def test_filespec_target_path(tmp_path) -> None:
    rt = RunTime(2026, 4, 27, 12)
    bb = BBox(-10.0, -25.0, 165.0, 145.0)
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
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/test_sources_base.py -v`
Expected: FAIL with `ModuleNotFoundError: weather4d.sources`

- [ ] **Step 3: Implement `src/weather4d/sources/__init__.py`**

```python
"""GRIB source providers: ECMWF Open Data, NOAA GFS/GFS-Wave/RTOFS, CMEMS."""
```

- [ ] **Step 4: Implement `src/weather4d/sources/base.py`**

```python
"""Common types and the GribSource ABC."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime, timezone
from enum import StrEnum
from pathlib import Path


class Variable(StrEnum):
    WIND10M_U = "wind10m_u"
    WIND10M_V = "wind10m_v"
    GUST10M = "gust10m"
    PRECIP = "precip"
    CAPE = "cape"
    HS = "Hs"
    MWD = "MWD"
    MWP = "MWP"
    U_CURRENT = "u_current"
    V_CURRENT = "v_current"


@dataclass(frozen=True)
class BBox:
    """Geographic bounding box, lat/lon in degrees."""

    north: float
    south: float
    east: float
    west: float

    def __post_init__(self) -> None:
        if not (-90.0 <= self.south <= 90.0 and -90.0 <= self.north <= 90.0):
            raise ValueError("latitude out of range [-90, 90]")
        if not (-180.0 <= self.west <= 180.0 and -180.0 <= self.east <= 180.0):
            raise ValueError("longitude out of range [-180, 180]")
        if self.north <= self.south:
            raise ValueError("north must be > south")
        if self.east <= self.west:
            raise ValueError("east must be > west (no antimeridian crossing in MVP)")

    def folder_name(self) -> str:
        return f"N{_fmt(self.north)}_S{_fmt(self.south)}_E{_fmt(self.east)}_W{_fmt(self.west)}"


def _fmt(v: float) -> str:
    return str(int(v)) if float(v).is_integer() else str(v)


@dataclass(frozen=True)
class RunTime:
    year: int
    month: int
    day: int
    hour: int

    def to_datetime(self) -> datetime:
        return datetime(self.year, self.month, self.day, self.hour, tzinfo=timezone.utc)

    def iso(self) -> str:
        return self.to_datetime().strftime("%Y-%m-%dT%H:00Z")

    def folder(self) -> str:
        return self.to_datetime().strftime("%Y-%m-%dT%HZ")


@dataclass(frozen=True)
class FileSpec:
    """Single download unit."""

    url: str
    variable: Variable
    step_h: int
    target: Path
    headers: dict[str, str] | None = None
    params: dict[str, str] | None = None
    post_slice_bbox: BBox | None = None  # set when source can't subset server-side


class GribSource(ABC):
    """Abstract base for a GRIB provider."""

    name: str  # e.g. "noaa_gfs"
    supported_variables: frozenset[Variable]
    max_horizon_h: int
    valid_step_intervals_h: tuple[int, ...]
    valid_run_hours: tuple[int, ...]

    @abstractmethod
    def latest_run(self) -> RunTime:
        """Return the most recent run available from the upstream."""

    @abstractmethod
    def list_files(
        self,
        bbox: BBox,
        run: RunTime,
        steps_h: list[int],
        variables: list[Variable],
        out_dir: Path,
    ) -> list[FileSpec]:
        """Return the FileSpecs to download for the given request."""
```

- [ ] **Step 5: Run test to verify it passes**

Run: `uv run pytest tests/test_sources_base.py -v`
Expected: 5 passed.

- [ ] **Step 6: Commit**

```bash
git add src/weather4d/sources tests/test_sources_base.py
git commit -m "sources: GribSource ABC + BBox/RunTime/FileSpec/Variable types"
```

---

## Task 6: NOAA GFS source via NOMADS g2sub

**Files:**
- Create: `src/weather4d/sources/noaa_gfs.py`
- Create: `tests/test_sources_noaa_gfs.py`

The g2sub URL pattern (verified at https://nomads.ncep.noaa.gov/) for the 0.25° GFS atmospheric file is:

```
https://nomads.ncep.noaa.gov/cgi-bin/filter_gfs_0p25.pl?
  file=gfs.t{HH}z.pgrb2.0p25.f{FFF}
  &lev_10_m_above_ground=on        # for U/V wind, gusts
  &lev_surface=on                  # for CAPE, gust on some setups
  &lev_entire_atmosphere=on        # for PWAT
  &var_UGRD=on&var_VGRD=on&var_GUST=on&var_APCP=on&var_CAPE=on
  &subregion=
  &leftlon={W}&rightlon={E}&toplat={N}&bottomlat={S}
  &dir=%2Fgfs.{YYYYMMDD}%2F{HH}%2Fatmos
```

Step intervals: `1` for f000–f120, `3` for f123–f384.

- [ ] **Step 1: Write the failing test**

`tests/test_sources_noaa_gfs.py`:
```python
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from weather4d.sources.base import BBox, RunTime, Variable
from weather4d.sources.noaa_gfs import NoaaGfs, valid_steps_for_horizon


def test_valid_steps_for_horizon_under_120() -> None:
    assert valid_steps_for_horizon(horizon_h=12, interval_h=1) == [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12]
    assert valid_steps_for_horizon(horizon_h=12, interval_h=3) == [0, 3, 6, 9, 12]


def test_valid_steps_crosses_120() -> None:
    steps = valid_steps_for_horizon(horizon_h=126, interval_h=3)
    assert steps[-1] == 126
    assert 120 in steps
    assert 123 in steps


def test_valid_steps_rejects_1h_past_120() -> None:
    with pytest.raises(ValueError, match="1h cadence"):
        valid_steps_for_horizon(horizon_h=130, interval_h=1)


def test_list_files_builds_g2sub_urls(tmp_path: Path) -> None:
    src = NoaaGfs()
    bb = BBox(north=-10.0, south=-25.0, east=165.0, west=145.0)
    run = RunTime(2026, 4, 27, 12)
    files = src.list_files(
        bbox=bb,
        run=run,
        steps_h=[0, 3, 6],
        variables=[Variable.WIND10M_U, Variable.WIND10M_V, Variable.GUST10M],
        out_dir=tmp_path,
    )
    # 3 steps * 1 file per step (vars combined into one g2sub call) = 3 files
    assert len(files) == 3
    f0 = files[0]
    assert "filter_gfs_0p25.pl" in f0.url
    assert "file=gfs.t12z.pgrb2.0p25.f000" in f0.url
    assert "var_UGRD=on" in f0.url and "var_VGRD=on" in f0.url and "var_GUST=on" in f0.url
    assert "leftlon=145" in f0.url and "rightlon=165" in f0.url
    assert "toplat=-10" in f0.url and "bottomlat=-25" in f0.url
    assert f0.target.name == "wind10m_u+wind10m_v+gust10m_f000.grib2"


@pytest.mark.network
def test_live_latest_run_is_recent() -> None:
    src = NoaaGfs()
    rt = src.latest_run()
    age_h = (datetime.now(timezone.utc) - rt.to_datetime()).total_seconds() / 3600
    assert 0 <= age_h <= 12, f"latest run unexpectedly stale: {rt.iso()}"


@pytest.mark.network
def test_live_download_one_file(tmp_path: Path) -> None:
    import httpx

    src = NoaaGfs()
    rt = src.latest_run()
    files = src.list_files(
        bbox=BBox(-10.0, -25.0, 165.0, 145.0),
        run=rt,
        steps_h=[0],
        variables=[Variable.WIND10M_U, Variable.WIND10M_V],
        out_dir=tmp_path,
    )
    f = files[0]
    with httpx.stream("GET", f.url, timeout=120.0) as resp:
        resp.raise_for_status()
        f.target.write_bytes(resp.read())
    assert f.target.stat().st_size > 1000
    # First 4 bytes of GRIB2 are "GRIB"
    assert f.target.read_bytes()[:4] == b"GRIB"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/test_sources_noaa_gfs.py -v -m "not network"`
Expected: FAIL with `ModuleNotFoundError`.

- [ ] **Step 3: Implement `src/weather4d/sources/noaa_gfs.py`**

```python
"""NOAA GFS atmospheric (0.25°) via the NOMADS g2sub filter endpoint."""

from __future__ import annotations

import urllib.parse
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx

from .base import BBox, FileSpec, GribSource, RunTime, Variable

_FILTER_URL = "https://nomads.ncep.noaa.gov/cgi-bin/filter_gfs_0p25.pl"
_DIR_LIST_URL = "https://nomads.ncep.noaa.gov/cgi-bin/filter_gfs_0p25.pl"

# variable -> (NOMADS var name, level checkbox)
_VAR_MAP: dict[Variable, tuple[str, str]] = {
    Variable.WIND10M_U: ("UGRD", "lev_10_m_above_ground"),
    Variable.WIND10M_V: ("VGRD", "lev_10_m_above_ground"),
    Variable.GUST10M: ("GUST", "lev_surface"),
    Variable.PRECIP: ("APCP", "lev_surface"),
    Variable.CAPE: ("CAPE", "lev_surface"),
}


def valid_steps_for_horizon(horizon_h: int, interval_h: int) -> list[int]:
    """GFS atmospheric: 1h cadence up to f120, then 3h to f384."""
    if interval_h not in (1, 3, 6):
        raise ValueError(f"interval_h must be 1, 3, or 6; got {interval_h}")
    if interval_h == 1 and horizon_h > 120:
        raise ValueError("GFS only supports 1h cadence up to f120; reduce horizon or pick 3h")
    if horizon_h < 0 or horizon_h > 384:
        raise ValueError("horizon_h must be in [0, 384]")
    steps: list[int] = []
    for h in range(0, min(horizon_h, 120) + 1, interval_h):
        steps.append(h)
    if horizon_h > 120 and interval_h in (1, 3):
        # past 120, only 3h cadence is published
        cadence = 3
        h = 123 if interval_h == 1 else 123
        # if interval_h == 3, last value in steps is a multiple of 3 already
        start = (steps[-1] + cadence) if steps else 123
        for h in range(start, horizon_h + 1, cadence):
            steps.append(h)
    return steps


class NoaaGfs(GribSource):
    name = "noaa_gfs"
    supported_variables = frozenset(_VAR_MAP)
    max_horizon_h = 384
    valid_step_intervals_h = (1, 3, 6)
    valid_run_hours = (0, 6, 12, 18)

    def latest_run(self) -> RunTime:
        """Probe the NOMADS index for the most recent run with at least f000 published."""
        now = datetime.now(timezone.utc)
        # Runs publish ~3h45 after run time. Walk back through valid hours.
        candidate = now.replace(minute=0, second=0, microsecond=0)
        # Snap to nearest valid run hour <= now
        while candidate.hour not in self.valid_run_hours:
            candidate -= timedelta(hours=1)
        for _ in range(8):  # check up to 48h back
            if self._run_has_f000(candidate):
                return RunTime(candidate.year, candidate.month, candidate.day, candidate.hour)
            candidate -= timedelta(hours=6)
        raise RuntimeError("No GFS run with f000 found in the last 48h")

    def _run_has_f000(self, dt: datetime) -> bool:
        params = {
            "file": f"gfs.t{dt.hour:02d}z.pgrb2.0p25.f000",
            "dir": f"/gfs.{dt.strftime('%Y%m%d')}/{dt.hour:02d}/atmos",
        }
        try:
            r = httpx.head(_DIR_LIST_URL, params=params, timeout=15.0)
            return r.status_code == 200
        except httpx.HTTPError:
            return False

    def list_files(
        self,
        bbox: BBox,
        run: RunTime,
        steps_h: list[int],
        variables: list[Variable],
        out_dir: Path,
    ) -> list[FileSpec]:
        unsupported = set(variables) - self.supported_variables
        if unsupported:
            raise ValueError(f"NoaaGfs does not provide: {sorted(unsupported)}")
        run_dir = out_dir / self.name / run.folder() / bbox.folder_name()
        run_dir.mkdir(parents=True, exist_ok=True)

        # Group all variables into one g2sub request per step (server allows multi-var).
        var_names = sorted({_VAR_MAP[v][0] for v in variables})
        levels = sorted({_VAR_MAP[v][1] for v in variables})
        var_label = "+".join(v.value for v in variables)

        files: list[FileSpec] = []
        for step in steps_h:
            params: dict[str, str] = {
                "file": f"gfs.t{run.hour:02d}z.pgrb2.0p25.f{step:03d}",
                "dir": f"/gfs.{run.to_datetime().strftime('%Y%m%d')}/{run.hour:02d}/atmos",
                "subregion": "",
                "leftlon": _fmt(bbox.west),
                "rightlon": _fmt(bbox.east),
                "toplat": _fmt(bbox.north),
                "bottomlat": _fmt(bbox.south),
            }
            for var in var_names:
                params[f"var_{var}"] = "on"
            for lev in levels:
                params[lev] = "on"
            url = _FILTER_URL + "?" + urllib.parse.urlencode(params, safe="/")
            target = run_dir / f"{var_label}_f{step:03d}.grib2"
            files.append(
                FileSpec(
                    url=url,
                    variable=variables[0],
                    step_h=step,
                    target=target,
                )
            )
        return files


def _fmt(v: float) -> str:
    return str(int(v)) if float(v).is_integer() else str(v)
```

- [ ] **Step 4: Run offline tests**

Run: `uv run pytest tests/test_sources_noaa_gfs.py -v -m "not network"`
Expected: 4 passed (`valid_steps_*` x 3, `list_files_builds_g2sub_urls`).

- [ ] **Step 5: Run live network tests**

Run: `uv run pytest tests/test_sources_noaa_gfs.py -v -m network`
Expected: 2 passed; downloaded file starts with `b"GRIB"`. If NOMADS is rate-limiting, retry once.

- [ ] **Step 6: Commit**

```bash
git add src/weather4d/sources/noaa_gfs.py tests/test_sources_noaa_gfs.py
git commit -m "sources: NOAA GFS via NOMADS g2sub (atmospheric 0.25)"
```

---

## Task 7: NOAA GFS-Wave source

**Files:**
- Create: `src/weather4d/sources/noaa_gfswave.py`
- Create: `tests/test_sources_noaa_gfswave.py`

NOMADS endpoint: `https://nomads.ncep.noaa.gov/cgi-bin/filter_gfswave.pl`. File: `gfswave.t{HH}z.global.0p25.f{FFF}.grib2`. Vars: `HTSGW` (Hs), `MWPER` (mean wave period), `MWDIR` (mean wave direction). Cadence: 1h to f120 then 3h to f384. Dir: `/gfs.{YYYYMMDD}/{HH}/wave/gridded`.

- [ ] **Step 1: Write the failing test**

`tests/test_sources_noaa_gfswave.py`:
```python
from pathlib import Path

import pytest

from weather4d.sources.base import BBox, RunTime, Variable
from weather4d.sources.noaa_gfswave import NoaaGfsWave


def test_list_files_url_and_target(tmp_path: Path) -> None:
    src = NoaaGfsWave()
    files = src.list_files(
        bbox=BBox(-10.0, -25.0, 165.0, 145.0),
        run=RunTime(2026, 4, 27, 12),
        steps_h=[0, 3],
        variables=[Variable.HS, Variable.MWD, Variable.MWP],
        out_dir=tmp_path,
    )
    assert len(files) == 2
    assert "filter_gfswave.pl" in files[0].url
    assert "gfswave.t12z.global.0p25.f000.grib2" in files[0].url
    assert "var_HTSGW=on" in files[0].url
    assert "var_MWDIR=on" in files[0].url
    assert "var_MWPER=on" in files[0].url
    assert files[0].target.name == "Hs+MWD+MWP_f000.grib2"


def test_unsupported_var_raises(tmp_path: Path) -> None:
    src = NoaaGfsWave()
    with pytest.raises(ValueError, match="does not provide"):
        src.list_files(
            bbox=BBox(-10.0, -25.0, 165.0, 145.0),
            run=RunTime(2026, 4, 27, 12),
            steps_h=[0],
            variables=[Variable.WIND10M_U],
            out_dir=tmp_path,
        )


@pytest.mark.network
def test_live_download_wave(tmp_path: Path) -> None:
    import httpx

    src = NoaaGfsWave()
    rt = src.latest_run()
    files = src.list_files(
        bbox=BBox(-10.0, -25.0, 165.0, 145.0),
        run=rt,
        steps_h=[0],
        variables=[Variable.HS],
        out_dir=tmp_path,
    )
    with httpx.stream("GET", files[0].url, timeout=120.0) as resp:
        resp.raise_for_status()
        files[0].target.write_bytes(resp.read())
    assert files[0].target.read_bytes()[:4] == b"GRIB"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/test_sources_noaa_gfswave.py -v -m "not network"`
Expected: FAIL with import error.

- [ ] **Step 3: Implement `src/weather4d/sources/noaa_gfswave.py`**

```python
"""NOAA GFS-Wave (0.25°) via NOMADS g2sub."""

from __future__ import annotations

import urllib.parse
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx

from .base import BBox, FileSpec, GribSource, RunTime, Variable

_FILTER_URL = "https://nomads.ncep.noaa.gov/cgi-bin/filter_gfswave.pl"

_VAR_MAP: dict[Variable, str] = {
    Variable.HS: "HTSGW",
    Variable.MWD: "MWDIR",
    Variable.MWP: "MWPER",
}


class NoaaGfsWave(GribSource):
    name = "noaa_gfswave"
    supported_variables = frozenset(_VAR_MAP)
    max_horizon_h = 384
    valid_step_intervals_h = (1, 3, 6)
    valid_run_hours = (0, 6, 12, 18)

    def latest_run(self) -> RunTime:
        now = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)
        while now.hour not in self.valid_run_hours:
            now -= timedelta(hours=1)
        for _ in range(8):
            params = {
                "file": f"gfswave.t{now.hour:02d}z.global.0p25.f000.grib2",
                "dir": f"/gfs.{now.strftime('%Y%m%d')}/{now.hour:02d}/wave/gridded",
            }
            try:
                if httpx.head(_FILTER_URL, params=params, timeout=15.0).status_code == 200:
                    return RunTime(now.year, now.month, now.day, now.hour)
            except httpx.HTTPError:
                pass
            now -= timedelta(hours=6)
        raise RuntimeError("No GFS-Wave run with f000 found in the last 48h")

    def list_files(
        self,
        bbox: BBox,
        run: RunTime,
        steps_h: list[int],
        variables: list[Variable],
        out_dir: Path,
    ) -> list[FileSpec]:
        unsupported = set(variables) - self.supported_variables
        if unsupported:
            raise ValueError(f"NoaaGfsWave does not provide: {sorted(unsupported)}")
        run_dir = out_dir / self.name / run.folder() / bbox.folder_name()
        run_dir.mkdir(parents=True, exist_ok=True)
        var_label = "+".join(v.value for v in variables)
        var_names = sorted({_VAR_MAP[v] for v in variables})

        files: list[FileSpec] = []
        for step in steps_h:
            params: dict[str, str] = {
                "file": f"gfswave.t{run.hour:02d}z.global.0p25.f{step:03d}.grib2",
                "dir": f"/gfs.{run.to_datetime().strftime('%Y%m%d')}/{run.hour:02d}/wave/gridded",
                "subregion": "",
                "leftlon": _fmt(bbox.west),
                "rightlon": _fmt(bbox.east),
                "toplat": _fmt(bbox.north),
                "bottomlat": _fmt(bbox.south),
            }
            for var in var_names:
                params[f"var_{var}"] = "on"
            url = _FILTER_URL + "?" + urllib.parse.urlencode(params, safe="/")
            files.append(
                FileSpec(
                    url=url,
                    variable=variables[0],
                    step_h=step,
                    target=run_dir / f"{var_label}_f{step:03d}.grib2",
                )
            )
        return files


def _fmt(v: float) -> str:
    return str(int(v)) if float(v).is_integer() else str(v)
```

- [ ] **Step 4: Run tests**

Run: `uv run pytest tests/test_sources_noaa_gfswave.py -v -m "not network"`
Expected: 2 passed.
Run: `uv run pytest tests/test_sources_noaa_gfswave.py -v -m network`
Expected: 1 passed.

- [ ] **Step 5: Commit**

```bash
git add src/weather4d/sources/noaa_gfswave.py tests/test_sources_noaa_gfswave.py
git commit -m "sources: NOAA GFS-Wave via NOMADS g2sub"
```

---

## Task 8: NOAA RTOFS source (currents)

**Files:**
- Create: `src/weather4d/sources/noaa_rtofs.py`
- Create: `tests/test_sources_noaa_rtofs.py`

NOMADS endpoint: `https://nomads.ncep.noaa.gov/cgi-bin/filter_rtofs_2dgrib.pl`. File pattern: `rtofs_glo_2ds_f{FFF}_prog.grib2`. Single 00Z run/day. Dir: `/rtofs.{YYYYMMDD}`. Vars `UOGRD` (u), `VOGRD` (v), level `lev_1_m_below_sea_level` (surface). Cadence 3h to f192.

- [ ] **Step 1: Write the failing test**

`tests/test_sources_noaa_rtofs.py`:
```python
from pathlib import Path

import pytest

from weather4d.sources.base import BBox, RunTime, Variable
from weather4d.sources.noaa_rtofs import NoaaRtofs


def test_list_files_url(tmp_path: Path) -> None:
    src = NoaaRtofs()
    files = src.list_files(
        bbox=BBox(-10.0, -25.0, 165.0, 145.0),
        run=RunTime(2026, 4, 27, 0),
        steps_h=[0, 3, 6],
        variables=[Variable.U_CURRENT, Variable.V_CURRENT],
        out_dir=tmp_path,
    )
    assert len(files) == 3
    assert "filter_rtofs_2dgrib.pl" in files[0].url
    assert "rtofs_glo_2ds_f000_prog.grib2" in files[0].url
    assert "var_UOGRD=on" in files[0].url
    assert "var_VOGRD=on" in files[0].url
    assert files[0].target.name == "u_current+v_current_f000.grib2"


def test_only_00z_run() -> None:
    src = NoaaRtofs()
    assert src.valid_run_hours == (0,)


def test_unsupported_var(tmp_path: Path) -> None:
    src = NoaaRtofs()
    with pytest.raises(ValueError, match="does not provide"):
        src.list_files(
            bbox=BBox(-10.0, -25.0, 165.0, 145.0),
            run=RunTime(2026, 4, 27, 0),
            steps_h=[0],
            variables=[Variable.WIND10M_U],
            out_dir=tmp_path,
        )


@pytest.mark.network
def test_live_download_currents(tmp_path: Path) -> None:
    import httpx

    src = NoaaRtofs()
    rt = src.latest_run()
    files = src.list_files(
        bbox=BBox(-10.0, -25.0, 165.0, 145.0),
        run=rt,
        steps_h=[0],
        variables=[Variable.U_CURRENT, Variable.V_CURRENT],
        out_dir=tmp_path,
    )
    with httpx.stream("GET", files[0].url, timeout=180.0) as resp:
        resp.raise_for_status()
        files[0].target.write_bytes(resp.read())
    assert files[0].target.read_bytes()[:4] == b"GRIB"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/test_sources_noaa_rtofs.py -v -m "not network"`
Expected: FAIL with import error.

- [ ] **Step 3: Implement `src/weather4d/sources/noaa_rtofs.py`**

```python
"""NOAA RTOFS surface currents via NOMADS g2sub."""

from __future__ import annotations

import urllib.parse
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx

from .base import BBox, FileSpec, GribSource, RunTime, Variable

_FILTER_URL = "https://nomads.ncep.noaa.gov/cgi-bin/filter_rtofs_2dgrib.pl"

_VAR_MAP: dict[Variable, str] = {
    Variable.U_CURRENT: "UOGRD",
    Variable.V_CURRENT: "VOGRD",
}


class NoaaRtofs(GribSource):
    name = "noaa_rtofs"
    supported_variables = frozenset(_VAR_MAP)
    max_horizon_h = 192
    valid_step_intervals_h = (3, 6)
    valid_run_hours = (0,)

    def latest_run(self) -> RunTime:
        now = datetime.now(timezone.utc)
        candidate = now.replace(hour=0, minute=0, second=0, microsecond=0)
        for _ in range(3):
            params = {
                "file": "rtofs_glo_2ds_f000_prog.grib2",
                "dir": f"/rtofs.{candidate.strftime('%Y%m%d')}",
            }
            try:
                if httpx.head(_FILTER_URL, params=params, timeout=15.0).status_code == 200:
                    return RunTime(candidate.year, candidate.month, candidate.day, 0)
            except httpx.HTTPError:
                pass
            candidate -= timedelta(days=1)
        raise RuntimeError("No RTOFS run with f000 found in the last 3 days")

    def list_files(
        self,
        bbox: BBox,
        run: RunTime,
        steps_h: list[int],
        variables: list[Variable],
        out_dir: Path,
    ) -> list[FileSpec]:
        unsupported = set(variables) - self.supported_variables
        if unsupported:
            raise ValueError(f"NoaaRtofs does not provide: {sorted(unsupported)}")
        run_dir = out_dir / self.name / run.folder() / bbox.folder_name()
        run_dir.mkdir(parents=True, exist_ok=True)
        var_label = "+".join(v.value for v in variables)
        var_names = sorted({_VAR_MAP[v] for v in variables})

        files: list[FileSpec] = []
        for step in steps_h:
            params: dict[str, str] = {
                "file": f"rtofs_glo_2ds_f{step:03d}_prog.grib2",
                "dir": f"/rtofs.{run.to_datetime().strftime('%Y%m%d')}",
                "subregion": "",
                "leftlon": _fmt(bbox.west),
                "rightlon": _fmt(bbox.east),
                "toplat": _fmt(bbox.north),
                "bottomlat": _fmt(bbox.south),
                "lev_1_m_below_sea_level": "on",
            }
            for var in var_names:
                params[f"var_{var}"] = "on"
            url = _FILTER_URL + "?" + urllib.parse.urlencode(params, safe="/")
            files.append(
                FileSpec(
                    url=url,
                    variable=variables[0],
                    step_h=step,
                    target=run_dir / f"{var_label}_f{step:03d}.grib2",
                )
            )
        return files


def _fmt(v: float) -> str:
    return str(int(v)) if float(v).is_integer() else str(v)
```

- [ ] **Step 4: Run tests**

Run: `uv run pytest tests/test_sources_noaa_rtofs.py -v -m "not network"`
Expected: 3 passed.
Run: `uv run pytest tests/test_sources_noaa_rtofs.py -v -m network`
Expected: 1 passed.

- [ ] **Step 5: Commit**

```bash
git add src/weather4d/sources/noaa_rtofs.py tests/test_sources_noaa_rtofs.py
git commit -m "sources: NOAA RTOFS surface currents via NOMADS g2sub"
```

---

## Task 9: ECMWF Open Data source (with post-slice)

**Files:**
- Create: `src/weather4d/sources/ecmwf_opendata.py`
- Create: `tests/test_sources_ecmwf_opendata.py`

`ecmwf-opendata` Python client builds the URLs for us; we then locally slice with `cfgrib`/`xarray` because the free endpoint doesn't subset server-side.

- [ ] **Step 1: Write the failing test**

`tests/test_sources_ecmwf_opendata.py`:
```python
from pathlib import Path

import pytest

from weather4d.sources.base import BBox, RunTime, Variable
from weather4d.sources.ecmwf_opendata import EcmwfOpenData


def test_list_files_marks_post_slice(tmp_path: Path) -> None:
    src = EcmwfOpenData()
    bb = BBox(-10.0, -25.0, 165.0, 145.0)
    files = src.list_files(
        bbox=bb,
        run=RunTime(2026, 4, 27, 0),
        steps_h=[0, 3],
        variables=[Variable.WIND10M_U, Variable.WIND10M_V, Variable.GUST10M],
        out_dir=tmp_path,
    )
    assert len(files) == 2
    for f in files:
        assert f.post_slice_bbox == bb
        assert f.url.startswith("https://data.ecmwf.int/forecasts/")


def test_horizon_clamped() -> None:
    src = EcmwfOpenData()
    assert src.max_horizon_h == 144


@pytest.mark.network
def test_live_download_and_postslice(tmp_path: Path) -> None:
    import httpx
    import xarray as xr

    from weather4d.sources.ecmwf_opendata import postslice_to_bbox

    src = EcmwfOpenData()
    rt = src.latest_run()
    bb = BBox(-10.0, -25.0, 165.0, 145.0)
    files = src.list_files(
        bbox=bb,
        run=rt,
        steps_h=[0],
        variables=[Variable.WIND10M_U, Variable.WIND10M_V],
        out_dir=tmp_path,
    )
    f = files[0]
    with httpx.stream("GET", f.url, timeout=300.0, follow_redirects=True) as resp:
        resp.raise_for_status()
        f.target.write_bytes(resp.read())
    assert f.target.read_bytes()[:4] == b"GRIB"

    sliced_size_before = f.target.stat().st_size
    postslice_to_bbox(f.target, bb)
    sliced_size_after = f.target.stat().st_size
    assert sliced_size_after < sliced_size_before, "post-slice should reduce file size"
    ds = xr.open_dataset(f.target, engine="cfgrib")
    lats = ds["latitude"].values
    lons = ds["longitude"].values
    assert lats.min() >= bb.south - 0.25 and lats.max() <= bb.north + 0.25
    # ECMWF uses 0..360 lon convention sometimes — handle either
    if lons.min() > 180:
        lons = lons - 360
    assert lons.min() >= bb.west - 0.25 and lons.max() <= bb.east + 0.25
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/test_sources_ecmwf_opendata.py -v -m "not network"`
Expected: FAIL with import error.

- [ ] **Step 3: Implement `src/weather4d/sources/ecmwf_opendata.py`**

```python
"""ECMWF Open Data (HRES 0.25°) via the official `ecmwf-opendata` client.

Free endpoint has no server-side bbox; we mark each FileSpec with `post_slice_bbox`
so the downloader will trim with cfgrib/xarray after the file lands.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

import xarray as xr
from ecmwf.opendata import Client

from .base import BBox, FileSpec, GribSource, RunTime, Variable

# variable -> (param shortName, levtype, levelist)
_VAR_MAP: dict[Variable, tuple[str, str, list[int] | None]] = {
    Variable.WIND10M_U: ("10u", "sfc", None),
    Variable.WIND10M_V: ("10v", "sfc", None),
    Variable.GUST10M: ("10fg", "sfc", None),
    Variable.PRECIP: ("tp", "sfc", None),
    Variable.CAPE: ("cape", "sfc", None),
}


class EcmwfOpenData(GribSource):
    name = "ecmwf_opendata"
    supported_variables = frozenset(_VAR_MAP)
    max_horizon_h = 144
    valid_step_intervals_h = (3, 6)
    valid_run_hours = (0, 6, 12, 18)

    def __init__(self) -> None:
        self._client = Client(source="ecmwf", model="ifs", resol="0p25")

    def latest_run(self) -> RunTime:
        # ecmwf-opendata client computes the latest run for the given resolution.
        latest = self._client.latest()
        return RunTime(latest.year, latest.month, latest.day, latest.hour)

    def list_files(
        self,
        bbox: BBox,
        run: RunTime,
        steps_h: list[int],
        variables: list[Variable],
        out_dir: Path,
    ) -> list[FileSpec]:
        unsupported = set(variables) - self.supported_variables
        if unsupported:
            raise ValueError(f"EcmwfOpenData does not provide: {sorted(unsupported)}")
        run_dir = out_dir / self.name / run.folder() / bbox.folder_name()
        run_dir.mkdir(parents=True, exist_ok=True)
        var_label = "+".join(v.value for v in variables)
        params = sorted({_VAR_MAP[v][0] for v in variables})

        # Use _client.urls() to get the actual URL list for the request without downloading.
        files: list[FileSpec] = []
        for step in steps_h:
            urls = self._client.urls(
                date=run.to_datetime().strftime("%Y%m%d"),
                time=run.hour,
                step=step,
                stream="oper",
                type="fc",
                param=params,
                levtype="sfc",
            )
            if not urls:
                raise RuntimeError(f"ECMWF returned no URL for run={run.iso()} step={step}")
            target = run_dir / f"{var_label}_f{step:03d}.grib2"
            files.append(
                FileSpec(
                    url=urls[0],
                    variable=variables[0],
                    step_h=step,
                    target=target,
                    post_slice_bbox=bbox,
                )
            )
        return files


def postslice_to_bbox(grib_path: Path, bbox: BBox) -> None:
    """Open a downloaded GRIB, slice to bbox, write back to the same path."""
    ds = xr.open_dataset(grib_path, engine="cfgrib")
    lons = ds["longitude"]
    # Normalize bbox to the file's longitude convention
    if float(lons.min()) >= 0 and bbox.west < 0:
        west = bbox.west + 360
        east = bbox.east + 360
    else:
        west, east = bbox.west, bbox.east
    sliced = ds.sel(
        latitude=slice(bbox.north, bbox.south),  # ECMWF stores N->S
        longitude=slice(west, east),
    )
    tmp = grib_path.with_suffix(grib_path.suffix + ".sliced")
    # cfgrib does not write GRIB; write NetCDF beside, replace .grib2 → .nc atomically
    nc_path = grib_path.with_suffix(".nc")
    sliced.to_netcdf(tmp.with_suffix(".nc"))
    nc_path.unlink(missing_ok=True)
    tmp.with_suffix(".nc").rename(nc_path)
    grib_path.unlink()
```

> **Note for the engineer:** `cfgrib` is read-only — there is no GRIB *writer* in the Python ecosystem outside of `eccodes` C bindings, which are awkward to call. The pragmatic choice is to slice and persist the result as a sibling NetCDF, deleting the original full GRIB. The `manifest.json` records the actual on-disk filename (with `.nc`) so external tools can still find it. Document this in the README under "ECMWF outputs".

- [ ] **Step 4: Update README to mention ECMWF .nc output**

Modify: `README.md` — add section after "Develop":

```markdown
## ECMWF Open Data outputs

The ECMWF Open Data free endpoint does not support server-side bbox. The downloader fetches the full global GRIB, slices it locally with `cfgrib`+`xarray`, and writes the sliced result as **NetCDF** (`.nc`) — the GRIB writer is not available in the Python ecosystem. NOAA / Copernicus outputs remain as `.grib2` / `.nc` per their respective servers.
```

- [ ] **Step 5: Run tests**

Run: `uv run pytest tests/test_sources_ecmwf_opendata.py -v -m "not network"`
Expected: 2 passed.
Run: `uv run pytest tests/test_sources_ecmwf_opendata.py -v -m network`
Expected: 1 passed (slow — full global GRIB download).

- [ ] **Step 6: Commit**

```bash
git add src/weather4d/sources/ecmwf_opendata.py tests/test_sources_ecmwf_opendata.py README.md
git commit -m "sources: ECMWF Open Data with cfgrib post-slice to NetCDF"
```

---

## Task 10: Copernicus CMEMS source (currents)

**Files:**
- Create: `src/weather4d/sources/copernicus_cmems.py`
- Create: `tests/test_sources_copernicus_cmems.py`

The `copernicusmarine` client doesn't expose URLs directly — its `subset` mode runs a server-side bbox+time slice and downloads NetCDF. We treat this source as "the GribSource yields FileSpecs whose `url` is the dataset id and whose `post_slice_bbox` is unused; the downloader special-cases `name == "copernicus_cmems"` and calls the client".

That's a leaky abstraction. The cleaner fix is to widen the FileSpec into a sealed type, but for MVP we keep one ABC and add an optional `cmems_request: dict | None` field. Update `base.py` once.

- [ ] **Step 1: Modify `src/weather4d/sources/base.py` — add CMEMS request field to FileSpec**

In the `FileSpec` dataclass, add:
```python
    cmems_request: dict | None = None  # set when the downloader must use copernicusmarine
```

The full updated FileSpec block:
```python
@dataclass(frozen=True)
class FileSpec:
    """Single download unit."""

    url: str
    variable: Variable
    step_h: int
    target: Path
    headers: dict[str, str] | None = None
    params: dict[str, str] | None = None
    post_slice_bbox: BBox | None = None
    cmems_request: dict | None = None
```

- [ ] **Step 2: Re-run base test to confirm no regression**

Run: `uv run pytest tests/test_sources_base.py -v`
Expected: 5 passed.

- [ ] **Step 3: Write the failing CMEMS test**

`tests/test_sources_copernicus_cmems.py`:
```python
from pathlib import Path

import pytest

from weather4d.sources.base import BBox, RunTime, Variable
from weather4d.sources.copernicus_cmems import CopernicusCmems


def test_list_files_marks_cmems_request(tmp_path: Path) -> None:
    src = CopernicusCmems()
    bb = BBox(-10.0, -25.0, 165.0, 145.0)
    files = src.list_files(
        bbox=bb,
        run=RunTime(2026, 4, 27, 0),
        steps_h=[0, 24, 48],
        variables=[Variable.U_CURRENT, Variable.V_CURRENT],
        out_dir=tmp_path,
    )
    # CMEMS subset is one request per (run-day, variable-set), not per step.
    assert len(files) == 1
    f = files[0]
    assert f.cmems_request is not None
    req = f.cmems_request
    assert req["dataset_id"] == "cmems_mod_glo_phy-cur_anfc_0.083deg_PT6H-i"
    assert req["variables"] == ["uo", "vo"]
    assert req["minimum_longitude"] == bb.west
    assert req["maximum_longitude"] == bb.east
    assert req["minimum_latitude"] == bb.south
    assert req["maximum_latitude"] == bb.north


def test_unsupported_var(tmp_path: Path) -> None:
    src = CopernicusCmems()
    with pytest.raises(ValueError, match="does not provide"):
        src.list_files(
            bbox=BBox(-10.0, -25.0, 165.0, 145.0),
            run=RunTime(2026, 4, 27, 0),
            steps_h=[0],
            variables=[Variable.WIND10M_U],
            out_dir=tmp_path,
        )


@pytest.mark.credentials
@pytest.mark.network
def test_live_subset_downloads_nc(tmp_path: Path) -> None:
    import os
    import copernicusmarine

    if not (os.environ.get("CMEMS_USERNAME") and os.environ.get("CMEMS_PASSWORD")):
        pytest.skip("set CMEMS_USERNAME/CMEMS_PASSWORD env vars")

    src = CopernicusCmems()
    rt = src.latest_run()
    bb = BBox(-10.0, -25.0, 165.0, 145.0)
    files = src.list_files(
        bbox=bb,
        run=rt,
        steps_h=[0, 6],
        variables=[Variable.U_CURRENT, Variable.V_CURRENT],
        out_dir=tmp_path,
    )
    req = dict(files[0].cmems_request)
    req["output_filename"] = files[0].target.name
    req["output_directory"] = str(files[0].target.parent)
    req["username"] = os.environ["CMEMS_USERNAME"]
    req["password"] = os.environ["CMEMS_PASSWORD"]
    copernicusmarine.subset(**req)
    assert files[0].target.exists()
    assert files[0].target.stat().st_size > 1000
```

- [ ] **Step 4: Implement `src/weather4d/sources/copernicus_cmems.py`**

```python
"""Copernicus Marine global currents — analysis + forecast, surface."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

from .base import BBox, FileSpec, GribSource, RunTime, Variable

# Global Ocean Physics Analysis & Forecast, surface currents, 6-hourly instantaneous.
_DATASET_ID = "cmems_mod_glo_phy-cur_anfc_0.083deg_PT6H-i"

_VAR_MAP: dict[Variable, str] = {
    Variable.U_CURRENT: "uo",
    Variable.V_CURRENT: "vo",
}


class CopernicusCmems(GribSource):
    name = "copernicus_cmems"
    supported_variables = frozenset(_VAR_MAP)
    max_horizon_h = 240  # 10-day forecast for this dataset
    valid_step_intervals_h = (6,)
    valid_run_hours = (0,)

    def latest_run(self) -> RunTime:
        # CMEMS analysis updates daily ~12:00 UTC. We use today's 00Z as the run anchor.
        now = datetime.now(timezone.utc)
        return RunTime(now.year, now.month, now.day, 0)

    def list_files(
        self,
        bbox: BBox,
        run: RunTime,
        steps_h: list[int],
        variables: list[Variable],
        out_dir: Path,
    ) -> list[FileSpec]:
        unsupported = set(variables) - self.supported_variables
        if unsupported:
            raise ValueError(f"CopernicusCmems does not provide: {sorted(unsupported)}")
        run_dir = out_dir / self.name / run.folder() / bbox.folder_name()
        run_dir.mkdir(parents=True, exist_ok=True)
        var_label = "+".join(v.value for v in variables)
        cmems_vars = [_VAR_MAP[v] for v in variables]

        start = run.to_datetime() + timedelta(hours=min(steps_h))
        end = run.to_datetime() + timedelta(hours=max(steps_h))
        target = run_dir / f"{var_label}_f{min(steps_h):03d}-f{max(steps_h):03d}.nc"
        request = {
            "dataset_id": _DATASET_ID,
            "variables": cmems_vars,
            "minimum_longitude": bbox.west,
            "maximum_longitude": bbox.east,
            "minimum_latitude": bbox.south,
            "maximum_latitude": bbox.north,
            "minimum_depth": 0.0,
            "maximum_depth": 1.0,
            "start_datetime": start.strftime("%Y-%m-%dT%H:%M:%S"),
            "end_datetime": end.strftime("%Y-%m-%dT%H:%M:%S"),
        }
        return [
            FileSpec(
                url=f"cmems://{_DATASET_ID}",
                variable=variables[0],
                step_h=min(steps_h),
                target=target,
                cmems_request=request,
            )
        ]
```

- [ ] **Step 5: Run tests**

Run: `uv run pytest tests/test_sources_copernicus_cmems.py -v -m "not network"`
Expected: 2 passed.

- [ ] **Step 6: Commit**

```bash
git add src/weather4d/sources/copernicus_cmems.py tests/test_sources_copernicus_cmems.py src/weather4d/sources/base.py
git commit -m "sources: Copernicus CMEMS surface currents (single subset request)"
```

---

## Task 11: Async downloader orchestrator + manifest

**Files:**
- Create: `src/weather4d/downloader.py`
- Create: `tests/test_downloader.py`
- Create: `tests/fixtures/.gitkeep`
- Create: `tests/fixtures/sample.grib2` (real bytes, generated once — see step 1)

- [ ] **Step 1: Generate the test fixture (one-time)**

Run this once and commit the result:
```bash
mkdir -p tests/fixtures
uv run python -c "
import httpx
url = (
    'https://nomads.ncep.noaa.gov/cgi-bin/filter_gfs_0p25.pl'
    '?file=gfs.t00z.pgrb2.0p25.f000'
    '&lev_10_m_above_ground=on&var_UGRD=on&var_VGRD=on'
    '&subregion=&leftlon=145&rightlon=150&toplat=-10&bottomlat=-15'
    '&dir=/gfs.' + __import__('datetime').datetime.utcnow().strftime('%Y%m%d') + '/00/atmos'
)
r = httpx.get(url, timeout=120.0)
r.raise_for_status()
open('tests/fixtures/sample.grib2', 'wb').write(r.content)
print('wrote', len(r.content), 'bytes')
"
test "$(head -c 4 tests/fixtures/sample.grib2)" = "GRIB"
```

If that fails because today's run isn't published yet, replace `gfs.tHHz` with the previous run.

```bash
git add tests/fixtures/sample.grib2
git commit -m "test: real GRIB fixture (small bbox UGRD/VGRD, one step)"
```

- [ ] **Step 2: Write the failing downloader test**

`tests/test_downloader.py`:
```python
from __future__ import annotations

import asyncio
import hashlib
import json
import socket
from pathlib import Path

import pytest
from aiohttp import web

from weather4d.downloader import DownloadOrchestrator
from weather4d.sources.base import BBox, FileSpec, RunTime, Variable


@pytest.fixture
def fixture_grib(repo_root: Path) -> bytes:
    return (repo_root / "tests" / "fixtures" / "sample.grib2").read_bytes()


@pytest.fixture
async def grib_server(fixture_grib: bytes):
    """Local aiohttp server serving the fixture bytes with Range support."""
    requests_seen: list[str] = []

    async def handler(request: web.Request) -> web.StreamResponse:
        requests_seen.append(request.path_qs)
        rng = request.headers.get("Range")
        if rng:
            start = int(rng.removeprefix("bytes=").split("-")[0])
            return web.Response(
                body=fixture_grib[start:],
                status=206,
                headers={"Content-Range": f"bytes {start}-{len(fixture_grib)-1}/{len(fixture_grib)}"},
            )
        return web.Response(body=fixture_grib)

    app = web.Application()
    app.router.add_get("/{tail:.*}", handler)
    runner = web.AppRunner(app)
    await runner.setup()
    s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
    site = web.TCPSite(runner, "127.0.0.1", port)
    await site.start()
    try:
        yield f"http://127.0.0.1:{port}", requests_seen
    finally:
        await runner.cleanup()


async def test_downloads_writes_files_and_manifest(tmp_path: Path, grib_server, fixture_grib: bytes):
    base, _ = grib_server
    bbox = BBox(-10.0, -25.0, 165.0, 145.0)
    run = RunTime(2026, 4, 27, 12)
    run_dir = tmp_path / "noaa_gfs" / run.folder() / bbox.folder_name()
    specs = [
        FileSpec(url=f"{base}/gfs/f000", variable=Variable.WIND10M_U, step_h=0,
                 target=run_dir / "wind10m_u_f000.grib2"),
        FileSpec(url=f"{base}/gfs/f003", variable=Variable.WIND10M_U, step_h=3,
                 target=run_dir / "wind10m_u_f003.grib2"),
    ]
    orch = DownloadOrchestrator(concurrency=2)
    await orch.run(
        source_name="noaa_gfs", run=run, bbox=bbox, variables=[Variable.WIND10M_U],
        steps_h=[0, 3], specs=specs,
    )
    for s in specs:
        assert s.target.read_bytes() == fixture_grib
        sha = hashlib.sha256(fixture_grib).hexdigest()
        assert (s.target.parent / (s.target.name + ".sha256")).read_text().strip().startswith(sha)
    manifest = json.loads((run_dir / "manifest.json").read_text())
    assert manifest["source"] == "noaa_gfs"
    assert manifest["run"] == "2026-04-27T12:00Z"
    assert {f["step_h"] for f in manifest["files"]} == {0, 3}
    assert all(f["status"] == "ok" for f in manifest["files"])


async def test_resumes_partial_with_range(tmp_path: Path, grib_server, fixture_grib: bytes):
    base, requests_seen = grib_server
    bbox = BBox(-10.0, -25.0, 165.0, 145.0)
    run = RunTime(2026, 4, 27, 12)
    run_dir = tmp_path / "noaa_gfs" / run.folder() / bbox.folder_name()
    run_dir.mkdir(parents=True)
    target = run_dir / "wind10m_u_f000.grib2"
    # Pre-write half the file as .partial to simulate an interrupted prior download
    partial = target.with_suffix(target.suffix + ".partial")
    partial.write_bytes(fixture_grib[: len(fixture_grib) // 2])

    spec = FileSpec(url=f"{base}/gfs/f000", variable=Variable.WIND10M_U, step_h=0, target=target)
    orch = DownloadOrchestrator(concurrency=1)
    await orch.run(
        source_name="noaa_gfs", run=run, bbox=bbox, variables=[Variable.WIND10M_U],
        steps_h=[0], specs=[spec],
    )
    assert target.read_bytes() == fixture_grib
    assert any("/gfs/f000" in r for r in requests_seen)


async def test_404_marked_pending_after_retries(tmp_path: Path):
    bbox = BBox(-10.0, -25.0, 165.0, 145.0)
    run = RunTime(2026, 4, 27, 12)
    run_dir = tmp_path / "noaa_gfs" / run.folder() / bbox.folder_name()
    spec = FileSpec(
        url="http://127.0.0.1:1/never",  # connect-refused
        variable=Variable.WIND10M_U, step_h=0, target=run_dir / "wind10m_u_f000.grib2",
    )
    orch = DownloadOrchestrator(concurrency=1, retry_delays_s=(0.01, 0.01, 0.01))
    await orch.run(
        source_name="noaa_gfs", run=run, bbox=bbox, variables=[Variable.WIND10M_U],
        steps_h=[0], specs=[spec],
    )
    manifest = json.loads((run_dir / "manifest.json").read_text())
    assert manifest["files"][0]["status"] == "failed"
```

- [ ] **Step 3: Run test to verify it fails**

Run: `uv run pytest tests/test_downloader.py -v`
Expected: FAIL with `ModuleNotFoundError: weather4d.downloader`.

- [ ] **Step 4: Implement `src/weather4d/downloader.py`**

```python
"""Async download orchestrator: parallel httpx, range-resume, sha256, manifest."""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import json
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

import httpx

from .sources.base import BBox, FileSpec, RunTime, Variable


@dataclass
class FileResult:
    spec: FileSpec
    status: str  # "ok" | "pending" | "failed"
    sha256: str | None
    error: str | None
    final_path: Path | None = None  # actual on-disk path (may differ from spec.target after ECMWF post-slice)


class DownloadOrchestrator:
    """Drives parallel downloads, writes per-file sha256 sidecars and manifest.json."""

    def __init__(
        self,
        concurrency: int = 4,
        retry_delays_s: tuple[float, ...] = (60.0, 120.0, 240.0),
        progress_cb: Callable[[FileSpec, int, int | None], None] | None = None,
    ) -> None:
        self.concurrency = concurrency
        self.retry_delays_s = retry_delays_s
        self.progress_cb = progress_cb

    async def run(
        self,
        *,
        source_name: str,
        run: RunTime,
        bbox: BBox,
        variables: list[Variable],
        steps_h: list[int],
        specs: list[FileSpec],
    ) -> list[FileResult]:
        sem = asyncio.Semaphore(self.concurrency)
        async with httpx.AsyncClient(timeout=httpx.Timeout(300.0, connect=15.0)) as client:
            results = await asyncio.gather(
                *(self._download_one(client, sem, s) for s in specs),
                return_exceptions=False,
            )
        if specs:
            run_dir = specs[0].target.parent
            self._write_manifest(
                run_dir=run_dir, source_name=source_name, run=run, bbox=bbox,
                variables=variables, steps_h=steps_h, results=results,
            )
        return results

    async def _download_one(
        self, client: httpx.AsyncClient, sem: asyncio.Semaphore, spec: FileSpec
    ) -> FileResult:
        # CMEMS is special-cased: dispatch to copernicusmarine.subset in a thread.
        if spec.cmems_request is not None:
            return await self._download_cmems(spec)

        async with sem:
            target = spec.target
            target.parent.mkdir(parents=True, exist_ok=True)
            partial = target.with_suffix(target.suffix + ".partial")
            attempt = 0
            last_err: Exception | None = None
            for delay in (0.0,) + self.retry_delays_s:
                if delay:
                    await asyncio.sleep(delay)
                attempt += 1
                try:
                    return await self._stream_to_partial(client, spec, partial)
                except _Pending as e:
                    last_err = e
                    continue
                except _Failed as e:
                    return FileResult(spec, "failed", None, str(e), final_path=None)
                except httpx.HTTPError as e:
                    last_err = e
                    continue
            return FileResult(spec, "failed", None, str(last_err) if last_err else "exhausted", final_path=None)

    async def _stream_to_partial(
        self, client: httpx.AsyncClient, spec: FileSpec, partial: Path
    ) -> FileResult:
        target = spec.target
        existing = partial.stat().st_size if partial.exists() else 0
        headers = dict(spec.headers or {})
        if existing:
            headers["Range"] = f"bytes={existing}-"
        async with client.stream(
            "GET", spec.url, headers=headers, params=spec.params, follow_redirects=True
        ) as resp:
            if resp.status_code == 404:
                raise _Pending(f"404 {spec.url}")
            if resp.status_code in (401, 403):
                raise _Failed(f"auth {resp.status_code} {spec.url}")
            resp.raise_for_status()
            total = int(resp.headers.get("Content-Length", 0)) + existing or None
            mode = "ab" if existing else "wb"
            written = existing
            with partial.open(mode) as f:
                async for chunk in resp.aiter_bytes(chunk_size=64 * 1024):
                    f.write(chunk)
                    written += len(chunk)
                    if self.progress_cb:
                        self.progress_cb(spec, written, total)
        if spec.post_slice_bbox is not None:
            from .sources.ecmwf_opendata import postslice_to_bbox
            partial.replace(target)
            postslice_to_bbox(target, spec.post_slice_bbox)
            final = target.with_suffix(".nc")
        else:
            partial.replace(target)
            final = target
        sha = _sha256(final)
        (final.parent / (final.name + ".sha256")).write_text(f"{sha}  {final.name}\n")
        return FileResult(spec, "ok", sha, None, final_path=final)

    async def _download_cmems(self, spec: FileSpec) -> FileResult:
        import copernicusmarine
        from . import config

        creds = config.get_cmems_credentials()
        if not creds:
            return FileResult(spec, "failed", None, "missing CMEMS credentials", final_path=None)
        req = dict(spec.cmems_request)
        req["output_directory"] = str(spec.target.parent)
        req["output_filename"] = spec.target.name
        req["username"] = creds[0]
        req["password"] = creds[1]
        spec.target.parent.mkdir(parents=True, exist_ok=True)
        try:
            await asyncio.to_thread(copernicusmarine.subset, **req)
        except Exception as e:
            return FileResult(spec, "failed", None, repr(e), final_path=None)
        if not spec.target.exists():
            return FileResult(spec, "failed", None, "CMEMS subset produced no file", final_path=None)
        sha = _sha256(spec.target)
        (spec.target.parent / (spec.target.name + ".sha256")).write_text(
            f"{sha}  {spec.target.name}\n"
        )
        return FileResult(spec, "ok", sha, None, final_path=spec.target)

    def _write_manifest(
        self, *, run_dir: Path, source_name: str, run: RunTime, bbox: BBox,
        variables: list[Variable], steps_h: list[int], results: list[FileResult],
    ) -> None:
        manifest = {
            "source": source_name,
            "run": run.iso(),
            "bbox": {"n": bbox.north, "s": bbox.south, "e": bbox.east, "w": bbox.west},
            "variables": [v.value for v in variables],
            "steps_h": steps_h,
            "files": [
                {
                    "variable": r.spec.variable.value,
                    "step_h": r.spec.step_h,
                    "path": (r.final_path or r.spec.target).name,
                    "sha256": r.sha256,
                    "status": r.status,
                    "error": r.error,
                }
                for r in results
            ],
            "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        }
        run_dir.mkdir(parents=True, exist_ok=True)
        (run_dir / "manifest.json").write_text(json.dumps(manifest, indent=2))


class _Pending(Exception):
    pass


class _Failed(Exception):
    pass


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(64 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()
```

- [ ] **Step 5: Run downloader tests**

Run: `uv run pytest tests/test_downloader.py -v`
Expected: 3 passed.

- [ ] **Step 6: Commit**

```bash
git add src/weather4d/downloader.py tests/test_downloader.py tests/fixtures
git commit -m "downloader: async httpx + range-resume + sha256 + manifest"
```

---

## Task 12: Config + keyring credentials

**Files:**
- Create: `src/weather4d/config.py`
- Create: `tests/test_config.py`

- [ ] **Step 1: Write the failing test**

`tests/test_config.py`:
```python
import json
from pathlib import Path

from weather4d import config


def test_config_round_trips_download_dir(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(config, "_config_path", lambda: tmp_path / "config.json")
    cfg = config.load()
    assert cfg.download_dir == config.default_download_dir()
    cfg.download_dir = tmp_path / "downloads"
    config.save(cfg)
    raw = json.loads((tmp_path / "config.json").read_text())
    assert raw["download_dir"] == str(tmp_path / "downloads")
    assert config.load().download_dir == tmp_path / "downloads"


def test_keyring_round_trip(monkeypatch) -> None:
    import keyring
    import keyring.backends.fail

    # Use an in-memory backend so the test never touches the real OS store
    class MemoryBackend(keyring.backend.KeyringBackend):
        priority = 1
        def __init__(self): self._store: dict[tuple[str, str], str] = {}
        def set_password(self, service, user, pw): self._store[(service, user)] = pw
        def get_password(self, service, user): return self._store.get((service, user))
        def delete_password(self, service, user): self._store.pop((service, user), None)

    keyring.set_keyring(MemoryBackend())
    config.set_cmems_credentials("u", "p")
    assert config.get_cmems_credentials() == ("u", "p")
    config.clear_cmems_credentials()
    assert config.get_cmems_credentials() is None
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/test_config.py -v`
Expected: FAIL with `ModuleNotFoundError: weather4d.config`.

- [ ] **Step 3: Implement `src/weather4d/config.py`**

```python
"""Persistent settings + secure credential storage."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path

import keyring
import platformdirs

_KEYRING_SERVICE = "weather4d"
_CMEMS_USER_KEY = "cmems_username"
_CMEMS_PASS_KEY = "cmems_password"


def _config_path() -> Path:
    return Path(platformdirs.user_config_dir("weather4d")) / "config.json"


def default_download_dir() -> Path:
    return Path(platformdirs.user_documents_dir()) / "weather4d" / "outputs"


@dataclass
class Config:
    download_dir: Path = field(default_factory=default_download_dir)
    last_source: str = "noaa_gfs"
    concurrency: int = 4


def load() -> Config:
    path = _config_path()
    if not path.exists():
        return Config()
    raw = json.loads(path.read_text())
    return Config(
        download_dir=Path(raw.get("download_dir", str(default_download_dir()))),
        last_source=raw.get("last_source", "noaa_gfs"),
        concurrency=int(raw.get("concurrency", 4)),
    )


def save(cfg: Config) -> None:
    path = _config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    serial = asdict(cfg)
    serial["download_dir"] = str(cfg.download_dir)
    path.write_text(json.dumps(serial, indent=2))


def get_cmems_credentials() -> tuple[str, str] | None:
    user = keyring.get_password(_KEYRING_SERVICE, _CMEMS_USER_KEY)
    pw = keyring.get_password(_KEYRING_SERVICE, _CMEMS_PASS_KEY)
    if user and pw:
        return user, pw
    return None


def set_cmems_credentials(username: str, password: str) -> None:
    keyring.set_password(_KEYRING_SERVICE, _CMEMS_USER_KEY, username)
    keyring.set_password(_KEYRING_SERVICE, _CMEMS_PASS_KEY, password)


def clear_cmems_credentials() -> None:
    for k in (_CMEMS_USER_KEY, _CMEMS_PASS_KEY):
        try:
            keyring.delete_password(_KEYRING_SERVICE, k)
        except keyring.errors.PasswordDeleteError:
            pass
```

- [ ] **Step 4: Run tests**

Run: `uv run pytest tests/test_config.py -v`
Expected: 2 passed.

- [ ] **Step 5: Commit**

```bash
git add src/weather4d/config.py tests/test_config.py
git commit -m "config: persistent JSON settings + keyring CMEMS creds"
```

---

## Task 13: Main window scaffold (PySide6, splitter, empty panels)

**Files:**
- Create: `src/weather4d/__main__.py`
- Create: `src/weather4d/app.py`
- Create: `src/weather4d/ui/__init__.py`
- Create: `src/weather4d/ui/main_window.py`

UI tests are visual; this task ships scaffolding and a manual smoke run only.

- [ ] **Step 1: Implement `src/weather4d/__main__.py`**

```python
"""python -m weather4d — launches the GUI."""

from __future__ import annotations

import sys

from .app import main


if __name__ == "__main__":
    sys.exit(main(sys.argv))
```

- [ ] **Step 2: Implement `src/weather4d/app.py`**

```python
"""QApplication entry."""

from __future__ import annotations

from PySide6.QtWidgets import QApplication

from .ui.main_window import MainWindow


def main(argv: list[str]) -> int:
    app = QApplication(argv)
    app.setApplicationName("weather4d")
    win = MainWindow()
    win.resize(1280, 800)
    win.show()
    return app.exec()
```

- [ ] **Step 3: Implement `src/weather4d/ui/__init__.py`**

```python
"""GUI widgets."""
```

- [ ] **Step 4: Implement `src/weather4d/ui/main_window.py` — splitter with placeholders**

```python
"""Main window: left controls / right map (placeholders for now)."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QLabel, QMainWindow, QSplitter, QVBoxLayout, QWidget


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("weather4d — GRIB Downloader")

        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.addWidget(self._build_controls_placeholder())
        splitter.addWidget(self._build_map_placeholder())
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([350, 930])
        self.setCentralWidget(splitter)

    def _build_controls_placeholder(self) -> QWidget:
        w = QWidget()
        layout = QVBoxLayout(w)
        layout.addWidget(QLabel("Controls (T15/16/17 will fill this)"))
        layout.addStretch()
        w.setMinimumWidth(300)
        return w

    def _build_map_placeholder(self) -> QWidget:
        w = QFrame()
        w.setFrameShape(QFrame.Shape.StyledPanel)
        layout = QVBoxLayout(w)
        layout.addWidget(QLabel("Map (T14 will replace this)"))
        layout.addStretch()
        return w
```

- [ ] **Step 5: Manual smoke test**

Run: `uv run python -m weather4d`
Expected: A window opens with two panels separated by a draggable splitter, each showing its placeholder label. Close the window to exit.

- [ ] **Step 6: Commit**

```bash
git add src/weather4d/__main__.py src/weather4d/app.py src/weather4d/ui
git commit -m "ui: main window scaffold with splitter and placeholders"
```

---

## Task 14: Map view (Leaflet + Leaflet.draw inside QWebEngineView, bridge for bbox)

**Files:**
- Create: `src/weather4d/ui/map.html`
- Create: `src/weather4d/ui/map_view.py`
- Modify: `src/weather4d/ui/main_window.py` — replace the map placeholder with `MapView`

- [ ] **Step 1: Create `src/weather4d/ui/map.html`**

```html
<!doctype html>
<html>
<head>
  <meta charset="utf-8" />
  <title>weather4d map</title>
  <link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css" />
  <link rel="stylesheet" href="https://unpkg.com/leaflet-draw@1.0.4/dist/leaflet.draw.css" />
  <style>html,body,#map{margin:0;height:100%;width:100%;}</style>
</head>
<body>
  <div id="map"></div>
  <script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"></script>
  <script src="https://unpkg.com/leaflet-draw@1.0.4/dist/leaflet.draw.js"></script>
  <script src="qrc:///qtwebchannel/qwebchannel.js"></script>
  <script>
    const map = L.map('map', { worldCopyJump: true }).setView([0, 0], 2);
    L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
      maxZoom: 19,
      attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>'
    }).addTo(map);

    const drawn = new L.FeatureGroup().addTo(map);
    let currentRect = null;

    const draw = new L.Control.Draw({
      draw: { polygon: false, polyline: false, marker: false, circle: false, circlemarker: false,
              rectangle: { shapeOptions: { color: '#1e88e5', weight: 1 } } },
      edit: { featureGroup: drawn, edit: false, remove: false }
    });
    map.addControl(draw);

    let bridge = null;
    new QWebChannel(qt.webChannelTransport, (channel) => { bridge = channel.objects.bridge; });

    function publishBbox(rect) {
      if (!bridge) return;
      const b = rect.getBounds();
      bridge.bbox_changed(b.getNorth(), b.getSouth(), b.getEast(), b.getWest());
    }

    map.on(L.Draw.Event.CREATED, (e) => {
      drawn.clearLayers();
      currentRect = e.layer; drawn.addLayer(currentRect);
      publishBbox(currentRect);
    });

    window.setBbox = (n, s, e, w) => {
      drawn.clearLayers();
      currentRect = L.rectangle([[s, w], [n, e]], { color: '#1e88e5', weight: 1 }).addTo(drawn);
      map.fitBounds(currentRect.getBounds(), { padding: [20, 20] });
    };
  </script>
</body>
</html>
```

- [ ] **Step 2: Implement `src/weather4d/ui/map_view.py`**

```python
"""Leaflet inside a QWebEngineView with a QWebChannel bridge."""

from __future__ import annotations

from importlib import resources
from pathlib import Path

from PySide6.QtCore import QObject, QUrl, Signal, Slot
from PySide6.QtWebChannel import QWebChannel
from PySide6.QtWebEngineWidgets import QWebEngineView


class _Bridge(QObject):
    bbox_changed_signal = Signal(float, float, float, float)  # n, s, e, w

    @Slot(float, float, float, float)
    def bbox_changed(self, n: float, s: float, e: float, w: float) -> None:
        self.bbox_changed_signal.emit(n, s, e, w)


class MapView(QWebEngineView):
    bbox_changed = Signal(float, float, float, float)

    def __init__(self) -> None:
        super().__init__()
        self._bridge = _Bridge()
        self._bridge.bbox_changed_signal.connect(self.bbox_changed.emit)
        channel = QWebChannel(self.page())
        channel.registerObject("bridge", self._bridge)
        self.page().setWebChannel(channel)
        html_path = Path(__file__).parent / "map.html"
        self.setUrl(QUrl.fromLocalFile(str(html_path)))

    def set_bbox(self, n: float, s: float, e: float, w: float) -> None:
        self.page().runJavaScript(f"setBbox({n},{s},{e},{w});")
```

- [ ] **Step 3: Modify `main_window.py` — wire MapView in**

Replace `_build_map_placeholder` with this:
```python
    def _build_map_placeholder(self) -> QWidget:
        from .map_view import MapView

        self.map_view = MapView()
        return self.map_view
```

- [ ] **Step 4: Manual smoke test**

Run: `uv run python -m weather4d`
Expected:
- A world map renders on the right
- Top-left of the map: rectangle draw tool
- Drag a rectangle anywhere — no crash; bbox values are emitted (visible in stdout if you connect a `print` slot temporarily)

- [ ] **Step 5: Commit**

```bash
git add src/weather4d/ui/map.html src/weather4d/ui/map_view.py src/weather4d/ui/main_window.py
git commit -m "ui: Leaflet map with bbox draw + QWebChannel bridge"
```

---

## Task 15: Source / variables / run / horizon / step controls (`source_panel.py`)

**Files:**
- Create: `src/weather4d/ui/source_panel.py`
- Modify: `src/weather4d/ui/main_window.py` — replace controls placeholder with `SourcePanel`

- [ ] **Step 1: Implement `src/weather4d/ui/source_panel.py`**

```python
"""Left-side controls: source, variables, run, horizon, step interval, bbox."""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QGroupBox,
    QLabel,
    QSlider,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)
from PySide6.QtCore import Qt

from ..sources.base import BBox, RunTime, Variable
from ..sources.copernicus_cmems import CopernicusCmems
from ..sources.ecmwf_opendata import EcmwfOpenData
from ..sources.noaa_gfs import NoaaGfs
from ..sources.noaa_gfswave import NoaaGfsWave
from ..sources.noaa_rtofs import NoaaRtofs

_SOURCES: dict[str, type] = {
    "ECMWF Open Data": EcmwfOpenData,
    "NOAA GFS": NoaaGfs,
    "NOAA GFS-Wave": NoaaGfsWave,
    "NOAA RTOFS (currents)": NoaaRtofs,
    "Copernicus CMEMS (currents)": CopernicusCmems,
}


class SourcePanel(QWidget):
    bbox_edited = Signal(float, float, float, float)  # n, s, e, w

    def __init__(self) -> None:
        super().__init__()
        layout = QVBoxLayout(self)

        # Source dropdown
        self.source_combo = QComboBox()
        for label in _SOURCES:
            self.source_combo.addItem(label)
        layout.addWidget(QLabel("Source"))
        layout.addWidget(self.source_combo)

        # Variables checklist
        self.vars_group = QGroupBox("Variables")
        self.vars_layout = QVBoxLayout(self.vars_group)
        self.var_checks: dict[Variable, QCheckBox] = {}
        layout.addWidget(self.vars_group)

        # Run dropdown (just placeholder labels until live-resolved)
        self.run_combo = QComboBox()
        layout.addWidget(QLabel("Run"))
        layout.addWidget(self.run_combo)

        # Horizon and step
        form = QFormLayout()
        self.horizon = QSlider(Qt.Orientation.Horizontal)
        self.horizon.setRange(0, 384)
        self.horizon.setValue(48)
        self.horizon_label = QLabel("48 h")
        self.horizon.valueChanged.connect(lambda v: self.horizon_label.setText(f"{v} h"))
        form.addRow(QLabel("Forecast horizon"), self.horizon)
        form.addRow("", self.horizon_label)

        self.step_combo = QComboBox()
        self.step_combo.addItems(["1 h", "3 h", "6 h"])
        form.addRow(QLabel("Step interval"), self.step_combo)

        layout.addLayout(form)

        # BBox numeric fields
        bb_box = QGroupBox("Bounding box")
        bb_form = QFormLayout(bb_box)
        self.north = self._spin(-90.0, 90.0)
        self.south = self._spin(-90.0, 90.0)
        self.east = self._spin(-180.0, 180.0)
        self.west = self._spin(-180.0, 180.0)
        bb_form.addRow("North", self.north)
        bb_form.addRow("South", self.south)
        bb_form.addRow("East", self.east)
        bb_form.addRow("West", self.west)
        for sb in (self.north, self.south, self.east, self.west):
            sb.valueChanged.connect(self._emit_bbox)
        layout.addWidget(bb_box)

        layout.addStretch()
        self.source_combo.currentTextChanged.connect(self._reload_for_source)
        self._reload_for_source(self.source_combo.currentText())

    def _spin(self, lo: float, hi: float) -> QDoubleSpinBox:
        sb = QDoubleSpinBox()
        sb.setRange(lo, hi)
        sb.setDecimals(2)
        sb.setSingleStep(0.25)
        return sb

    def _reload_for_source(self, source_label: str) -> None:
        cls = _SOURCES[source_label]
        src = cls()
        # Variables
        while self.vars_layout.count():
            w = self.vars_layout.takeAt(0).widget()
            if w:
                w.deleteLater()
        self.var_checks.clear()
        for var in sorted(src.supported_variables, key=lambda v: v.value):
            cb = QCheckBox(var.value)
            self.var_checks[var] = cb
            self.vars_layout.addWidget(cb)
        # Horizon clamp
        self.horizon.setMaximum(src.max_horizon_h)
        if self.horizon.value() > src.max_horizon_h:
            self.horizon.setValue(src.max_horizon_h)
        # Step intervals filter
        self.step_combo.clear()
        for iv in src.valid_step_intervals_h:
            self.step_combo.addItem(f"{iv} h")
        # Run dropdown — populate with placeholder; live latest_run is fetched on demand by caller
        self.run_combo.clear()
        self.run_combo.addItem("(use latest)")

    def selected_variables(self) -> list[Variable]:
        return [v for v, cb in self.var_checks.items() if cb.isChecked()]

    def selected_step_interval_h(self) -> int:
        return int(self.step_combo.currentText().split()[0])

    def selected_horizon_h(self) -> int:
        return self.horizon.value()

    def selected_source_class(self) -> type:
        return _SOURCES[self.source_combo.currentText()]

    def selected_bbox(self) -> BBox | None:
        try:
            return BBox(
                north=self.north.value(),
                south=self.south.value(),
                east=self.east.value(),
                west=self.west.value(),
            )
        except ValueError:
            return None

    def set_bbox(self, n: float, s: float, e: float, w: float) -> None:
        for sb, val in ((self.north, n), (self.south, s), (self.east, e), (self.west, w)):
            sb.blockSignals(True)
            sb.setValue(val)
            sb.blockSignals(False)
        self._emit_bbox()

    def _emit_bbox(self) -> None:
        self.bbox_edited.emit(self.north.value(), self.south.value(), self.east.value(), self.west.value())
```

- [ ] **Step 2: Modify `main_window.py` — wire SourcePanel ↔ MapView**

Replace the entire body of `MainWindow.__init__` with:
```python
        super().__init__()
        self.setWindowTitle("weather4d — GRIB Downloader")

        from .map_view import MapView
        from .source_panel import SourcePanel

        self.source_panel = SourcePanel()
        self.map_view = MapView()
        self.source_panel.bbox_edited.connect(self.map_view.set_bbox)
        self.map_view.bbox_changed.connect(self.source_panel.set_bbox)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.addWidget(self.source_panel)
        splitter.addWidget(self.map_view)
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([350, 930])
        self.setCentralWidget(splitter)
```

Remove the now-unused `_build_controls_placeholder` and `_build_map_placeholder` methods.

- [ ] **Step 3: Manual smoke test**

Run: `uv run python -m weather4d`
Expected:
- Switching the source dropdown updates the variables list and the step-interval choices
- Drawing a rectangle on the map populates the four lat/lon spinboxes
- Editing a spinbox redraws the rectangle on the map

- [ ] **Step 4: Commit**

```bash
git add src/weather4d/ui/source_panel.py src/weather4d/ui/main_window.py
git commit -m "ui: source panel — variables/run/horizon/step/bbox, two-way map sync"
```

---

## Task 16: Download panel + wiring to orchestrator (`download_panel.py`)

**Files:**
- Create: `src/weather4d/ui/download_panel.py`
- Modify: `src/weather4d/ui/main_window.py` — add download panel below source panel

- [ ] **Step 1: Implement `src/weather4d/ui/download_panel.py`**

```python
"""Download panel: folder picker, button, progress + log."""

from __future__ import annotations

import asyncio
from pathlib import Path

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtWidgets import (
    QFileDialog,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QProgressBar,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from .. import config
from ..downloader import DownloadOrchestrator
from ..sources.base import BBox, FileSpec, RunTime, Variable


class _DownloadWorker(QThread):
    progress = Signal(str)
    finished_with = Signal(str)  # ok | failed: <reason>

    def __init__(self, *, source_name: str, run: RunTime, bbox: BBox,
                 variables: list[Variable], steps_h: list[int], specs: list[FileSpec],
                 concurrency: int) -> None:
        super().__init__()
        self.source_name = source_name; self.run = run; self.bbox = bbox
        self.variables = variables; self.steps_h = steps_h; self.specs = specs
        self.concurrency = concurrency

    def run(self) -> None:  # noqa: D401 - QThread.run override
        loop = asyncio.new_event_loop()
        try:
            def _cb(spec: FileSpec, written: int, total: int | None) -> None:
                self.progress.emit(f"{spec.target.name}: {written:,} / {total or '?'} bytes")
            orch = DownloadOrchestrator(concurrency=self.concurrency, progress_cb=_cb)
            results = loop.run_until_complete(
                orch.run(
                    source_name=self.source_name, run=self.run, bbox=self.bbox,
                    variables=self.variables, steps_h=self.steps_h, specs=self.specs,
                )
            )
        except Exception as e:
            self.finished_with.emit(f"failed: {e!r}")
            return
        finally:
            loop.close()
        bad = [r for r in results if r.status != "ok"]
        if bad:
            self.finished_with.emit(f"failed: {len(bad)} of {len(results)} files")
        else:
            self.finished_with.emit("ok")


class DownloadPanel(QGroupBox):
    request_specs = Signal()  # emitted to ask the parent to compute FileSpecs

    def __init__(self) -> None:
        super().__init__("Download")
        layout = QVBoxLayout(self)
        cfg = config.load()

        row = QHBoxLayout()
        self.folder_edit = QLineEdit(str(cfg.download_dir))
        browse = QPushButton("Browse…")
        browse.clicked.connect(self._pick_folder)
        row.addWidget(QLabel("Folder")); row.addWidget(self.folder_edit, 1); row.addWidget(browse)
        layout.addLayout(row)

        self.start_btn = QPushButton("Download")
        self.start_btn.clicked.connect(self.request_specs.emit)
        layout.addWidget(self.start_btn)

        self.progress = QProgressBar()
        self.progress.setRange(0, 0)
        self.progress.setVisible(False)
        layout.addWidget(self.progress)

        self.log = QTextEdit()
        self.log.setReadOnly(True)
        self.log.setMinimumHeight(150)
        layout.addWidget(self.log)

        self._worker: _DownloadWorker | None = None

    def folder(self) -> Path:
        return Path(self.folder_edit.text())

    def _pick_folder(self) -> None:
        chosen = QFileDialog.getExistingDirectory(self, "Download folder", self.folder_edit.text())
        if chosen:
            self.folder_edit.setText(chosen)
            cfg = config.load()
            cfg.download_dir = Path(chosen)
            config.save(cfg)

    def start(self, *, source_name: str, run: RunTime, bbox: BBox,
              variables: list[Variable], steps_h: list[int], specs: list[FileSpec],
              concurrency: int) -> None:
        self.start_btn.setEnabled(False)
        self.progress.setVisible(True)
        self.log.append(f"Starting {source_name} run={run.iso()} files={len(specs)}")
        self._worker = _DownloadWorker(
            source_name=source_name, run=run, bbox=bbox,
            variables=variables, steps_h=steps_h, specs=specs, concurrency=concurrency,
        )
        self._worker.progress.connect(self.log.append)
        self._worker.finished_with.connect(self._on_done)
        self._worker.start()

    def _on_done(self, status: str) -> None:
        self.log.append(f"=== {status}")
        self.progress.setVisible(False)
        self.start_btn.setEnabled(True)
```

- [ ] **Step 2: Modify `main_window.py` — wire `DownloadPanel`**

Replace `MainWindow.__init__` again with:
```python
        super().__init__()
        self.setWindowTitle("weather4d — GRIB Downloader")

        from .download_panel import DownloadPanel
        from .map_view import MapView
        from .source_panel import SourcePanel
        from .. import config

        self._cfg = config.load()
        self.source_panel = SourcePanel()
        self.map_view = MapView()
        self.download_panel = DownloadPanel()
        self.source_panel.bbox_edited.connect(self.map_view.set_bbox)
        self.map_view.bbox_changed.connect(self.source_panel.set_bbox)
        self.download_panel.request_specs.connect(self._begin_download)

        controls = QWidget()
        controls_layout = QVBoxLayout(controls)
        controls_layout.addWidget(self.source_panel, 1)
        controls_layout.addWidget(self.download_panel, 1)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.addWidget(controls)
        splitter.addWidget(self.map_view)
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([400, 880])
        self.setCentralWidget(splitter)
```

Add this method to `MainWindow`:
```python
    def _begin_download(self) -> None:
        bbox = self.source_panel.selected_bbox()
        variables = self.source_panel.selected_variables()
        if bbox is None or not variables:
            self.download_panel.log.append("Need bbox + at least one variable")
            return
        SrcCls = self.source_panel.selected_source_class()
        src = SrcCls()
        run = src.latest_run()
        interval = self.source_panel.selected_step_interval_h()
        horizon = self.source_panel.selected_horizon_h()
        steps_h = list(range(0, horizon + 1, interval))
        out_dir = self.download_panel.folder()
        try:
            specs = src.list_files(bbox=bbox, run=run, steps_h=steps_h,
                                   variables=variables, out_dir=out_dir)
        except ValueError as e:
            self.download_panel.log.append(f"Error: {e}")
            return
        self.download_panel.start(
            source_name=src.name, run=run, bbox=bbox,
            variables=variables, steps_h=steps_h, specs=specs,
            concurrency=self._cfg.concurrency,
        )
```

- [ ] **Step 3: Manual smoke test**

Run: `uv run python -m weather4d`
Expected:
- Pick "NOAA GFS", check `wind10m_u`+`wind10m_v`, set horizon to 6h, step 3h.
- Draw a small rectangle near the user's home water (e.g. Sydney area: drag from approx 145E,−10N to 165E,−25N).
- Click Download. Log shows progress lines; files appear under `<download dir>/noaa_gfs/<run>/<bbox>/`.
- Open one of the resulting `.grib2` files in another tool (e.g. Panoply, qtVlm) — confirm the bbox is what was requested.

- [ ] **Step 4: Commit**

```bash
git add src/weather4d/ui/download_panel.py src/weather4d/ui/main_window.py
git commit -m "ui: download panel + worker thread; wire MainWindow end-to-end"
```

---

## Task 17: Credentials dialog (CMEMS)

**Files:**
- Create: `src/weather4d/ui/credentials_dialog.py`
- Modify: `src/weather4d/ui/main_window.py` — add a "Credentials…" menu item that opens it

- [ ] **Step 1: Implement `src/weather4d/ui/credentials_dialog.py`**

```python
"""Modal dialog to set CMEMS username/password into the OS keyring."""

from __future__ import annotations

from PySide6.QtWidgets import (
    QDialog, QDialogButtonBox, QFormLayout, QLabel, QLineEdit, QVBoxLayout,
)

from .. import config


class CredentialsDialog(QDialog):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("Copernicus Marine credentials")
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(
            "Enter your Copernicus Marine username and password.\n"
            "Stored in the OS keyring; never written to disk."
        ))
        form = QFormLayout()
        self.user = QLineEdit()
        self.pw = QLineEdit()
        self.pw.setEchoMode(QLineEdit.EchoMode.Password)
        existing = config.get_cmems_credentials()
        if existing:
            self.user.setText(existing[0])
            self.pw.setText(existing[1])
        form.addRow("Username", self.user)
        form.addRow("Password", self.pw)
        layout.addLayout(form)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save
            | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self._save)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _save(self) -> None:
        u, p = self.user.text().strip(), self.pw.text()
        if not u or not p:
            return
        config.set_cmems_credentials(u, p)
        self.accept()
```

- [ ] **Step 2: Modify `main_window.py` — add menu**

In `MainWindow.__init__`, after `setCentralWidget(splitter)`, append:
```python
        self._build_menu()
```

Add method:
```python
    def _build_menu(self) -> None:
        from .credentials_dialog import CredentialsDialog

        menubar = self.menuBar()
        settings = menubar.addMenu("Settings")
        creds = settings.addAction("CMEMS Credentials…")
        creds.triggered.connect(lambda: CredentialsDialog().exec())
```

- [ ] **Step 3: Manual smoke test**

Run: `uv run python -m weather4d`
Expected:
- "Settings → CMEMS Credentials…" opens the dialog.
- Saving writes to the keyring (verify with `uv run python -c "import keyring; print(keyring.get_password('weather4d', 'cmems_username'))"`).
- Picking "Copernicus CMEMS (currents)" as the source and clicking Download (with a small bbox + 1 step) actually downloads a `.nc` file from CMEMS.

- [ ] **Step 4: Commit**

```bash
git add src/weather4d/ui/credentials_dialog.py src/weather4d/ui/main_window.py
git commit -m "ui: CMEMS credentials dialog stored in OS keyring"
```

---

## Task 18: End-to-end manual acceptance

No code; verifies the MVP shipped its goal.

- [ ] **Step 1: Run all non-network tests**

Run: `WEATHER4D_NO_NET=1 uv run pytest -v`
Expected: all green, no skips for non-network/credentials items.

- [ ] **Step 2: Run network tests against live endpoints**

Run: `uv run pytest -m network -v`
Expected: all green (NOAA + ECMWF).

- [ ] **Step 3: Acceptance walkthrough**

Launch: `uv run python -m weather4d`

For each of these scenarios, perform the action and confirm files land under `<download dir>/<source>/<run>/<bbox>/`:

1. NOAA GFS: wind+gusts, 12h horizon, 3h step, ~5°×5° bbox.
2. NOAA GFS-Wave: Hs+MWD+MWP, 24h horizon, 6h step, ~10°×10° bbox.
3. NOAA RTOFS: u_current+v_current, 24h horizon, 6h step.
4. ECMWF Open Data: wind+gusts, 12h horizon, 3h step. Output is `.nc` (per spec).
5. CMEMS (after entering credentials): u_current+v_current, 24h.

Verify each `manifest.json` lists the files with `status: "ok"` and matching sha256 sidecars.

- [ ] **Step 4: Tag the MVP**

```bash
git tag -a v0.1.0 -m "Phase 1: GRIB downloader MVP"
```

---

## Out of scope (Phase 2/3 per spec)

GRIB visualisation, GPX import, time-series plots, polar consumption by routing, AWA/TWA along route, CMEMS depth picker, ECMWF paid HRES 0.1°, ensembles. Each gets its own brainstorm → spec → plan cycle.
