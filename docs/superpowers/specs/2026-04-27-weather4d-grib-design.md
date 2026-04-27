# Weather4D-GRIB Desktop — Design Spec

**Status:** Approved (brainstorm)
**Date:** 2026-04-27
**Owner:** ryan@altarecapital.com.au

## Purpose

Desktop application (Windows-first, cross-platform-capable) inspired by Weather4D Routing. The app lets a sailor select a region of ocean on a map, choose a forecast model and variables, and download the matching GRIB files to local disk for use elsewhere. Later phases add GRIB visualisation, GPX-route plotting, polar ingestion, and apparent-wind / boat-speed-along-route analysis.

The primary near-term success criterion is: **a quick, reliable way to pull bbox-clipped GRIB bundles from ECMWF Open Data, NOAA GFS, NOAA GFS-Wave, NOAA RTOFS, and Copernicus CMEMS onto the user's PC.**

## Phased Scope

### Phase 1 — Downloader MVP (this spec)
Map + bbox selection → multi-source GRIB downloader → files on disk with manifest. Includes the one-off `.w4d` polar converter so a working canonical polar exists when later phases land.

### Phase 2 — GRIB viewer + plotting
Load downloaded GRIB; render a chosen variable on the map; import a GPX route or pick a static point; produce time-series plots:
- Wind, gusts, wave height: line plots
- Precipitation: faded bar chart
- Wind, waves: include direction (barbs/arrows)

