# weather4d Phase 2.2 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add long-range Windy ECMWF point-forecast augmentation, recursive route densification at 30 nm, splitter-preset chart sizing, and a dual right-y-axis "Precip + CAPE" overlay to the existing weather4d viewer.

**Architecture:** Four mostly-independent feature areas built in dependency order: route densification first (zero UI risk; foundation for Windy waypoint sampling), then chart UI polish (splitter + dual-axis, both isolated to existing files), then the Windy source (fetch helpers → session manager → integration → chart merge). Persist Windy results as per-route NetCDFs so the existing chart-payload pipeline treats them as just another `GribFile`. Camoufox handles auth + cookie+JWT extraction; pure `httpx` does the actual JSON fetches once we have the live `token2`.

**Tech Stack:** Python 3.11, PySide6 (Qt), gpxpy, xarray + cfgrib, NetCDF4 (writing the per-route Windy file), httpx, **camoufox** (new dep, anti-detect Firefox controller for the auth round-trip), pytest. The chart is hand-rolled SVG inside `wind_chart.html`, driven via `QWebChannel`.

**Specs referenced:** `docs/superpowers/specs/2026-04-28-weather4d-phase2.2-design.md`

---

## File Structure

| File | Action | Responsibility |
|---|---|---|
| `src/weather4d/viewer/types.py` | Modify | Add `Waypoint.synthetic: bool = False` |
| `src/weather4d/viewer/gpx_io.py` | Modify | Add `densify_route()` |
| `src/weather4d/viewer/library.py` | Modify | Call `densify_route` on registration |
| `src/weather4d/sources/windy_point.py` | Create | URL builder + token2 extraction + per-waypoint fetch + NetCDF writer |
| `src/weather4d/sources/windy_session.py` | Create | Camoufox session manager (interactive login, cookie persistence, JWT refresh) |
| `src/weather4d/config.py` | Modify | Add `splitter_preset` + Windy cookie path helpers |
| `src/weather4d/ui/viewer/viewer_tab.py` | Modify | Splitter preset buttons + keyboard + new chooser column for Windy |
| `src/weather4d/ui/viewer/chooser_row.py` | Modify | Add 4th dropdown: long-range Windy ECMWF |
| `src/weather4d/ui/viewer/wind_chart.html` | Modify | Dual right y-axis + single Precip+CAPE toggle button |
| `tests/viewer/test_densify.py` | Create | densify_route unit tests on real GPX |
| `tests/sources/test_windy_url.py` | Create | base64-path URL builder unit tests |
| `tests/sources/test_windy_session.py` | Create | Cookie/JWT lifecycle unit tests |
| `tests/sources/test_windy_point.py` | Create | Point-forecast parser tests against recorded JSON |
| `tests/sources/test_windy_live.py` | Create | `@pytest.mark.network` end-to-end against Windy |
| `tests/viewer/test_chart_payload_merge.py` | Create | Two-source merge correctness |
| `tests/ui/test_splitter_presets.py` | Create | QSplitter preset controller |
| `tests/fixtures/windy/point_forecast_sample.json` | Create | Recorded ECMWF point-forecast response |
| `pyproject.toml` | Modify | Add `camoufox`, `netcdf4`, optional `pytest-qt` |
| `README.md` | Modify | Phase 2.2 section + Windy Premium note |
| `CHANGELOG.md` | Create-or-modify | v0.3.0 entry |

---

## Section A — Route densification

### Task 1: `Waypoint.synthetic` field

**Files:**
- Modify: `src/weather4d/viewer/types.py`
- Test: `tests/viewer/test_densify.py` (created in Task 2; this task only adds the field)

- [ ] **Step 1: Add `synthetic` field to `Waypoint`**

In `src/weather4d/viewer/types.py`, find the `Waypoint` dataclass (lines 30-42) and add a `synthetic` field with a default. Because it's a frozen dataclass with positional fields, the new field MUST go at the end and MUST have a default so existing call-sites keep working.

```python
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
    synthetic: bool = False
```

- [ ] **Step 2: Run existing tests to confirm nothing broke**

```bash
cd C:/code/grib
.venv/Scripts/python.exe -m pytest tests/viewer/ -q
```

Expected: all pre-existing tests still pass.

- [ ] **Step 3: Commit**

```bash
git add src/weather4d/viewer/types.py
git commit -m "viewer: add Waypoint.synthetic flag for densified inserts"
```

---

### Task 2: `densify_route()` — failing tests first

**Files:**
- Create: `tests/viewer/test_densify.py`
- Modify: `src/weather4d/viewer/gpx_io.py` (in Task 3)

- [ ] **Step 1: Write the failing tests**

Create `tests/viewer/test_densify.py`:

```python
"""Tests for densify_route — recursive bisection of long GPX legs."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from weather4d.viewer.gpx_io import densify_route, parse_route
from weather4d.viewer.types import RouteFile, Waypoint


def _wp(lat: float, lon: float, t: datetime, **kw) -> Waypoint:
    """Concise Waypoint constructor for tests."""
    return Waypoint(
        lat=lat, lon=lon, time=t,
        cog_deg=kw.get("cog", 90.0),
        twd_deg=kw.get("twd", 180.0),
        tws_kt_baked=kw.get("tws", 12.0),
        twa_baked=kw.get("twa", "30S"),
        pres_hpa_baked=kw.get("pres", 1015.0),
        synthetic=kw.get("synthetic", False),
    )


def _route(*wps: Waypoint) -> RouteFile:
    """Build a RouteFile from a tuple of waypoints."""
    return RouteFile(
        path=Path("test.gpx"), label="test", source_model="GFS",
        departure=wps[0].time, eta=wps[-1].time,
        total_nm=0.0,  # not relevant to densification tests
        waypoints=tuple(wps),
    )


_T0 = datetime(2026, 5, 1, 0, 0, tzinfo=UTC)


def test_no_change_when_legs_short():
    """A route whose legs are already <30 nm should be returned unchanged."""
    # 0.1 deg lat ≈ 6 nm; well under threshold
    r = _route(
        _wp(0.0, 0.0, _T0),
        _wp(0.1, 0.0, _T0 + timedelta(hours=1)),
        _wp(0.2, 0.0, _T0 + timedelta(hours=2)),
    )
    out = densify_route(r, max_leg_nm=30.0)
    assert len(out.waypoints) == 3
    assert all(not wp.synthetic for wp in out.waypoints)


def test_single_long_leg_bisects():
    """A 60 nm leg gets one inserted midpoint; both halves are ≤30 nm."""
    # 1 deg lat = 60 nm
    r = _route(
        _wp(0.0, 0.0, _T0),
        _wp(1.0, 0.0, _T0 + timedelta(hours=10)),
    )
    out = densify_route(r, max_leg_nm=30.0)
    assert len(out.waypoints) == 3
    assert out.waypoints[0].synthetic is False
    assert out.waypoints[1].synthetic is True
    assert out.waypoints[-1].synthetic is False
    # midpoint position = halfway in lat, time
    mid = out.waypoints[1]
    assert abs(mid.lat - 0.5) < 1e-9
    assert abs(mid.lon - 0.0) < 1e-9
    assert mid.time == _T0 + timedelta(hours=5)


def test_recursive_bisect_until_under_threshold():
    """A 95 nm leg should split into 4 equal sub-legs (~24 nm each)."""
    # ~95 nm lat span
    r = _route(
        _wp(0.0, 0.0, _T0),
        _wp(95 / 60.0, 0.0, _T0 + timedelta(hours=20)),
    )
    out = densify_route(r, max_leg_nm=30.0)
    # Recursive bisection on a single 95 nm leg: 1 split → two ~47.5 nm halves,
    # each split again → 4 sub-legs → 5 total waypoints.
    assert len(out.waypoints) == 5
    # First and last are originals.
    assert not out.waypoints[0].synthetic
    assert not out.waypoints[-1].synthetic
    # Middles are synthetic.
    for wp in out.waypoints[1:-1]:
        assert wp.synthetic
    # Times monotonically increase.
    for a, b in zip(out.waypoints[:-1], out.waypoints[1:]):
        assert a.time < b.time


def test_endpoints_preserved_exactly():
    """The first and last waypoint must remain bit-identical (lat/lon/time)."""
    r = _route(
        _wp(10.0, 20.0, _T0),
        _wp(15.0, 25.0, _T0 + timedelta(hours=50)),  # ~415 nm — many splits
    )
    out = densify_route(r, max_leg_nm=30.0)
    assert out.waypoints[0].lat == 10.0
    assert out.waypoints[0].lon == 20.0
    assert out.waypoints[0].time == _T0
    assert out.waypoints[-1].lat == 15.0
    assert out.waypoints[-1].lon == 25.0
    assert out.waypoints[-1].time == _T0 + timedelta(hours=50)


def test_route_metadata_preserved():
    """Densification must keep label, source_model, path, departure, eta."""
    r = _route(
        _wp(0.0, 0.0, _T0),
        _wp(2.0, 0.0, _T0 + timedelta(hours=20)),
    )
    out = densify_route(r, max_leg_nm=30.0)
    assert out.label == "test"
    assert out.source_model == "GFS"
    assert out.path == Path("test.gpx")
    assert out.departure == _T0
    assert out.eta == _T0 + timedelta(hours=20)


def test_real_predictwind_gpx_has_no_long_legs_after_densify():
    """End-to-end against the committed PredictWind sample."""
    sample = Path(__file__).resolve().parents[1] / "fixtures" / "predictwind"
    gpx = next(sample.glob("*.gpx"), None)
    if gpx is None:
        pytest.skip("PredictWind GPX fixture not present")
    route = parse_route(gpx)
    dense = densify_route(route, max_leg_nm=30.0)
    # Compute leg distances and assert all ≤30 nm with a tiny tolerance.
    from weather4d.viewer.gpx_io import _great_circle_nm
    for a, b in zip(dense.waypoints[:-1], dense.waypoints[1:]):
        d = _great_circle_nm(a.lat, a.lon, b.lat, b.lon)
        assert d <= 30.0 + 1e-6, f"leg too long: {d} nm"
    # Original waypoints (synthetic=False) must be a subsequence of dense.
    originals = [wp for wp in dense.waypoints if not wp.synthetic]
    assert len(originals) == len(route.waypoints)
    for a, b in zip(originals, route.waypoints):
        assert a.lat == b.lat and a.lon == b.lon and a.time == b.time
```

- [ ] **Step 2: Run the new tests to confirm they fail**

```bash
.venv/Scripts/python.exe -m pytest tests/viewer/test_densify.py -v
```

Expected: all tests FAIL with `ImportError: cannot import name 'densify_route' from 'weather4d.viewer.gpx_io'`.

