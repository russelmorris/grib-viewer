# Weather4D Viewer Phase 2 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a Viewer tab to Phase 1's window that ingests on-disk GRIB + GPX files (PredictWind sample as primary test substrate), renders an integrated map + time-series + instrument view modeled on Weather4D Pro, with model+route choosers feeding all three displays.

**Architecture:** PySide6 `QTabWidget` with Phase 1's UI as the Downloader tab and the new Viewer as the second tab. Viewer ingests files via drag-drop + watched folders into in-memory registries. Three dropdowns above the charts pick the active Weather/Waves/Route. Map is Leaflet (reused from Phase 1) with matplotlib-rendered PNG `imageOverlay`s for GRIB fields. Time-series dash uses `pyqtgraph` for fast draggable playhead. Instrument strip is a row of monospace readouts. Everything is a pure function of `ActiveSelection` + playhead time.

**Tech Stack:** Python 3.11+, PySide6 (Qt 6), Leaflet 1.9 (existing), `gpxpy`, `pyqtgraph`, `matplotlib`, `cartopy` (transitively for cfgrib), `cfgrib`, `xarray`, `watchdog`, `Pillow`. Reuses Phase 1's `BBox`, `RunTime`, `Variable`, `GribSource`, `config`, `MapView` infrastructure.

**Spec:** `docs/superpowers/specs/2026-04-27-weather4d-viewer-phase2-design.md`

---

## File Structure (created across tasks)

```
pyproject.toml                                          # T1 — add deps
src/weather4d/viewer/__init__.py                        # T1
src/weather4d/viewer/types.py                           # T2 — GribFile, RouteFile, Waypoint, ActiveSelection, InterpolatedWaypoint
src/weather4d/viewer/grib_meta.py                       # T3
src/weather4d/viewer/gpx_io.py                          # T4
src/weather4d/viewer/wind_math.py                       # T5
src/weather4d/viewer/interpolation.py                   # T6
src/weather4d/viewer/instruments.py                     # T7
src/weather4d/viewer/library.py                         # T8 — registries + watchdog
src/weather4d/viewer/raster_render.py                   # T9
src/weather4d/ui/viewer/__init__.py                     # T10
src/weather4d/ui/viewer/viewer_map.py                   # T10 — extends MapView with imageOverlay channel
src/weather4d/ui/viewer/viewer_map.html                 # T10 — Leaflet HTML with overlay slot
src/weather4d/ui/viewer/instrument_strip.py             # T11
src/weather4d/ui/viewer/time_series_dash.py             # T12
src/weather4d/ui/viewer/library_panel.py                # T13
src/weather4d/ui/viewer/chooser_row.py                  # T14
src/weather4d/ui/viewer/viewer_tab.py                   # T15 — wires all panels + holds ActiveSelection
src/weather4d/ui/main_window.py                        # T16 — modified: QTabWidget wraps Downloader + Viewer
src/weather4d/config.py                                 # T13 — modified: add library_folders field

tests/viewer/__init__.py                                # T1
tests/viewer/conftest.py                                # T2 — predictwind_dir + sample fixtures
tests/viewer/test_grib_meta.py                          # T3
tests/viewer/test_gpx_io.py                             # T4
tests/viewer/test_wind_math.py                          # T5
tests/viewer/test_interpolation.py                      # T6
tests/viewer/test_instruments.py                        # T7
tests/viewer/test_library.py                            # T8
tests/viewer/test_raster_render.py                      # T9
tests/viewer/test_ui_viewer_map.py                      # T10
tests/viewer/test_ui_instrument_strip.py                # T11
tests/viewer/test_ui_time_series_dash.py                # T12
tests/viewer/test_ui_library_panel.py                   # T13
tests/viewer/test_ui_chooser_row.py                     # T14
tests/viewer/test_ui_viewer_tab.py                      # T15
tests/viewer/golden/raster_wind_barbs.png               # T9 — committed snapshot (regenerated locally if matplotlib drifts)
```

Existing PredictWind fixtures (already in repo): `preditcWind/Offshore_Route_GFS_20260502_0151Z.gpx`, `preditcWind/GRIB Files/*.grb`.

---

## Task 1: Project deps + viewer subpackage scaffolding

**Files:**
- Modify: `pyproject.toml`
- Create: `src/weather4d/viewer/__init__.py`
- Create: `tests/viewer/__init__.py`

- [ ] **Step 1: Modify `pyproject.toml` — add Phase 2 dependencies**

In the `dependencies = [...]` block, add (alphabetised within the existing list):
```toml
    "gpxpy>=1.6",
    "matplotlib>=3.8",
    "Pillow>=10",
    "pyqtgraph>=0.13",
    "watchdog>=4",
```

The full updated `dependencies` block:
```toml
dependencies = [
    "PySide6>=6.6",
    "copernicusmarine>=2.0",
    "cfgrib>=0.9.10",
    "ecmwf-opendata>=0.3.13",
    "eccodes>=2.34",
    "gpxpy>=1.6",
    "httpx[http2]>=0.27",
    "keyring>=25",
    "matplotlib>=3.8",
    "Pillow>=10",
    "platformdirs>=4.2",
    "pyqtgraph>=0.13",
    "watchdog>=4",
    "xarray>=2024.3",
]
```

- [ ] **Step 2: Create `src/weather4d/viewer/__init__.py`**

```python
"""Phase 2 viewer: file-driven GRIB + GPX visualization.

This subpackage adds the read/visualize half of the application that
complements Phase 1's downloader. Modules are organised by responsibility:
- types: in-memory dataclasses for the registries + active selection
- grib_meta: filename + cfgrib metadata extraction
- gpx_io: GPX parsing
- wind_math: true_to_apparent, bsp_from_leg
- interpolation: time/space sampling of GRIB datasets
- instruments: compute_instruments
- library: registries + watchdog file watcher
- raster_render: matplotlib -> PNG for Leaflet imageOverlay
"""
```

- [ ] **Step 3: Create `tests/viewer/__init__.py`**

Empty file (zero bytes).

- [ ] **Step 4: Sync env**

Run: `export PATH="/c/Users/skyeAM/.local/bin:$PATH" && uv sync --all-extras`
Expected: completes without error; the 5 new packages install cleanly.

- [ ] **Step 5: Confirm no regression**

Run: `export PATH="/c/Users/skyeAM/.local/bin:$PATH" && WEATHER4D_NO_NET=1 uv run pytest -q`
Expected: 73 passed, 5 skipped (all Phase 1 tests still green).

- [ ] **Step 6: Commit**

```bash
git add pyproject.toml uv.lock src/weather4d/viewer tests/viewer
git -c user.email=ryan@altarecapital.com.au -c user.name="Ryan" commit -m "viewer: add Phase 2 deps + empty subpackage"
```

---

## Task 2: Shared types (`viewer/types.py`)

**Files:**
- Create: `src/weather4d/viewer/types.py`
- Create: `tests/viewer/conftest.py`

- [ ] **Step 1: Create `tests/viewer/conftest.py`**

```python
"""Shared fixtures for viewer tests."""

from __future__ import annotations

from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
PREDICTWIND_DIR = REPO_ROOT / "preditcWind"


@pytest.fixture(scope="session")
def predictwind_dir() -> Path:
    return PREDICTWIND_DIR


@pytest.fixture(scope="session")
def sample_gpx(predictwind_dir: Path) -> Path:
    return predictwind_dir / "Offshore_Route_GFS_20260502_0151Z.gpx"


@pytest.fixture(scope="session")
def sample_gfs_grib(predictwind_dir: Path) -> Path:
    grib_dir = predictwind_dir / "GRIB Files"
    return next(grib_dir.glob("*GFS_WRPaG*.grb"))


@pytest.fixture(scope="session")
def sample_ecmwf_wave_grib(predictwind_dir: Path) -> Path:
    grib_dir = predictwind_dir / "GRIB Files"
    return next(grib_dir.glob("*ECMWF_Wave*.grb"))
```

- [ ] **Step 2: Write the failing test**

`tests/viewer/test_types.py`:
```python
from datetime import UTC, datetime
from pathlib import Path

from weather4d.sources.base import BBox, Variable
from weather4d.viewer.types import (
    ActiveSelection,
    GribFile,
    InterpolatedWaypoint,
    RouteFile,
    Waypoint,
)


def test_grib_file_construction() -> None:
    f = GribFile(
        path=Path("/tmp/x.grb"),
        label="GFS 27 Apr 01:20Z",
        model="GFS",
        kind="weather",
        run=datetime(2026, 4, 27, 1, 20, tzinfo=UTC),
        bbox=BBox(north=-8.0, south=-51.0, east=-118.0, west=-166.0),
        horizon_h=360,
        step_h=3,
        variables=frozenset({Variable.WIND10M_U, Variable.WIND10M_V}),
    )
    assert f.kind == "weather"
    assert f.label == "GFS 27 Apr 01:20Z"


def test_waypoint_construction() -> None:
    wp = Waypoint(
        lat=-26.16,
        lon=153.24,
        time=datetime(2026, 5, 2, 1, 51, tzinfo=UTC),
        cog_deg=137.0,
        twd_deg=171.0,
        tws_kt_baked=11.6,
        twa_baked="34S",
        pres_hpa_baked=1017.0,
    )
    assert wp.lat == -26.16
    assert wp.tws_kt_baked == 11.6


def test_route_file_total_nm_field() -> None:
    rf = RouteFile(
        path=Path("/tmp/r.gpx"),
        label="test",
        source_model="GFS",
        departure=datetime(2026, 5, 2, 1, 51, tzinfo=UTC),
        eta=datetime(2026, 5, 9, 1, 24, tzinfo=UTC),
        total_nm=1276.0,
        waypoints=(),
    )
    assert rf.total_nm == 1276.0


def test_interpolated_waypoint_carries_bsp() -> None:
    iw = InterpolatedWaypoint(
        lat=-26.16,
        lon=153.24,
        time=datetime(2026, 5, 2, 1, 51, tzinfo=UTC),
        cog_deg=137.0,
        twd_deg=171.0,
        bsp_kt=7.7,
    )
    assert iw.bsp_kt == 7.7


def test_active_selection_defaults_none() -> None:
    sel = ActiveSelection(
        weather=None,
        waves_currents=None,
        route=None,
        playhead_time=datetime(2026, 4, 27, 0, 0, tzinfo=UTC),
    )
    assert sel.weather is None
    assert sel.waves_currents is None
    assert sel.route is None
```

- [ ] **Step 3: Run test to verify it fails**

Run: `export PATH="/c/Users/skyeAM/.local/bin:$PATH" && uv run pytest tests/viewer/test_types.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'weather4d.viewer.types'`.

- [ ] **Step 4: Implement `src/weather4d/viewer/types.py`**

```python
"""Phase 2 viewer types: registries + active selection."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Literal

from ..sources.base import BBox, Variable

GribKind = Literal["weather", "waves", "currents", "mixed"]


@dataclass(frozen=True)
class GribFile:
    """Metadata for one loaded GRIB on disk. Pure data — no I/O methods."""

    path: Path
    label: str
    model: str
    kind: GribKind
    run: datetime
    bbox: BBox
    horizon_h: int
    step_h: int
    variables: frozenset[Variable]


@dataclass(frozen=True)
class Waypoint:
    """A single GPX route point with PredictWind name-encoded metadata."""

    lat: float
    lon: float
    time: datetime
    cog_deg: float
    twd_deg: float
    tws_kt_baked: float
    twa_baked: str
    pres_hpa_baked: float


@dataclass(frozen=True)
class RouteFile:
    """Metadata for one loaded GPX route."""

    path: Path
    label: str
    source_model: str
    departure: datetime
    eta: datetime
    total_nm: float
    waypoints: tuple[Waypoint, ...]


@dataclass(frozen=True)
class InterpolatedWaypoint:
    """Result of `interpolate_route(route, t)` — base waypoint fields plus
    derived `bsp_kt` from leg timing."""

    lat: float
    lon: float
    time: datetime
    cog_deg: float
    twd_deg: float
    bsp_kt: float


@dataclass
class ActiveSelection:
    """The three chooser dropdowns + the playhead. Mutable so widgets can
    update fields and re-emit a single 'selection changed' signal."""

    weather: GribFile | None
    waves_currents: GribFile | None
    route: RouteFile | None
    playhead_time: datetime
```

- [ ] **Step 5: Run test to verify it passes**

Run: `export PATH="/c/Users/skyeAM/.local/bin:$PATH" && uv run pytest tests/viewer/test_types.py -v`
Expected: 5 passed.

Run: `export PATH="/c/Users/skyeAM/.local/bin:$PATH" && uv run ruff check src tests`
Expected: All checks passed.

- [ ] **Step 6: Commit**

```bash
git add src/weather4d/viewer/types.py tests/viewer/conftest.py tests/viewer/test_types.py
git -c user.email=ryan@altarecapital.com.au -c user.name="Ryan" commit -m "viewer: shared types — GribFile, RouteFile, Waypoint, ActiveSelection"
```

---

## Task 3: GRIB metadata extraction (`viewer/grib_meta.py`)

**Files:**
- Create: `src/weather4d/viewer/grib_meta.py`
- Create: `tests/viewer/test_grib_meta.py`

- [ ] **Step 1: Write the failing test**

`tests/viewer/test_grib_meta.py`:
```python
from datetime import UTC, datetime
from pathlib import Path

import pytest

from weather4d.viewer.grib_meta import (
    GribMetaError,
    extract_grib_meta,
    parse_predictwind_filename,
)


def test_parse_gfs_filename() -> None:
    name = "20260427_0120_GFS_WRPaG_100k_15d_3h_-8N_-51S_-166E_118W.grb"
    meta = parse_predictwind_filename(name)
    assert meta.model == "GFS"
    assert meta.kind == "weather"
    assert meta.run == datetime(2026, 4, 27, 1, 20, tzinfo=UTC)
    assert meta.bbox.north == -8.0
    assert meta.bbox.south == -51.0
    assert meta.bbox.east == -118.0
    assert meta.bbox.west == -166.0
    assert meta.horizon_h == 360  # 15 days
    assert meta.step_h == 3


def test_parse_ecmwf_wave_filename() -> None:
    name = "20260427_0150_ECMWF_Wave_100k_15d_3h_-8N_-51S_-166E_118W.grb"
    meta = parse_predictwind_filename(name)
    assert meta.model == "ECMWF_Wave"
    assert meta.kind == "waves"


def test_parse_pwg_filename() -> None:
    name = "20260427_0000_PWG_WRP_100k_15d_3h_-8N_-51S_-166E_118W.grb"
    meta = parse_predictwind_filename(name)
    assert meta.model == "PWG"
    assert meta.kind == "weather"


def test_parse_filename_with_dedupe_suffix() -> None:
    """PredictWind downloads sometimes have ` (2)` etc. suffixes."""
    name = "20260427_0120_GFS_WRPaG_100k_15d_3h_-8N_-51S_-166E_118W (3).grb"
    meta = parse_predictwind_filename(name)
    assert meta.model == "GFS"


def test_parse_unknown_filename_raises() -> None:
    with pytest.raises(GribMetaError, match="does not match"):
        parse_predictwind_filename("some_random_file.grb")


def test_extract_grib_meta_from_predictwind_file(sample_gfs_grib: Path) -> None:
    grib = extract_grib_meta(sample_gfs_grib)
    assert grib.path == sample_gfs_grib
    assert grib.model == "GFS"
    assert grib.kind == "weather"
    assert grib.label.startswith("GFS")
    assert "01:20" in grib.label  # run time appears in label


def test_extract_grib_meta_label_format(sample_ecmwf_wave_grib: Path) -> None:
    grib = extract_grib_meta(sample_ecmwf_wave_grib)
    assert grib.kind == "waves"
    assert "ECMWF_Wave" in grib.label
```

