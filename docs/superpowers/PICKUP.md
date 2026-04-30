# Pick-back-up — weather4d, 2026-04-30

This is the "where we are" doc for the next session (Claude Code, possibly under a
different user account). Read this first.

---

## Where the project is right now

- **Branch:** `main` (pushed to `origin/main`)
- **Latest tag:** `v0.3.0` (Phase 2.2 release)
- **Latest commit on main:** `339cc4c` (wave pre/post valid-water + dist row reorder)
  plus the shortcut-installer script being committed alongside this update.

### Quick verification commands

```bash
cd C:/code/grib
git log --oneline -10
.venv/Scripts/python.exe -m pytest -q -m "not network and not credentials"   # expect 189 pass, 1 skip
.venv/Scripts/python.exe -m weather4d                                         # launches the Qt app
```

### Desktop / Start Menu shortcut

A `GRIB-Viewer` shortcut is installed on Desktop and Start Menu pointing at
`.venv\Scripts\pythonw.exe -m weather4d` with working dir `C:\code\grib`.
Regenerate via:

```
powershell -NoProfile -ExecutionPolicy Bypass -File C:\code\grib\scripts\install_shortcut.ps1
```

The full plan + spec for the work just finished lives at
`docs/superpowers/specs/2026-04-28-weather4d-phase2.2-design.md` and
`docs/superpowers/plans/2026-04-28-weather4d-phase2.2.md`.

---

## Sessions covered by this pickup doc

This is a single multi-day session that:

1. **Phase 2.2 (v0.3.0)** — landed densification + splitter presets +
   dual right y-axis for precip/CAPE + Windy long-range plumbing (currently
   capped at 5.5 days and hidden behind `WEATHER4D_WINDY_BETA=1`).
2. **GRIB-mixed-typeOfLevel fix** — wrapped cfgrib opens in
   `_open_grib_dataset` so files with both `heightAboveGround` (10m wind) and
   `surface` (MSLP/precip) and `unknown` (CAPE) load without crashing.
3. **Phase 2.3 polish (this run)** — CAPE line red+dotted; keybar dropped;
   instrument strip extended with conditional Precip + CAPE rows ABOVE a
   permanently-visible Distance row; new wave-chart panel below the wind
   chart with linked hover crosshair.

---

## Design choices that were locked in (don't second-guess)

- **Distance is permanent in the instrument-strip "extras" cell.** Precip and
  CAPE rows stack ABOVE Distance when their chart layers are toggled on. The
  cell label always reads "Distance". User said "I still want distance in
  there!" — don't drop it again.
- **Wave chart x-axis is locked to the wind chart's time domain.** Both share
  `tMin` / `tMax` and the wave chart's `xScaleW` mirrors the main `xScale`
  function (different left/right margins so columns line up; arrow density
  uses the same `indicatorPositions` stride).
- **Hover crosshair drops through both charts.** Driven from `setReadout(idx)`
  in `wind_chart.html` — extending it touches both.
- **Wave-direction arrows are TRUE convention (compass-relative, head points
  where waves go TO)** — matches the wind arrow convention. Boat icon faded
  underneath, rotated to COG.
- **CAPE colour is `#ef4444` (red), dotted line via `stroke-dasharray: '3 4'`.**
- **The TRUE/APPARENT key examples were removed** to free vertical space for
  the wave chart. Same with the `live-twa` / `live-awa` / `live-delta` JS
  hooks — those DOM nodes don't exist anymore. Don't re-add unless asked.

---

## Files touched in the latest run (this is what changed since `v0.3.0`)