---

### Task 3: Implement `densify_route()`

**Files:**
- Modify: `src/weather4d/viewer/gpx_io.py`

- [ ] **Step 1: Add `densify_route` and helpers**

Append to `src/weather4d/viewer/gpx_io.py` (keep all existing code unchanged):

```python
from dataclasses import replace


def densify_route(route: RouteFile, *, max_leg_nm: float = 30.0) -> RouteFile:
    """Recursively bisect any leg longer than ``max_leg_nm``.

    Inserted midpoints are linear-interpolated in lat/lon and time, COG is
    carried from the parent leg, TWD is linear-interpolated, and the new
    waypoints are tagged ``synthetic=True``. Original waypoints are preserved
    bit-identically (same lat/lon/time/synthetic=False) and remain a
    subsequence of the densified route.

    The returned ``RouteFile`` keeps the same path/label/source_model/
    departure/eta and recomputes ``total_nm`` from the densified leg sum
    (which equals the original within floating-point because midpoints lie
    on the chord, not the great circle — see note below).
    """
    if not route.waypoints or len(route.waypoints) < 2:
        return route

    densified: list[Waypoint] = [route.waypoints[0]]
    for a, b in zip(route.waypoints[:-1], route.waypoints[1:], strict=True):
        densified.extend(_bisect_until(a, b, max_leg_nm))
        densified.append(b)

    # Recompute total_nm from the (now-finer) leg sum.
    total = 0.0
    for x, y in zip(densified[:-1], densified[1:], strict=True):
        total += _great_circle_nm(x.lat, x.lon, y.lat, y.lon)

    return replace(route, waypoints=tuple(densified), total_nm=total)


def _bisect_until(a: Waypoint, b: Waypoint, max_leg_nm: float) -> list[Waypoint]:
    """Return the synthetic midpoints needed so every sub-leg ≤ max_leg_nm.
    Excludes the endpoints — caller appends them."""
    d = _great_circle_nm(a.lat, a.lon, b.lat, b.lon)
    if d <= max_leg_nm:
        return []
    mid = _midpoint(a, b)
    left = _bisect_until(a, mid, max_leg_nm)
    right = _bisect_until(mid, b, max_leg_nm)
    return [*left, mid, *right]


def _midpoint(a: Waypoint, b: Waypoint) -> Waypoint:
    """Linear midpoint in lat/lon/time. COG inherited from `a` (leg-constant);
    TWD linear-interpolated between endpoints."""
    return Waypoint(
        lat=(a.lat + b.lat) / 2.0,
        lon=(a.lon + b.lon) / 2.0,
        time=a.time + (b.time - a.time) / 2,
        cog_deg=a.cog_deg,
        twd_deg=(a.twd_deg + b.twd_deg) / 2.0,
        tws_kt_baked=(a.tws_kt_baked + b.tws_kt_baked) / 2.0,
        twa_baked=a.twa_baked,  # qualitative tag — keep parent
        pres_hpa_baked=(a.pres_hpa_baked + b.pres_hpa_baked) / 2.0,
        synthetic=True,
    )
```

- [ ] **Step 2: Run the densify tests to verify they pass**

```bash
.venv/Scripts/python.exe -m pytest tests/viewer/test_densify.py -v
```

Expected: all 6 tests PASS.

- [ ] **Step 3: Run the full viewer test suite to confirm nothing broke**

```bash
.venv/Scripts/python.exe -m pytest tests/viewer/ -q
```

Expected: 100% pass.

- [ ] **Step 4: Commit**

```bash
git add tests/viewer/test_densify.py src/weather4d/viewer/gpx_io.py
git commit -m "viewer: densify_route — recursive 30nm bisection with synthetic tag"
```

---

### Task 4: Wire densify into `Library.add_file`

**Files:**
- Modify: `src/weather4d/viewer/library.py`

- [ ] **Step 1: Add a regression test that the Library densifies on add**

Append to `tests/viewer/test_densify.py` (NOT a new file):

```python
def test_library_densifies_on_add(tmp_path):
    """Library.add_file must store a densified RouteFile, not the raw parse."""
    from weather4d.viewer.library import Library
    sample = Path(__file__).resolve().parents[1] / "fixtures" / "predictwind"
    gpx = next(sample.glob("*.gpx"), None)
    if gpx is None:
        pytest.skip("PredictWind GPX fixture not present")
    lib = Library()
    kind = lib.add_file(gpx)
    assert kind == "route"
    [stored] = lib.routes
    # Densified routes always contain at least one synthetic waypoint on the
    # 14-day Pacific passage sample (≥1000 nm has many >30 nm legs).
    assert any(wp.synthetic for wp in stored.waypoints)
```

- [ ] **Step 2: Run to confirm failure**

```bash
.venv/Scripts/python.exe -m pytest tests/viewer/test_densify.py::test_library_densifies_on_add -v
```

Expected: FAIL — no synthetic waypoints because Library currently stores the raw parse.

- [ ] **Step 3: Modify `Library.add_file` to densify routes on registration**

In `src/weather4d/viewer/library.py`, change the route branch of `add_file`:

```python
        try:
            if kind == "grib":
                self._gribs[path] = extract_grib_meta(path)
            else:
                from .gpx_io import densify_route
                raw = parse_route(path)
                self._routes[path] = densify_route(raw, max_leg_nm=30.0)
        except (GribMetaError, GpxParseError):
            return None
```

(Move the `from .gpx_io import densify_route` to the top-of-file imports if you prefer; the local import is fine and keeps the dependency change tightly scoped.)

- [ ] **Step 4: Run the test to verify**

```bash
.venv/Scripts/python.exe -m pytest tests/viewer/test_densify.py -v
```

Expected: all densify tests pass, including the new library wiring test.

- [ ] **Step 5: Run the full test suite**

```bash
.venv/Scripts/python.exe -m pytest -q -m "not network and not credentials"
```

Expected: 100% pass.

- [ ] **Step 6: Commit**

```bash
git add tests/viewer/test_densify.py src/weather4d/viewer/library.py
git commit -m "viewer: Library.add_file densifies routes at 30nm on registration"
```

---

## Section B — Splitter presets

### Task 5: Splitter preset persistence in Config

**Files:**
- Modify: `src/weather4d/config.py`

- [ ] **Step 1: Add `splitter_preset` field to Config**

Edit the `Config` dataclass and the `load`/`save` functions:

```python
@dataclass
class Config:
    download_dir: Path = field(default_factory=default_download_dir)
    last_source: str = "noaa_gfs"
    concurrency: int = 4
    library_folders: list[Path] = field(default_factory=list)
    splitter_preset: str = "50_50"  # "map_full" | "50_50" | "chart_full"
```

In `load`, add:

```python
        splitter_preset=raw.get("splitter_preset", "50_50"),
```

`asdict` in `save` already serialises this — no change needed.

- [ ] **Step 2: Run config tests if any**

```bash
.venv/Scripts/python.exe -m pytest tests/ -k config -q
```

Expected: pass (or no tests collected — both fine).

- [ ] **Step 3: Commit**

```bash
git add src/weather4d/config.py
git commit -m "config: persist splitter_preset for chart/map ratio"
```

---

### Task 6: Splitter preset controller (testable, no Qt)

**Files:**
- Create: `src/weather4d/ui/viewer/splitter_presets.py`
- Create: `tests/ui/test_splitter_presets.py`

- [ ] **Step 1: Write the failing test**

Create `tests/ui/test_splitter_presets.py`:

```python
"""Pure-logic tests for splitter preset sizing — no Qt required."""

from __future__ import annotations

import pytest

from weather4d.ui.viewer.splitter_presets import (
    PRESETS,
    next_preset,
    preset_sizes,
)


def test_known_presets():
    assert set(PRESETS) == {"map_full", "50_50", "chart_full"}


def test_preset_sizes_50_50():
    assert preset_sizes("50_50", total=1240) == [620, 620]


def test_preset_sizes_chart_full():
    sizes = preset_sizes("chart_full", total=1240)
    assert sizes[1] == 0
    assert sizes[0] == 1240


def test_preset_sizes_map_full():
    # Chart keeps a small minimum so user can drag back.
    sizes = preset_sizes("map_full", total=1240)
    assert sizes[0] == 200
    assert sizes[1] == 1040


def test_preset_sizes_unknown_raises():
    with pytest.raises(ValueError):
        preset_sizes("garbage", total=1000)


def test_next_preset_cycle():
    assert next_preset("map_full") == "50_50"
    assert next_preset("50_50") == "chart_full"
    assert next_preset("chart_full") == "map_full"


def test_next_preset_unknown_returns_default():
    assert next_preset("nonsense") == "50_50"
```

- [ ] **Step 2: Run to confirm failure**

```bash
.venv/Scripts/python.exe -m pytest tests/ui/test_splitter_presets.py -v
```

Expected: FAIL with `ModuleNotFoundError`.

- [ ] **Step 3: Implement the controller**

Create `src/weather4d/ui/viewer/splitter_presets.py`:

```python
"""Pure-logic helpers for the chart/map splitter presets.

The Qt widget consumes these to call ``QSplitter.setSizes()`` and to cycle
through presets on a keyboard shortcut. Keeping the logic out of the widget
makes it unit-testable without instantiating a QApplication.
"""

from __future__ import annotations

PRESETS: tuple[str, ...] = ("map_full", "50_50", "chart_full")
_DEFAULT = "50_50"

# Minimum chart height when "map_full" is active so the user can still see
# the chart titlebar and grab the splitter handle.
_CHART_MIN_PX = 200


def preset_sizes(preset: str, *, total: int) -> list[int]:
    """Return ``[chart, map]`` sizes that sum to ``total`` for the given preset."""
    if preset == "50_50":
        half = total // 2
        return [half, total - half]
    if preset == "chart_full":
        return [total, 0]
    if preset == "map_full":
        return [_CHART_MIN_PX, max(0, total - _CHART_MIN_PX)]
    raise ValueError(f"unknown preset: {preset!r}")


def next_preset(current: str) -> str:
    """Cycle: map_full → 50_50 → chart_full → map_full. Unknown → default."""
    if current not in PRESETS:
        return _DEFAULT
    i = PRESETS.index(current)
    return PRESETS[(i + 1) % len(PRESETS)]
```

- [ ] **Step 4: Run tests to verify**

```bash
.venv/Scripts/python.exe -m pytest tests/ui/test_splitter_presets.py -v
```

Expected: 7 PASS.

- [ ] **Step 5: Commit**

```bash
git add tests/ui/test_splitter_presets.py src/weather4d/ui/viewer/splitter_presets.py
git commit -m "ui(viewer): splitter preset controller — pure logic, Qt-free"
```