- [ ] **Step 2: Run test to verify it fails**

Run: `export PATH="/c/Users/skyeAM/.local/bin:$PATH" && uv run pytest tests/viewer/test_grib_meta.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'weather4d.viewer.grib_meta'`.

- [ ] **Step 3: Implement `src/weather4d/viewer/grib_meta.py`**

```python
"""Extract metadata from on-disk GRIB files.

Two paths:
1. Filename pattern (PredictWind convention) — fast, no file I/O.
2. cfgrib fallback — open the file and inspect variable shortNames + GRIB
   message keys to infer kind, run, bbox, horizon, step.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from ..sources.base import BBox, Variable
from .types import GribFile, GribKind

# Maps PredictWind model token (extracted from filename) to (model, kind).
_MODEL_KIND: dict[str, tuple[str, GribKind]] = {
    "GFS_WRPaG": ("GFS", "weather"),
    "ECMWF_WRPaG": ("ECMWF", "weather"),
    "PWG_WRP": ("PWG", "weather"),
    "PWE_WRP": ("PWE", "weather"),
    "PWA_WRP": ("PWA", "weather"),
    "ECMWF_Wave": ("ECMWF_Wave", "waves"),
}

# Filename: 20260427_0120_GFS_WRPaG_100k_15d_3h_-8N_-51S_-166E_118W.grb
# Optional `(2)` etc. dedupe suffix between bbox and extension.
_FILENAME_RE = re.compile(
    r"^(?P<date>\d{8})_(?P<time>\d{4})_(?P<model_token>[A-Za-z_]+?)_"
    r"(?P<res>\d+k)_(?P<horizon>\d+)d_(?P<step>\d+)h_"
    r"(?P<n>-?\d+)N_(?P<s>-?\d+)S_(?P<e>-?\d+)E_(?P<w>-?\d+)W"
    r"(?: \(\d+\))?\.grb2?$"
)


class GribMetaError(ValueError):
    """Raised when a file's metadata cannot be determined."""


@dataclass(frozen=True)
class _ParsedName:
    model: str
    kind: GribKind
    run: datetime
    bbox: BBox
    horizon_h: int
    step_h: int


def parse_predictwind_filename(name: str) -> _ParsedName:
    """Parse a PredictWind GRIB filename into structured metadata."""
    m = _FILENAME_RE.match(name)
    if not m:
        raise GribMetaError(f"Filename does not match PredictWind pattern: {name!r}")
    token = m.group("model_token")
    if token not in _MODEL_KIND:
        # Try matching the longest prefix in case the token has trailing parts
        for known in sorted(_MODEL_KIND, key=len, reverse=True):
            if token.startswith(known):
                token = known
                break
        else:
            raise GribMetaError(f"Unknown PredictWind model token: {token!r}")
    model, kind = _MODEL_KIND[token]
    run = datetime.strptime(m.group("date") + m.group("time"), "%Y%m%d%H%M").replace(tzinfo=UTC)
    bbox = BBox(
        north=float(m.group("n")),
        south=float(m.group("s")),
        east=float(m.group("e")),
        west=float(m.group("w")),
    )
    horizon_h = int(m.group("horizon")) * 24
    step_h = int(m.group("step"))
    return _ParsedName(
        model=model, kind=kind, run=run, bbox=bbox,
        horizon_h=horizon_h, step_h=step_h,
    )


def extract_grib_meta(path: Path) -> GribFile:
    """Extract metadata for a single GRIB file. Tries filename first, falls
    back to cfgrib if the filename is unrecognised."""
    name = path.name
    try:
        parsed = parse_predictwind_filename(name)
    except GribMetaError:
        return _extract_via_cfgrib(path)

    label = _build_label(parsed.model, parsed.run)
    variables = _variables_for_model(parsed.model, parsed.kind)
    return GribFile(
        path=path,
        label=label,
        model=parsed.model,
        kind=parsed.kind,
        run=parsed.run,
        bbox=parsed.bbox,
        horizon_h=parsed.horizon_h,
        step_h=parsed.step_h,
        variables=variables,
    )


def _build_label(model: str, run: datetime) -> str:
    # "GFS 27 Apr 01:20Z"
    return f"{model} {run.strftime('%d %b %H:%M')}Z"


# Conservative variable inventory per model (matches what PredictWind ships).
_MODEL_VARIABLES: dict[str, frozenset[Variable]] = {
    "GFS": frozenset({Variable.WIND10M_U, Variable.WIND10M_V, Variable.GUST10M, Variable.PRECIP, Variable.CAPE}),
    "ECMWF": frozenset({Variable.WIND10M_U, Variable.WIND10M_V, Variable.GUST10M, Variable.PRECIP, Variable.CAPE}),
    "PWG": frozenset({Variable.WIND10M_U, Variable.WIND10M_V, Variable.GUST10M, Variable.PRECIP}),
    "PWE": frozenset({Variable.WIND10M_U, Variable.WIND10M_V, Variable.GUST10M, Variable.PRECIP}),
    "PWA": frozenset({Variable.WIND10M_U, Variable.WIND10M_V, Variable.GUST10M, Variable.PRECIP}),
    "ECMWF_Wave": frozenset({Variable.HS, Variable.MWD, Variable.MWP}),
}


def _variables_for_model(model: str, kind: GribKind) -> frozenset[Variable]:
    return _MODEL_VARIABLES.get(model, frozenset())


def _extract_via_cfgrib(path: Path) -> GribFile:
    """Fallback: open with cfgrib and infer everything we can. Used for
    Phase-1-downloaded files whose names follow a different convention."""
    import xarray as xr

    ds = xr.open_dataset(path, engine="cfgrib")
    try:
        var_shortnames = set(ds.data_vars)
        kind = _infer_kind_from_shortnames(var_shortnames)
        # GRIB time coords give us the run anchor (first step is f000).
        if "time" in ds.coords:
            run = _to_datetime_utc(ds["time"].values.flatten()[0])
        else:
            run = datetime.now(UTC)
        # bbox from coordinate min/max
        lat = ds["latitude"].values
        lon = ds["longitude"].values
        bbox = BBox(
            north=float(lat.max()),
            south=float(lat.min()),
            east=float(lon.max()) if float(lon.max()) <= 180 else float(lon.max()) - 360,
            west=float(lon.min()) if float(lon.min()) <= 180 else float(lon.min()) - 360,
        )
        # horizon + step from valid-time coord
        if "step" in ds.coords:
            steps = ds["step"].values
            horizon_h = int(steps.max() / 3_600_000_000_000)  # ns -> hours
            step_h = int((steps[1] - steps[0]) / 3_600_000_000_000) if len(steps) > 1 else 3
        else:
            horizon_h = 0
            step_h = 3
        variables = _infer_variables_from_shortnames(var_shortnames)
        label = f"{path.stem[:24]}"
    finally:
        ds.close()
    return GribFile(
        path=path,
        label=label,
        model="unknown",
        kind=kind,
        run=run,
        bbox=bbox,
        horizon_h=horizon_h,
        step_h=step_h,
        variables=variables,
    )


def _infer_kind_from_shortnames(names: set[str]) -> GribKind:
    if names & {"swh", "mwd", "mwp", "HTSGW", "MWDIR", "MWPER"}:
        return "waves"
    if names & {"uo", "vo", "UOGRD", "VOGRD"}:
        return "currents"
    if names & {"10u", "10v", "UGRD", "VGRD"}:
        return "weather"
    return "mixed"


_GRIB_TO_VARIABLE: dict[str, Variable] = {
    "10u": Variable.WIND10M_U, "10v": Variable.WIND10M_V,
    "UGRD": Variable.WIND10M_U, "VGRD": Variable.WIND10M_V,
    "10fg": Variable.GUST10M, "GUST": Variable.GUST10M,
    "tp": Variable.PRECIP, "APCP": Variable.PRECIP,
    "cape": Variable.CAPE, "CAPE": Variable.CAPE,
    "swh": Variable.HS, "HTSGW": Variable.HS,
    "mwd": Variable.MWD, "MWDIR": Variable.MWD,
    "mwp": Variable.MWP, "MWPER": Variable.MWP,
    "uo": Variable.U_CURRENT, "UOGRD": Variable.U_CURRENT,
    "vo": Variable.V_CURRENT, "VOGRD": Variable.V_CURRENT,
}


def _infer_variables_from_shortnames(names: set[str]) -> frozenset[Variable]:
    return frozenset({v for k, v in _GRIB_TO_VARIABLE.items() if k in names})


def _to_datetime_utc(npdt) -> datetime:
    """numpy datetime64 -> UTC datetime."""
    import numpy as np

    return datetime.fromtimestamp(np.datetime64(npdt, "s").astype(int), tz=UTC)
```

- [ ] **Step 4: Run test to verify it passes**

Run: `export PATH="/c/Users/skyeAM/.local/bin:$PATH" && uv run pytest tests/viewer/test_grib_meta.py -v`
Expected: 7 passed.

Run: `export PATH="/c/Users/skyeAM/.local/bin:$PATH" && uv run ruff check src tests`
Expected: All checks passed.

- [ ] **Step 5: Commit**

```bash
git add src/weather4d/viewer/grib_meta.py tests/viewer/test_grib_meta.py
git -c user.email=ryan@altarecapital.com.au -c user.name="Ryan" commit -m "viewer: GRIB filename + cfgrib metadata extraction"
```

---

## Task 4: GPX parser (`viewer/gpx_io.py`)

**Files:**
- Create: `src/weather4d/viewer/gpx_io.py`
- Create: `tests/viewer/test_gpx_io.py`

- [ ] **Step 1: Write the failing test**

`tests/viewer/test_gpx_io.py`:
```python
from datetime import UTC, datetime
from pathlib import Path

import pytest

from weather4d.viewer.gpx_io import GpxParseError, parse_route


def test_parse_predictwind_route(sample_gpx: Path) -> None:
    route = parse_route(sample_gpx)
    assert route.source_model == "GFS"
    assert len(route.waypoints) == 59
    assert route.departure == datetime(2026, 5, 2, 1, 51, tzinfo=UTC)
    assert route.eta == datetime(2026, 5, 9, 1, 24, tzinfo=UTC)
    # Total nm verified manually in brainstorm: ~1276 nm
    assert 1270 <= route.total_nm <= 1285


def test_first_waypoint_fields(sample_gpx: Path) -> None:
    route = parse_route(sample_gpx)
    wp0 = route.waypoints[0]
    assert wp0.lat == pytest.approx(-26.15979, abs=1e-5)
    assert wp0.lon == pytest.approx(153.23733, abs=1e-5)
    assert wp0.time == datetime(2026, 5, 2, 1, 51, tzinfo=UTC)
    assert wp0.cog_deg == 137.0
    assert wp0.twd_deg == 171.0
    assert wp0.tws_kt_baked == 11.6
    assert wp0.twa_baked == "34S"
    assert wp0.pres_hpa_baked == 1017.0


def test_last_waypoint_fields(sample_gpx: Path) -> None:
    route = parse_route(sample_gpx)
    wpN = route.waypoints[-1]
    assert wpN.time == datetime(2026, 5, 9, 1, 24, tzinfo=UTC)
    assert wpN.cog_deg == 0.0  # last leg's bearing is 0


def test_label_format(sample_gpx: Path) -> None:
    route = parse_route(sample_gpx)
    assert route.label.startswith("Offshore")
    assert "GFS" in route.label or "02 May" in route.label


def test_unparseable_file_raises(tmp_path: Path) -> None:
    bad = tmp_path / "bad.gpx"
    bad.write_text("<gpx><not-a-route/></gpx>")
    with pytest.raises(GpxParseError):
        parse_route(bad)
```

- [ ] **Step 2: Run test to verify it fails**

Run: `export PATH="/c/Users/skyeAM/.local/bin:$PATH" && uv run pytest tests/viewer/test_gpx_io.py -v`
Expected: FAIL with `ModuleNotFoundError`.

- [ ] **Step 3: Implement `src/weather4d/viewer/gpx_io.py`**

