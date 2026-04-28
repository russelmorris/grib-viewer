# weather4d

Desktop app for sailors: download free weather GRIBs by drawing a bbox on a map, then open them alongside a route GPX in an integrated chart + map + instrument view modeled on Weather4D Pro.

Two tabs in one Qt window:

- **Downloader** (Phase 1, `v0.1.0`) — pick source, draw bbox, choose variables/run/horizon, async-download to disk with sha256 sidecars and a `manifest.json`.
- **Viewer** (Phase 2 + 2.1, `v0.2.0`) — load GRIBs + GPX from disk, render an integrated wind/gust/SOG chart with True/Apparent toggle, color-banded direction arrows, draggable hover crosshair, plus a Leaflet map showing the route, boat marker, and (when re-enabled) wind barbs / pressure isobars / precipitation overlay.

Tested end-to-end against PredictWind Offshore sample data (6 model GRIBs over a 14-day Pacific passage GPX, 59 waypoints, 1276 nm).

## Quick start

```bash
uv sync --all-extras
uv run python -m weather4d
```

### Downloader workflow

1. Pick a source (NOAA GFS / GFS-Wave, ECMWF Open Data, Copernicus CMEMS)
2. Draw a bbox on the map
3. Tick variables (wind/gusts/precip/CAPE/waves/currents)
4. Pick run + forecast horizon + step interval
5. Pick output folder, click Download
6. Files land at `<dir>/<source>/<run>/<bbox>/<var>_f<step>.grib2` with manifest.json

CMEMS requires a free Copernicus Marine account: register at https://data.marine.copernicus.eu/register and enter credentials via `Settings → CMEMS Credentials…` (stored in Windows Credential Manager via `keyring`).

### Viewer workflow

1. Switch to the **Viewer** tab
2. **Add folder** in the Library tray (left) — point at any folder containing `.grb` / `.grib2` / `.nc` / `.gpx` files
3. Choosers populate: pick a Weather GRIB, optional Waves/Currents GRIB, and a Route
4. Wait ~3-5s while the chart payload builds (one GRIB open, batch-sampled at every timestep)
5. Hover across the chart — the instrument strip + map boat marker track the cursor at native browser frame rate

## Tests

```bash
# Offline tests only (default for CI)
WEATHER4D_NO_NET=1 uv run pytest -q

# All tests including live network hits
uv run pytest -q

# CMEMS-credentials test (requires CMEMS_USERNAME/PASSWORD env vars)
CMEMS_USERNAME=xxx CMEMS_PASSWORD=yyy uv run pytest -m credentials
```

Test count at `v0.2.0`-plus-Phase-2.1: **152 offline + 4 live network + 1 credentials**. No mocks — all source tests hit real GRIB bytes (live for downloader integration, on-disk samples for viewer).

## Architecture

```
src/weather4d/
├── __main__.py          # python -m weather4d
├── app.py               # QApplication entry
├── config.py            # JSON config + keyring credentials
├── downloader.py        # async httpx + range-resume + sha256 + manifest
├── sources/
│   ├── base.py          # GribSource ABC + BBox / RunTime / FileSpec / Variable
│   ├── _nomads.py       # shared 48h walk-back run-resolver for NOMADS sources
│   ├── noaa_gfs.py      # NOAA GFS atmospheric via NOMADS g2sub
│   ├── noaa_gfswave.py  # NOAA GFS-Wave
│   ├── ecmwf_opendata.py # ECMWF Open Data + cfgrib post-slice to NetCDF
│   └── copernicus_cmems.py # CMEMS surface currents (single subset request)
├── polars_io/           # .w4d → cleaned CSVs + max-of-sails combiner
├── viewer/              # Phase 2 logic
│   ├── types.py         # GribFile, RouteFile, Waypoint, ActiveSelection, …
│   ├── grib_meta.py     # filename + cfgrib metadata extraction
│   ├── gpx_io.py        # PredictWind GPX parser
│   ├── wind_math.py     # true_to_apparent + bsp_from_leg
│   ├── interpolation.py # sample_grib + batch_sample_grib + interpolate_route
│   ├── instruments.py   # compute_instruments
│   ├── library.py       # Library registry with on_change callbacks
│   └── raster_render.py # matplotlib renderers for map overlays (currently disabled)
├── ui/
│   ├── main_window.py   # QTabWidget wrapping Downloader + Viewer
│   ├── source_panel.py  # Phase 1 source picker
│   ├── map_view.py      # Phase 1 Leaflet bbox-draw
│   ├── download_panel.py
│   ├── credentials_dialog.py
│   └── viewer/
│       ├── viewer_tab.py        # composes the Viewer
│       ├── library_panel.py     # left tray
│       ├── chooser_row.py       # 3 dropdowns
│       ├── instrument_strip.py  # one-row monospace readouts
│       ├── wind_chart.py        # WindChart (HTML/SVG via QWebEngineView + QWebChannel)
│       ├── wind_chart.html      # the actual chart
│       └── viewer_map.py        # Leaflet imageOverlay map
```