---

### Task 7: Wire presets into ViewerTab

**Files:**
- Modify: `src/weather4d/ui/viewer/viewer_tab.py`

- [ ] **Step 1: Add a button row above the chart and bind keyboard shortcuts**

In `src/weather4d/ui/viewer/viewer_tab.py`, after the existing imports add:

```python
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import QHBoxLayout, QPushButton

from ... import config
from .splitter_presets import next_preset, preset_sizes
```

Inside `ViewerTab.__init__`, replace the block that creates `self.wind_chart`, `self.viewer_map`, and `chart_map_splitter` (currently around lines 237-249) with this:

```python
        # Chart sizing presets — buttons + keyboard shortcuts cycle/snap.
        preset_row = QWidget()
        preset_layout = QHBoxLayout(preset_row)
        preset_layout.setContentsMargins(8, 4, 8, 4)
        preset_layout.setSpacing(6)
        preset_layout.addStretch(1)

        self._cfg = config.load()
        self._splitter_preset = self._cfg.splitter_preset

        def _make_btn(label: str, key: str) -> QPushButton:
            btn = QPushButton(label)
            btn.setFlat(True)
            btn.setFixedHeight(22)
            btn.clicked.connect(lambda _checked=False, k=key: self._apply_preset(k))
            return btn

        self._btn_map_full = _make_btn("Map ▣", "map_full")
        self._btn_5050     = _make_btn("50/50", "50_50")
        self._btn_chart    = _make_btn("Chart ▣", "chart_full")
        for b in (self._btn_map_full, self._btn_5050, self._btn_chart):
            preset_layout.addWidget(b)

        right_layout.addWidget(preset_row)

        self.wind_chart = WindChart()
        self.wind_chart.hover_changed.connect(self._on_chart_hover)
        self.wind_chart.setMinimumHeight(800)

        self.viewer_map = ViewerMap()
        self.viewer_map.setMinimumHeight(320)

        self._chart_map_splitter = QSplitter(Qt.Orientation.Vertical)
        self._chart_map_splitter.addWidget(self.wind_chart)
        self._chart_map_splitter.addWidget(self.viewer_map)
        self._chart_map_splitter.setStretchFactor(0, 1)
        self._chart_map_splitter.setStretchFactor(1, 1)

        chart_map_splitter = self._chart_map_splitter

        # Keyboard shortcuts: Ctrl+1 / Ctrl+2 / Ctrl+3
        for seq, key in (("Ctrl+1", "map_full"), ("Ctrl+2", "50_50"), ("Ctrl+3", "chart_full")):
            sc = QShortcut(QKeySequence(seq), self)
            sc.activated.connect(lambda k=key: self._apply_preset(k))
```

Then add two methods on `ViewerTab` (placed near the other private methods):

```python
    def _apply_preset(self, preset: str) -> None:
        """Snap the chart/map splitter to a named preset and persist."""
        sp = self._chart_map_splitter
        total = sum(sp.sizes()) or sp.height() or 1240
        sp.setSizes(preset_sizes(preset, total=total))
        self._splitter_preset = preset
        self._cfg.splitter_preset = preset
        try:
            config.save(self._cfg)
        except OSError as e:
            log.warning("config.save failed: %s", e)

    def showEvent(self, event):  # noqa: N802 — Qt naming
        """Apply the persisted preset once the widget has its real size."""
        super().showEvent(event)
        if not getattr(self, "_preset_applied", False):
            self._apply_preset(self._splitter_preset)
            self._preset_applied = True
```

- [ ] **Step 2: Manual smoke test**

```bash
.venv/Scripts/python.exe -m weather4d
```

Verify: the three buttons appear above the chart, clicking each snaps the splitter, `Ctrl+1/2/3` work, and the last-used preset is restored on relaunch.

- [ ] **Step 3: Run the test suite to confirm nothing else broke**

```bash
.venv/Scripts/python.exe -m pytest -q -m "not network and not credentials"
```

- [ ] **Step 4: Commit**

```bash
git add src/weather4d/ui/viewer/viewer_tab.py
git commit -m "viewer: chart/map splitter presets — buttons + Ctrl+1/2/3 + persisted"
```

---

## Section C — Dual right y-axis + Precip+CAPE toggle

### Task 8: Dual right y-axis in the chart

**Files:**
- Modify: `src/weather4d/ui/viewer/wind_chart.html`

- [ ] **Step 1: Re-route precip rendering to its own right y-axis**

In `wind_chart.html`, find the `// Precip bars (faded blue, bottom 15% of plot area)` block (around line 531) and replace it with a precip y-scale + bars that render against the right edge:

```javascript
  // Precip right y-axis 1 — mm/h, scale auto-extends.
  const precipMaxRaw = Math.max(...DATA.map(d => d.precip || 0));
  const precip_max = Math.max(20, Math.ceil(precipMaxRaw / 5) * 5);
  precipYScale = v => M.top + innerH - (v / precip_max) * innerH;

  // Right-axis-1 ticks (precip).  Use a small offset away from the CAPE axis.
  const precipTicks = [0, 5, 10, 15, 20, 30, 40].filter(v => v <= precip_max + 0.001);
  precipTicks.forEach(v => {
    const y = precipYScale(v);
    if (y < M.top - 2 || y > M.top + innerH + 2) return;
    el('text', { x: M.left + innerW + 8, y: y + 4, 'text-anchor': 'start',
      fill: 'var(--precip)', 'font-size': 9, 'font-family': 'var(--mono)', opacity: 0.7 }).textContent = v;
  });
  el('text', { x: M.left + innerW + 8, y: M.top - 8, 'text-anchor': 'start',
    fill: 'var(--precip)', 'font-size': 10, 'font-family': 'var(--mono)',
    'letter-spacing': '0.1em' }).textContent = 'mm/h';

  const barWidth = Math.max(2, innerW / DATA.length * 0.6);
  precipEl = el('g', { id: 'precipBars' });
  DATA.forEach(p => {
    if (!p.precip || p.precip <= 0) return;
    const yTop = precipYScale(p.precip);
    el('rect', {
      x: xScale(p.ts_ms) - barWidth / 2,
      y: yTop,
      width: barWidth,
      height: (M.top + innerH) - yTop,
      fill: 'var(--precip)',
      opacity: 0.35
    }, precipEl);
  });
```

(That removes the in-bar text labels; with a real y-axis the user can read the scale directly.)

- [ ] **Step 2: Move the CAPE axis label further right so it doesn't overlap precip**

Find the CAPE labelling block (around lines 458-470) and bump `x` offsets by `40`:

```javascript
  // CAPE right-axis-2 — J/kg, offset further right to clear precip axis.
  const CAPE_OFFSET = 40;
  cape_max_val = Math.ceil(Math.max(...DATA.map(d => d.cape || 0)) / 100) * 100 || 1000;
  capeYScale = v => M.top + innerH - (v / cape_max_val) * innerH;
  const capeTicks = [0, 250, 500, 1000, 1500, 2000, 3000].filter(v => v <= cape_max_val + 100);
  capeTicks.forEach(v => {
    const y = capeYScale(v);
    if (y < M.top - 2 || y > M.top + innerH + 2) return;
    el('text', { x: M.left + innerW + 8 + CAPE_OFFSET, y: y + 4, 'text-anchor': 'start',
      fill: 'var(--cape)', 'font-size': 9, 'font-family': 'var(--mono)', opacity: 0.7 }).textContent = v;
  });
  el('text', { x: M.left + innerW + 8 + CAPE_OFFSET, y: M.top - 8, 'text-anchor': 'start',
    fill: 'var(--cape)', 'font-size': 10, 'font-family': 'var(--mono)',
    'letter-spacing': '0.1em' }).textContent = 'J/kg';
```

- [ ] **Step 3: Add `precipYScale` and `cape_max_val` to the top-of-file state declarations**

Find the `let xScale, yScale, ...` line (around line 411) and ensure `precipYScale` is declared:

```javascript
let xScale, yScale, tMin, tMax, speed_max;
let twsLineEl, twsAreaEl, gustEl, sogEl;
let precipEl, capeEl;
let capeYScale, cape_max_val;
let precipYScale;
let arrowsGroup, indicatorPositions;
let cursor, cDotTws, cDotGust, cDotSog, cDotPrecip, cDotCape;
```

- [ ] **Step 4: Increase right-side margin so the new axis labels fit**

Find the `M` margin definition (search for `const M = ` near the top of the script block) and bump the right margin:

```javascript
const M = { left: 60, right: 100, top: 24, bottom: 38 };
```

(If it's already ≥100, skip this step.)

- [ ] **Step 5: Manual smoke test**

```bash
.venv/Scripts/python.exe -m weather4d
```

Switch to Viewer tab, load a route + GRIB, toggle Precip and CAPE on. Verify:
- Precip bars use a `mm/h` axis on the right.
- CAPE line uses a `J/kg` axis further right.
- They no longer fight for the wind y-axis scale.

- [ ] **Step 6: Commit**

```bash
git add src/weather4d/ui/viewer/wind_chart.html
git commit -m "viewer: dual right y-axis — precip mm/h + CAPE J/kg, no wind-scale squashing"
```

---

### Task 9: Single Precip+CAPE titlebar toggle

**Files:**
- Modify: `src/weather4d/ui/viewer/wind_chart.html`

- [ ] **Step 1: Add the combined toggle button in the legend**

Find the legend block in the chart HTML (around line 251):

```html
      <div class="legend" id="legend">
        <button class="tws active" data-series="tws"><span class="swatch"></span>True Wind Speed</button>
        <button class="gust active" data-series="gust"><span class="swatch"></span>Gust (est.)</button>
        <button class="sog active" data-series="sog"><span class="swatch"></span>SOG</button>
        <button class="precip off" data-series="precip"><span class="swatch"></span>Precip (mm/h)</button>
        <button class="cape off" data-series="cape"><span class="swatch"></span>CAPE (J/kg)</button>
      </div>
```

Insert a new button at the end:

```html
      <div class="legend" id="legend">
        <button class="tws active" data-series="tws"><span class="swatch"></span>True Wind Speed</button>
        <button class="gust active" data-series="gust"><span class="swatch"></span>Gust (est.)</button>
        <button class="sog active" data-series="sog"><span class="swatch"></span>SOG</button>
        <button class="precip off" data-series="precip"><span class="swatch"></span>Precip (mm/h)</button>
        <button class="cape off" data-series="cape"><span class="swatch"></span>CAPE (J/kg)</button>
        <button class="convective off" data-series="convective"><span class="swatch" style="background:linear-gradient(90deg,var(--precip) 50%,var(--cape) 50%)"></span>⛈ Precip + CAPE</button>
      </div>
```

- [ ] **Step 2: Wire the click handler — flip both layers together**

Find the legend click handler in the script section (search for `data-series` near the bottom). Add a branch that, when `convective` is clicked, toggles both precip and cape state:

```javascript
  document.getElementById('legend').addEventListener('click', (ev) => {
    const btn = ev.target.closest('button');
    if (!btn) return;
    const s = btn.dataset.series;

    if (s === 'convective') {
      const turnOn = btn.classList.contains('off');
      const newState = turnOn ? 'on' : 'off';
      // Drive precip + cape buttons to the same state and re-render.
      ['precip', 'cape'].forEach(name => {
        const subBtn = document.querySelector(`#legend button[data-series='${name}']`);
        if (!subBtn) return;
        if (newState === 'on') {
          subBtn.classList.add('active');
          subBtn.classList.remove('off');
        } else {
          subBtn.classList.remove('active');
          subBtn.classList.add('off');
        }
      });
      btn.classList.toggle('active', turnOn);
      btn.classList.toggle('off', !turnOn);
      seriesVisible.precip = turnOn;
      seriesVisible.cape = turnOn;
      applySeriesVisibility();
      return;
    }

    // Existing per-series toggle behaviour
    btn.classList.toggle('active');
    btn.classList.toggle('off');
    const visible = btn.classList.contains('active');
    seriesVisible[s] = visible;
    applySeriesVisibility();
  });