```python
"""Parse GPX routes (PredictWind convention) into RouteFile records."""

from __future__ import annotations

import re
from datetime import UTC, datetime
from math import asin, cos, radians, sin, sqrt
from pathlib import Path

import gpxpy

from .types import RouteFile, Waypoint

# Name pattern: 20260502-0151-TWS11.6-TWD171-TWA34S-Pres1017
_NAME_RE = re.compile(
    r"^(?P<date>\d{8})-(?P<time>\d{4})-TWS(?P<tws>[\d.]+)-TWD(?P<twd>\d+)-"
    r"TWA(?P<twa>\d+[PSC]?)-Pres(?P<pres>\d+)"
)

# Earth radius in nautical miles for great-circle distance.
_R_NM = 3440.065


class GpxParseError(ValueError):
    """Raised when a GPX file cannot be parsed into a route."""


def parse_route(path: Path) -> RouteFile:
    """Parse a GPX file into a RouteFile. Expects PredictWind's structure:
    one <rte> element with <rtept>s whose <name> encodes time + wind data."""
    with path.open(encoding="utf-8") as f:
        gpx = gpxpy.parse(f)
    if not gpx.routes:
        raise GpxParseError(f"No <rte> in {path.name}")
    rte = gpx.routes[0]
    if not rte.points:
        raise GpxParseError(f"Route in {path.name} has no points")

    waypoints = tuple(_parse_point(p, path.name) for p in rte.points)
    source_model = (rte.source or rte.name or "unknown").strip()
    label = _build_label(path, source_model, waypoints[0].time)
    total_nm = _total_great_circle_nm(waypoints)
    return RouteFile(
        path=path,
        label=label,
        source_model=source_model,
        departure=waypoints[0].time,
        eta=waypoints[-1].time,
        total_nm=total_nm,
        waypoints=waypoints,
    )


def _parse_point(p, source_filename: str) -> Waypoint:
    name = p.name or ""
    m = _NAME_RE.match(name)
    if not m:
        raise GpxParseError(
            f"Waypoint name does not match PredictWind format in {source_filename}: {name!r}"
        )
    t = datetime.strptime(m.group("date") + m.group("time"), "%Y%m%d%H%M").replace(tzinfo=UTC)
    cog = _extract_extension_float(p, "brg", default=0.0)
    twd_ext = _extract_extension_float(p, "twd", default=float(m.group("twd")))
    return Waypoint(
        lat=p.latitude,
        lon=p.longitude,
        time=t,
        cog_deg=cog,
        twd_deg=twd_ext,
        tws_kt_baked=float(m.group("tws")),
        twa_baked=m.group("twa"),
        pres_hpa_baked=float(m.group("pres")),
    )


def _extract_extension_float(point, tag: str, *, default: float) -> float:
    """gpxpy stores extensions as a list of lxml Elements. Find one whose
    local-name matches `tag` (e.g. brg, twd) and return its float text."""
    for ext in (point.extensions or []):
        # lxml Element — tag is "{namespace}local". Match on local-name.
        local = ext.tag.rsplit("}", 1)[-1] if "}" in ext.tag else ext.tag
        if local == tag and ext.text:
            try:
                return float(ext.text)
            except ValueError:
                continue
    return default


def _build_label(path: Path, source_model: str, departure: datetime) -> str:
    # "Offshore Route GFS 02 May 01:51Z"  — derive from filename prefix
    # if it starts with "Offshore_Route_", else use the source model + time.
    stem = path.stem.replace("_", " ")
    if stem.lower().startswith("offshore route"):
        return f"{stem.split(' ')[0]} {stem.split(' ')[1]} {source_model} {departure.strftime('%d %b %H:%M')}Z"
    return f"{source_model} {departure.strftime('%d %b %H:%M')}Z"


def _total_great_circle_nm(waypoints: tuple[Waypoint, ...]) -> float:
    total = 0.0
    for a, b in zip(waypoints[:-1], waypoints[1:], strict=True):
        total += _great_circle_nm(a.lat, a.lon, b.lat, b.lon)
    return total


def _great_circle_nm(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    dlat = radians(lat2 - lat1)
    dlon = radians(lon2 - lon1)
    a = sin(dlat / 2) ** 2 + cos(radians(lat1)) * cos(radians(lat2)) * sin(dlon / 2) ** 2
    return 2 * _R_NM * asin(sqrt(a))
```

- [ ] **Step 4: Run test to verify it passes**

Run: `export PATH="/c/Users/skyeAM/.local/bin:$PATH" && uv run pytest tests/viewer/test_gpx_io.py -v`
Expected: 5 passed.

Run: `export PATH="/c/Users/skyeAM/.local/bin:$PATH" && uv run ruff check src tests`
Expected: All checks passed.

- [ ] **Step 5: Commit**

```bash
git add src/weather4d/viewer/gpx_io.py tests/viewer/test_gpx_io.py
git -c user.email=ryan@altarecapital.com.au -c user.name="Ryan" commit -m "viewer: gpxpy-based PredictWind GPX parser"
```

---

## Task 5: Wind math (`viewer/wind_math.py`)

**Files:**
- Create: `src/weather4d/viewer/wind_math.py`
- Create: `tests/viewer/test_wind_math.py`

- [ ] **Step 1: Write the failing test**

`tests/viewer/test_wind_math.py`:
```python
import pytest

from weather4d.viewer.wind_math import bsp_from_leg, true_to_apparent


def test_dead_into_wind() -> None:
    """Boat heading 0° (N), wind from 0° (N) at 10 kt, BSP=5: AWS=15, AWA=0."""
    aws, awa = true_to_apparent(tws=10.0, twd=0.0, bsp=5.0, cog=0.0)
    assert aws == pytest.approx(15.0, abs=1e-9)
    assert awa == pytest.approx(0.0, abs=1e-9)


def test_dead_down_wind() -> None:
    """Boat 0°, wind from 180° at 10 kt, BSP=5: wind from astern, apparent
    is 10 - 5 = 5 kt from astern; AWA = 180."""
    aws, awa = true_to_apparent(tws=10.0, twd=180.0, bsp=5.0, cog=0.0)
    assert aws == pytest.approx(5.0, abs=1e-9)
    assert abs(awa) == pytest.approx(180.0, abs=1e-9)


def test_beam_reach_starboard() -> None:
    """Boat 0°, wind from 90° (E) at 10 kt, BSP=5: beam-reach pulled forward."""
    aws, awa = true_to_apparent(tws=10.0, twd=90.0, bsp=5.0, cog=0.0)
    assert aws == pytest.approx((10**2 + 5**2) ** 0.5, abs=1e-9)  # ~11.18
    # Wind on starboard, pulled forward — AWA between 0 and 90, positive sign.
    assert 0 < awa < 90
    assert awa == pytest.approx(63.4349, abs=1e-3)


def test_beam_reach_port() -> None:
    """Wind from 270° (W), boat heading 0°: same magnitude, opposite tack."""
    aws, awa = true_to_apparent(tws=10.0, twd=270.0, bsp=5.0, cog=0.0)
    assert aws == pytest.approx((10**2 + 5**2) ** 0.5, abs=1e-9)
    assert -90 < awa < 0
    assert awa == pytest.approx(-63.4349, abs=1e-3)


def test_no_wind_creates_apparent_from_motion() -> None:
    """Boat moving at 5 kt N, no wind: AWS=5 from the bow, AWA=0."""
    aws, awa = true_to_apparent(tws=0.0, twd=0.0, bsp=5.0, cog=0.0)
    assert aws == pytest.approx(5.0, abs=1e-9)
    assert awa == pytest.approx(0.0, abs=1e-9)


def test_at_anchor_apparent_equals_true() -> None:
    """BSP=0: AWS=TWS, AWA computed from TWD-COG."""
    aws, awa = true_to_apparent(tws=12.0, twd=45.0, bsp=0.0, cog=0.0)
    assert aws == pytest.approx(12.0, abs=1e-9)
    assert awa == pytest.approx(45.0, abs=1e-3)


def test_bsp_from_leg_meridian() -> None:
    """1° latitude north at the equator ≈ 60 nm. 1 hour → 60 kt."""
    from datetime import UTC, datetime
    t1 = datetime(2026, 5, 2, 0, 0, tzinfo=UTC)
    t2 = datetime(2026, 5, 2, 1, 0, tzinfo=UTC)
    bsp = bsp_from_leg(lat1=0.0, lon1=0.0, lat2=1.0, lon2=0.0, t1=t1, t2=t2)
    assert bsp == pytest.approx(60.04, abs=0.5)


def test_bsp_from_leg_zero_dt_raises() -> None:
    from datetime import UTC, datetime
    t = datetime(2026, 5, 2, 0, 0, tzinfo=UTC)
    with pytest.raises(ValueError, match="zero duration"):
        bsp_from_leg(lat1=0.0, lon1=0.0, lat2=1.0, lon2=0.0, t1=t, t2=t)
```

- [ ] **Step 2: Run test to verify it fails**

Run: `export PATH="/c/Users/skyeAM/.local/bin:$PATH" && uv run pytest tests/viewer/test_wind_math.py -v`
Expected: FAIL with `ModuleNotFoundError`.

- [ ] **Step 3: Implement `src/weather4d/viewer/wind_math.py`**

```python
"""Pure sailing-physics functions: true→apparent wind, BSP from route leg."""

from __future__ import annotations

import math
from datetime import datetime

_R_NM = 3440.065  # earth radius in nautical miles


def true_to_apparent(*, tws: float, twd: float, bsp: float, cog: float) -> tuple[float, float]:
    """Compute (apparent wind speed kt, signed apparent wind angle deg).

    Convention:
      TWD/COG are compass bearings in degrees, "from where the wind blows /
      where the boat heads" respectively.
      AWA is signed: positive = starboard side (wind on right of bow),
      negative = port side. Magnitude in [0, 180].

    Formula (vector addition, boat-relative frame with bow along +y):
      relative wind direction = TWD - COG (degrees from bow)
      x: tws * sin(rel)               # crosswind component
      y: tws * cos(rel) + bsp         # longitudinal: boat motion adds opposing wind
      AWS = hypot(x, y)
      AWA = degrees(atan2(x, y))
    """
    rel = math.radians(twd - cog)
    awa_x = tws * math.sin(rel)
    awa_y = tws * math.cos(rel) + bsp
    aws = math.hypot(awa_x, awa_y)
    awa = math.degrees(math.atan2(awa_x, awa_y))
    return aws, awa


def bsp_from_leg(
    *, lat1: float, lon1: float, lat2: float, lon2: float, t1: datetime, t2: datetime
) -> float:
    """Boat speed for a leg = great-circle distance (nm) / hours elapsed."""
    dt_s = (t2 - t1).total_seconds()
    if dt_s <= 0:
        raise ValueError("leg has zero duration")
    return _great_circle_nm(lat1, lon1, lat2, lon2) / (dt_s / 3600)


def _great_circle_nm(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    dlat = math.radians(lat2 - lat1)
    dlon = math.radians(lon2 - lon1)
    a = (
        math.sin(dlat / 2) ** 2
        + math.cos(math.radians(lat1)) * math.cos(math.radians(lat2)) * math.sin(dlon / 2) ** 2
    )
    return 2 * _R_NM * math.asin(math.sqrt(a))
```

- [ ] **Step 4: Run test to verify it passes**

Run: `export PATH="/c/Users/skyeAM/.local/bin:$PATH" && uv run pytest tests/viewer/test_wind_math.py -v`
Expected: 8 passed.

Run: `export PATH="/c/Users/skyeAM/.local/bin:$PATH" && uv run ruff check src tests`
Expected: All checks passed.

- [ ] **Step 5: Commit**

```bash
git add src/weather4d/viewer/wind_math.py tests/viewer/test_wind_math.py
git -c user.email=ryan@altarecapital.com.au -c user.name="Ryan" commit -m "viewer: true_to_apparent + bsp_from_leg pure functions"
```

---

## Task 6: Time/space interpolation (`viewer/interpolation.py`)

**Files:**
- Create: `src/weather4d/viewer/interpolation.py`
- Create: `tests/viewer/test_interpolation.py`

- [ ] **Step 1: Write the failing test**

`tests/viewer/test_interpolation.py`:
```python
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from weather4d.viewer.gpx_io import parse_route
from weather4d.viewer.grib_meta import extract_grib_meta
from weather4d.viewer.interpolation import (
    interpolate_route,
    sample_grib,
)


def test_sample_grib_returns_scalars(sample_gfs_grib: Path) -> None:
    grib = extract_grib_meta(sample_gfs_grib)
    # Sample at a point inside the bbox, at the run time itself.
    values = sample_grib(grib, lat=-26.0, lon=153.0, t=grib.run)
    assert isinstance(values, dict)
    # GFS_WRPaG carries 10u, 10v, etc. (cfgrib shortName)
    assert "10u" in values or "u10" in values
    assert isinstance(next(iter(values.values())), float)


def test_sample_grib_at_step_3h(sample_gfs_grib: Path) -> None:
    grib = extract_grib_meta(sample_gfs_grib)
    values = sample_grib(grib, lat=-26.0, lon=153.0, t=grib.run + timedelta(hours=3))
    assert "10u" in values or "u10" in values


def test_interpolate_route_at_first_waypoint(sample_gpx: Path) -> None:
    route = parse_route(sample_gpx)
    wp = interpolate_route(route, route.waypoints[0].time)
    assert wp.lat == pytest.approx(route.waypoints[0].lat, abs=1e-6)
    assert wp.lon == pytest.approx(route.waypoints[0].lon, abs=1e-6)
    assert wp.cog_deg == route.waypoints[0].cog_deg
    # BSP for first leg ~6.89 kt (verified in brainstorm)
    assert 6.0 < wp.bsp_kt < 8.0


def test_interpolate_route_midway_between_waypoints(sample_gpx: Path) -> None:
    route = parse_route(sample_gpx)
    a, b = route.waypoints[0], route.waypoints[1]
    midpoint_time = a.time + (b.time - a.time) / 2
    wp = interpolate_route(route, midpoint_time)
    # Linear lat/lon interp between two close points
    assert wp.lat == pytest.approx((a.lat + b.lat) / 2, abs=1e-3)
    assert wp.lon == pytest.approx((a.lon + b.lon) / 2, abs=1e-3)
    # BSP equals the leg BSP (constant within leg)
    assert wp.bsp_kt > 0


def test_interpolate_route_clamps_before_departure(sample_gpx: Path) -> None:
    route = parse_route(sample_gpx)
    before = route.departure - timedelta(hours=5)
    wp = interpolate_route(route, before)
    # Returns the first waypoint clamped
    assert wp.lat == route.waypoints[0].lat
    assert wp.lon == route.waypoints[0].lon


def test_interpolate_route_clamps_after_eta(sample_gpx: Path) -> None:
    route = parse_route(sample_gpx)
    after = route.eta + timedelta(hours=5)
    wp = interpolate_route(route, after)
    assert wp.lat == route.waypoints[-1].lat
    assert wp.lon == route.waypoints[-1].lon
```

- [ ] **Step 2: Run test to verify it fails**

Run: `export PATH="/c/Users/skyeAM/.local/bin:$PATH" && uv run pytest tests/viewer/test_interpolation.py -v`
Expected: FAIL with `ModuleNotFoundError`.

- [ ] **Step 3: Implement `src/weather4d/viewer/interpolation.py`**