**Visual reference for the wind/gust panel** (per `chart_dark_bg.png` provided 2026-04-27):
- Dark (near-black) background with optional translucent map underlay
- Two stacked time-series lines on the same axis: **wind** (lighter cyan) and **gusts** (darker blue), Y axis = knots
- **Direction arrows** rendered along the top of the chart, one per timestep, pointing in the direction the wind is blowing *toward* on the chart's reference frame (so an arrow pointing top-to-bottom means the wind is from the top — i.e. the boat is sailing into it if the route is heading "up" the chart)
- **Toggle: True Wind ↔ Apparent Wind** controls which directional value the arrows represent. AWA computed from boat speed (polar lookup along route) + heading + true wind vector
- **Arrow colour by tack:** red for port-tack wind (wind on the port side of the route's bearing), green for starboard-tack — matching standard nav-light convention. A directly-on-the-nose arrow uses a neutral colour (yellow/white).
- **Header readouts** show current values at the playhead: Wind, Gust, (later) Pressure, Temperature
- **X-axis = full forecast horizon** (e.g. all 144 h of ECMWF or 384 h of GFS). The plot always shows the entire downloaded window so the user has full meteorological context.
- **Two green vertical dotted lines mark the passage start and end** (departure time → ETA), highlighting the decision-relevant window inside the broader forecast. Times shown as labels at the top of each line (e.g. `14:05` and `08:59` over the line tops).
- **Vertical playhead** as a separate green dotted line (lighter shade or different style than the passage bounds); draggable to scrub the time axis. Header readouts (Wind, Gust, Pressure, Temperature) update to the playhead's timestamp. X axis shows date labels every day plus minor gridlines per timestep.

**Wind angle as a standalone line chart.**
The user can select wind angle (true or apparent) as its own variable, independent of the wind-strength panel. When selected on its own (or alongside other line variables but not wind speed), it renders as a time-series line with degrees on the Y axis (0–360°, or use a polar wrap so 359° → 1° doesn't pen-up across the chart). The same True ↔ Apparent toggle that drives the arrows above the wind-strength panel also drives this line chart. Both representations (arrows-above-speed-chart and standalone-angle-line-chart) are independently togglable; a user can show neither, either, or both.

### Phase 3 — Polars + routing analysis
Ingest CSV polars (combined + per-sail). Compute and plot:
- Apparent wind angle along a slid route position
- Compass (true) wind angle
- Boat speed from polar lookup at each route waypoint

This document specifies **Phase 1 only**. Phases 2 and 3 will be brainstormed and specced separately.

## Tech Stack

- **Language:** Python 3.11+
- **GUI:** PySide6 (Qt 6) — `QMainWindow`, `QSplitter`, `QWebEngineView` for map
- **Map:** Leaflet 1.9 + `Leaflet.draw` rendered inside `QWebEngineView`; OSM tiles. Python ↔ JS bridge via `QWebChannel`
- **HTTP:** `httpx` (async) for parallel downloads
- **GRIB read/slice:** `cfgrib` + `xarray` + `eccodes` (for ECMWF Open Data post-download bbox slicing)
- **Copernicus client:** `copernicusmarine` (official Python client)
- **ECMWF client:** `ecmwf-opendata`
- **Credential storage:** `keyring` (Windows Credential Manager backend)
- **Packaging:** `uv` for env + lockfile; `PyInstaller` for `.exe` distribution
- **Tests:** `pytest`, real network and real fixtures (no mocks per project rule). Network tests are tagged so they can be skipped offline.

## Repository Layout

```
weather4d-grib/
├── pyproject.toml
├── uv.lock
├── README.md
├── docs/superpowers/specs/
├── src/weather4d/
│   ├── __init__.py
│   ├── __main__.py                 # python -m weather4d
│   ├── app.py                      # QApplication, main window wiring
│   ├── config.py                   # download dir, defaults; uses keyring for secrets
│   ├── ui/
│   │   ├── __init__.py
│   │   ├── main_window.py          # splitter: controls | map
│   │   ├── map_view.py             # QWebEngineView + Leaflet bridge
│   │   ├── map.html                # Leaflet page loaded by map_view
│   │   ├── source_panel.py         # source/variables/run/horizon picker
│   │   ├── download_panel.py       # progress, log, open-folder
│   │   └── credentials_dialog.py   # CMEMS username/password capture
│   ├── sources/
│   │   ├── __init__.py
│   │   ├── base.py                 # GribSource ABC
│   │   ├── ecmwf_opendata.py
│   │   ├── noaa_gfs.py
│   │   ├── noaa_gfswave.py
│   │   ├── noaa_rtofs.py
│   │   └── copernicus_cmems.py
│   ├── downloader.py               # async download orchestrator + manifest writer
│   └── polars_io/
│       ├── __init__.py
│       ├── w4d.py                  # .w4d ZIP → cleaned per-sail CSVs
│       └── combine.py              # combined max-speed polar + sail-winner sister CSV
├── tests/
│   ├── conftest.py                 # network skip marker; fixture: outremer_55.w4d copy
│   ├── test_polars_w4d.py
│   ├── test_polars_combine.py
│   ├── test_sources_ecmwf_opendata.py     # @pytest.mark.network
│   ├── test_sources_noaa_gfs.py           # @pytest.mark.network
│   ├── test_sources_noaa_rtofs.py         # @pytest.mark.network
│   └── test_downloader.py
├── data/                           # committed: seed inputs and reference data
│   └── polars/<boat>/{combined.csv, main+jib.csv, main+spin.csv, main+aspin.csv, sail_winner.csv}
├── seeds/
│   └── outremer 55.w4d             # original Weather4D file we converted from
└── outputs/                        # gitignored: runtime artefacts
    ├── gribs/<source>/<run>/<bbox>/<var>_f<step>.grib2
    └── polars/<boat>/...           # produced by re-running the converter
```

## Sources & Variables

| Source | Resolution | Run cadence | Horizon | Variables exposed in UI |
|---|---|---|---|---|
| ECMWF Open Data (HRES) | 0.25° | 00/06/12/18 Z | 144 h | `wind10m_u`, `wind10m_v`, `gust10m`, `precip`, `cape` |
| NOAA GFS (atmospheric) | 0.25° | 00/06/12/18 Z | 384 h | `wind10m_u`, `wind10m_v`, `gust10m`, `precip`, `cape` |
| NOAA GFS-Wave | 0.25° | 00/06/12/18 Z | 384 h | `hs`, `mwd` (mean wave direction), `mwp` (mean wave period) |
| Copernicus CMEMS (currents) | 1/12° | daily analysis + forecast | model-dependent | `u_current`, `v_current` (surface; depth picker deferred) |

**RTOFS dropped 2026-04-27.** The original spec included NOAA RTOFS as a second currents source for users without a Copernicus account. Implementation discovered NOMADS does not expose RTOFS via the g2sub filter — RTOFS files are NetCDF-only, no server-side bbox, and each global file is 50–100 MB per timestep, making a 24h forecast a ~400–800 MB download before local slicing. CMEMS is strictly better for currents (higher resolution, server-side bbox, tiny downloads) so RTOFS was removed. Currents now require a free Copernicus Marine account.

The variables checklist in the UI is dynamic — it shows only the variables the selected source carries. No silent fallback between sources.

### Source-specific download mechanics

- **ECMWF Open Data:** uses `ecmwf-opendata` client. No server-side bbox subset — full grids are downloaded then sliced locally with `cfgrib`/`xarray` and the sliced file replaces the raw download. Step interval 3h up to 144h.
- **NOAA GFS / GFS-Wave:** uses NOMADS `g2sub` filter URLs which subset by variable, level, and bbox server-side. Step intervals: GFS atmospheric is 1h to 120h then 3h to 384h; 1h and 6h cadences are rejected past f120 because NOMADS doesn't publish them on those alignments.
- **Copernicus CMEMS:** uses the `copernicusmarine` client `subset` mode with bbox + time range. Requires `CMEMS_USERNAME`/`CMEMS_PASSWORD` from `keyring`.

## UI Layout

Single `QMainWindow`, horizontal `QSplitter`:

- **Left (~350 px, resizable): controls panel**
  1. Source dropdown
  2. Variables checklist (dynamic)
  3. Model run dropdown — auto-detects latest available; user can override
  4. Forecast horizon slider 0–384 h, clamped per source
  5. Step interval radio: 1h / 3h / 6h, clamped per source
  6. Bounding box: four numeric fields (N, S, E, W), live-bound to map rectangle
  7. Download folder picker (persisted in config)
  8. Download button (disabled until bbox + ≥1 variable + ≥1 step)
  9. Progress area: per-file progress bars, total ETA, cancel button, log tail

- **Right: map**
  - `QWebEngineView` loads `ui/map.html`
  - Leaflet 1.9 + `Leaflet.draw` with the rectangle tool always active
  - OSM tile layer
  - Drag corner → updates bbox; bbox numeric fields update map rectangle in turn
  - Display rectangle snapped to source's native grid resolution

### Python ↔ JS bridge

`QWebChannel` exposes a `Bridge(QObject)` to JS:
- JS → Python: `bridge.bbox_changed(n, s, e, w)`
- Python → JS: `view.page().runJavaScript('setBbox(n, s, e, w)')`

## Download Flow

1. User clicks **Download**.
2. Orchestrator (`downloader.py`) asks the selected `GribSource` for `list_files(bbox, run, steps, vars)` → list of `(url, target_path, headers, params)` tuples.
3. Tuples queued into an `asyncio.Semaphore`-guarded worker pool (4 concurrent by default, configurable).
4. Each worker uses `httpx.AsyncClient` with `Range` support, streams body to `<target>.partial`, atomically renames on completion.
5. SHA256 written as sibling `<target>.sha256`.
6. ECMWF post-slice step runs after a full file lands: open with `cfgrib`, select bbox, write back to the target path, delete original.
7. Per-run `manifest.json` written to the bbox folder root:
   ```json
   {
     "source": "noaa_gfs",
     "run": "2026-04-27T12:00Z",
     "bbox": {"n": -10.0, "s": -25.0, "e": 165.0, "w": 145.0},
     "variables": ["wind10m_u", "wind10m_v", "gust10m"],
     "steps_h": [0, 3, 6, 9, 12],
     "files": [
       {"variable": "wind10m_u", "step_h": 0, "path": "wind10m_u_f000.grib2", "sha256": "...", "status": "ok"},
       ...
     ],
     "generated_at": "2026-04-27T12:34:56Z"
   }
   ```

### Folder layout for one download

```
outputs/gribs/noaa_gfs/2026-04-27T12Z/N-10_S-25_E165_W145/
├── manifest.json
├── wind10m_u_f000.grib2
├── wind10m_u_f000.grib2.sha256
├── wind10m_v_f000.grib2
├── wind10m_v_f000.grib2.sha256
├── gust10m_f000.grib2
├── ...
```

Bbox folder name: `N{n}_S{s}_E{e}_W{w}` rounded to the source's grid spacing.

### Errors and retries

- HTTP 404 on a forecast step (not yet posted): retried at 60s / 120s / 240s back-off, then marked `pending` in the manifest.
- HTTP 5xx: same back-off, then `failed`.
- HTTP 401/403 (CMEMS): immediate failure, prompt for re-auth — no retry.
- Network error mid-stream: resume from byte offset using `Range`.
- **No silent fallback to a different run, source, or variable** — failures are surfaced explicitly. (Project rule: no default fallbacks.)

## Polar Conversion

Bundled into Phase 1 because Phase 3 will consume the canonical polar shape produced here, and because the user provided `outremer 55.w4d` as the seed.

`.w4d` files are ZIP archives containing one CSV per sail config. Each CSV is a `TWA × TWS` matrix in knots:
- Row 0: `TWA/TWS, ...TWS values...`
- Rows 1..N: `TWA, ...boat speed values...`

`polars_io/w4d.py`:
- Unzips the `.w4d` to a temp dir.
- For each member CSV, strips whitespace from every cell and writes a cleaned comma-separated CSV with header `twa,tws_<v1>,tws_<v2>,...`. Boat-speed values formatted to 2 decimal places.

`polars_io/combine.py`:
- Reads the three cleaned per-sail CSVs.
- Asserts identical TWA and TWS axes.
- Builds `combined.csv` = elementwise max across the three matrices.
- Builds `sail_winner.csv` of the same shape; each cell contains the sail label that achieved the max (`jib`, `spin`, or `aspin`).
- Writes both to the directory passed on the command line. Re-conversion at runtime targets `outputs/polars/<boat>/`; the committed reference copy lives under `data/polars/<boat>/`.

CLI surface (also a menu item later):
```
python -m weather4d.polars_io.w4d "path/to/Outremer 55.w4d" --boat outremer_55
```

## Configuration & Secrets

- `config.py` reads/writes a JSON file at `%APPDATA%/weather4d/config.json` (Windows) for non-secret defaults: download root, last-used source, last bbox, concurrency.
- Secrets (Copernicus username/password) stored via `keyring` only — never written to JSON.

## Tests

- `tests/test_polars_w4d.py` — uses the actual `outremer 55.w4d` from the repo. Asserts: 3 cleaned CSVs produced, axes match the documented ones, sample cell values match.
- `tests/test_polars_combine.py` — combined ≥ each input at every (twa, tws); `sail_winner` matches argmax.
- `tests/test_sources_*.py` (`@pytest.mark.network`) — for each source, build a tiny request (1 variable, 2 steps, ~5°×5° bbox), execute, open result with `cfgrib`, assert variable present.
- `tests/test_downloader.py` — uses a local `aiohttp` test server serving real GRIB bytes from a fixture; asserts manifest, sha256, partial-rename, range-resume.

No mocks for I/O are used — fixtures use real GRIB byte streams the project ships.

## Out of Scope (Phase 1)

- GRIB visualisation on the map
- GPX/route handling
- Time-series plots
- Polar consumption by a routing engine (only ingestion + canonicalisation)
- Apparent-wind / boat-speed math
- Currents at depth (surface only)
- ECMWF paid HRES 0.1° products
- Wind/wave ensemble products

## Open Questions (deferred, non-blocking for Phase 1)

- Phase 2 plotting library: `pyqtgraph` for interactive feel vs `matplotlib` embedded for richer styling.
- Phase 3: should the routing engine be in-process Python or shelled to an external isochrones tool (e.g. `qtVlm` headless)?
- Tile provider for offline use (MBTiles bundle?) — currently OSM only.