| File | What changed |
|---|---|
| `src/weather4d/viewer/interpolation.py` | Added `_open_grib_dataset()` wrapper; routes all cfgrib opens through it. Fallback to per-typeOfLevel open + xr.merge when cfgrib raises `DatasetBuildError: multiple values for unique key 'typeOfLevel'`. |
| `src/weather4d/ui/viewer/viewer_tab.py` | Added `_SWH_KEYS`/`_MWD_KEYS`/`_MWP_KEYS` and `_build_wave_payload(waves, route, times)`. Wired the wave payload into `_refresh_from_selection` after the Windy-merge step. |
| `src/weather4d/ui/viewer/wind_chart.html` | (1) `--cape` colour → red, CAPE line dotted. (2) Keybar block + CSS removed. (3) Distance cell rebuilt as a stacked `cell-extras` block with conditional `row-precip` / `row-cape` rows above a permanent `row-dist`. (4) New `wave-host` div + CSS + `#waveChart` SVG below the wind chart. (5) `WAVE_DATA`, `xScaleW`, `waveYScale`, `waveCursor`, `waveDot`, `renderWaveChart()`. (6) `setReadout()` now also drives the wave cursor. |

---

## Known issues parked for later

### 1. Windy long-range still capped at ~5.5 days

The `forecast/ecmwf/point/...` endpoint returns 45 timesteps for tokens minted
by a fresh headless `WindySession` (~5.5d), but 84 timesteps (~14.9d) for tokens
"elevated" by some interaction sequence in Windy's web UI. We confirmed:
- The magic header `Accept: application/json binary/hcacac$indd299` is real.
- Same JWT payload (magic=426, premium tier, same userID) but server returns
  different responses for different tokens — implies per-token server state.
- Suspected elevation triggers (untested): device registration via
  `PUT /users/v3/devices/<uuid>`, or a click sequence the +days strip does in
  the live UI.
- A real 15-day response is captured at
  `tests/fixtures/windy/point_forecast_magic.json` (proof of life).

The dropdown is hidden behind `WEATHER4D_WINDY_BETA=1`. The full pipeline (URL
builder → JSON parser → NetCDF write → chart merge) works end-to-end against
the live API; only the elevation trigger is missing.

A scheduled remote agent will recheck the Windy frontend bundle on
**2026-05-13** (cron routine `trig_01HAQFWdKqiT7TKGCWDkz82k`) for any
header/path rotation.

### 2. PredictWind GPX fixture isn't under `tests/fixtures/predictwind/`

`tests/viewer/test_densify.py::test_real_predictwind_gpx_has_no_long_legs_after_densify`
skips because the GPX sample lives at `preditcWind/` (typo) at the project root,
not the canonical fixture path. The earlier T4 regression test in the same
file does fall back to the project-root path — it runs. Only the spec test
skips. Low priority.

### 3. Map raster overlays still disabled

Tracked since Phase 2.1 — eccodes process-state crash. Not in scope for the
current viewer work. The map shows OSM tiles + route polyline + boat marker
only.

### 4. The wave SVG's CSS is tucked in `wind_chart.html`

We have one HTML page driving two charts (wind + wave) for hover-link
simplicity. If the page grows past ~1200 lines it might be worth splitting
into per-chart files with a Python-side hover bus. Currently ~830 lines,
manageable.

---

## Active TODOs / work items the user has signalled but not asked for yet

- **Visualise wave model** — done as of this session. The user said "we will
  work out how to visualise shortly" and we did: line for swh, arrow row for
  mwd. If they ask for additional wave variables (period, swell vs sea wind,
  etc.), the payload already carries `mwp` (peak period); just unused in the
  current SVG.
- **Show Precip + CAPE numeric values in instrument panel when toggled** —
  done. Rows appear above Distance when the legend buttons are active.
- **CAPE dotted red line** — done.
- **Drop the legend examples below chart** — done.
- **Wave chart 33% size** — done (200 viewBox height vs 552 main = 36%).
  Acceptable; tighten if user complains.

---

## How to read the project structure (for orientation)