```python
"""Time + space interpolation of GRIB data and GPX routes."""

from __future__ import annotations

from datetime import datetime, timedelta

import xarray as xr

from .types import GribFile, InterpolatedWaypoint, RouteFile, Waypoint
from .wind_math import bsp_from_leg


def sample_grib(
    grib: GribFile, *, lat: float, lon: float, t: datetime
) -> dict[str, float]:
    """Open `grib` with cfgrib and interpolate (t, lat, lon) → dict of
    {GRIB shortName: float}. Returns scalar floats. Closes the dataset.
    """
    ds = xr.open_dataset(grib.path, engine="cfgrib")
    try:
        # Normalize longitude convention if file uses 0..360
        lon_use = lon
        lons = ds["longitude"].values
        if lons.min() >= 0 and lon < 0:
            lon_use = lon + 360
        # cfgrib produces a `valid_time` coordinate (run + step). Interpolate
        # along that axis. If only `time` is present (single step), use it.
        time_coord = "valid_time" if "valid_time" in ds.coords else "time"
        sliced = ds.interp({time_coord: t, "latitude": lat, "longitude": lon_use})
        out: dict[str, float] = {}
        for name in sliced.data_vars:
            value = float(sliced[name].values)
            out[name] = value
    finally:
        ds.close()
    return out


def interpolate_route(route: RouteFile, t: datetime) -> InterpolatedWaypoint:
    """Linearly interpolate position + COG along the route at time `t`.

    Outside [departure, eta], returns the nearest endpoint clamped (with the
    leg's BSP from the adjacent leg). BSP is the mean speed across the leg
    containing `t` — not interpolated, since it's a leg-level quantity.
    """
    wps = route.waypoints
    if t <= wps[0].time:
        return _from_waypoint_with_bsp(wps[0], wps[0], wps[1])
    if t >= wps[-1].time:
        return _from_waypoint_with_bsp(wps[-1], wps[-2], wps[-1])

    # Find bracketing waypoints
    for i in range(len(wps) - 1):
        a, b = wps[i], wps[i + 1]
        if a.time <= t <= b.time:
            frac = _fraction(a.time, b.time, t)
            lat = a.lat + frac * (b.lat - a.lat)
            lon = a.lon + frac * (b.lon - a.lon)
            cog = a.cog_deg  # COG is leg-constant
            twd = a.twd_deg + frac * (b.twd_deg - a.twd_deg)
            bsp = bsp_from_leg(
                lat1=a.lat, lon1=a.lon, lat2=b.lat, lon2=b.lon, t1=a.time, t2=b.time
            )
            return InterpolatedWaypoint(
                lat=lat, lon=lon, time=t, cog_deg=cog, twd_deg=twd, bsp_kt=bsp,
            )
    # Should not reach here given the bracketing check above
    raise RuntimeError("interpolate_route: failed to bracket time")


def _from_waypoint_with_bsp(
    wp: Waypoint, leg_a: Waypoint, leg_b: Waypoint
) -> InterpolatedWaypoint:
    """Build an InterpolatedWaypoint at `wp`'s coords with BSP from a given leg."""
    bsp = bsp_from_leg(
        lat1=leg_a.lat, lon1=leg_a.lon, lat2=leg_b.lat, lon2=leg_b.lon,
        t1=leg_a.time, t2=leg_b.time,
    )
    return InterpolatedWaypoint(
        lat=wp.lat, lon=wp.lon, time=wp.time,
        cog_deg=wp.cog_deg, twd_deg=wp.twd_deg, bsp_kt=bsp,
    )


def _fraction(t0: datetime, t1: datetime, t: datetime) -> float:
    span = (t1 - t0).total_seconds()
    return ((t - t0).total_seconds() / span) if span > 0 else 0.0
```

- [ ] **Step 4: Run test to verify it passes**

Run: `export PATH="/c/Users/skyeAM/.local/bin:$PATH" && uv run pytest tests/viewer/test_interpolation.py -v`
Expected: 6 passed.

If a test fails because cfgrib's variable shortName is `u10` not `10u` (or vice versa) on this specific file, look at `xr.open_dataset(path, engine="cfgrib").data_vars` to find the actual key, and fix the test assertion to match. Do NOT change the interpolation code.

Run: `export PATH="/c/Users/skyeAM/.local/bin:$PATH" && uv run ruff check src tests`
Expected: All checks passed.

- [ ] **Step 5: Commit**

```bash
git add src/weather4d/viewer/interpolation.py tests/viewer/test_interpolation.py
git -c user.email=ryan@altarecapital.com.au -c user.name="Ryan" commit -m "viewer: time + space interpolation for GRIBs and routes"
```

---

## Task 7: Instruments aggregator (`viewer/instruments.py`)

**Files:**
- Create: `src/weather4d/viewer/instruments.py`
- Create: `tests/viewer/test_instruments.py`

- [ ] **Step 1: Write the failing test**

`tests/viewer/test_instruments.py`:
```python
from datetime import timedelta
from pathlib import Path

import pytest

from weather4d.viewer.gpx_io import parse_route
from weather4d.viewer.grib_meta import extract_grib_meta
from weather4d.viewer.instruments import compute_instruments
from weather4d.viewer.types import ActiveSelection


def test_compute_instruments_full_selection(
    sample_gfs_grib: Path, sample_ecmwf_wave_grib: Path, sample_gpx: Path
) -> None:
    weather = extract_grib_meta(sample_gfs_grib)
    waves = extract_grib_meta(sample_ecmwf_wave_grib)
    route = parse_route(sample_gpx)
    sel = ActiveSelection(
        weather=weather,
        waves_currents=waves,
        route=route,
        playhead_time=route.departure + timedelta(hours=12),
    )
    inst = compute_instruments(sel, sel.playhead_time)
    assert 0 <= inst.tws <= 100
    assert 0 <= inst.twd < 360
    assert inst.aws >= 0
    assert -180 <= inst.awa <= 180
    assert inst.tack in {"P", "S"}
    assert inst.bsp > 0
    assert inst.hs is None or inst.hs >= 0
    assert -90 <= inst.pos[0] <= 90
    assert -180 <= inst.pos[1] <= 180
    assert 0 <= inst.cog < 360


def test_compute_instruments_without_route_raises(
    sample_gfs_grib: Path,
) -> None:
    weather = extract_grib_meta(sample_gfs_grib)
    sel = ActiveSelection(
        weather=weather, waves_currents=None, route=None,
        playhead_time=weather.run,
    )
    with pytest.raises(ValueError, match="route"):
        compute_instruments(sel, sel.playhead_time)


def test_compute_instruments_without_weather_raises(sample_gpx: Path) -> None:
    route = parse_route(sample_gpx)
    sel = ActiveSelection(
        weather=None, waves_currents=None, route=route,
        playhead_time=route.departure,
    )
    with pytest.raises(ValueError, match="weather"):
        compute_instruments(sel, sel.playhead_time)
```

- [ ] **Step 2: Run test to verify it fails**

Run: `export PATH="/c/Users/skyeAM/.local/bin:$PATH" && uv run pytest tests/viewer/test_instruments.py -v`
Expected: FAIL with `ModuleNotFoundError`.

- [ ] **Step 3: Implement `src/weather4d/viewer/instruments.py`**

```python
"""Aggregate GRIB samples + route position into a single instrument readout."""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime

from .interpolation import interpolate_route, sample_grib
from .types import ActiveSelection
from .wind_math import true_to_apparent

# cfgrib variable shortName aliases — different files use different conventions
_U_KEYS = ("10u", "u10", "UGRD")
_V_KEYS = ("10v", "v10", "VGRD")
_GUST_KEYS = ("10fg", "i10fg", "GUST")
_PRECIP_KEYS = ("tp", "APCP")
_CAPE_KEYS = ("cape", "CAPE")
_HS_KEYS = ("swh", "HTSGW")


@dataclass(frozen=True)
class Instruments:
    tws: float          # kt
    twd: float          # deg, met convention "from"
    aws: float          # kt
    awa: float          # deg, magnitude in [0, 180]
    tack: str           # "P" or "S"
    bsp: float          # kt
    hs: float | None    # m
    precip: float | None    # mm/h
    cape: float | None      # J/kg
    pos: tuple[float, float]    # (lat, lon)
    cog: float          # deg


def compute_instruments(sel: ActiveSelection, t: datetime) -> Instruments:
    if sel.route is None:
        raise ValueError("compute_instruments requires a route in ActiveSelection")
    if sel.weather is None:
        raise ValueError("compute_instruments requires a weather source in ActiveSelection")

    wp = interpolate_route(sel.route, t)
    bsp = wp.bsp_kt
    cog = wp.cog_deg
    pos = (wp.lat, wp.lon)

    wx = sample_grib(sel.weather, lat=wp.lat, lon=wp.lon, t=t)
    u = _first_present(wx, _U_KEYS)
    v = _first_present(wx, _V_KEYS)
    if u is None or v is None:
        raise ValueError(f"weather GRIB missing wind components; have {sorted(wx)}")
    tws = math.hypot(u, v) * _MS_TO_KT
    # Met convention: TWD is the direction the wind blows FROM. The (u, v)
    # vector points TO; "from" is opposite, hence atan2(-u, -v).
    twd = math.degrees(math.atan2(-u, -v)) % 360

    aws, awa_signed = true_to_apparent(tws=tws, twd=twd, bsp=bsp, cog=cog)
    tack = "P" if awa_signed < 0 else "S"

    hs: float | None = None
    if sel.waves_currents is not None:
        try:
            waves = sample_grib(sel.waves_currents, lat=wp.lat, lon=wp.lon, t=t)
            hs = _first_present(waves, _HS_KEYS)
        except Exception:
            hs = None

    return Instruments(
        tws=tws, twd=twd, aws=aws, awa=abs(awa_signed), tack=tack,
        bsp=bsp,
        hs=hs,
        precip=_first_present(wx, _PRECIP_KEYS),
        cape=_first_present(wx, _CAPE_KEYS),
        pos=pos, cog=cog,
    )


def _first_present(d: dict[str, float], keys: tuple[str, ...]) -> float | None:
    for k in keys:
        if k in d:
            return d[k]
    return None


# GRIB stores wind in m/s; UI displays knots.
_MS_TO_KT = 1.943844
```

- [ ] **Step 4: Run test to verify it passes**

Run: `export PATH="/c/Users/skyeAM/.local/bin:$PATH" && uv run pytest tests/viewer/test_instruments.py -v`
Expected: 3 passed.

Run: `export PATH="/c/Users/skyeAM/.local/bin:$PATH" && uv run ruff check src tests`
Expected: All checks passed.

- [ ] **Step 5: Commit**

```bash
git add src/weather4d/viewer/instruments.py tests/viewer/test_instruments.py
git -c user.email=ryan@altarecapital.com.au -c user.name="Ryan" commit -m "viewer: compute_instruments aggregates GRIB + route into readouts"
```

---

## Task 8: Library + file watcher (`viewer/library.py`)

**Files:**
- Create: `src/weather4d/viewer/library.py`
- Create: `tests/viewer/test_library.py`

- [ ] **Step 1: Write the failing test**

`tests/viewer/test_library.py`:
```python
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


def test_scan_handles_unknown_files(tmp_path: Path, predictwind_dir: Path) -> None:
    """Unrecognised files in the folder should be skipped without crashing."""
    (tmp_path / "junk.txt").write_text("not a grib")
    shutil.copy2(
        predictwind_dir / "Offshore_Route_GFS_20260502_0151Z.gpx",
        tmp_path / "Offshore_Route_GFS_20260502_0151Z.gpx",
    )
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
    lib.add_file(target)
    assert len(lib.routes) == 1
    assert lib.routes[0].path == target


def test_add_file_unknown_extension_ignored(tmp_path: Path) -> None:
    bad = tmp_path / "ignore.txt"
    bad.write_text("nothing")
    lib = Library()
    lib.add_file(bad)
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
```

- [ ] **Step 2: Run test to verify it fails**

Run: `export PATH="/c/Users/skyeAM/.local/bin:$PATH" && uv run pytest tests/viewer/test_library.py -v`
Expected: FAIL with `ModuleNotFoundError`.

- [ ] **Step 3: Implement `src/weather4d/viewer/library.py`**

```python
"""In-memory GRIB + Route registries with optional folder watching."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Literal

from .gpx_io import GpxParseError, parse_route
from .grib_meta import GribMetaError, extract_grib_meta
from .types import GribFile, RouteFile

_GRIB_EXTS = {".grb", ".grib", ".grib2", ".nc"}
_GPX_EXTS = {".gpx"}

_OnChange = Callable[[], None]


class Library:
    """In-memory registry of loaded GRIBs and routes.

    Use `scan_folder` to populate from a directory, `add_file` for individual
    drops, or `start_watching` to wire up a watchdog observer (added in T15
    when the GUI mounts the library)."""

    def __init__(self) -> None:
        self._gribs: dict[Path, GribFile] = {}
        self._routes: dict[Path, RouteFile] = {}
        self._listeners: list[_OnChange] = []

    @property
    def gribs(self) -> tuple[GribFile, ...]:
        return tuple(self._gribs.values())

    @property
    def routes(self) -> tuple[RouteFile, ...]:
        return tuple(self._routes.values())

    def on_change(self, listener: _OnChange) -> None:
        self._listeners.append(listener)

    def add_file(self, path: Path) -> Literal["grib", "route"] | None:
        """Add a single file. Returns kind on success, None if unsupported."""
        kind = _classify(path)
        if kind is None:
            return None
        try:
            if kind == "grib":
                self._gribs[path] = extract_grib_meta(path)
            else:
                self._routes[path] = parse_route(path)
        except (GribMetaError, GpxParseError):
            return None
        self._notify()
        return kind

    def remove_file(self, path: Path) -> bool:
        removed = False
        if path in self._gribs:
            del self._gribs[path]
            removed = True
        if path in self._routes:
            del self._routes[path]
            removed = True
        if removed:
            self._notify()
        return removed

    def scan_folder(self, folder: Path) -> None:
        for child in _walk_files(folder):
            self.add_file(child)
        # `add_file` notifies per-file. For a bulk scan, suppress per-file
        # notifications by deferring to one final notify? Keep simple for now.

    def _notify(self) -> None:
        for ln in self._listeners:
            ln()


def _classify(path: Path) -> Literal["grib", "route"] | None:
    suffix = path.suffix.lower()
    if suffix in _GRIB_EXTS:
        return "grib"
    if suffix in _GPX_EXTS:
        return "route"
    return None


def _walk_files(folder: Path) -> Iterable[Path]:
    for p in folder.rglob("*"):
        if p.is_file():
            yield p
```

- [ ] **Step 4: Run test to verify it passes**

Run: `export PATH="/c/Users/skyeAM/.local/bin:$PATH" && uv run pytest tests/viewer/test_library.py -v`
Expected: 6 passed.

Run: `export PATH="/c/Users/skyeAM/.local/bin:$PATH" && uv run ruff check src tests`
Expected: All checks passed.

- [ ] **Step 5: Commit**

```bash
git add src/weather4d/viewer/library.py tests/viewer/test_library.py
git -c user.email=ryan@altarecapital.com.au -c user.name="Ryan" commit -m "viewer: Library registry for GRIBs + routes with on_change callbacks"
```

---

## Task 9: Raster renderer (`viewer/raster_render.py`)

**Files:**
- Create: `src/weather4d/viewer/raster_render.py`
- Create: `tests/viewer/test_raster_render.py`

- [ ] **Step 1: Write the failing test**

