# Weather4D Viewer — Phase 2 Design Spec

**Status:** v0.2.0 shipped + Phase 2.1 in progress
**Date:** 2026-04-27 (Phase 2.1 follow-ups 2026-04-28)
**Owner:** ryan@altarecapital.com.au
**Builds on:** `docs/superpowers/specs/2026-04-27-weather4d-grib-design.md` (Phase 1 — downloader)

## Phase 2.1 changelog (post-MVP refinements)

After shipping `v0.2.0`, the user supplied a polished HTML/SVG wind chart (`preditcWind/route_wind_chart.html`) as the design target for the time-series surface. Phase 2.1 absorbs those refinements:

- **Wind chart rebuild** — replaced the pyqtgraph TimeSeriesDash with the user-supplied HTML/SVG chart embedded in `QWebEngineView`, fed live data via `QWebChannel`. Adds True/Apparent arrow toggle, color-banded direction indicators, internal hover crosshair with readout panel, SOG line, file-format flexibility.
- **Hover sync** — JS hover events flow back to Python via `QWebChannel.notifyHover(ts_ms)`, driving the Qt instrument strip + map boat marker. Hover handler reads from a cached payload (zero cfgrib calls per frame) so cursor tracking is sub-millisecond.
- **Batch GRIB sampling** — new `batch_sample_grib` opens the GRIB once, samples N points; 20× speedup over per-call. Critical because the chart payload samples ~88 timesteps per refresh.
- **Vertical chart sizing** — chart claims its natural ~800 px space via `setMinimumHeight` + a vertical `QSplitter` between chart and map; `QScrollArea` fallback when the window is short.
- **Precip + CAPE series** — added as togglable chart series (precip = faded bars hugging the bottom 15% of the plot area; CAPE = orange line on a secondary right Y axis).
- **Map raster overlays disabled** — see "Known issue" in the Phase 2 plan: eccodes/matplotlib process-state pollution causes a hard process exit on repeated renders. Workarounds documented; not blocking the chart-driven workflow.

## Purpose

Phase 2 adds the **viewer** half of the application. The user already has GRIB and GPX files on disk — either downloaded by Phase 1 or supplied by an external tool (PredictWind Offshore is the primary test substrate). The viewer reads those files, sample GRIBs at route waypoints, computes apparent-wind / boat-speed, and renders an integrated map + time-series + instrument view modeled on Weather4D Pro.

**Reverse testing order vs the original Phase 2 plan:** the viewer is built and tested against PredictWind's existing outputs first. Integration with Phase 1's downloader is a follow-on — the file ingestion layer is source-agnostic.

## Phased Scope (refresher)

- **Phase 1 (shipped, `v0.1.0`)** — bbox-selecting downloader for GFS / GFS-Wave / ECMWF Open Data / CMEMS, polar engine for `.w4d` files.
- **Phase 2 (this spec)** — file-driven viewer: load GRIBs + GPX, render map + time-series + instruments. No new download paths.
- **Phase 3 (deferred)** — own-routing engine, polar consumption beyond what Phase 2 needs for AWA, longer-range planning.

## App Structure

Phase 1's main window gains a tab bar. Two tabs:

- **Downloader** — Phase 1's existing source-picker / bbox / download UI, unchanged.
- **Viewer** — this spec.

Both tabs share the same `QMainWindow`, the same `config.load()` instance, and the same `Settings → CMEMS Credentials…` menu. Switching tabs preserves panel state.

## Viewer Tab Layout

Top-down composition inside the Viewer tab:

```
┌──────────────────────────────────────────────────────────────────────────┐
│ Library tray (collapsible left, 250px)  │  Viewer pane                   │
├─────────────────────────────────────────┤                                │
│ Watched folders + add                   │  ┌──────────────────────────┐  │
│ GRIBs (filterable list)                 │  │ Choosers row             │  │
│ Routes (filterable list)                │  ├──────────────────────────┤  │
│                                         │  │ Instrument strip ~36 px  │  │
│                                         │  ├──────────────────────────┤  │
│                                         │  │ Time-series dash ~20%    │  │
│                                         │  ├──────────────────────────┤  │
│                                         │  │ GRIB-rendered map ~80%   │  │
│                                         │  │  + route + boat marker   │  │
│                                         │  └──────────────────────────┘  │
└─────────────────────────────────────────┴────────────────────────────────┘
```

Choosers row contents:
```
[Weather: GFS_WRPaG ▾] [Waves/Currents: ECMWF_Wave ▾] [Route: Offshore… ▾]
```