```

(If the existing handler is structured differently — e.g., uses inline lambdas rather than `seriesVisible` and `applySeriesVisibility` — adapt the new branch to call the same per-series toggle function the existing buttons use, applied twice. The intent: clicking `convective` is exactly equivalent to clicking precip and cape buttons together to land on the same state.)

- [ ] **Step 3: Manual smoke test**

```bash
.venv/Scripts/python.exe -m weather4d
```

Click the new `⛈ Precip + CAPE` button. Confirm both layers turn on/off in lock-step, and that the individual buttons reflect the new state.

- [ ] **Step 4: Commit**

```bash
git add src/weather4d/ui/viewer/wind_chart.html
git commit -m "viewer: combined Precip+CAPE legend button toggles both layers"
```

---

## Section D — Windy long-range source

### Task 10: Add Camoufox + NetCDF dependencies

**Files:**
- Modify: `pyproject.toml`

- [ ] **Step 1: Add deps**

In `pyproject.toml`, append to `dependencies`:

```toml
    "camoufox>=0.4",
    "netcdf4>=1.6",
```

- [ ] **Step 2: Install into the project venv**

```bash
.venv/Scripts/python.exe -m pip install "camoufox>=0.4" "netcdf4>=1.6"
.venv/Scripts/python.exe -m camoufox fetch
```

Expected: pip install succeeds and `camoufox fetch` reports either "Camoufox binaries up to date!" or downloads ~100 MB.

- [ ] **Step 3: Quick import smoke test**

```bash
.venv/Scripts/python.exe -c "from camoufox.sync_api import Camoufox; import netCDF4; print('ok')"
```

Expected: `ok`.

- [ ] **Step 4: Commit**

```bash
git add pyproject.toml
git commit -m "deps: add camoufox + netcdf4 for Windy point-forecast source"
```

---

### Task 11: URL builder with base64 path obfuscation

**Files:**
- Create: `src/weather4d/sources/windy_point.py` (start of file)
- Create: `tests/sources/test_windy_url.py`

- [ ] **Step 1: Write the failing test**

Create `tests/sources/test_windy_url.py`:

```python
"""Tests for the windy node-API URL builder.

The path segments after the host are base64url-encoded; the query string is
NOT (it's appended raw and remains readable to logs/inspection)."""

from __future__ import annotations

from datetime import UTC, datetime

from weather4d.sources.windy_point import (
    build_point_forecast_url,
    decode_obfuscated_path,
)


def test_known_url_round_trips():
    """Encoded path round-trips through decode_obfuscated_path."""
    lat = -31.190
    lon = 112.344
    run = datetime(2026, 4, 27, 18, 0, tzinfo=UTC)
    token2 = "JWT.STUB.SIG"
    url = build_point_forecast_url(
        lat=lat, lon=lon, model_segment="ecmwf", version="v2.9",
        run=run, token2=token2,
    )
    # Host should be node.windy.com.
    assert url.startswith("https://node.windy.com/")
    # Decoded path must contain the human-readable original.
    decoded = decode_obfuscated_path(url)
    assert "forecast/ecmwf/point/ecmwf/v2.9/-31.190/112.344" in decoded
    # Query string is plaintext and contains the token.
    assert f"token2={token2}" in url
    assert "extended=true" in url
    assert "refTime=2026-04-27T18:00:00Z" in url


def test_lat_lon_three_decimal_format():
    """Windy uses three decimal places in path; builder must match."""
    url = build_point_forecast_url(
        lat=-1.0, lon=2.0, model_segment="ecmwf", version="v2.9",
        run=datetime(2026, 1, 1, 0, 0, tzinfo=UTC), token2="t",
    )
    decoded = decode_obfuscated_path(url)
    # We accept either truncated (-1.000) or zero-stripped (-1.0) but mirror
    # the captured live request which used 3dp.
    assert "/-1.000/2.000" in decoded


def test_model_segment_swap():
    url = build_point_forecast_url(
        lat=0.0, lon=0.0, model_segment="ecmwfEns", version="v2.9",
        run=datetime(2026, 1, 1, 0, 0, tzinfo=UTC), token2="t",
    )
    decoded = decode_obfuscated_path(url)
    assert "/ecmwfEns/" in decoded
```

- [ ] **Step 2: Run to confirm failure**

```bash
.venv/Scripts/python.exe -m pytest tests/sources/test_windy_url.py -v
```

Expected: FAIL — module doesn't exist.

- [ ] **Step 3: Create `src/weather4d/sources/windy_point.py` (URL helpers only)**

```python
"""Windy point-forecast source — URL builder + JWT helpers + per-waypoint fetcher.

Reverse-engineered from a live www.windy.com network capture on 2026-04-28.
The node service obfuscates paths with base64url segment-by-segment; the query
string is plaintext.  See the design doc at
docs/superpowers/specs/2026-04-28-weather4d-phase2.2-design.md for context.

This module is pure-Python (no network) for the URL/parser layer; the network
+ Camoufox auth lives in ``windy_session.py``.
"""

from __future__ import annotations

import base64
from datetime import datetime
from urllib.parse import quote

_HOST = "https://node.windy.com"


def _b64url(s: str) -> str:
    """Base64url encode a string with no padding (Windy strips '=')."""
    return base64.urlsafe_b64encode(s.encode("utf-8")).decode("ascii").rstrip("=")


def _b64url_decode(s: str) -> str:
    """Inverse of ``_b64url`` — pads back to a multiple of 4."""
    pad = "=" * (-len(s) % 4)
    return base64.urlsafe_b64decode((s + pad).encode("ascii")).decode("utf-8")


def build_point_forecast_url(
    *,
    lat: float,
    lon: float,
    model_segment: str,
    version: str,
    run: datetime,
    token2: str,
    extended: bool = True,
    step: int = 3,
) -> str:
    """Construct the full obfuscated point-forecast URL for one waypoint.

    Path layout (decoded): ``forecast/<model>/point/<model>/<version>/<lat>/<lon>``
    Query (plaintext): ``extended, refTime, source=detail, step, pr=0, sc=0, token2``
    """
    # Three decimal places mirrors the live capture. Windy uses signed numerics.
    lat_s = f"{lat:.3f}"
    lon_s = f"{lon:.3f}"

    # Two segment groups in the live capture:
    #   "forecast"            -> Zm9yZWNhc3Q
    #   "ecmwf"               -> ZWNtd2Y
    #   "point/<model>/<v>/<lat>/<lon>"  -> single base64 segment
    #   "<query string>"      -> single base64 segment (yes — Windy puts the
    #                            query in a 4th encoded segment)
    seg1 = _b64url("forecast")
    seg2 = _b64url(model_segment)
    seg3_plain = f"point/{model_segment}/{version}/{lat_s}/{lon_s}"
    seg3 = _b64url(seg3_plain)

    run_iso = run.strftime("%Y-%m-%dT%H:%M:%SZ")
    query_plain = (
        f"extended={'true' if extended else 'false'}"
        f"&refTime={run_iso}"
        f"&source=detail"
        f"&step={step}"
        f"&pr=0&sc=0"
        f"&token2={token2}"
    )
    seg4 = _b64url(query_plain)

    return f"{_HOST}/{seg1}/{seg2}/{seg3}/{seg4}"


def decode_obfuscated_path(url: str) -> str:
    """Round-trip a built URL back to its plaintext form (for tests / logs)."""
    if not url.startswith(_HOST + "/"):
        raise ValueError(f"not a node.windy.com url: {url!r}")
    rest = url[len(_HOST) + 1:]
    parts = rest.split("/")
    decoded = []
    for p in parts:
        try:
            decoded.append(_b64url_decode(p))
        except Exception:
            decoded.append(p)
    return "/".join(decoded)
```

- [ ] **Step 4: Run the URL tests to verify**

```bash
.venv/Scripts/python.exe -m pytest tests/sources/test_windy_url.py -v
```

Expected: 3 PASS. If `test_known_url_round_trips` fails because of the live-capture's 4th-segment encoding, adjust the `seg3_plain` / `seg4` plumbing to match what `decode_obfuscated_path` produces — the round-trip test is the source of truth.

- [ ] **Step 5: Commit**

```bash
git add tests/sources/test_windy_url.py src/weather4d/sources/windy_point.py
git commit -m "sources(windy): URL builder with base64url path obfuscation"
```

---

### Task 12: Capture a real point-forecast response as a fixture

**Files:**
- Create: `tests/fixtures/windy/point_forecast_sample.json`
- Modify: `tests/scratch/windy_api_probe.py` (extend to dump one ECMWF response)

- [ ] **Step 1: Extend the scratch probe to dump a real response**

Append to `tests/scratch/windy_api_probe.py` (right before the `return 0`):

```python
            # Capture one real ECMWF point-forecast response for fixture use.
            # Re-uses the captured token2 from the network sniff above.
            log("dumping real ECMWF point-forecast for fixture...")
            try:
                # Find a captured request that matches the point-forecast pattern
                # so we can replay its exact obfuscated URL with our cookies.
                pf = next(
                    (c for c in captured if "/forecast/" in (c.get("url") or "")
                     or len((c.get("url") or "").split("/")) >= 5),
                    None,
                )
                if pf is not None:
                    url = pf["url"]
                    log(f"  replaying captured PF URL (truncated): {url[:120]}...")
                    resp = page.evaluate(f"""
                        async () => {{
                            const r = await fetch({json.dumps(url)}, {{
                                method: 'GET', credentials: 'include',
                            }});
                            return {{ status: r.status, body: await r.text() }};
                        }}
                    """)
                    log(f"  PF status={resp['status']}, body bytes={len(resp['body'])}")
                    if resp["status"] == 200:
                        fixture_dir = Path(__file__).resolve().parents[1] / "fixtures" / "windy"
                        fixture_dir.mkdir(parents=True, exist_ok=True)
                        (fixture_dir / "point_forecast_sample.json").write_text(
                            resp["body"], encoding="utf-8"
                        )
                        log(f"  wrote fixture to {fixture_dir / 'point_forecast_sample.json'}")
            except Exception as e:
                log(f"  PF capture failed: {e}")