`tests/viewer/test_raster_render.py`:
```python
from datetime import timedelta
from pathlib import Path

from weather4d.viewer.grib_meta import extract_grib_meta
from weather4d.viewer.raster_render import (
    render_pressure_isobars,
    render_scalar_heatmap,
    render_wind_barbs,
)


def test_render_wind_barbs_produces_png(tmp_path: Path, sample_gfs_grib: Path) -> None:
    grib = extract_grib_meta(sample_gfs_grib)
    out = tmp_path / "barbs.png"
    bbox = render_wind_barbs(grib, t=grib.run, out_path=out)
    assert out.exists()
    assert out.stat().st_size > 1000
    assert out.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"
    # bbox is (south, west, north, east) for Leaflet bounds
    assert len(bbox) == 4


def test_render_scalar_heatmap_precip(tmp_path: Path, sample_gfs_grib: Path) -> None:
    grib = extract_grib_meta(sample_gfs_grib)
    out = tmp_path / "precip.png"
    bbox = render_scalar_heatmap(grib, var="precip", t=grib.run, out_path=out)
    assert out.exists()
    assert out.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"


def test_render_pressure_isobars(tmp_path: Path, sample_gfs_grib: Path) -> None:
    grib = extract_grib_meta(sample_gfs_grib)
    out = tmp_path / "pressure.png"
    bbox = render_pressure_isobars(grib, t=grib.run, out_path=out)
    assert out.exists()
    assert out.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"


def test_render_at_later_time(tmp_path: Path, sample_gfs_grib: Path) -> None:
    """Renders at f024 (the spec says interpolate, so any in-range time works)."""
    grib = extract_grib_meta(sample_gfs_grib)
    out = tmp_path / "barbs_24h.png"
    render_wind_barbs(grib, t=grib.run + timedelta(hours=24), out_path=out)
    assert out.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `export PATH="/c/Users/skyeAM/.local/bin:$PATH" && uv run pytest tests/viewer/test_raster_render.py -v`
Expected: FAIL with `ModuleNotFoundError`.

- [ ] **Step 3: Implement `src/weather4d/viewer/raster_render.py`**

```python
"""matplotlib-based raster generation for Leaflet imageOverlay layers.

Each render function:
1. Opens the GRIB with cfgrib
2. Interpolates to the requested time
3. Rasterises with matplotlib (no axes, no title, transparent background)
4. Saves PNG to `out_path`
5. Returns (south, west, north, east) for L.imageOverlay bounds
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Literal

import matplotlib

matplotlib.use("Agg")  # headless — no Qt clash
import matplotlib.pyplot as plt
import numpy as np
import xarray as xr

from .types import GribFile

ScalarVar = Literal["precip", "cape", "Hs", "current_speed"]

# cfgrib shortName aliases (same as instruments.py — keep in sync).
_U_KEYS = ("10u", "u10", "UGRD")
_V_KEYS = ("10v", "v10", "VGRD")
_PRESSURE_KEYS = ("msl", "prmsl", "PRMSL", "MSL")
_PRECIP_KEYS = ("tp", "APCP")
_CAPE_KEYS = ("cape", "CAPE")
_HS_KEYS = ("swh", "HTSGW")
_UCURR_KEYS = ("uo", "UOGRD")
_VCURR_KEYS = ("vo", "VOGRD")


def render_wind_barbs(
    grib: GribFile, *, t: datetime, out_path: Path,
    barb_density_deg: float = 1.5,
) -> tuple[float, float, float, float]:
    """Render wind barbs at the given time as a transparent PNG."""
    ds = _open_and_interp(grib, t)
    try:
        u = _da_first(ds, _U_KEYS)
        v = _da_first(ds, _V_KEYS)
        if u is None or v is None:
            raise ValueError(f"wind components missing in {grib.path.name}")
        lats = ds["latitude"].values
        lons = _normalize_lons(ds["longitude"].values)
        # Resample for barb density
        lat_step = max(1, int(barb_density_deg / abs(lats[1] - lats[0])))
        lon_step = max(1, int(barb_density_deg / abs(lons[1] - lons[0])))
        lat_grid, lon_grid = np.meshgrid(lats[::lat_step], lons[::lon_step], indexing="ij")
        u_sub = u.values[::lat_step, ::lon_step] * 1.943844  # m/s -> kt
        v_sub = v.values[::lat_step, ::lon_step] * 1.943844

        bbox = _bbox_of(lats, lons)
        fig = _fig_for_bbox(bbox)
        ax = fig.add_axes((0, 0, 1, 1))
        ax.set_xlim(bbox[1], bbox[3])  # west, east
        ax.set_ylim(bbox[0], bbox[2])  # south, north
        ax.barbs(lon_grid, lat_grid, u_sub, v_sub, length=5, linewidth=0.7, color="#222")
        ax.set_axis_off()
        fig.savefig(out_path, dpi=120, transparent=True, bbox_inches=None, pad_inches=0)
        plt.close(fig)
        return bbox
    finally:
        ds.close()


def render_scalar_heatmap(
    grib: GribFile, *, var: ScalarVar, t: datetime, out_path: Path,
) -> tuple[float, float, float, float]:
    """Render one scalar variable as a color heatmap (alpha 0.45)."""
    ds = _open_and_interp(grib, t)
    try:
        data = _scalar_for(ds, var)
        if data is None:
            raise ValueError(f"variable {var} not in {grib.path.name}")
        lats = ds["latitude"].values
        lons = _normalize_lons(ds["longitude"].values)
        bbox = _bbox_of(lats, lons)
        fig = _fig_for_bbox(bbox)
        ax = fig.add_axes((0, 0, 1, 1))
        ax.set_xlim(bbox[1], bbox[3])
        ax.set_ylim(bbox[0], bbox[2])
        cmap = _cmap_for(var)
        ax.pcolormesh(lons, lats, data, cmap=cmap, alpha=0.45, shading="auto")
        ax.set_axis_off()
        fig.savefig(out_path, dpi=120, transparent=True, bbox_inches=None, pad_inches=0)
        plt.close(fig)
        return bbox
    finally:
        ds.close()


def render_pressure_isobars(
    grib: GribFile, *, t: datetime, out_path: Path,
) -> tuple[float, float, float, float]:
    """Render pressure as faded gray contour lines."""
    ds = _open_and_interp(grib, t)
    try:
        p = _da_first(ds, _PRESSURE_KEYS)
        if p is None:
            # No pressure in this file — write a transparent placeholder so
            # the caller still gets a valid PNG bbox to overlay.
            lats = ds["latitude"].values
            lons = _normalize_lons(ds["longitude"].values)
            bbox = _bbox_of(lats, lons)
            fig = _fig_for_bbox(bbox)
            fig.savefig(out_path, dpi=120, transparent=True, bbox_inches=None, pad_inches=0)
            plt.close(fig)
            return bbox
        lats = ds["latitude"].values
        lons = _normalize_lons(ds["longitude"].values)
        bbox = _bbox_of(lats, lons)
        fig = _fig_for_bbox(bbox)
        ax = fig.add_axes((0, 0, 1, 1))
        ax.set_xlim(bbox[1], bbox[3])
        ax.set_ylim(bbox[0], bbox[2])
        # Pressure in Pa — convert to hPa for the contour spacing
        ax.contour(lons, lats, p.values / 100.0, levels=20, colors="#888", linewidths=0.6, alpha=0.35)
        ax.set_axis_off()
        fig.savefig(out_path, dpi=120, transparent=True, bbox_inches=None, pad_inches=0)
        plt.close(fig)
        return bbox
    finally:
        ds.close()


# ---- helpers ----

def _open_and_interp(grib: GribFile, t: datetime) -> xr.Dataset:
    ds = xr.open_dataset(grib.path, engine="cfgrib")
    time_coord = "valid_time" if "valid_time" in ds.coords else "time"
    return ds.interp({time_coord: t})


def _da_first(ds: xr.Dataset, keys: tuple[str, ...]) -> xr.DataArray | None:
    for k in keys:
        if k in ds.data_vars:
            return ds[k]
    return None


def _normalize_lons(lons: np.ndarray) -> np.ndarray:
    """Convert 0..360 to -180..180 if needed."""
    if lons.min() >= 0 and lons.max() > 180:
        return np.where(lons > 180, lons - 360, lons)
    return lons


def _bbox_of(lats: np.ndarray, lons: np.ndarray) -> tuple[float, float, float, float]:
    return (float(lats.min()), float(lons.min()), float(lats.max()), float(lons.max()))


def _fig_for_bbox(bbox: tuple[float, float, float, float]):
    south, west, north, east = bbox
    h = max(north - south, 1e-3)
    w = max(east - west, 1e-3)
    aspect = w / h
    fig = plt.figure(figsize=(8 * aspect, 8), dpi=120, frameon=False)
    return fig


def _scalar_for(ds: xr.Dataset, var: ScalarVar) -> np.ndarray | None:
    keymap = {
        "precip": _PRECIP_KEYS,
        "cape": _CAPE_KEYS,
        "Hs": _HS_KEYS,
    }
    if var == "current_speed":
        u = _da_first(ds, _UCURR_KEYS)
        v = _da_first(ds, _VCURR_KEYS)
        if u is None or v is None:
            return None
        return np.hypot(u.values, v.values)
    da = _da_first(ds, keymap.get(var, ()))
    return None if da is None else da.values


def _cmap_for(var: ScalarVar) -> str:
    return {
        "precip": "Blues",
        "cape": "YlOrRd",
        "Hs": "viridis_r",
        "current_speed": "viridis",
    }[var]
```

- [ ] **Step 4: Run test to verify it passes**

Run: `export PATH="/c/Users/skyeAM/.local/bin:$PATH" && uv run pytest tests/viewer/test_raster_render.py -v`
Expected: 4 passed.

If a render fails because the test GRIB doesn't have the variable (e.g. `ECMWF_Wave` has no precip/cape/wind), the test for that var will assert against a `ValueError` raised by the renderer. The current tests only render variables we know are in the GFS sample.

Run: `export PATH="/c/Users/skyeAM/.local/bin:$PATH" && uv run ruff check src tests`
Expected: All checks passed.

- [ ] **Step 5: Commit**

```bash
git add src/weather4d/viewer/raster_render.py tests/viewer/test_raster_render.py
git -c user.email=ryan@altarecapital.com.au -c user.name="Ryan" commit -m "viewer: matplotlib raster renderers for wind barbs, scalars, isobars"
```

---

## Task 10: Viewer map widget (`ui/viewer/viewer_map.py` + html)

**Files:**
- Create: `src/weather4d/ui/viewer/__init__.py`
- Create: `src/weather4d/ui/viewer/viewer_map.html`
- Create: `src/weather4d/ui/viewer/viewer_map.py`
- Create: `tests/viewer/test_ui_viewer_map.py`

- [ ] **Step 1: Create `src/weather4d/ui/viewer/__init__.py`**

```python
"""Viewer-tab Qt widgets."""
```

- [ ] **Step 2: Create `src/weather4d/ui/viewer/viewer_map.html`**

```html
<!doctype html>
<html>
<head>
  <meta charset="utf-8" />
  <title>weather4d viewer map</title>
  <link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css" />
  <style>html,body,#map{margin:0;height:100%;width:100%;background:#eef;}</style>
</head>
<body>
  <div id="map"></div>
  <script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"></script>
  <script src="qrc:///qtwebchannel/qwebchannel.js"></script>
  <script>
    const map = L.map('map', { worldCopyJump: true }).setView([0, 0], 2);
    L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
      maxZoom: 19,
      attribution: '&copy; OpenStreetMap'
    }).addTo(map);

    // Named imageOverlay slots — clearLayer + setLayer keyed by name.
    const overlays = {};

    window.setOverlay = (name, url, south, west, north, east) => {
      if (overlays[name]) { map.removeLayer(overlays[name]); }
      overlays[name] = L.imageOverlay(url, [[south, west], [north, east]], {opacity: 1});
      overlays[name].addTo(map);
    };

    window.clearOverlay = (name) => {
      if (overlays[name]) { map.removeLayer(overlays[name]); delete overlays[name]; }
    };

    window.clearAllOverlays = () => {
      for (const name of Object.keys(overlays)) {
        map.removeLayer(overlays[name]);
        delete overlays[name];
      }
    };

    let routeLine = null;
    let boatMarker = null;
    window.setRoute = (latlngs) => {
      if (routeLine) { map.removeLayer(routeLine); }
      routeLine = L.polyline(latlngs, { color: '#1e88e5', weight: 3 }).addTo(map);
      map.fitBounds(routeLine.getBounds(), { padding: [40, 40] });
    };

    window.setBoat = (lat, lon, cog_deg) => {
      if (boatMarker) { map.removeLayer(boatMarker); }
      const icon = L.divIcon({
        className: 'boat-icon',
        html: `<div style="transform: rotate(${cog_deg}deg); font-size: 20px;">▲</div>`,
        iconSize: [20, 20], iconAnchor: [10, 10],
      });
      boatMarker = L.marker([lat, lon], { icon }).addTo(map);
    };
  </script>
</body>
</html>
```

- [ ] **Step 3: Implement `src/weather4d/ui/viewer/viewer_map.py`**

```python
"""Leaflet map widget for the viewer tab — supports named imageOverlay layers,
a route polyline, and a boat marker rotated to COG."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QUrl
from PySide6.QtWebEngineWidgets import QWebEngineView


class ViewerMap(QWebEngineView):
    """Embedded Leaflet for the Viewer tab. Exposes Python methods that
    push commands to JS via runJavaScript."""

    def __init__(self) -> None:
        super().__init__()
        html_path = Path(__file__).parent / "viewer_map.html"
        self.setUrl(QUrl.fromLocalFile(str(html_path)))

    def set_overlay(
        self, name: str, url: str, south: float, west: float, north: float, east: float
    ) -> None:
        self.page().runJavaScript(
            f'setOverlay("{name}", "{url}", {south}, {west}, {north}, {east});'
        )

    def clear_overlay(self, name: str) -> None:
        self.page().runJavaScript(f'clearOverlay("{name}");')

    def clear_all_overlays(self) -> None:
        self.page().runJavaScript("clearAllOverlays();")

    def set_route(self, latlngs: list[tuple[float, float]]) -> None:
        coords = "[" + ",".join(f"[{la},{lo}]" for la, lo in latlngs) + "]"
        self.page().runJavaScript(f"setRoute({coords});")

    def set_boat(self, lat: float, lon: float, cog_deg: float) -> None:
        self.page().runJavaScript(f"setBoat({lat}, {lon}, {cog_deg});")
```

- [ ] **Step 4: Write the test**

`tests/viewer/test_ui_viewer_map.py`:
```python
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from weather4d.ui.viewer.viewer_map import ViewerMap


@pytest.fixture(scope="module")
def qt_app():
    app = QApplication.instance() or QApplication([])
    yield app


def test_viewer_map_instantiates(qt_app) -> None:
    m = ViewerMap()
    assert m.url().toString().endswith("viewer_map.html")


def test_viewer_map_methods_do_not_raise(qt_app) -> None:
    """The JS commands aren't actually executed in offscreen mode without a
    real page load, but the Python wrappers should accept the calls without
    raising on argument formatting."""
    m = ViewerMap()
    m.set_overlay("wind", "file:///tmp/x.png", -10, 145, -8, 150)
    m.clear_overlay("wind")
    m.clear_all_overlays()
    m.set_route([(-10, 145), (-8, 150)])
    m.set_boat(-9, 147, 90)