The three pickers above the charts are **shared across the whole pane** — they are *not* per-chart. Picking a different model updates the map render, the time-series lines, and the instrument readouts together.

## Data Model

Three frozen-dataclass registries hydrated from disk on startup and maintained by a `watchdog` file-watcher:

```python
@dataclass(frozen=True)
class GribFile:
    path: Path
    label: str                    # "GFS 27 Apr 01:20Z"
    model: str                    # "GFS", "ECMWF", "ECMWF_Wave", "PWG", "PWE", "PWA"
    kind: Literal["weather", "waves", "currents", "mixed"]
    run: datetime                 # UTC
    bbox: BBox                    # reuses Phase 1 type
    horizon_h: int
    step_h: int
    variables: frozenset[Variable]  # reuses Phase 1 enum
```

```python
@dataclass(frozen=True)
class Waypoint:
    lat: float
    lon: float
    time: datetime                # parsed from name "20260502-0151"
    cog_deg: float                # from <exp:brg>
    twd_deg: float                # from <exp:twd> — informational only
    tws_kt_baked: float           # from name "TWS11.6" — informational
    twa_baked: str                # from name "TWA34S" — informational
    pres_hpa_baked: float         # from name "Pres1017" — informational
```

```python
@dataclass(frozen=True)
class RouteFile:
    path: Path
    label: str                    # "Offshore Route GFS 02 May 01:51Z"
    source_model: str             # from <exp:model>
    departure: datetime           # waypoints[0].time
    eta: datetime                 # waypoints[-1].time
    total_nm: float               # sum of leg great-circle distances
    waypoints: tuple[Waypoint, ...]
```

```python
@dataclass
class ActiveSelection:
    weather: GribFile | None
    waves_currents: GribFile | None
    route: RouteFile | None
    playhead_time: datetime
```

Everything in the viewer is a pure function of `ActiveSelection` + the registries.

### File detection

GRIB files are classified by filename pattern first, cfgrib variable inspection second:

- PredictWind: `{date}_{time}_{MODEL}_{varcode}_{res}_{horizon}_{step}_{bbox}.grb` →
  - `GFS_WRPaG`, `ECMWF_WRPaG`, `PWG_WRP`, `PWE_WRP`, `PWA_WRP` → `kind="weather"`
  - `ECMWF_Wave` → `kind="waves"`
- Phase-1-downloaded: read sibling `manifest.json` for source/run/bbox; `kind` from manifest's `variables` list.
- Anything else: open with cfgrib, detect `kind` from variable shortNames present (`HTSGW`/`MWDIR` → waves, `UGRD`/`VGRD` at 10 m → weather, `UOGRD` at sea-level → currents).

GPX files are parsed with `gpxpy` (new dependency). Waypoint metadata is extracted from the `<name>` field via regex `(\d{8}-\d{4})-TWS([\d.]+)-TWD(\d+)-TWA(\d+[PSC]?)-Pres(\d+)`.

## Map Renderer & Layers

Renderer: **Leaflet inside `QWebEngineView`** — the same tech as Phase 1's bbox-draw map. No tech change.

Layer stack, bottom to top (each layer independently togglable):

1. OSM tiles (base map, fixed)
2. Pressure isobars — faded gray (`#888`–`#bbb`, alpha 0.35), default ON when weather selected; always sits below other scalar layers
3. Scalar heatmaps — any subset of `{precip, CAPE, Hs, current_speed}` may be stacked. Each renders at alpha 0.45 so co-displayed layers don't fully obscure each other. User-toggle each independently. Visual muddiness is the user's call: defaults are precip ON, others OFF.
4. Wind barbs (from active Weather source) — vector overlay, transparent background, draws over scalar heatmaps
5. Current arrows (from active Waves/Currents source if currents present)
6. Route polyline — colored by per-leg BSP (gradient: blue at low, red at high)
7. Boat marker — rotated to COG at `playhead_time`

Layer toggle UI: Leaflet's `L.control.layers` in the top-right of the map.

### Raster generation pipeline

For each layer requiring raster (pressure, scalar heatmap, wind barbs, current arrows), Python renders server-side at the current playhead time:

```
xarray.Dataset (loaded with cfgrib)
  └── .interp(time=playhead_time)      # linear between GRIB steps
  └── matplotlib.pyplot rendering
        ├── pcolormesh for scalars
        ├── barbs() for wind
        ├── quiver() for currents
        └── contour() for pressure isobars
  └── save to PNG (transparent background)
  └── written to tempdir, served via file:// URL
  └── Leaflet L.imageOverlay(url, [[s,w],[n,e]])
```