```
src/weather4d/
├── __main__.py              # python -m weather4d
├── app.py                   # QApplication entry
├── config.py                # JSON config + keyring
├── downloader.py            # async httpx downloader (Phase 1)
├── sources/
│   ├── base.py              # BBox, RunTime, FileSpec, Variable, GribSource ABC
│   ├── noaa_gfs.py          # NOAA GFS via NOMADS
│   ├── noaa_gfswave.py      # NOAA GFS-Wave
│   ├── ecmwf_opendata.py    # ECMWF Open Data
│   ├── copernicus_cmems.py  # CMEMS currents
│   ├── windy_point.py       # Windy point-forecast (URL builder + parser + writer + fetcher)
│   └── windy_session.py     # Camoufox-driven login + JWT + cookies
├── polars_io/               # .w4d → CSV polar canonicalisation
├── viewer/
│   ├── types.py             # GribFile, RouteFile, Waypoint (synthetic flag), ActiveSelection
│   ├── grib_meta.py         # Filename + cfgrib metadata extraction
│   ├── gpx_io.py            # PredictWind GPX parser + densify_route
│   ├── wind_math.py         # true_to_apparent + bsp_from_leg
│   ├── interpolation.py     # _open_grib_dataset + sample_grib + batch_sample_grib + interpolate_route + list_grib_times
│   ├── instruments.py       # compute_instruments
│   ├── library.py           # Library registry (densifies routes on add)
│   └── raster_render.py     # Currently disabled (eccodes crash)
└── ui/
    ├── main_window.py       # QTabWidget for Downloader + Viewer
    ├── source_panel.py
    ├── map_view.py
    ├── download_panel.py
    ├── credentials_dialog.py
    └── viewer/
        ├── viewer_tab.py        # Composes Viewer; _build_chart_payload, _build_wave_payload, _merge_chart_payloads, _fetch_windy
        ├── library_panel.py     # Left tray
        ├── chooser_row.py       # 4 dropdowns (Weather/Waves/Route/Long-range)
        ├── instrument_strip.py  # One-row monospace readouts (Python side)
        ├── splitter_presets.py  # Pure-logic presets controller
        ├── wind_chart.py        # WindChart Qt widget (loads HTML)
        ├── wind_chart.html      # The actual hand-rolled SVG chart (now hosts BOTH wind and wave SVGs)
        ├── viewer_map.py        # Leaflet map widget
        └── viewer_map.html
```

---

## Test counts

- **Offline:** 186 passing + 1 skipped (the PredictWind GPX fixture-path test).
- **Live network:** 1 (Windy login + 3-waypoint fetch). Run with
  `WINDY_USER=russ1111 WINDY_PASS=naish1111 .venv/Scripts/python.exe -m pytest tests/sources/test_windy_live.py -v -m network`
- **Credentials-only:** 1 (CMEMS keyring; needs `CMEMS_USERNAME`/`CMEMS_PASSWORD`).

---

## What I'd suggest doing first when you pick this back up

1. **Run the app once** to eyeball the new Wave panel + tweaked instrument
   strip with a wave GRIB selected. The user has wave GRIBs available
   (PredictWind sample dir `preditcWind/` at project root may have them; check).
2. **Listen for the user's reaction.** They may want tweaks: wave panel
   bigger/smaller, different arrow density, mwp shown numerically somewhere,
   per-tack colour on swh line, etc. Don't pre-emptively change anything —
   the current shape was approved.
3. **If the user says nothing about the wave panel and asks for unrelated
   work,** treat the wave panel as shipped and move on.

---

## What NOT to do

- Don't merge the wave SVG into a separate Qt widget — keep it in
  `wind_chart.html` for the linked-hover simplicity. The user explicitly asked
  for "linked x axis and cross hair goes across both charts."
- Don't add a `live-twa`/`live-awa`/`live-delta` block back. The TRUE/APPARENT
  examples are gone for good unless the user asks.
- Don't drop Distance from the instrument strip again. It has to be there.
- Don't enable `WEATHER4D_WINDY_BETA` by default until the elevation trigger
  is reverse-engineered.
- Don't auto-merge to main without user confirmation if the work is
  user-visible (UI changes, chart-layout shifts). The current workflow:
  feature-branch off main → PR or fast-forward when user says go.

---

Last updated: 2026-04-30 by the previous session.