```

- [ ] **Step 5: Run tests**

Run: `export PATH="/c/Users/skyeAM/.local/bin:$PATH" && uv run pytest tests/viewer/test_ui_viewer_map.py -v`
Expected: 2 passed.

Run: `export PATH="/c/Users/skyeAM/.local/bin:$PATH" && uv run ruff check src tests`
Expected: All checks passed.

- [ ] **Step 6: Commit**

```bash
git add src/weather4d/ui/viewer tests/viewer/test_ui_viewer_map.py
git -c user.email=ryan@altarecapital.com.au -c user.name="Ryan" commit -m "viewer: ViewerMap widget with named imageOverlays + route + boat"
```

---

## Task 11: Instrument strip widget (`ui/viewer/instrument_strip.py`)

**Files:**
- Create: `src/weather4d/ui/viewer/instrument_strip.py`
- Create: `tests/viewer/test_ui_instrument_strip.py`

- [ ] **Step 1: Write the failing test**

`tests/viewer/test_ui_instrument_strip.py`:
```python
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from weather4d.ui.viewer.instrument_strip import InstrumentStrip
from weather4d.viewer.instruments import Instruments


@pytest.fixture(scope="module")
def qt_app():
    app = QApplication.instance() or QApplication([])
    yield app


def test_strip_renders_all_fields(qt_app) -> None:
    strip = InstrumentStrip()
    inst = Instruments(
        tws=11.6, twd=171, aws=14.2, awa=34, tack="S",
        bsp=7.7, hs=1.8, precip=0.0, cape=312,
        pos=(-26.16, 153.24), cog=137,
    )
    strip.update(inst)
    text = strip.dump_text()  # debug-only join of all readouts
    assert "TWS" in text and "11.6" in text
    assert "TWD" in text and "171" in text
    assert "AWS" in text and "14.2" in text
    assert "AWA" in text and "34" in text and "S" in text
    assert "BSP" in text and "7.7" in text
    assert "Hs" in text and "1.8" in text
    assert "COG" in text and "137" in text


def test_strip_handles_none_values(qt_app) -> None:
    strip = InstrumentStrip()
    inst = Instruments(
        tws=11.6, twd=171, aws=14.2, awa=34, tack="S",
        bsp=7.7, hs=None, precip=None, cape=None,
        pos=(-26.16, 153.24), cog=137,
    )
    strip.update(inst)
    text = strip.dump_text()
    # None values render as "—"
    assert "Hs —" in text or "Hs  —" in text


def test_strip_clears_on_blank(qt_app) -> None:
    strip = InstrumentStrip()
    strip.clear()
    text = strip.dump_text()
    assert "—" in text  # all readouts default to em-dash
```

- [ ] **Step 2: Run test to verify it fails**

Run: `export PATH="/c/Users/skyeAM/.local/bin:$PATH" && uv run pytest tests/viewer/test_ui_instrument_strip.py -v`
Expected: FAIL with `ModuleNotFoundError`.

- [ ] **Step 3: Implement `src/weather4d/ui/viewer/instrument_strip.py`**

```python
"""One-row read-only display of the current instrument readout."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QHBoxLayout, QLabel, QWidget

from ...viewer.instruments import Instruments

_LABELS = (
    "TWS", "TWD", "AWS", "AWA", "BSP",
    "Hs", "Precip", "CAPE", "Pos", "COG",
)
_UNITS = {
    "TWS": "kt", "TWD": "°", "AWS": "kt", "AWA": "°", "BSP": "kt",
    "Hs": "m", "Precip": "mm/h", "CAPE": "J/kg", "Pos": "", "COG": "°",
}


class InstrumentStrip(QWidget):
    """One-row, monospace readout strip across the top of the viewer."""

    def __init__(self) -> None:
        super().__init__()
        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 4, 8, 4)
        layout.setSpacing(16)
        font = QFont("Consolas")
        font.setStyleHint(QFont.StyleHint.Monospace)
        font.setPointSize(10)
        self._labels: dict[str, QLabel] = {}
        for key in _LABELS:
            box = QLabel()
            box.setFont(font)
            box.setAlignment(Qt.AlignmentFlag.AlignCenter)
            box.setText(self._format(key, None))
            layout.addWidget(box)
            self._labels[key] = box
        layout.addStretch()

    def update(self, inst: Instruments) -> None:  # noqa: A003 - QWidget.update shadowed deliberately
        self._labels["TWS"].setText(self._format("TWS", inst.tws))
        self._labels["TWD"].setText(self._format("TWD", inst.twd))
        self._labels["AWS"].setText(self._format("AWS", inst.aws))
        self._labels["AWA"].setText(f"AWA {inst.awa:.0f}°{inst.tack}")
        self._labels["BSP"].setText(self._format("BSP", inst.bsp))
        self._labels["Hs"].setText(self._format("Hs", inst.hs))
        self._labels["Precip"].setText(self._format("Precip", inst.precip))
        self._labels["CAPE"].setText(self._format("CAPE", inst.cape))
        self._labels["Pos"].setText(f"Pos {inst.pos[0]:.2f},{inst.pos[1]:.2f}")
        self._labels["COG"].setText(self._format("COG", inst.cog))

    def clear(self) -> None:
        for key, label in self._labels.items():
            label.setText(self._format(key, None))

    def _format(self, key: str, value: float | None) -> str:
        unit = _UNITS[key]
        if value is None:
            return f"{key} —" + (f" {unit}" if unit else "")
        if key in ("TWD", "COG"):
            return f"{key} {value:.0f}°"
        return f"{key} {value:.1f} {unit}".rstrip()

    def dump_text(self) -> str:
        return " | ".join(label.text() for label in self._labels.values())
```

- [ ] **Step 4: Run test to verify it passes**

Run: `export PATH="/c/Users/skyeAM/.local/bin:$PATH" && uv run pytest tests/viewer/test_ui_instrument_strip.py -v`
Expected: 3 passed.

Run: `export PATH="/c/Users/skyeAM/.local/bin:$PATH" && uv run ruff check src tests`
Expected: All checks passed.

- [ ] **Step 5: Commit**

```bash
git add src/weather4d/ui/viewer/instrument_strip.py tests/viewer/test_ui_instrument_strip.py
git -c user.email=ryan@altarecapital.com.au -c user.name="Ryan" commit -m "viewer: InstrumentStrip widget — monospace one-row readout"
```

---

## Task 12: Time-series dashboard (`ui/viewer/time_series_dash.py`)

**Files:**
- Create: `src/weather4d/ui/viewer/time_series_dash.py`
- Create: `tests/viewer/test_ui_time_series_dash.py`

- [ ] **Step 1: Write the failing test**

`tests/viewer/test_ui_time_series_dash.py`:
```python
import os
from datetime import UTC, datetime, timedelta

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from weather4d.ui.viewer.time_series_dash import TimeSeriesDash


@pytest.fixture(scope="module")
def qt_app():
    app = QApplication.instance() or QApplication([])
    yield app


def test_dash_instantiates(qt_app) -> None:
    dash = TimeSeriesDash()
    assert dash.playhead_time is not None


def test_dash_set_wind_series(qt_app) -> None:
    dash = TimeSeriesDash()
    base = datetime(2026, 5, 2, 0, 0, tzinfo=UTC)
    times = [base + timedelta(hours=i * 3) for i in range(20)]
    wind = [10 + i * 0.1 for i in range(20)]
    gust = [w + 5 for w in wind]
    dash.set_wind_series(times=times, wind_kt=wind, gust_kt=gust)
    # Pen objects are created — sanity check they're attached
    assert dash._wind_curve is not None
    assert dash._gust_curve is not None


def test_dash_passage_window(qt_app) -> None:
    dash = TimeSeriesDash()
    base = datetime(2026, 5, 2, 0, 0, tzinfo=UTC)
    dash.set_passage_window(base + timedelta(hours=6), base + timedelta(hours=120))
    assert dash._passage_start_line is not None
    assert dash._passage_end_line is not None


def test_dash_playhead_emits_signal(qt_app) -> None:
    dash = TimeSeriesDash()
    base = datetime(2026, 5, 2, 0, 0, tzinfo=UTC)
    captured: list[datetime] = []
    dash.playhead_changed.connect(captured.append)
    dash.set_playhead(base + timedelta(hours=12))
    assert captured and captured[-1] == base + timedelta(hours=12)
```

- [ ] **Step 2: Run test to verify it fails**

Run: `export PATH="/c/Users/skyeAM/.local/bin:$PATH" && uv run pytest tests/viewer/test_ui_time_series_dash.py -v`
Expected: FAIL with `ModuleNotFoundError`.

- [ ] **Step 3: Implement `src/weather4d/ui/viewer/time_series_dash.py`**

```python
"""pyqtgraph-based time-series dashboard with draggable playhead.

Displays wind + gust as line charts with passage-start, passage-end, and
draggable playhead vertical green lines. Time axis spans full forecast
horizon; passage window is highlighted.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Iterable

import pyqtgraph as pg
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QVBoxLayout, QWidget

# Treat datetimes as POSIX timestamps for the X axis.
def _ts(dt: datetime) -> float:
    return dt.timestamp()


def _from_ts(ts: float) -> datetime:
    return datetime.fromtimestamp(ts, tz=UTC)


class _DateAxis(pg.AxisItem):
    def tickStrings(self, values, scale, spacing):
        return [_from_ts(v).strftime("%d %b\n%H:%M") for v in values]


class TimeSeriesDash(QWidget):
    """The 20% strip with wind/gust line + draggable playhead."""

    playhead_changed = Signal(datetime)

    def __init__(self) -> None:
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        pg.setConfigOptions(antialias=True, background="#0e1421", foreground="#cfd8e3")
        self._plot = pg.PlotWidget(axisItems={"bottom": _DateAxis(orientation="bottom")})
        self._plot.showGrid(x=True, y=True, alpha=0.15)
        self._plot.setLabel("left", "Wind / Gust", units="kt", color="#cfd8e3")
        layout.addWidget(self._plot)

        self._wind_curve: pg.PlotDataItem | None = None
        self._gust_curve: pg.PlotDataItem | None = None
        self._passage_start_line: pg.InfiniteLine | None = None
        self._passage_end_line: pg.InfiniteLine | None = None
        self._playhead_line = pg.InfiniteLine(
            pos=_ts(datetime.now(UTC)),
            angle=90,
            movable=True,
            pen=pg.mkPen("#7fff7f", style=Qt.PenStyle.DashLine, width=1.2),
        )
        self._plot.addItem(self._playhead_line)
        self._playhead_line.sigPositionChanged.connect(self._on_playhead_moved)
        self.playhead_time: datetime = datetime.now(UTC)

    # --- public API ---

    def set_wind_series(
        self,
        *,
        times: Iterable[datetime],
        wind_kt: Iterable[float],
        gust_kt: Iterable[float],
    ) -> None:
        x = [_ts(t) for t in times]
        wind_vals = list(wind_kt)
        gust_vals = list(gust_kt)
        if self._wind_curve is None:
            self._wind_curve = self._plot.plot(
                x, wind_vals, pen=pg.mkPen("#4fc3f7", width=2), name="Wind"
            )
            self._gust_curve = self._plot.plot(
                x, gust_vals, pen=pg.mkPen("#1565c0", width=2), name="Gust"
            )
        else:
            self._wind_curve.setData(x, wind_vals)
            self._gust_curve.setData(x, gust_vals)

    def set_passage_window(self, start: datetime, end: datetime) -> None:
        if self._passage_start_line is not None:
            self._plot.removeItem(self._passage_start_line)
        if self._passage_end_line is not None:
            self._plot.removeItem(self._passage_end_line)
        pen = pg.mkPen("#2bc25b", style=Qt.PenStyle.DotLine, width=1.5)
        self._passage_start_line = pg.InfiniteLine(pos=_ts(start), angle=90, pen=pen)
        self._passage_end_line = pg.InfiniteLine(pos=_ts(end), angle=90, pen=pen)
        self._plot.addItem(self._passage_start_line)
        self._plot.addItem(self._passage_end_line)

    def set_playhead(self, t: datetime) -> None:
        self._playhead_line.blockSignals(True)
        self._playhead_line.setPos(_ts(t))
        self._playhead_line.blockSignals(False)
        self.playhead_time = t
        self.playhead_changed.emit(t)

    # --- handlers ---

    def _on_playhead_moved(self) -> None:
        t = _from_ts(self._playhead_line.value())
        self.playhead_time = t
        self.playhead_changed.emit(t)
```

- [ ] **Step 4: Run test to verify it passes**

Run: `export PATH="/c/Users/skyeAM/.local/bin:$PATH" && uv run pytest tests/viewer/test_ui_time_series_dash.py -v`
Expected: 4 passed.

Run: `export PATH="/c/Users/skyeAM/.local/bin:$PATH" && uv run ruff check src tests`
Expected: All checks passed.

- [ ] **Step 5: Commit**

```bash
git add src/weather4d/ui/viewer/time_series_dash.py tests/viewer/test_ui_time_series_dash.py
git -c user.email=ryan@altarecapital.com.au -c user.name="Ryan" commit -m "viewer: pyqtgraph TimeSeriesDash with draggable playhead + passage lines"
```

---

## Task 13: Library panel widget + config persistence

**Files:**
- Create: `src/weather4d/ui/viewer/library_panel.py`
- Create: `tests/viewer/test_ui_library_panel.py`
- Modify: `src/weather4d/config.py` — add `library_folders: list[Path]` field
- Modify: `tests/test_config.py` — assert library_folders round-trips

- [ ] **Step 1: Modify `src/weather4d/config.py`**

In the `@dataclass class Config:` block, add the field (after `concurrency: int = 4`):
```python
    library_folders: list[Path] = field(default_factory=list)
```

In `load()`, add the `library_folders` line to the constructor call:
```python
def load() -> Config:
    path = _config_path()
    if not path.exists():
        return Config()
    raw = json.loads(path.read_text())
    return Config(
        download_dir=Path(raw.get("download_dir", str(default_download_dir()))),
        last_source=raw.get("last_source", "noaa_gfs"),
        concurrency=int(raw.get("concurrency", 4)),
        library_folders=[Path(p) for p in raw.get("library_folders", [])],
    )
```

In `save()`, ensure paths are stringified:
```python
def save(cfg: Config) -> None:
    path = _config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    serial = asdict(cfg)
    serial["download_dir"] = str(cfg.download_dir)
    serial["library_folders"] = [str(p) for p in cfg.library_folders]
    path.write_text(json.dumps(serial, indent=2))