Each layer is a separate `L.imageOverlay`. Layer toggles add/remove overlays without re-rendering. Playhead changes re-render only layers whose time-slice depends on it (route polyline never re-renders; boat marker just moves).

### Color tables

| Variable | Palette | Notes |
|---|---|---|
| Pressure | Gray, low alpha | Bottom layer; barely visible |
| Precip | Blue → green → yellow → red | Windy-style intensity ramp |
| CAPE | Yellow → orange → red | Severe-weather feel |
| Hs (wave height) | Blue → cyan → orange → magenta | Oceanographic standard |
| Current speed | Viridis | Perceptually uniform; distinct from atmospheric ramps |

### Wind-barb resampling

Barbs at every grid cell would be visually overwhelming. We sample every Nth point where N is computed from the current Leaflet zoom level so on-screen barb density stays roughly constant. Standard meteorological convention: 5 kt half-tick, 10 kt full tick, 50 kt pennant.

### Performance

At zoom 4–6 over the PredictWind sample bbox (~58° × 38°), wind barbs at every 1° = ~2,200 barbs. Renders in ~150 ms with matplotlib. Playhead drag is throttled to 10 Hz max; rendering happens in a `QThread` worker so the UI stays responsive.

## Time-Series Dashboard (~20 % of vertical space)

**Renderer: `pyqtgraph`** — Qt-native, fast, built for live-updating charts and draggable cursors. matplotlib's interactive performance is too laggy for a draggable playhead at 60 fps; pyqtgraph handles it natively.

### Always-visible top strip

- **Wind / gust line chart** — wind (cyan) + gusts (darker blue) on shared kt Y-axis; full forecast horizon on X-axis.
- **Direction arrows row above the chart** — one arrow per route waypoint (or per GRIB step if no route is selected). Tack-colored: red port, green starboard, yellow nose. Driven by a True ↔ Apparent toggle.

### User-toggleable charts (radio chips above the dash)

Up to 3 simultaneous; each shares the same X-axis time domain and the same playhead cursor:

- Wave height (line)
- AWA / TWA standalone (deg Y-axis with polar wrap to avoid pen-up at 0/360)
- BSP (line, derived from route timing)
- Precip (faded bar chart)
- CAPE (line)
- Pressure (line)

### Vertical reference lines

Three green dotted vertical lines, distinct shades:

- Passage start (waypoints[0].time)
- Passage end (waypoints[-1].time)
- Playhead — draggable, lighter shade. Dragging it in any chart updates the map's boat marker, the instrument strip, and the GRIB raster slice.

X-axis spans the full forecast horizon of the active Weather source. The passage window is rendered as a subtle highlighted band between start/end so the user sees both context and decision-relevant range at once.

## Instrument Strip (~36 px, single row)

Horizontal layout of `InstrumentReadout` widgets, monospace numerals:

```
TWS 11.6 kt  TWD 171°  AWS 14.2 kt  AWA 34°S  BSP 7.7 kt  Hs 1.8 m  Precip 0.0 mm/h  CAPE 312 J/kg
Pos -26.16,153.24  COG 137°
```

All values computed at `playhead_time`. The data-access helpers live in `viewer/interpolation.py` as module-level functions (the registry dataclasses are pure metadata — no instance methods on frozen records):

```python
# viewer/interpolation.py
def sample_grib(grib: GribFile, *, lat: float, lon: float, t: datetime) -> dict[str, float]:
    """Open the file with cfgrib, .interp() at (t, lat, lon), return scalar values keyed by GRIB shortName."""

def interpolate_route(route: RouteFile, t: datetime) -> Waypoint:
    """Return a Waypoint whose lat/lon/cog/bsp are linearly interpolated between
    the bracketing waypoints at time t. Outside [departure, eta] returns the
    nearest endpoint with a flag (handled by caller for display dimming)."""
```