## Specs and plans

- `docs/superpowers/specs/2026-04-27-weather4d-grib-design.md` — Phase 1 (downloader)
- `docs/superpowers/specs/2026-04-27-weather4d-viewer-phase2-design.md` — Phase 2 (viewer)
- `docs/superpowers/plans/2026-04-27-weather4d-grib-phase1.md` — Phase 1 implementation plan
- `docs/superpowers/plans/2026-04-27-weather4d-viewer-phase2.md` — Phase 2 plan + Phase 2.1 follow-up tracking
- `docs/superpowers/backlog/2026-04-27-windy-ecmwf-ens-scraping.md` — Windy/Camoufox idea (deferred)

## Phase 2.1 known issue

The map raster overlays (wind barbs / pressure isobars / precipitation heatmap) are **disabled** in the current build. eccodes (cfgrib's C backend) has process-global state that crashes the app when matplotlib's PNG renderer touches it after multiple opens within a single session.

Workarounds being considered:
- **Subprocess worker** for raster rendering (eccodes state per-process; can't pollute the parent)
- Tile caching / pre-rendering at download time
- Pure-Python pcolormesh without cfgrib re-read (use the dataset already opened by `batch_sample_grib`)

The chart, route polyline, and boat marker all work fine without the rasters; the map is currently OSM tiles + route line + boat icon only.

## Phase 2.2 highlights — `v0.3.0`

Three user-visible changes:

1. **Route densification.** Any PredictWind GPX leg longer than 30 nm is
   recursively bisected on load. Synthetic midpoints get
   ``Waypoint.synthetic=True`` for introspection; the on-disk GPX is
   untouched. Densified routes feed every downstream consumer (chart,
   map polyline, instrument strip).
2. **Chart sizing presets.** Three buttons above the chart — ``Map ▣``,
   ``50/50``, ``Chart ▣`` — snap the chart-vs-map splitter. ``Ctrl+1``
   / ``Ctrl+2`` / ``Ctrl+3`` are equivalent. Last-used preset persists
   across sessions in ``config.json``.
3. **Dual right y-axis on the wind chart.** Precip is now on its own
   ``mm/h`` axis on the right edge; CAPE is on its own ``J/kg`` axis
   slightly further out. The ⛈ ``Precip + CAPE`` button toggles both at
   once. Neither layer distorts the wind/SOG scale anymore.

### Windy long-range — BETA, hidden by default

Phase 2.2 includes a fully-wired pipeline for fetching Windy ECMWF
point-forecasts (Camoufox-driven login → base64-obfuscated URL builder →
JSON parser → per-route NetCDF cache → chart-payload merger). It works
end-to-end against the live Windy API and is gated on a Windy Premium
subscription.

The catch: the per-point endpoint currently truncates responses to ~5.5
days for tokens minted by a headless session, regardless of the magic
``Accept`` header that unlocks the full 15 days for browser-elevated
tokens. Until the elevation trigger is reverse-engineered, this feature
adds no horizon past PredictWind's 10-day ECMWF coverage.

The dropdown is therefore hidden unless you set
``WEATHER4D_WINDY_BETA=1`` in your environment. Set ``WINDY_USER`` and
``WINDY_PASS`` to enable the live fetch flow.

## ECMWF Open Data outputs

The ECMWF Open Data free endpoint does not support server-side bbox. The downloader fetches the full global GRIB, slices it locally with `cfgrib`+`xarray`, and writes the sliced result as **NetCDF** (`.nc`) — the GRIB writer is not available in the Python ecosystem. NOAA outputs remain as `.grib2` per their respective servers.

## Polar engine

CSV polar canonicalisation lives in `src/weather4d/polars_io/`. Convert a Weather4D `.w4d` zip into per-sail CSVs + a max-of-sails combined polar + a sail-winner sister CSV via:

```bash
uv run python -m weather4d.polars_io.w4d "seeds/outremer 55.w4d" data/polars/outremer_55
```

The Outremer 55 reference output is committed at `data/polars/outremer_55/`.