```

- [ ] **Step 2: Add config test**

Append to `tests/test_config.py`:
```python
def test_library_folders_round_trip(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(config, "_config_path", lambda: tmp_path / "config.json")
    cfg = config.load()
    assert cfg.library_folders == []
    cfg.library_folders = [tmp_path / "a", tmp_path / "b"]
    config.save(cfg)
    assert config.load().library_folders == [tmp_path / "a", tmp_path / "b"]
```

Run: `export PATH="/c/Users/skyeAM/.local/bin:$PATH" && uv run pytest tests/test_config.py -v`
Expected: 7 passed.

- [ ] **Step 3: Write the library panel test**

`tests/viewer/test_ui_library_panel.py`:
```python
import os
import shutil
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from weather4d.ui.viewer.library_panel import LibraryPanel


@pytest.fixture(scope="module")
def qt_app():
    app = QApplication.instance() or QApplication([])
    yield app


def test_panel_lists_loaded_files(qt_app, predictwind_dir: Path) -> None:
    panel = LibraryPanel()
    panel.add_folder(predictwind_dir)
    grib_count = panel.grib_list.count()
    route_count = panel.route_list.count()
    assert grib_count >= 6
    assert route_count >= 1


def test_panel_emits_change_signal(qt_app, tmp_path: Path, sample_gpx: Path) -> None:
    panel = LibraryPanel()
    fired: list[bool] = []
    panel.library_changed.connect(lambda: fired.append(True))
    target = tmp_path / "Offshore_Route_GFS_20260502_0151Z.gpx"
    shutil.copy2(sample_gpx, target)
    panel.add_folder(tmp_path)
    assert fired
```

- [ ] **Step 4: Implement `src/weather4d/ui/viewer/library_panel.py`**

```python
"""Library tray: shows loaded GRIBs + routes, watches folders, emits changes."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QFileDialog,
    QHBoxLayout,
    QListWidget,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ... import config
from ...viewer.library import Library


class LibraryPanel(QWidget):
    """Left tray showing loaded GRIBs + routes with folder add/scan."""

    library_changed = Signal()

    def __init__(self) -> None:
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)

        self.library = Library()
        self.library.on_change(self.library_changed.emit)

        # Add-folder row
        row = QHBoxLayout()
        add_btn = QPushButton("Add folder…")
        add_btn.clicked.connect(self._pick_folder)
        row.addWidget(add_btn)
        layout.addLayout(row)

        self.grib_list = QListWidget()
        self.route_list = QListWidget()
        layout.addWidget(self.grib_list, 2)
        layout.addWidget(self.route_list, 1)

        self.library_changed.connect(self._refresh_lists)

        # Restore previously-watched folders from config
        cfg = config.load()
        for folder in cfg.library_folders:
            if folder.exists():
                self.add_folder(folder)

    def add_folder(self, folder: Path) -> None:
        self.library.scan_folder(folder)
        # Persist
        cfg = config.load()
        if folder not in cfg.library_folders:
            cfg.library_folders = [*cfg.library_folders, folder]
            config.save(cfg)
        self._refresh_lists()

    def _pick_folder(self) -> None:
        chosen = QFileDialog.getExistingDirectory(self, "Add library folder")
        if chosen:
            self.add_folder(Path(chosen))

    def _refresh_lists(self) -> None:
        self.grib_list.clear()
        self.route_list.clear()
        for g in self.library.gribs:
            self.grib_list.addItem(f"{g.label}  ({g.kind})")
        for r in self.library.routes:
            self.route_list.addItem(r.label)
```

- [ ] **Step 5: Run test to verify it passes**

Run: `export PATH="/c/Users/skyeAM/.local/bin:$PATH" && uv run pytest tests/viewer/test_ui_library_panel.py -v`
Expected: 2 passed.

Run: `export PATH="/c/Users/skyeAM/.local/bin:$PATH" && uv run ruff check src tests`
Expected: All checks passed.

- [ ] **Step 6: Commit**

```bash
git add src/weather4d/ui/viewer/library_panel.py src/weather4d/config.py tests/viewer/test_ui_library_panel.py tests/test_config.py
git -c user.email=ryan@altarecapital.com.au -c user.name="Ryan" commit -m "viewer: LibraryPanel with watched-folder persistence in config"
```

---

## Task 14: Chooser row widget (`ui/viewer/chooser_row.py`)

**Files:**
- Create: `src/weather4d/ui/viewer/chooser_row.py`
- Create: `tests/viewer/test_ui_chooser_row.py`

- [ ] **Step 1: Write the failing test**

`tests/viewer/test_ui_chooser_row.py`:
```python
import os
from datetime import UTC, datetime
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from weather4d.sources.base import BBox, Variable
from weather4d.ui.viewer.chooser_row import ChooserRow
from weather4d.viewer.types import GribFile, RouteFile


@pytest.fixture(scope="module")
def qt_app():
    app = QApplication.instance() or QApplication([])
    yield app


def _make_grib(model: str, kind: str) -> GribFile:
    return GribFile(
        path=Path(f"/tmp/{model}.grb"),
        label=f"{model} test",
        model=model,
        kind=kind,
        run=datetime(2026, 4, 27, 0, 0, tzinfo=UTC),
        bbox=BBox(north=-8.0, south=-51.0, east=-118.0, west=-166.0),
        horizon_h=360,
        step_h=3,
        variables=frozenset({Variable.WIND10M_U}),
    )


def _make_route() -> RouteFile:
    return RouteFile(
        path=Path("/tmp/r.gpx"),
        label="test route",
        source_model="GFS",
        departure=datetime(2026, 5, 2, 0, 0, tzinfo=UTC),
        eta=datetime(2026, 5, 5, 0, 0, tzinfo=UTC),
        total_nm=500,
        waypoints=(),
    )


def test_populates_dropdowns_by_kind(qt_app) -> None:
    row = ChooserRow()
    gribs = [
        _make_grib("GFS", "weather"),
        _make_grib("ECMWF", "weather"),
        _make_grib("ECMWF_Wave", "waves"),
    ]
    routes = [_make_route()]
    row.populate(gribs=gribs, routes=routes)

    # Weather dropdown has 2 items + "(none)"
    assert row.weather_combo.count() == 3
    # Waves/currents dropdown has 1 + "(none)"
    assert row.waves_combo.count() == 2
    # Route dropdown has 1 + "(none)"
    assert row.route_combo.count() == 2


def test_emits_selection_change(qt_app) -> None:
    row = ChooserRow()
    gribs = [_make_grib("GFS", "weather")]
    row.populate(gribs=gribs, routes=[])
    fired: list[str] = []
    row.selection_changed.connect(lambda: fired.append("changed"))
    row.weather_combo.setCurrentIndex(1)  # pick the GFS one
    assert fired == ["changed"]


def test_selected_returns_files(qt_app) -> None:
    row = ChooserRow()
    g = _make_grib("GFS", "weather")
    w = _make_grib("ECMWF_Wave", "waves")
    r = _make_route()
    row.populate(gribs=[g, w], routes=[r])
    row.weather_combo.setCurrentIndex(1)
    row.waves_combo.setCurrentIndex(1)
    row.route_combo.setCurrentIndex(1)
    weather, waves, route = row.selected()
    assert weather is g
    assert waves is w
    assert route is r


def test_none_selection(qt_app) -> None:
    row = ChooserRow()
    row.populate(gribs=[], routes=[])
    weather, waves, route = row.selected()
    assert weather is None
    assert waves is None
    assert route is None
```

- [ ] **Step 2: Run test to verify it fails**

Run: `export PATH="/c/Users/skyeAM/.local/bin:$PATH" && uv run pytest tests/viewer/test_ui_chooser_row.py -v`
Expected: FAIL with `ModuleNotFoundError`.

- [ ] **Step 3: Implement `src/weather4d/ui/viewer/chooser_row.py`**

```python
"""Three dropdowns above the charts: Weather / Waves+Currents / Route."""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QLabel, QWidget

from ...viewer.types import GribFile, RouteFile


class ChooserRow(QWidget):
    """Three combo boxes for the active selection. Holds GribFile/RouteFile
    objects in the userData of each item; the index 0 entry is always
    'None' (the user can intentionally clear)."""

    selection_changed = Signal()

    def __init__(self) -> None:
        super().__init__()
        layout = QHBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)

        layout.addWidget(QLabel("Weather:"))
        self.weather_combo = QComboBox()
        layout.addWidget(self.weather_combo, 1)

        layout.addWidget(QLabel("Waves/Currents:"))
        self.waves_combo = QComboBox()
        layout.addWidget(self.waves_combo, 1)

        layout.addWidget(QLabel("Route:"))
        self.route_combo = QComboBox()
        layout.addWidget(self.route_combo, 1)

        for combo in (self.weather_combo, self.waves_combo, self.route_combo):
            combo.currentIndexChanged.connect(self.selection_changed.emit)

    def populate(
        self,
        *,
        gribs: list[GribFile],
        routes: list[RouteFile],
    ) -> None:
        weather = [g for g in gribs if g.kind == "weather"]
        waves_currents = [g for g in gribs if g.kind in ("waves", "currents", "mixed")]
        self._reload(self.weather_combo, weather)
        self._reload(self.waves_combo, waves_currents)
        self._reload(self.route_combo, routes)

    def selected(self) -> tuple[GribFile | None, GribFile | None, RouteFile | None]:
        return (
            self.weather_combo.currentData(),
            self.waves_combo.currentData(),
            self.route_combo.currentData(),
        )

    def _reload(self, combo: QComboBox, items: list) -> None:
        combo.blockSignals(True)
        combo.clear()
        combo.addItem("(none)", userData=None)
        for it in items:
            combo.addItem(it.label, userData=it)
        combo.blockSignals(False)
```

- [ ] **Step 4: Run test to verify it passes**

Run: `export PATH="/c/Users/skyeAM/.local/bin:$PATH" && uv run pytest tests/viewer/test_ui_chooser_row.py -v`
Expected: 4 passed.

Run: `export PATH="/c/Users/skyeAM/.local/bin:$PATH" && uv run ruff check src tests`
Expected: All checks passed.

- [ ] **Step 5: Commit**

```bash
git add src/weather4d/ui/viewer/chooser_row.py tests/viewer/test_ui_chooser_row.py
git -c user.email=ryan@altarecapital.com.au -c user.name="Ryan" commit -m "viewer: ChooserRow with 3 dropdowns + selection_changed signal"
```

---

## Task 15: Viewer tab assembly (`ui/viewer/viewer_tab.py`)

**Files:**
- Create: `src/weather4d/ui/viewer/viewer_tab.py`
- Create: `tests/viewer/test_ui_viewer_tab.py`

- [ ] **Step 1: Write the failing test**

`tests/viewer/test_ui_viewer_tab.py`:
```python
import os
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from weather4d.ui.viewer.viewer_tab import ViewerTab


@pytest.fixture(scope="module")
def qt_app():
    app = QApplication.instance() or QApplication([])
    yield app


def test_tab_instantiates(qt_app) -> None:
    tab = ViewerTab()
    assert tab.library_panel is not None
    assert tab.chooser_row is not None
    assert tab.instrument_strip is not None
    assert tab.time_series_dash is not None
    assert tab.viewer_map is not None


def test_tab_loads_predictwind_sample(qt_app, predictwind_dir: Path) -> None:
    tab = ViewerTab()
    tab.library_panel.add_folder(predictwind_dir)
    # After scan, choosers should be populated
    assert tab.chooser_row.weather_combo.count() >= 5  # 5 weather GRIBs + (none)
    assert tab.chooser_row.waves_combo.count() >= 2   # 1 waves + (none)
    assert tab.chooser_row.route_combo.count() >= 2   # 1 route + (none)


def test_tab_selecting_full_set_renders_instruments(
    qt_app, predictwind_dir: Path
) -> None:
    tab = ViewerTab()
    tab.library_panel.add_folder(predictwind_dir)
    # Pick the first weather + waves + route
    tab.chooser_row.weather_combo.setCurrentIndex(1)
    tab.chooser_row.waves_combo.setCurrentIndex(1)
    tab.chooser_row.route_combo.setCurrentIndex(1)
    tab._refresh_from_selection()
    text = tab.instrument_strip.dump_text()
    assert "TWS" in text
    # If selection was complete, TWS should be a number not a dash
    assert "TWS —" not in text
```

- [ ] **Step 2: Run test to verify it fails**

Run: `export PATH="/c/Users/skyeAM/.local/bin:$PATH" && uv run pytest tests/viewer/test_ui_viewer_tab.py -v`
Expected: FAIL with `ModuleNotFoundError`.

- [ ] **Step 3: Implement `src/weather4d/ui/viewer/viewer_tab.py`**

```python
"""The Viewer tab — composes library + choosers + instruments + dash + map."""

from __future__ import annotations

import logging
import tempfile
from datetime import UTC, datetime, timedelta
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QSplitter, QVBoxLayout, QWidget

from ...viewer.instruments import compute_instruments
from ...viewer.raster_render import (
    render_pressure_isobars,
    render_scalar_heatmap,
    render_wind_barbs,
)
from ...viewer.types import ActiveSelection
from .chooser_row import ChooserRow
from .instrument_strip import InstrumentStrip
from .library_panel import LibraryPanel
from .time_series_dash import TimeSeriesDash
from .viewer_map import ViewerMap

log = logging.getLogger(__name__)


class ViewerTab(QWidget):
    """Top-level Viewer tab. Assembles all sub-widgets and owns the
    `ActiveSelection` state machine."""

    def __init__(self) -> None:
        super().__init__()
        self._tmpdir = Path(tempfile.mkdtemp(prefix="weather4d-rasters-"))
        self._selection = ActiveSelection(
            weather=None, waves_currents=None, route=None,
            playhead_time=datetime.now(UTC),
        )

        # --- left tray + right pane via horizontal splitter ---
        self.library_panel = LibraryPanel()
        self.library_panel.setMaximumWidth(280)
        self.library_panel.library_changed.connect(self._repopulate_choosers)

        right = QWidget()
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(0, 0, 0, 0)

        self.chooser_row = ChooserRow()
        self.chooser_row.selection_changed.connect(self._refresh_from_selection)
        right_layout.addWidget(self.chooser_row)

        self.instrument_strip = InstrumentStrip()
        right_layout.addWidget(self.instrument_strip)

        self.time_series_dash = TimeSeriesDash()
        self.time_series_dash.playhead_changed.connect(self._on_playhead_moved)
        right_layout.addWidget(self.time_series_dash, 2)  # ~20%

        self.viewer_map = ViewerMap()
        right_layout.addWidget(self.viewer_map, 8)  # ~80%

        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.addWidget(self.library_panel)
        splitter.addWidget(right)
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([280, 1000])

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(splitter)

    # --- internals ---

    def _repopulate_choosers(self) -> None:
        self.chooser_row.populate(
            gribs=list(self.library_panel.library.gribs),
            routes=list(self.library_panel.library.routes),
        )

    def _refresh_from_selection(self) -> None:
        weather, waves, route = self.chooser_row.selected()
        self._selection.weather = weather
        self._selection.waves_currents = waves
        self._selection.route = route
        if route is not None:
            # Default playhead to halfway through the passage on first load
            mid = route.departure + (route.eta - route.departure) / 2
            self._selection.playhead_time = mid
            self.time_series_dash.set_passage_window(route.departure, route.eta)
            self.time_series_dash.set_playhead(mid)
            latlngs = [(wp.lat, wp.lon) for wp in route.waypoints]
            self.viewer_map.set_route(latlngs)

        self._refresh_instruments()
        self._refresh_map_overlays()
        self._refresh_time_series()

    def _on_playhead_moved(self, t: datetime) -> None:
        self._selection.playhead_time = t
        self._refresh_instruments()
        self._refresh_map_overlays()

    def _refresh_instruments(self) -> None:
        sel = self._selection
        if sel.route is None or sel.weather is None:
            self.instrument_strip.clear()
            return
        try:
            inst = compute_instruments(sel, sel.playhead_time)
        except Exception as e:
            log.warning("compute_instruments failed: %s", e)
            self.instrument_strip.clear()
            return
        self.instrument_strip.update(inst)
        self.viewer_map.set_boat(lat=inst.pos[0], lon=inst.pos[1], cog_deg=inst.cog)

    def _refresh_map_overlays(self) -> None:
        sel = self._selection
        self.viewer_map.clear_all_overlays()
        if sel.weather is None:
            return
        t = sel.playhead_time
        # Pressure (faded background)
        try:
            out = self._tmpdir / f"pressure_{int(t.timestamp())}.png"
            bbox = render_pressure_isobars(sel.weather, t=t, out_path=out)
            self.viewer_map.set_overlay(
                "pressure", out.as_uri(), bbox[0], bbox[1], bbox[2], bbox[3]
            )
        except Exception as e:
            log.warning("pressure render failed: %s", e)
        # Wind barbs
        try:
            out = self._tmpdir / f"wind_{int(t.timestamp())}.png"
            bbox = render_wind_barbs(sel.weather, t=t, out_path=out)
            self.viewer_map.set_overlay(
                "wind", out.as_uri(), bbox[0], bbox[1], bbox[2], bbox[3]
            )
        except Exception as e:
            log.warning("wind render failed: %s", e)
        # Default scalar: precip
        try:
            out = self._tmpdir / f"precip_{int(t.timestamp())}.png"
            bbox = render_scalar_heatmap(sel.weather, var="precip", t=t, out_path=out)
            self.viewer_map.set_overlay(
                "precip", out.as_uri(), bbox[0], bbox[1], bbox[2], bbox[3]
            )
        except Exception as e:
            log.warning("precip render failed: %s", e)

    def _refresh_time_series(self) -> None:
        """Sample the active weather GRIB at the route position+time for each
        leg, build the wind/gust series, and push into the dash."""
        sel = self._selection
        if sel.route is None or sel.weather is None:
            return
        # Time domain spans the GRIB horizon; sample at every step
        from ...viewer.interpolation import sample_grib

        run = sel.weather.run
        step_h = max(1, sel.weather.step_h)
        steps = list(range(0, sel.weather.horizon_h + 1, step_h))
        times = [run + timedelta(hours=h) for h in steps]
        wind_kt: list[float] = []
        gust_kt: list[float] = []
        for t in times:
            # Use route position at this time for spatial sampling
            try:
                from ...viewer.interpolation import interpolate_route
                wp = interpolate_route(sel.route, t)
                vals = sample_grib(sel.weather, lat=wp.lat, lon=wp.lon, t=t)
                u = next((vals[k] for k in ("10u", "u10", "UGRD") if k in vals), 0.0)
                v = next((vals[k] for k in ("10v", "v10", "VGRD") if k in vals), 0.0)
                gust = next((vals[k] for k in ("10fg", "i10fg", "GUST") if k in vals), 0.0)
                import math
                wind_kt.append(math.hypot(u, v) * 1.943844)
                gust_kt.append(gust * 1.943844)
            except Exception as e:
                log.warning("time-series sample failed at %s: %s", t, e)
                wind_kt.append(0.0)
                gust_kt.append(0.0)
        self.time_series_dash.set_wind_series(times=times, wind_kt=wind_kt, gust_kt=gust_kt)
```

- [ ] **Step 4: Run test to verify it passes**

Run: `export PATH="/c/Users/skyeAM/.local/bin:$PATH" && uv run pytest tests/viewer/test_ui_viewer_tab.py -v`
Expected: 3 passed.

This may take 30+ seconds because the third test exercises the full render pipeline. If `test_tab_selecting_full_set_renders_instruments` fails due to a missing GRIB variable in the chosen file, the assertion `"TWS —" not in text` will catch it — investigate which weather file got picked first by listing `tab.chooser_row.weather_combo.itemText(1)` and verify that file actually contains UGRD/VGRD.

Run: `export PATH="/c/Users/skyeAM/.local/bin:$PATH" && uv run ruff check src tests`
Expected: All checks passed.

- [ ] **Step 5: Commit**

```bash
git add src/weather4d/ui/viewer/viewer_tab.py tests/viewer/test_ui_viewer_tab.py
git -c user.email=ryan@altarecapital.com.au -c user.name="Ryan" commit -m "viewer: ViewerTab assembles all panels into one widget"
```

---

## Task 16: Add tabs to MainWindow

**Files:**
- Modify: `src/weather4d/ui/main_window.py`

- [ ] **Step 1: Refactor `MainWindow.__init__` to use a QTabWidget**

Replace the current `MainWindow.__init__` body (the splitter-based one) with this version that wraps the existing Downloader content in a tab and adds the Viewer tab:

```python
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("weather4d")

        from .. import config
        from .download_panel import DownloadPanel
        from .map_view import MapView
        from .source_panel import SourcePanel
        from .viewer.viewer_tab import ViewerTab
        from PySide6.QtWidgets import QTabWidget

        self._cfg = config.load()

        # --- Downloader tab (Phase 1) ---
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

        downloader_tab = QWidget()
        downloader_layout = QVBoxLayout(downloader_tab)
        downloader_layout.setContentsMargins(0, 0, 0, 0)
        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.addWidget(controls)
        splitter.addWidget(self.map_view)
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([400, 880])
        downloader_layout.addWidget(splitter)

        # --- Viewer tab (Phase 2) ---
        self.viewer_tab = ViewerTab()

        # --- Tab container ---
        tabs = QTabWidget()
        tabs.addTab(downloader_tab, "Downloader")
        tabs.addTab(self.viewer_tab, "Viewer")
        self.setCentralWidget(tabs)

        self._build_menu()
```

- [ ] **Step 2: Headless smoke verification**

```bash
export PATH="/c/Users/skyeAM/.local/bin:$PATH"
QT_QPA_PLATFORM=offscreen uv run python -c "
import sys
from PySide6.QtWidgets import QApplication
from weather4d.ui.main_window import MainWindow
app = QApplication(sys.argv)
win = MainWindow()
print('window:', win.windowTitle())
tabs = win.centralWidget()
print('tab count:', tabs.count())
print('tab 0:', tabs.tabText(0))
print('tab 1:', tabs.tabText(1))
print('viewer panels:', type(win.viewer_tab.library_panel).__name__,
      type(win.viewer_tab.chooser_row).__name__,
      type(win.viewer_tab.viewer_map).__name__)
"
```

Expected output:
```
window: weather4d
tab count: 2
tab 0: Downloader
tab 1: Viewer
viewer panels: LibraryPanel ChooserRow ViewerMap
```

- [ ] **Step 3: Run full offline suite**

Run: `export PATH="/c/Users/skyeAM/.local/bin:$PATH" && WEATHER4D_NO_NET=1 uv run pytest -q`
Expected: prior Phase 1 tests still pass + all new Phase 2 tests pass. Total ~110+ passed, ~5 skipped.

- [ ] **Step 4: Run ruff**

Run: `export PATH="/c/Users/skyeAM/.local/bin:$PATH" && uv run ruff check src tests`
Expected: All checks passed.

- [ ] **Step 5: Commit**

```bash
git add src/weather4d/ui/main_window.py
git -c user.email=ryan@altarecapital.com.au -c user.name="Ryan" commit -m "ui: wrap Downloader + Viewer in QTabWidget; preserve Settings menu"
```

---

## Task 17: End-to-end manual acceptance + tag v0.2.0

No code; verifies the Phase 2 MVP works against the PredictWind sample.

- [ ] **Step 1: Run all non-network tests**

Run: `export PATH="/c/Users/skyeAM/.local/bin:$PATH" && WEATHER4D_NO_NET=1 uv run pytest -v`
Expected: all green (Phase 1's 73 + Phase 2's ~30+).

- [ ] **Step 2: Run live network tests (Phase 1 still works)**

Run: `export PATH="/c/Users/skyeAM/.local/bin:$PATH" && uv run pytest -m network -v`
Expected: Phase 1's 4 network tests still pass.

- [ ] **Step 3: Manual acceptance walk-through**

Launch: `export PATH="/c/Users/skyeAM/.local/bin:$PATH" && uv run python -m weather4d`

Verify each:
1. Window opens with two tabs: **Downloader** | **Viewer**
2. Switch to **Viewer** tab — Library panel on the left, empty
3. Click "Add folder…" → pick `C:/code/grib/preditcWind` → Library populates with 6 GRIBs + 1 route
4. The three dropdowns above the charts populate: Weather (5 entries + none), Waves/Currents (1 + none), Route (1 + none)
5. Pick **GFS 27 Apr 01:20Z** as Weather, **ECMWF Wave 27 Apr 01:50Z** as Waves/Currents, **Offshore Route GFS 02 May 01:51Z** as Route
6. Map zooms/pans to fit the route, blue line drawn between waypoints, boat marker (▲) appears at the playhead position
7. Wind barbs render across the bbox; pressure isobars show faintly underneath; precip heatmap visible if there's any precipitation
8. Time-series dash shows wind (cyan) + gust (darker blue) lines; two green dotted vertical lines mark passage start/end; lighter green draggable line is the playhead
9. Drag the playhead — boat marker moves along the route, instrument strip values update, map overlays re-render
10. Switch the Weather chooser to **PWG** — overlays + instruments update with PWG's data (different from GFS values)
11. Switch back to **Downloader** tab → Phase 1 UI is intact and functional
12. Open Settings → CMEMS Credentials… → dialog still works

- [ ] **Step 4: Tag the release**

```bash
git tag -a v0.2.0 -m "Phase 2: file-driven viewer

Viewer tab added to Phase 1's main window. Loads GRIB + GPX files from
disk, renders an integrated map + time-series + instrument view modeled
on Weather4D Pro. Tested against PredictWind Offshore sample data:
6 model GRIBs (GFS / ECMWF / ECMWF_Wave / PWG / PWE / PWA) + 1 route GPX.

Three choosers above the charts pick active Weather / Waves+Currents /
Route. All displays driven from a single ActiveSelection record.
Map uses Leaflet imageOverlays from matplotlib-rendered PNGs. Time-
series uses pyqtgraph for fast draggable playhead with passage from/to
vertical lines. Instrument strip computes TWS/TWD/AWS/AWA/BSP/Hs/
Precip/CAPE/Pos/COG from GRIB samples + route timing.

Spec: docs/superpowers/specs/2026-04-27-weather4d-viewer-phase2-design.md
Plan: docs/superpowers/plans/2026-04-27-weather4d-viewer-phase2.md"

git tag -l v0.2.0 -n10
```

---

## Phase 2.1 status (post-`v0.2.0` follow-ups)

| Spec feature | v0.2.0 (Phase 2 MVP) | Phase 2.1 status |
|---|---|---|
| Wind/gust line chart | ✓ | ✓ — replaced pyqtgraph dash with HTML/SVG `WindChart` (`commit e185c89`) |
| Direction arrows above wind chart (true/apparent toggle, tack colors) | — | ✓ — shipped in HTML chart with True/Apparent toggle (`e185c89`) |
| SOG line on chart | — | ✓ — yellow line in chart (`e185c89`) |
| Hover crosshair + readout panel | — (Qt-side strip only) | ✓ — chart-internal hover panel + sync to Qt instrument strip + boat marker (`6612309`, `23588d9`) |
| Precip-bar series (toggle) | — | ✓ — faded blue bars hugging chart bottom (`68cc9d0`) |
| CAPE line (toggle, secondary right Y axis) | — | ✓ — orange line on right axis (`68cc9d0`) |
| Bigger chart (~700px tall) | — (~150px stretch) | ✓ — vertical splitter; min 800px, default 840 (`7fdfdc7`, `68cc9d0`) |
| Wave height / AWA / BSP / pressure toggleable lines | — | Deferred — pattern is now established (precip/CAPE), each new line = ~30 lines |
| Map layer toggles (`L.control.layers` UI) | — | Deferred — see "Known issue" below |
| Multi-stack scalar heatmap selection on map | — | Deferred — see "Known issue" below |
| Current arrows (vector overlay from CMEMS u/v) | — | Deferred |
| Drag-and-drop file ingestion (drop files onto window) | — (only "Add folder" button) | Deferred |
| Watchdog file watcher (live updates) | — (only scan-on-add) | Deferred |
| Per-leg BSP-colored route polyline | — (single blue) | Deferred |

### Known issue (Phase 2.1, blocking re-enable of map field overlays)

The map raster overlays (`render_wind_barbs`, `render_pressure_isobars`, `render_scalar_heatmap`) are **currently disabled** in `viewer_tab.py`. Symptom: app hard-crashes (silent process exit, no Python traceback even with `faulthandler`) when the second or third chooser change triggers re-rendering of all 3 PNGs.

Root cause hypothesis: eccodes (cfgrib's C backend) has process-global state that interacts badly with matplotlib's repeated `xr.open_dataset` calls within the same session. `batch_sample_grib` (used by the chart payload build) opens the file ONCE per refresh; the raster renderers each open + close again, multiplying the eccodes state churn.

Three viable fixes for a future task:

1. **Subprocess worker for rendering** — spawn a child Python process that does cfgrib + matplotlib, writes PNG to disk, parent reads it. eccodes state is per-process, so it can't pollute the parent. Robust but adds IPC complexity.
2. **Single-open shared dataset** — open the GRIB once via `batch_sample_grib`'s pattern, pass the already-loaded `xarray.Dataset` (or pre-extracted numpy arrays) into the matplotlib renderers so they don't re-touch cfgrib.
3. **Pre-render at download time** — emit PNG tiles when the downloader writes the GRIB; viewer just displays them.

Recommend (2) first as least invasive; if cross-renderer state pollution remains, fall back to (1).

## Out of scope (Phase 3+)

Per the spec: polar-predicted BSP overlay, routing engine, ensemble GRIB rendering, animated streamlines, tile caching for offline maps, color-blind palette switch, sub-step interpolation snapping.