```python
# viewer/instruments.py
def compute_instruments(sel: ActiveSelection, t: datetime) -> Instruments:
    wp = interpolate_route(sel.route, t)
    bsp = wp.bsp_kt
    cog = wp.cog_deg
    pos = (wp.lat, wp.lon)

    wx = sample_grib(sel.weather, lat=wp.lat, lon=wp.lon, t=t)
    u, v = wx["10u"], wx["10v"]
    tws = math.hypot(u, v)
    twd = math.degrees(math.atan2(-u, -v)) % 360  # met convention "from"

    aws, awa_signed = true_to_apparent(tws=tws, twd=twd, bsp=bsp, cog=cog)
    tack = "P" if awa_signed < 0 else "S"

    waves = sample_grib(sel.waves_currents, lat=wp.lat, lon=wp.lon, t=t) if sel.waves_currents else None
    return Instruments(
        tws=tws, twd=twd, aws=aws, awa=abs(awa_signed), tack=tack,
        bsp=bsp, hs=waves["HTSGW"] if waves else None,
        precip=wx.get("APCP"), cape=wx.get("CAPE"),
        pos=pos, cog=cog,
    )
```

`Waypoint.bsp_kt` is *not* on the original waypoint dataclass — it's a derived attribute attached by `interpolate_route` based on the leg's timing. The interpolation function returns an enriched record (a separate `InterpolatedWaypoint` dataclass) carrying `bsp_kt` alongside the base waypoint fields.

### True → apparent wind formula

Lives in `src/weather4d/wind_math.py` as a pure function:

```python
def true_to_apparent(tws: float, twd: float, bsp: float, cog: float) -> tuple[float, float]:
    """Return (apparent wind speed kt, signed apparent wind angle deg).

    AWA sign: positive = starboard (wind on right side of boat),
              negative = port. Magnitude in [0, 180].
    """
    rel = math.radians(twd - cog)         # wind direction relative to boat heading
    awa_x = tws * math.sin(rel)           # crosswind component
    awa_y = tws * math.cos(rel) + bsp     # longitudinal: boat's forward motion adds opposing wind
    aws = math.hypot(awa_x, awa_y)
    awa = math.degrees(math.atan2(awa_x, awa_y))
    return aws, awa
```

### BSP derivation

Boat speed is *not* in PredictWind's GPX (verified: only `<exp:brg>`, `<exp:model>`, `<exp:twd>` extensions exist). Derived from leg timing:

```
BSP_leg = great_circle_nm(p_n, p_n+1) / hours(t_n+1 - t_n)
```

Constant within a leg; step-function across the route. For an interpolated `playhead_time` between waypoints, the leg's BSP is used unchanged. Polar-predicted BSP comparison is deferred to Phase 3.

Verified on the PredictWind sample: 59 waypoints, mean leg = 22 nm / 2.9 h, mean BSP = 7.72 kt, range 5.5–10.5 kt — physically plausible for an Outremer 55.

## File Ingestion UX

**Library tray** (collapsible left, 250 px wide):

```
┌─────────────────────────────────────┐
│ Library                       [_]   │
├─────────────────────────────────────┤
│ Watched folders:                    │
│   • outputs/gribs/         [scan]   │
│   • preditcWind/           [scan]   │
│   [+ Add folder]                    │
├─────────────────────────────────────┤
│ GRIBs (12):                         │
│   ☑ GFS 27 Apr 01:20Z weather  ⓘ    │
│   ☐ ECMWF 27 Apr 01:55Z weather ⓘ   │
│   ☐ ECMWF Wave 27 Apr   waves   ⓘ   │
│   ☐ PWG 27 Apr 00:00Z   weather ⓘ   │
│   …                                 │
│ Routes (1):                         │
│   ☑ Offshore GFS 02 May 01:51Z  ⓘ   │
└─────────────────────────────────────┘
```

- Drag any `.grb` / `.grib2` / `.nc` / `.gpx` onto the window → adds to library.
- "Add folder" → recursively scans + registers + watches with `watchdog`.
- Phase 1's `outputs/gribs/` is auto-watched on startup.
- Tooltip (`ⓘ` hover) shows parsed metadata: model, run, bbox, horizon, variables.
- Checkbox = "show this in the chooser dropdown options" (filter).
- Dropdown selection = "currently active" (independent of which library items are checked).

## Repository Layout (additive on top of Phase 1)