```

- [ ] **Step 2: Run the probe to populate the fixture**

```bash
$env:WINDY_USER="russ1111"; $env:WINDY_PASS="naish1111"
.venv/Scripts/python.exe tests/scratch/windy_api_probe.py
```

(Use bash `WINDY_USER=russ1111 WINDY_PASS=naish1111 ...` if you're on bash.)

Expected: a real `tests/fixtures/windy/point_forecast_sample.json` lands on disk (~2-50 KB JSON).

- [ ] **Step 3: Inspect the fixture structure**

Open `tests/fixtures/windy/point_forecast_sample.json` and identify the keys you'll parse: typically `ts` (epoch ms array), wind components, msl, prate, cape, etc. Note the actual keys for use in Task 13.

- [ ] **Step 4: Commit the fixture**

```bash
git add tests/fixtures/windy/point_forecast_sample.json
git commit -m "fixture: real Windy ECMWF point-forecast sample for parser tests"
```

---

### Task 13: Point-forecast JSON parser

**Files:**
- Modify: `src/weather4d/sources/windy_point.py`
- Create: `tests/sources/test_windy_point.py`

- [ ] **Step 1: Read the fixture and identify field names**

Open `tests/fixtures/windy/point_forecast_sample.json` and note:
- The timestamp array key (likely `ts` — millisecond epochs).
- Wind component keys (likely `wind_u-surface` and `wind_v-surface`, or `wind-surface` arrays).
- Pressure key (likely `pressure-surface`).
- Precip key (likely `past3hPrecip-surface` or `past3hPrecip` or `mm-3h`).
- CAPE key (may be absent — flag in test).

Pick a couple of these to assert in the test.

- [ ] **Step 2: Write the failing test**

Create `tests/sources/test_windy_point.py`:

```python
"""Tests for the Windy point-forecast JSON parser.

Parses a real recorded response — no mocks. If the fixture is missing
(`tests/fixtures/windy/point_forecast_sample.json`), all tests skip."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from weather4d.sources.windy_point import parse_point_forecast


_FIX = Path(__file__).resolve().parents[1] / "fixtures" / "windy" / "point_forecast_sample.json"


def _load_fix():
    if not _FIX.exists():
        pytest.skip("Windy point-forecast fixture not present")
    return json.loads(_FIX.read_text(encoding="utf-8"))


def test_parse_returns_aligned_arrays():
    raw = _load_fix()
    parsed = parse_point_forecast(raw)
    n = len(parsed.times)
    assert n > 0, "fixture has no timesteps"
    # Every variable array must align with times.
    for key, arr in parsed.variables.items():
        assert len(arr) == n, f"{key}: len={len(arr)} but times={n}"


def test_parse_times_are_utc_datetimes_in_increasing_order():
    raw = _load_fix()
    parsed = parse_point_forecast(raw)
    assert all(isinstance(t, datetime) for t in parsed.times)
    assert all(t.tzinfo is UTC for t in parsed.times)
    for a, b in zip(parsed.times[:-1], parsed.times[1:]):
        assert a < b


def test_parse_extracts_wind_components():
    raw = _load_fix()
    parsed = parse_point_forecast(raw)
    # ECMWF response should contain at least U & V surface wind.
    keys = set(parsed.variables.keys())
    assert "u10" in keys
    assert "v10" in keys
```

- [ ] **Step 3: Run to confirm failure**

```bash
.venv/Scripts/python.exe -m pytest tests/sources/test_windy_point.py -v
```

Expected: FAIL — `parse_point_forecast` does not exist.

- [ ] **Step 4: Implement the parser**

Append to `src/weather4d/sources/windy_point.py`:

```python
from dataclasses import dataclass


@dataclass(frozen=True)
class PointForecast:
    """Parsed Windy point-forecast for one waypoint.

    Attributes:
        times: UTC datetimes, one per timestep, monotonically increasing.
        variables: mapping of canonical short-name → list[float], aligned to ``times``.
            Canonical names match GRIB conventions used elsewhere in weather4d:
            ``u10``, ``v10``, ``msl``, ``prate``, ``cape``.  Variables not
            present in the response are simply absent from this dict.
    """

    times: list[datetime]
    variables: dict[str, list[float]]


# Map Windy raw keys → canonical short-names.  The exact Windy keys vary by
# model and product version; this list reflects the 2026-04-28 capture and is
# extended at fixture-discovery time.
_KEY_MAP: dict[str, str] = {
    # Wind components, surface
    "wind_u-surface": "u10",
    "wind_v-surface": "v10",
    "wind-u-surface": "u10",
    "wind-v-surface": "v10",
    # Mean sea level pressure
    "pressure-surface": "msl",
    "mslp-surface": "msl",
    # Precip rate / accumulated
    "past3hPrecip-surface": "prate",
    "mm-3h": "prate",
    # CAPE — only present in some models
    "cape-surface": "cape",
}


def parse_point_forecast(raw: dict) -> PointForecast:
    """Parse a Windy node-API point-forecast JSON response.

    Robust to extra/missing keys: any unmapped variable is silently skipped.
    Times come from the ``ts`` array (epoch milliseconds).  Raises ``KeyError``
    if ``ts`` is absent — that's a malformed response, not a missing variable.
    """
    if "ts" not in raw:
        raise KeyError("Windy response missing 'ts' array")
    ts_ms: list[int] = list(raw["ts"])
    times = [datetime.fromtimestamp(ms / 1000, tz=UTC) for ms in ts_ms]

    variables: dict[str, list[float]] = {}
    for windy_key, canonical in _KEY_MAP.items():
        if windy_key in raw:
            arr = raw[windy_key]
            if isinstance(arr, list) and len(arr) == len(times):
                variables[canonical] = [float(v) if v is not None else float("nan") for v in arr]
    return PointForecast(times=times, variables=variables)
```

Also add to the imports at top of `windy_point.py`:

```python
from datetime import UTC, datetime
```

- [ ] **Step 5: Run tests**

```bash
.venv/Scripts/python.exe -m pytest tests/sources/test_windy_point.py -v
```

Expected: 3 PASS. If `u10`/`v10` aren't present, inspect the fixture to find the actual key names and extend `_KEY_MAP`.

- [ ] **Step 6: Commit**

```bash
git add tests/sources/test_windy_point.py src/weather4d/sources/windy_point.py
git commit -m "sources(windy): parse_point_forecast — JSON → canonical arrays"
```

---

### Task 14: Camoufox session manager

**Files:**
- Create: `src/weather4d/sources/windy_session.py`
- Create: `tests/sources/test_windy_session.py`

- [ ] **Step 1: Write the failing tests**

Create `tests/sources/test_windy_session.py`:

```python
"""Pure-logic tests for WindySession — no Camoufox launch.

The session manager has two parts: cookie persistence (file IO, easy to test)
and the live-browser flow (covered by tests/sources/test_windy_live.py).
"""

from __future__ import annotations

import json
import time

from weather4d.sources.windy_session import (
    cookies_are_fresh,
    decode_token2_payload,
    extract_token2_from_url,
    save_cookies,
    load_cookies,
)


def test_save_and_load_cookies(tmp_path):
    cookies = [
        {"name": "_account_sid", "value": "abc", "domain": ".windy.com"},
        {"name": "GCLB", "value": "xyz", "domain": ".windy.com"},
    ]
    path = tmp_path / "windy_cookies.json"
    save_cookies(cookies, path)
    loaded = load_cookies(path)
    assert loaded == cookies


def test_load_cookies_missing_file_returns_empty(tmp_path):
    assert load_cookies(tmp_path / "nope.json") == []


def test_cookies_are_fresh_within_24h(tmp_path):
    path = tmp_path / "c.json"
    path.write_text(json.dumps([{"name": "x", "value": "y"}]))
    assert cookies_are_fresh(path, max_age_hours=24)


def test_cookies_are_fresh_too_old(tmp_path, monkeypatch):
    path = tmp_path / "c.json"
    path.write_text(json.dumps([{"name": "x", "value": "y"}]))
    # Set mtime to 25 hours ago.
    old = time.time() - 25 * 3600
    import os
    os.utime(path, (old, old))
    assert not cookies_are_fresh(path, max_age_hours=24)


def test_extract_token2_from_url():
    url = (
        "https://node.windy.com/forecast?token2=eyJhbGciOiJIUzI1NiJ9."
        "eyJzdWIiOiIxIn0.SflKxwRJSMeKKF2QT4fwpMeJf36POk6yJV_adQssw5c"
        "&other=stuff"
    )
    assert extract_token2_from_url(url) == (
        "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxIn0.SflKxwRJSMeKKF2QT4fwpMeJf36POk6yJV_adQssw5c"
    )


def test_extract_token2_absent():
    assert extract_token2_from_url("https://node.windy.com/x?foo=bar") is None


def test_decode_token2_payload():
    # eyJzdWJzY3JpcHRpb25UaWVycyI6WyJwcmVtaXVtIl19
    token = (
        "header." + "eyJzdWJzY3JpcHRpb25UaWVycyI6WyJwcmVtaXVtIl19" + ".sig"
    )
    payload = decode_token2_payload(token)
    assert payload == {"subscriptionTiers": ["premium"]}
```

- [ ] **Step 2: Run to confirm failure**

```bash
.venv/Scripts/python.exe -m pytest tests/sources/test_windy_session.py -v
```

Expected: FAIL — module doesn't exist.

- [ ] **Step 3: Implement the session manager**

Create `src/weather4d/sources/windy_session.py`:

```python
"""Windy auth session — Camoufox-driven login + cookie/JWT lifecycle.