```
src/weather4d/
├── viewer/                                 # NEW (Phase 2)
│   ├── __init__.py
│   ├── library.py                          # registries + watchdog file watcher
│   ├── grib_meta.py                        # filename-pattern + cfgrib metadata extraction
│   ├── gpx_io.py                           # gpxpy-based GPX → RouteFile parser
│   ├── instruments.py                      # compute_instruments()
│   ├── wind_math.py                        # true_to_apparent() + bsp_from_leg()
│   ├── interpolation.py                    # xarray time/space sampling
│   └── raster_render.py                    # matplotlib → PNG → Leaflet imageOverlay
├── ui/                                     # MODIFIED (add tabs + viewer)
│   ├── main_window.py                      # add QTabWidget; preserve Downloader tab
│   ├── viewer/                             # NEW subpackage
│   │   ├── __init__.py
│   │   ├── viewer_tab.py                   # the whole Viewer tab widget
│   │   ├── library_panel.py                # left tray
│   │   ├── chooser_row.py                  # 3 dropdowns
│   │   ├── instrument_strip.py             # readouts
│   │   ├── time_series_dash.py             # pyqtgraph charts + playhead
│   │   ├── viewer_map.py                   # extends Phase 1's MapView with raster overlays
│   │   └── viewer_map.html                 # Leaflet HTML with imageOverlay support
└── ... (Phase 1 modules unchanged)

tests/
├── viewer/                                 # NEW
│   ├── conftest.py                         # PredictWind sample fixtures
│   ├── test_gpx_io.py
│   ├── test_grib_meta.py
│   ├── test_wind_math.py
│   ├── test_instruments.py
│   ├── test_library.py
│   ├── test_interpolation.py
│   ├── test_raster_render.py               # snapshot test against checked-in golden PNG
│   └── test_viewer_tab_smoke.py            # offscreen Qt instantiation
└── ... (Phase 1 tests unchanged)

preditcWind/                                # already in repo — used as primary test fixture
├── Offshore_Route_GFS_20260502_0151Z.gpx
└── GRIB Files/
    ├── 20260427_0120_GFS_WRPaG_…grb
    ├── 20260427_0150_ECMWF_Wave_…grb
    └── … (and 4 more)
```

## New Dependencies

- `gpxpy>=1.6` — GPX parsing
- `pyqtgraph>=0.13` — time-series charts with draggable cursors
- `matplotlib>=3.8` — raster generation (already a transitive dep through xarray plotting)
- `watchdog>=4` — file-watch the library folders
- `Pillow>=10` — PNG composition (matplotlib backend)

## Testing

No mocks (project rule). Real fixtures from the PredictWind sample directory:

| Test layer | Fixture | What it verifies |
|---|---|---|
| GPX parsing (`test_gpx_io.py`) | `Offshore_Route_GFS_20260502_0151Z.gpx` | 59 waypoints, name-field regex extracts TWS/TWD/TWA/Pres, BSP per leg matches manual calculation |
| GRIB metadata (`test_grib_meta.py`) | All 6 PredictWind `.grb` files + Phase-1-downloaded NOAA file | Filename pattern dispatch, cfgrib fallback, kind inference |
| Wind math (`test_wind_math.py`) | Synthetic cases: dead-into-wind, dead-down-wind, beam reach | Asserts AWS / AWA to 0.01 kt / 0.01 deg |
| Instruments (`test_instruments.py`) | Sample GRIB + waypoint pair | End-to-end TWS/TWD/AWS/AWA/Hs computation |
| Library (`test_library.py`) | `tmp_path` + `watchdog.observers.api.BaseObserver` mock event injection | New file detected → registry updated → signal emitted |
| Interpolation (`test_interpolation.py`) | ECMWF_Wave sample at known lat/lon between two GRIB steps | Linear-in-time, bilinear-in-space agreement with manual calc |
| Raster render (`test_raster_render.py`) | One GRIB step → PNG | sha256 matches checked-in golden bytes (catches matplotlib version drift) |
| Viewer tab smoke | Offscreen Qt + headless instantiation | Mirrors Phase 1's pattern; verifies wiring + no exceptions |

Network tests: **none** in Phase 2 — viewer is offline-only against on-disk files.

## Out of Scope (Phase 3+)

- Polar-predicted BSP overlay on the BSP chart
- Boat-relative AWA-vs-TWA performance analysis
- Routing engine (compute optimal path through the loaded GRIBs given the polar)
- Ensemble/probabilistic GRIB rendering (GEFS spread cones, ECMWF ENS)
- Tile caching for offline maps
- Animated streamlines (Windy.com-style particle fields)
- 14-day ECMWF deterministic — no public source exists
- Long-range S2S subseasonal forecasts

## Open Questions (deferred, non-blocking)

- Should the playhead snap to GRIB steps or move continuously? Default: continuous (matplotlib `interp` is cheap), but a snap toggle could reduce raster-re-render churn.
- Library tray persistence — remember collapsed/expanded state across restarts? Default: yes, in `config.json`.
- Color-blind-friendly palettes for the heatmaps — viridis works for currents; precip/CAPE/Hs ramps may need a colorblind-safe alternative as a config switch in Phase 3.