Exposes ``WindySession`` (context manager) for live use, plus a handful of
pure-logic helpers that are easy to unit-test."""

from __future__ import annotations

import base64
import contextlib
import json
import logging
import re
from collections.abc import Iterator
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

import platformdirs

log = logging.getLogger(__name__)


def _cookies_path() -> Path:
    return Path(platformdirs.user_config_dir("weather4d", appauthor=False)) / "windy_cookies.json"


# ---------- pure-logic helpers (covered by test_windy_session.py) ----------


def save_cookies(cookies: list[dict], path: Path | None = None) -> None:
    p = path or _cookies_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(cookies, indent=2), encoding="utf-8")


def load_cookies(path: Path | None = None) -> list[dict]:
    p = path or _cookies_path()
    if not p.exists():
        return []
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return []


def cookies_are_fresh(path: Path | None = None, *, max_age_hours: int = 24) -> bool:
    p = path or _cookies_path()
    if not p.exists():
        return False
    age_s = datetime.now(tz=timezone.utc).timestamp() - p.stat().st_mtime
    return age_s < max_age_hours * 3600


_TOKEN2_RE = re.compile(r"[?&]token2=([^&]+)")


def extract_token2_from_url(url: str) -> str | None:
    """Pull the ``token2`` query param out of a Windy node URL.  Returns None
    when absent."""
    m = _TOKEN2_RE.search(url)
    return m.group(1) if m else None


def decode_token2_payload(token2: str) -> dict[str, Any]:
    """Decode the JWT payload (middle segment); does NOT verify the signature."""
    parts = token2.split(".")
    if len(parts) != 3:
        raise ValueError(f"not a JWT: {token2[:20]}...")
    payload_b64 = parts[1]
    pad = "=" * (-len(payload_b64) % 4)
    raw = base64.urlsafe_b64decode((payload_b64 + pad).encode("ascii"))
    return json.loads(raw)


# ---------- live session (covered by test_windy_live.py) ----------


class WindySession:
    """Context manager owning a Camoufox browser + cookies + live token2.

    Usage::

        with WindySession(username="...", password="...") as sess:
            sess.ensure_logged_in()
            token = sess.token2  # JWT string, valid ~48h
            # issue point-forecast fetches via sess.fetch_json(url) so cookies
            # + windy.com origin get attached automatically.
    """

    def __init__(self, *, username: str, password: str,
                 cookies_path: Path | None = None, headless: bool = True) -> None:
        self.username = username
        self.password = password
        self._cookies_path = cookies_path or _cookies_path()
        self._headless = headless
        self._cm = None
        self._browser = None
        self._page = None
        self.token2: str | None = None

    def __enter__(self) -> "WindySession":
        from camoufox.sync_api import Camoufox

        self._cm = Camoufox(headless=self._headless, humanize=True)
        self._browser = self._cm.__enter__()
        self._page = self._browser.new_page()

        # Restore cookies if fresh; navigate to windy.com to issue token2.
        if cookies_are_fresh(self._cookies_path):
            cookies = load_cookies(self._cookies_path)
            if cookies:
                self._page.context.add_cookies(cookies)

        return self

    def __exit__(self, *exc) -> None:
        try:
            if self._page is not None:
                cookies = self._page.context.cookies()
                save_cookies(cookies, self._cookies_path)
        except Exception as e:
            log.warning("save_cookies failed: %s", e)
        if self._cm is not None:
            self._cm.__exit__(*exc)

    def ensure_logged_in(self) -> None:
        """Land on www.windy.com and confirm the session is logged-in.
        If not, run the interactive login flow once."""
        page = self._require_page()
        page.goto("https://www.windy.com/", wait_until="domcontentloaded", timeout=45_000)
        page.wait_for_timeout(2500)
        body = page.locator("body").inner_text()
        if "Sign out" in body or "Premium" in body:
            self._capture_token2()
            return

        # Not logged in — submit the in-app login form.  Click the top-right
        # login button to open the modal, then fill+submit.
        log.info("not logged in; running interactive login flow")
        page.locator("text=Login").first.click(timeout=10_000)
        page.wait_for_timeout(1500)
        page.locator("input[autocomplete='email']").first.fill(self.username)
        page.locator("input[type='password']").first.fill(self.password)
        page.locator("button:has-text('Login')").first.click()
        page.wait_for_timeout(4500)
        self._capture_token2()

    def _capture_token2(self) -> None:
        """Sniff one outgoing request to extract a live token2."""
        page = self._require_page()
        captured: list[str] = []

        def _on_req(req):
            tok = extract_token2_from_url(req.url)
            if tok:
                captured.append(tok)

        page.on("request", _on_req)
        # Navigate around to trigger backend calls if we don't already have one.
        try:
            page.goto("https://www.windy.com/-31.95/115.86", wait_until="domcontentloaded", timeout=30_000)
            page.wait_for_timeout(3000)
        finally:
            page.remove_listener("request", _on_req)
        if not captured:
            raise RuntimeError("could not capture token2 from windy.com requests")
        self.token2 = captured[0]

    def fetch_json(self, url: str, *, timeout_ms: int = 30_000) -> dict:
        """Issue a GET against ``url`` from the windy.com page origin
        (cookies + correct CORS) and return the parsed JSON."""
        page = self._require_page()
        resp = page.evaluate(f"""
            async () => {{
                const r = await fetch({json.dumps(url)}, {{
                    method: 'GET', credentials: 'include',
                    headers: {{ 'Accept': 'application/json' }},
                }});
                const t = await r.text();
                return {{ status: r.status, body: t }};
            }}
        """)
        if resp["status"] >= 400:
            raise RuntimeError(f"windy fetch {resp['status']}: {resp['body'][:200]}")
        return json.loads(resp["body"])

    def _require_page(self):
        if self._page is None:
            raise RuntimeError("WindySession used outside of context-manager")
        return self._page
```

- [ ] **Step 4: Run tests**

```bash
.venv/Scripts/python.exe -m pytest tests/sources/test_windy_session.py -v
```

Expected: 6 PASS.

- [ ] **Step 5: Commit**

```bash
git add tests/sources/test_windy_session.py src/weather4d/sources/windy_session.py
git commit -m "sources(windy): WindySession + cookie/JWT lifecycle helpers"
```

---

### Task 15: Per-route fetcher → NetCDF

**Files:**
- Modify: `src/weather4d/sources/windy_point.py`
- Create: `tests/sources/test_windy_netcdf.py`

- [ ] **Step 1: Write the failing test**

Create `tests/sources/test_windy_netcdf.py`:

```python
"""NetCDF writer test — feed it parsed PointForecast objects, read back."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import xarray as xr

from weather4d.sources.windy_point import (
    PointForecast,
    write_route_forecast_nc,
)


def _stub_pf(start: datetime, n_steps: int = 8) -> PointForecast:
    times = [start + timedelta(hours=3 * i) for i in range(n_steps)]
    return PointForecast(
        times=times,
        variables={
            "u10": [float(i) for i in range(n_steps)],
            "v10": [float(-i) for i in range(n_steps)],
            "msl": [101325.0 + i for i in range(n_steps)],
        },
    )


def test_write_then_read_round_trip(tmp_path):
    start = datetime(2026, 5, 1, 0, 0, tzinfo=UTC)
    pfs = [
        (10.0, 20.0, _stub_pf(start)),
        (10.5, 20.0, _stub_pf(start)),
        (11.0, 20.0, _stub_pf(start)),
    ]
    out = tmp_path / "windy.nc"
    write_route_forecast_nc(out, waypoint_forecasts=pfs, run=start, model_label="ecmwf-ens")

    ds = xr.open_dataset(out)
    try:
        assert "u10" in ds.data_vars
        assert "v10" in ds.data_vars
        assert ds.sizes["time"] == 8
        assert ds.sizes["waypoint"] == 3
        # Per-waypoint coords preserved.
        assert list(ds["waypoint_lat"].values) == [10.0, 10.5, 11.0]
        # Variable shape (waypoint, time)
        assert ds["u10"].shape == (3, 8)
    finally:
        ds.close()
```

- [ ] **Step 2: Run to confirm failure**

```bash
.venv/Scripts/python.exe -m pytest tests/sources/test_windy_netcdf.py -v
```

Expected: FAIL — `write_route_forecast_nc` does not exist.

- [ ] **Step 3: Implement the writer + per-route fetcher**

Append to `src/weather4d/sources/windy_point.py`:

```python
import time as _time
from collections.abc import Iterable

import numpy as np
import xarray as xr


def write_route_forecast_nc(
    out_path: Path,
    *,
    waypoint_forecasts: Iterable[tuple[float, float, "PointForecast"]],
    run: datetime,
    model_label: str,
) -> None:
    """Write the per-waypoint Windy forecast to a NetCDF.

    Layout:
      dims:   time, waypoint
      coords: time (UTC), waypoint_lat (waypoint,), waypoint_lon (waypoint,)
      vars:   one per canonical short-name in PointForecast.variables, shape
              (waypoint, time).
    """
    items = list(waypoint_forecasts)
    if not items:
        raise ValueError("no waypoint forecasts to write")

    # Use the first PF's time axis as canonical; assume all are aligned.  Windy
    # returns identical timesteps for every point under the same model+run, so
    # this holds in practice.
    base = items[0][2]
    times_np = np.array([t.replace(tzinfo=None) for t in base.times], dtype="datetime64[ns]")
    n_t = len(times_np)
    n_w = len(items)

    lats = np.array([lat for lat, _, _ in items], dtype="float64")
    lons = np.array([lon for _, lon, _ in items], dtype="float64")

    var_keys = sorted({k for _, _, pf in items for k in pf.variables})
    data_vars = {}
    for key in var_keys:
        arr = np.full((n_w, n_t), np.nan, dtype="float32")
        for i, (_, _, pf) in enumerate(items):
            if key in pf.variables and len(pf.variables[key]) == n_t:
                arr[i, :] = pf.variables[key]
        data_vars[key] = (("waypoint", "time"), arr)

    ds = xr.Dataset(
        data_vars=data_vars,
        coords={
            "time": times_np,
            "waypoint_lat": ("waypoint", lats),
            "waypoint_lon": ("waypoint", lons),
        },
        attrs={
            "source": "windy.com node-API point-forecast",
            "model": model_label,
            "run": run.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "created": datetime.now(tz=UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        },
    )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    ds.to_netcdf(out_path)


def fetch_route_forecast(
    *,
    session,  # WindySession
    waypoints: list[tuple[float, float]],
    run: datetime,
    model_segment: str = "ecmwf",
    version: str = "v2.9",
    sleep_ms: int = 250,
    max_waypoints: int = 200,
) -> list[tuple[float, float, "PointForecast"]]:
    """Fetch one PointForecast per (lat, lon) using the live session.

    Sleeps ``sleep_ms`` between calls.  Refuses to run if ``len(waypoints) >
    max_waypoints``.  Single retry on transient errors.
    """
    if len(waypoints) > max_waypoints:
        raise ValueError(
            f"refusing to fetch {len(waypoints)} waypoints (cap is {max_waypoints})"
        )
    if session.token2 is None:
        raise RuntimeError("session has no token2 — call session.ensure_logged_in() first")

    out: list[tuple[float, float, PointForecast]] = []
    for i, (lat, lon) in enumerate(waypoints):
        url = build_point_forecast_url(
            lat=lat, lon=lon, model_segment=model_segment, version=version,
            run=run, token2=session.token2,
        )
        try:
            raw = session.fetch_json(url)
        except Exception:
            _time.sleep(2.0)
            raw = session.fetch_json(url)
        out.append((lat, lon, parse_point_forecast(raw)))
        if i + 1 < len(waypoints):
            _time.sleep(sleep_ms / 1000.0)
    return out
```

- [ ] **Step 4: Run tests**

```bash
.venv/Scripts/python.exe -m pytest tests/sources/test_windy_netcdf.py -v
```

Expected: 1 PASS.

- [ ] **Step 5: Run all source tests**

```bash
.venv/Scripts/python.exe -m pytest tests/sources/ -q -m "not network"
```

Expected: 100% PASS.

- [ ] **Step 6: Commit**

```bash
git add tests/sources/test_windy_netcdf.py src/weather4d/sources/windy_point.py
git commit -m "sources(windy): per-route fetcher + NetCDF writer"
```

---

### Task 16: Live network smoke test (gated)

**Files:**
- Create: `tests/sources/test_windy_live.py`

- [ ] **Step 1: Write the live test**

Create `tests/sources/test_windy_live.py`:

```python
"""End-to-end live network test — requires WINDY_USER + WINDY_PASS env vars
and an active Windy Premium subscription.  Skips gracefully when env vars
are missing.  Marked ``network`` so CI default WEATHER4D_NO_NET=1 skips it."""

from __future__ import annotations

import os
from datetime import UTC, datetime, timedelta

import pytest

from weather4d.sources.windy_point import fetch_route_forecast
from weather4d.sources.windy_session import WindySession

pytestmark = pytest.mark.network


@pytest.fixture
def creds():
    user = os.environ.get("WINDY_USER")
    pwd = os.environ.get("WINDY_PASS")
    if not user or not pwd:
        pytest.skip("WINDY_USER / WINDY_PASS not set")
    return user, pwd


def test_login_and_fetch_three_waypoints(creds, tmp_path):
    user, pwd = creds
    with WindySession(username=user, password=pwd, headless=True,
                       cookies_path=tmp_path / "cookies.json") as sess:
        sess.ensure_logged_in()
        assert sess.token2, "token2 not captured"
        # Use today's 00z run for ECMWF.
        run = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
        wps = [(-31.95, 115.86), (-32.0, 116.0), (-32.05, 116.1)]
        results = fetch_route_forecast(session=sess, waypoints=wps, run=run)
    assert len(results) == 3
    for lat, lon, pf in results:
        assert pf.times, f"no times for ({lat}, {lon})"
        assert "u10" in pf.variables or "v10" in pf.variables, \
            f"no wind in response for ({lat}, {lon})"
```

- [ ] **Step 2: Run it (with credentials)**

```bash
WINDY_USER=russ1111 WINDY_PASS=naish1111 \
  .venv/Scripts/python.exe -m pytest tests/sources/test_windy_live.py -v -m network
```

(PowerShell: `$env:WINDY_USER="russ1111"; $env:WINDY_PASS="naish1111"; .venv/Scripts/python.exe -m pytest tests/sources/test_windy_live.py -v -m network`)

Expected: 1 PASS in ~30-60 s.

If the test fails because of model_segment / version mismatch (Windy's response is empty or 404), inspect the captured fixture from Task 12 and adjust `model_segment` / `version` defaults in `fetch_route_forecast` and `build_point_forecast_url` to match the captured live URL.

- [ ] **Step 3: Commit**

```bash
git add tests/sources/test_windy_live.py
git commit -m "sources(windy): live end-to-end network test (network mark)"
```

---

### Task 17: Long-range chooser dropdown + fetch wiring

**Files:**
- Modify: `src/weather4d/ui/viewer/chooser_row.py`
- Modify: `src/weather4d/ui/viewer/viewer_tab.py`
- Modify: `src/weather4d/viewer/library.py`

- [ ] **Step 1: Add a 4th dropdown to ChooserRow**

In `src/weather4d/ui/viewer/chooser_row.py`, add a long-range Windy combo:

```python
"""Three dropdowns above the charts: Weather / Waves+Currents / Route + Long-range Windy."""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QLabel, QWidget

from ...viewer.types import GribFile, RouteFile

_WINDY_FETCH = "__fetch_now__"
_WINDY_NONE = "__none__"


class ChooserRow(QWidget):
    selection_changed = Signal()
    request_windy_fetch = Signal()  # emitted when user picks "Fetch now"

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

        layout.addWidget(QLabel("Long-range:"))
        self.windy_combo = QComboBox()
        layout.addWidget(self.windy_combo, 1)

        for combo in (self.weather_combo, self.waves_combo, self.route_combo):
            combo.currentIndexChanged.connect(lambda _: self.selection_changed.emit())
        self.windy_combo.currentIndexChanged.connect(self._on_windy_change)

    def populate(
        self,
        *,
        gribs: list[GribFile],
        routes: list[RouteFile],
        windy_files: list[GribFile] | None = None,
    ) -> None:
        weather = [g for g in gribs if g.kind == "weather"]
        waves_currents = [g for g in gribs if g.kind in ("waves", "currents", "mixed")]
        self._reload(self.weather_combo, weather)
        self._reload(self.waves_combo, waves_currents)
        self._reload(self.route_combo, routes)

        self.windy_combo.blockSignals(True)
        self.windy_combo.clear()
        self.windy_combo.addItem("(none)", userData=_WINDY_NONE)
        for w in (windy_files or []):
            self.windy_combo.addItem(w.label, userData=w)
        self.windy_combo.addItem("⟳ Fetch now (Windy ECMWF)", userData=_WINDY_FETCH)
        self.windy_combo.blockSignals(False)

    def selected(self) -> tuple[GribFile | None, GribFile | None, RouteFile | None]:
        return (
            self.weather_combo.currentData(),
            self.waves_combo.currentData(),
            self.route_combo.currentData(),
        )

    def selected_windy(self) -> GribFile | None:
        d = self.windy_combo.currentData()
        return d if isinstance(d, GribFile) else None

    def _on_windy_change(self) -> None:
        d = self.windy_combo.currentData()
        if d == _WINDY_FETCH:
            self.request_windy_fetch.emit()
            # Snap back to (none) until the fetch completes; the parent will
            # re-populate with the new cached entry.
            self.windy_combo.blockSignals(True)
            self.windy_combo.setCurrentIndex(0)
            self.windy_combo.blockSignals(False)
        else:
            self.selection_changed.emit()

    def _reload(self, combo: QComboBox, items: list) -> None:
        combo.blockSignals(True)
        combo.clear()
        combo.addItem("(none)", userData=None)
        for it in items:
            combo.addItem(it.label, userData=it)
        combo.blockSignals(False)
```

- [ ] **Step 2: Wire `request_windy_fetch` in ViewerTab**

In `src/weather4d/ui/viewer/viewer_tab.py`, after `self.chooser_row.selection_changed.connect(...)`, add:

```python
        self.chooser_row.request_windy_fetch.connect(self._fetch_windy)
```

Add the method on `ViewerTab`:

```python
    def _fetch_windy(self) -> None:
        """Fetch Windy ECMWF point-forecasts for the currently selected route.
        Runs synchronously with a wait cursor (typical 50-waypoint route ~13s)."""
        import os
        from datetime import UTC, datetime as _dt
        from pathlib import Path as _Path

        from ...sources.windy_point import (
            fetch_route_forecast, write_route_forecast_nc,
        )
        from ...sources.windy_session import WindySession

        sel = self._selection
        if sel.route is None:
            log.warning("Windy fetch requested with no route selected")
            return

        user = os.environ.get("WINDY_USER")
        pwd = os.environ.get("WINDY_PASS")
        if not user or not pwd:
            log.error("WINDY_USER / WINDY_PASS env vars not set; cannot fetch")
            return

        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            run = _dt.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
            waypoints = [(wp.lat, wp.lon) for wp in sel.route.waypoints]
            with WindySession(username=user, password=pwd, headless=True) as sess:
                sess.ensure_logged_in()
                results = fetch_route_forecast(session=sess, waypoints=waypoints, run=run)

            cache_dir = sel.route.path.parent / "_windy_cache"
            run_tag = run.strftime("%Y%m%dT%H%MZ")
            stem = sel.route.path.stem
            out_path = cache_dir / f"{stem}_{run_tag}_ecmwf.nc"
            write_route_forecast_nc(
                out_path, waypoint_forecasts=results, run=run, model_label="ecmwf-ens",
            )
            log.info("Windy fetch wrote %s", out_path)

            # Re-register through the Library so the new file appears in the
            # long-range dropdown.
            self.library_panel.library.add_file(out_path)
        finally:
            QApplication.restoreOverrideCursor()
```

- [ ] **Step 3: Update the chooser repopulate to include Windy NetCDFs**

In the same file, modify `_repopulate_choosers`:

```python
    def _repopulate_choosers(self) -> None:
        all_gribs = list(self.library_panel.library.gribs)
        windy = [g for g in all_gribs if "_windy_cache" in g.path.as_posix() or "windy" in g.label.lower()]
        non_windy = [g for g in all_gribs if g not in windy]
        self.chooser_row.populate(
            gribs=non_windy,
            routes=list(self.library_panel.library.routes),
            windy_files=windy,
        )
```

- [ ] **Step 4: Manual smoke test**

```bash
WINDY_USER=russ1111 WINDY_PASS=naish1111 .venv/Scripts/python.exe -m weather4d
```

Load a route + GRIB, then click "⟳ Fetch now (Windy ECMWF)" in the long-range dropdown. Verify:
- Hourglass cursor for ~10-20 s.
- A new `<route>_<run>_ecmwf.nc` file lands under `<route_dir>/_windy_cache/`.
- The long-range dropdown re-populates with that file's label.

- [ ] **Step 5: Run the offline test suite**

```bash
.venv/Scripts/python.exe -m pytest -q -m "not network and not credentials"
```

- [ ] **Step 6: Commit**

```bash
git add src/weather4d/ui/viewer/chooser_row.py src/weather4d/ui/viewer/viewer_tab.py
git commit -m "viewer: long-range Windy dropdown + Fetch-now flow"
```

---

### Task 18: Merge Windy series into the chart payload

**Files:**
- Modify: `src/weather4d/ui/viewer/viewer_tab.py`
- Create: `tests/viewer/test_chart_payload_merge.py`

- [ ] **Step 1: Write the failing test**

Create `tests/viewer/test_chart_payload_merge.py`:

```python
"""Verify that Windy points are appended after the PredictWind horizon
without time duplication at the seam."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from weather4d.ui.viewer.viewer_tab import _merge_chart_payloads


def _payload(start: datetime, n: int, hours_step: int = 3, label: str = "src") -> dict:
    pts = []
    for i in range(n):
        ts = start + timedelta(hours=i * hours_step)
        pts.append({"ts_ms": int(ts.timestamp() * 1000), "tws": float(i), "twd": 0,
                    "twa": 0, "twa_abs": 0, "twa_side": "S",
                    "pres": 1013, "precip": None, "cape": None,
                    "lat": 0.0, "lon": 0.0, "brg": 0,
                    "sog": None, "leg_nm": 0, "cum_nm": 0, "in_passage": False,
                    "t": ts.isoformat()})
    return {"model_label": label, "passage_start_ms": None,
            "passage_end_ms": None, "points": pts}


def test_pure_predictwind_unchanged_when_no_windy():
    pw = _payload(datetime(2026, 5, 1, 0, 0, tzinfo=UTC), 80, label="GFS")
    out = _merge_chart_payloads(pw, None)
    assert out is pw


def test_windy_appended_past_predictwind_horizon():
    start = datetime(2026, 5, 1, 0, 0, tzinfo=UTC)
    pw = _payload(start, 80, label="GFS-10d")  # 80 * 3h = 240h coverage
    # Windy starts at the same run but extends to 14 days.
    windy = _payload(start, 112, label="ECMWF-ENS-14d")  # 112 * 3h = 336h
    out = _merge_chart_payloads(pw, windy)
    pts = out["points"]
    # Length: 80 PW points + (112 - 80) Windy points beyond the seam.
    assert len(pts) == 80 + 32
    # No duplicate timestamps.
    ts = [p["ts_ms"] for p in pts]
    assert len(set(ts)) == len(ts)
    # Times monotonically increase.
    assert ts == sorted(ts)
    # Last point comes from Windy (label preserved on payload).
    assert "ECMWF-ENS-14d" in out["model_label"]
```

- [ ] **Step 2: Run to confirm failure**

```bash
.venv/Scripts/python.exe -m pytest tests/viewer/test_chart_payload_merge.py -v
```

Expected: FAIL — `_merge_chart_payloads` doesn't exist.

- [ ] **Step 3: Implement the merger**

Add to `src/weather4d/ui/viewer/viewer_tab.py`, near the existing module-level helpers:

```python
def _merge_chart_payloads(pw: dict, windy: dict | None) -> dict:
    """Append Windy points after the PredictWind horizon, drop seam overlap.

    PredictWind ECMWF caps at hour 240 (10d).  Windy ECMWF ENS reaches hour
    336 (14d).  We keep PredictWind for every timestep it covers, and append
    only Windy timestamps strictly greater than PredictWind's last ts_ms.
    """
    if not windy or not windy.get("points"):
        return pw
    pw_pts = pw.get("points") or []
    if not pw_pts:
        return windy

    last_pw = max(p["ts_ms"] for p in pw_pts)
    extra = [p for p in windy["points"] if p["ts_ms"] > last_pw]
    if not extra:
        return pw

    merged = list(pw_pts) + extra
    merged.sort(key=lambda p: p["ts_ms"])
    label = f"{pw['model_label']} + {windy['model_label']}"
    return {
        **pw,
        "model_label": label,
        "points": merged,
    }
```

Then change `_refresh_from_selection` to use it.  Find the block that pushes the payload to the chart (around line 304 in the current file) and wrap it:

```python
            payload = _build_chart_payload(weather, route)
            if payload:
                # Optional Windy long-range layer.
                windy_file = self.chooser_row.selected_windy()
                if windy_file is not None:
                    windy_payload = _build_chart_payload(windy_file, route)
                    payload = _merge_chart_payloads(payload, windy_payload)
                n = len(payload.get("points", []))
                log.info("refresh: pushing payload to chart (%d points)", n)
                self.wind_chart.set_data(payload)
                self._cached_points = payload["points"]
            else:
                self._cached_points = []
```

- [ ] **Step 4: Run tests**

```bash
.venv/Scripts/python.exe -m pytest tests/viewer/test_chart_payload_merge.py -v
```

Expected: 3 PASS.

- [ ] **Step 5: Manual smoke test**

```bash
WINDY_USER=russ1111 WINDY_PASS=naish1111 .venv/Scripts/python.exe -m weather4d
```

Pick a PredictWind ECMWF GRIB + a route, then fetch Windy, then pick the Windy file in the long-range dropdown. Verify:
- The chart x-axis now extends past the original 10-day horizon.
- TWS / pressure traces are continuous across the seam at hour 240.
- The model label header shows `<PW> + ecmwf-ens` (or similar).

- [ ] **Step 6: Run the full offline suite**

```bash
.venv/Scripts/python.exe -m pytest -q -m "not network and not credentials"
```

- [ ] **Step 7: Commit**

```bash
git add tests/viewer/test_chart_payload_merge.py src/weather4d/ui/viewer/viewer_tab.py
git commit -m "viewer: merge Windy ECMWF ENS payload past PredictWind horizon"
```

---

## Section E — Documentation + final wiring

### Task 19: README + CHANGELOG

**Files:**
- Modify: `README.md`
- Create-or-modify: `CHANGELOG.md`

- [ ] **Step 1: Add a Phase 2.2 section to the README**

In `README.md`, after the existing "Phase 2.1 known issue" section, add:

```markdown
## Phase 2.2 — Long-range ECMWF + chart polish

`v0.3.0` adds:

- **Long-range ECMWF ENS (Windy Premium)** — extend the chart past PredictWind's
  10-day ECMWF horizon by fetching Windy's point-forecast at every densified
  route waypoint.  Requires a Windy Premium subscription and the
  `WINDY_USER` / `WINDY_PASS` environment variables.  A Camoufox-driven login
  handles Cloudflare; cookies persist for ~24 h between sessions.  Fetched
  data is cached as a NetCDF under `<route_dir>/_windy_cache/`.
- **30 nm route densification** — any GPX leg longer than 30 nm is recursively
  bisected on load.  Synthetic waypoints carry `synthetic=True` for
  introspection; existing GPX files on disk are untouched.
- **Chart sizing presets** — three buttons (`Map ▣` / `50/50` / `Chart ▣`)
  and `Ctrl+1 / 2 / 3` snap the chart-vs-map splitter; last-used preset
  persists across sessions.
- **Convective overlay** — precip and CAPE now render on dedicated right
  y-axes (`mm/h`, `J/kg`) so neither distorts the wind scale.  A combined
  ⛈ Precip+CAPE button toggles both layers in one click.

Windy data is for personal use within this app only — do not redistribute.
```

- [ ] **Step 2: Add a CHANGELOG entry**

If `CHANGELOG.md` does not exist, create it with:

```markdown
# Changelog

## v0.3.0 — 2026-04-28 — Phase 2.2

### Added
- `densify_route()` — recursive 30 nm leg bisection in `viewer.gpx_io`.
- `Waypoint.synthetic` — flag for densified inserts (default False).
- `WindySource` and `WindySession` — Camoufox-driven Windy ECMWF ENS
  point-forecast fetcher producing per-route NetCDF caches.
- Long-range Windy chooser dropdown + Fetch-now flow.
- Chart splitter presets (`Map ▣` / `50/50` / `Chart ▣`) + Ctrl+1/2/3.
- Dual right y-axis on the chart (`mm/h` for precip, `J/kg` for CAPE) and
  combined ⛈ Precip+CAPE toggle.

### Changed
- `Library.add_file` now densifies routes at 30 nm on registration.

### Deps
- Added `camoufox`, `netcdf4`.
```

If it already exists, prepend the v0.3.0 block to the top.

- [ ] **Step 3: Commit**

```bash
git add README.md CHANGELOG.md
git commit -m "docs: README + CHANGELOG for Phase 2.2"
```

---

### Task 20: Final verification

- [ ] **Step 1: Run the entire offline test suite**

```bash
.venv/Scripts/python.exe -m pytest -q -m "not network and not credentials"
```

Expected: all green.  Compare the test count to the README's stated "152 offline" baseline plus the new tests (~20 added) → roughly 172+ passing.

- [ ] **Step 2: Run the live network test once**

```bash
WINDY_USER=russ1111 WINDY_PASS=naish1111 \
  .venv/Scripts/python.exe -m pytest tests/sources/test_windy_live.py -v -m network
```

Expected: 1 PASS.

- [ ] **Step 3: Manual end-to-end smoke**

```bash
WINDY_USER=russ1111 WINDY_PASS=naish1111 .venv/Scripts/python.exe -m weather4d
```

Verify in one session:

1. Load PredictWind sample folder.
2. Pick the GFS / ECMWF GRIB and the GPX route.
3. Click `⟳ Fetch now (Windy ECMWF)`.
4. Pick the resulting Windy entry in the long-range dropdown.
5. Chart x-axis extends past hour 240 with continuous trace.
6. Click `⛈ Precip+CAPE` — both layers come on; precip on `mm/h` axis, CAPE on `J/kg` axis.
7. Click `Chart ▣` (or `Ctrl+3`) — map collapses, chart fills the panel.
8. Quit, relaunch — `Chart ▣` is still active.

- [ ] **Step 4: Tag**

```bash
git tag v0.3.0
```

---

## Self-review notes

- Spec coverage: §1 Windy = Tasks 10–17; §2 densify = Tasks 1–4; §3 splitter = Tasks 5–7; §4 dual-axis = Tasks 8–9. README/CHANGELOG = Task 19. Live verification = Task 16, 20.
- Type consistency: `Waypoint.synthetic` introduced Task 1, used in Tasks 2-4 and onward. `PointForecast` introduced Task 13, consumed by Tasks 15, 16. `WindySession` introduced Task 14, used Tasks 15, 16, 17. URL builder signature stable across Tasks 11, 15, 16.
- No placeholders / TBDs.
- Known live-time variability: model_segment + version path tokens may need tweaking after the live capture in Task 12 lands — Task 12 explicitly resolves this before Tasks 15/16/17 run.
