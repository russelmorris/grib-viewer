# weather4d Phase 2.2 — Long-range Windy ECMWF + chart UX polish

**Captured:** 2026-04-28
**Owner:** ryan@altarecapital.com.au
**Builds on:** Phase 2 (`v0.2.0`) + Phase 2.1 (chart shipped, map raster overlays disabled)

## Goals

Extend the existing wind chart past PredictWind's 10-day ECMWF horizon by pulling Windy's ECMWF ENS point-forecast for every densified route waypoint, and tighten the chart UI so a 14-day passage with overlaid precip + CAPE is readable at a glance.

Four user-visible deliverables:

1. **Long-range ECMWF ENS** — Windy point-forecast queried via Camoufox-authenticated session at every densified route waypoint, persisted as a per-route NetCDF, fed into the chart payload alongside the PredictWind GRIB.
2. **Route densification** — any GPX leg longer than 30 nm is recursively bisected on load, mutating the in-memory `RouteFile.waypoints` once, so the chart, map polyline, instrument strip, and Windy fetch all see the same dense list.
3. **Chart sizing presets** — three preset buttons (`Map ▣` / `50/50` / `Chart ▣`) plus keyboard shortcuts that snap the chart-vs-map splitter, with drag still available between snaps. Last-used preset persisted.
4. **Convective-weather overlap** — dual right y-axes on the chart (left axis stays kt for wind/SOG; new right-axis-1 mm/h for precip; new right-axis-2 J/kg for CAPE), and a single titlebar toggle that flips both layers at once.

## Non-goals

- Re-enabling the map raster overlays (still blocked by the `eccodes` process-state crash; tracked separately).
- In-chart x-axis time-range zoom (deferred).
- Windy map tiles or any rasterised Windy data (TOS-grey + low fidelity from a colour ramp).
- Adding a GEFS-16d source (separate easy follow-up; not in this phase).

## Architecture

### §1 — `WindySource` (new module)

**File:** `src/weather4d/sources/windy_point.py`

A new source-like provider that does **not** return a `.grib2`. Instead it returns a NetCDF (`.nc`) at a per-route path, holding ECMWF ENS values at every densified waypoint at 3h cadence to ~day 14.

**Auth model**

- One-time interactive Camoufox login flow opens `https://www.windy.com/`, the user logs in, cookies persist to `<platformdirs.user_config_dir("weather4d")>/windy_cookies.json` (matches existing `config.py` convention).
- Subsequent fetches reload cookies into a headless Camoufox context.
- If cookies are >24h old or a fetch returns 401/403/Cloudflare-challenge, re-prompt for interactive login (modal dialog launches Camoufox visibly).
- No detection-evasion beyond what a normal browser ships with — Camoufox's role is purely to keep Cloudflare's bot challenge from triggering when a clean Python `httpx` session would be flagged.

**Fetch shape** — verified 2026-04-28 by sniffing live network traffic from a logged-in Camoufox session against `www.windy.com`.

The www.windy.com app uses an internal Node service at `node.windy.com`. Backend
calls are gated by a short-lived JWT (`token2`) whose payload is:

```json
{"magic":430,"subscriptionTiers":["premium"],"userID":<id>,"iat":<unix>,"exp":<unix+48h>}
```

The URL path is **base64-encoded segment-by-segment** as a light anti-scraping
measure. Decoded, the point-forecast URL pattern is:

```
GET https://node.windy.com/forecast/ecmwf/point/ecmwf/v2.9/<lat>/<lon>
  ?extended=true&refTime=<run-iso>&source=detail&step=3&pr=0&sc=0&token2=<JWT>
```

For ECMWF ENS specifically the model path segment is `ecmwfEns` (still under
discovery — confirmed at fetch time by checking the response's `model` field).

`api.windy.com/api/point-forecast/v3` is the **paid commercial MapForecast API**
(separate product, requires its own paid key). We do **not** use it.

**Per-fetch flow:**

1. `page.goto("https://www.windy.com/")` (loads cookies → triggers token issuance).
2. Sniff the first outgoing request to extract the live `token2` JWT.
3. For each densified waypoint, call `page.evaluate(fetch(...))` against the
   constructed URL so the call originates from the windy.com origin and the
   browser attaches cookies + Origin header automatically.
4. JWT expires at 48h — re-extract once per fetch session, not per waypoint.

Each call returns a JSON time-series at 3h cadence to ~day 14. Sleep 250 ms
between calls (50-waypoint route → ~13 s). Single retry on 5xx with 2 s backoff.

**Hard cap**

If the densified route produces >200 waypoints, refuse to fetch and surface an error toast — protects against accidental N=2000-call sprees on a thousand-mile route with bad densification config.

**Output**

NetCDF at `<routes-dir>/_windy_cache/<route_name>_<run>_ecmwf-ens.nc` with:

- dims: `(time, waypoint)`
- vars: `u10`, `v10`, `msl`, `prate`, plus any others returned by Windy
- coords: `time`, `waypoint_lat`, `waypoint_lon`

The viewer's `Library` registry treats these `.nc` files as another `GribFile` (the existing chooser already accepts NetCDF — Phase 1's ECMWF Open Data slicer already produces them).

**Time alignment**

The fetched NetCDF's metadata is pinned to the actual run reported in the API response, not "now," so the chart's playhead and the existing PredictWind ECMWF GRIB share the same time origin. When both files are selectable, the chart shows them as separate series with a pickable model label.

**TOS posture**

Personal use only, never redistributed, cookies kept local. The README carries a one-line note that this requires a Windy Premium account and is for the user's own forecasts.

### §2 — Route densification

**File:** extend `src/weather4d/viewer/gpx_io.py` (not a new module).

**Function:** `densify_route(route: RouteFile, max_leg_nm: float = 30.0) -> RouteFile`

After `parse_predictwind_gpx` finishes, recursively bisect any leg longer than `max_leg_nm`:

- Midpoint computed by linear interpolation in lat/lon and time (matches the existing `interpolate_route` semantics).
- COG carried from the parent leg unchanged (COG is a leg-level quantity in the existing data model).
- TWD linear-interpolated from the leg's endpoints.
- BSP recomputed for each new sub-leg via the existing `bsp_from_leg`.
- Continue until every leg ≤ `max_leg_nm`.

**Where it runs**

`LibraryPanel` calls `densify_route()` once when a GPX gets registered. The on-disk GPX is untouched; the in-memory `RouteFile` carries dense waypoints from that point on. Map polyline, chart sampling, instrument strip, and the Windy fetch all see the dense list.

**Identity tag**

`Waypoint` gains a new field `synthetic: bool = False`. Default `False` for GPX-loaded points, `True` for densified inserts. Informational — useful for "show only original PredictWind waypoints" filters down the road; doesn't change any current behaviour.

### §3 — Chart sizing presets

**File:** `src/weather4d/ui/viewer/viewer_tab.py`

A thin button row above the chart titlebar:

- `[Map ▣]`  → `chart_map_splitter.setSizes([200, 1040])` (chart ~16%, map ~84%)
- `[50/50]`  → `chart_map_splitter.setSizes([620, 620])`
- `[Chart ▣]` → `chart_map_splitter.setSizes([1240, 0])` (map collapsed)

Keyboard shortcuts `Ctrl+1` / `Ctrl+2` / `Ctrl+3` bind to the same actions. Drag continues to work freely. Last-used preset persisted in `config.json` so it sticks across sessions.

### §4 — Dual right y-axis + Precip+CAPE toggle

**Files:** `src/weather4d/ui/viewer/wind_chart.html` and the JS bundle inside it.

Today the SVG chart has one left y-axis (wind/SOG, units kt). Add two right y-axes:

- **Right-axis-1**, label `mm/h`, blue (`--precip`), tick range 0–20 (auto-extends if max precip in the payload exceeds 20).
- **Right-axis-2**, label `J/kg`, orange (`--cape`), tick range 0–3000 (auto-extends similarly).

Re-route the existing precip-bars series to right-axis-1 and the existing CAPE-line series to right-axis-2. Bars get 35% alpha so the line reads through them.

Replace the two separate `[Precip] [CAPE]` toggles in the keybar with one `[ ⛈ Precip+CAPE ]` toggle that flips both layers at once. Keep the individual `p` and `c` keys working for power users.

## Data flow (selection → chart)

1. User picks a route in the chooser. `LibraryPanel` registers the densified `RouteFile`.
2. User picks Weather GRIB. Existing `_build_chart_payload` runs against the PredictWind GRIB, paints chart up to its horizon (10 d ECMWF or 14 d GFS).
3. New chooser dropdown — `[ Long-range ECMWF ENS via Windy ▾ ]` — with options `(none) | Fetch now | Use cached <run>`.
4. On `Fetch now`, the Windy fetch runs in a `QThread` (Camoufox is async-friendly, unlike eccodes). Progress shown in a status bar. Result cached as `.nc`. Chart payload re-builds with the second source appended past the PredictWind horizon, on the same time axis.
5. On `Use cached <run>`, payload re-builds without a network hit.

## Error handling

- **Windy 401/403** → modal "Windy session expired, log in again" → re-launches Camoufox interactive.
- **Cloudflare challenge page detected** → same path.
- **Network failure mid-fetch** → keep partial cache, retry only missing waypoints next click.
- **Densify > 200 wp cap** → error toast in chooser row; no fetch attempted.
- **Densify produces 0 new points** (route already dense enough) → no-op, log only.

## Testing

- `tests/viewer/test_densify.py` — pure-function tests on real PredictWind GPX from `tests/fixtures/predictwind/`. Assert max leg nm ≤30 after densify, original endpoints preserved at original times, total distance within 0.1% of un-densified linear sum.
- `tests/sources/test_windy_point.py` — unit tests against a recorded JSON response (one `.json` fixture in `tests/fixtures/windy/`); marker `@live_network` for an actual end-to-end fetch hidden behind `WEATHER4D_NO_NET`.
- `tests/viewer/test_chart_payload_dual_source.py` — assert two-source chart payload merges PredictWind + Windy on a shared time axis with no duplication at the seam where horizons overlap.
- `tests/ui/test_splitter_presets.py` — Qt test that clicks each preset and asserts `splitter.sizes()` matches the expected ratio; persists across reload.

No mocks for the Windy fetch — the offline test uses a real recorded response, the live-network test hits the actual API.

## Feasibility validation (2026-04-28)

Validated end-to-end ahead of implementation:

- **Camoufox cleared Cloudflare** on `windy.com` and `account.windy.com` — no challenge interstitial.
- **Login round-trip works** with the user's credentials (username `russ1111`
  goes in the email field; the in-app dialog on `www.windy.com` is the cleaner
  flow than the standalone `account.windy.com/login` page because it leaves the
  session on the right origin for subsequent API calls).
- **Subscription confirmed** — Windy Premium, prepaid until 2/27/2027. ECMWF ENS access greenlit.
- **JWT mechanism captured** — `token2` JWT with `subscriptionTiers: ["premium"]` claim is required on every API call; lasts 48h.
- **URL obfuscation captured** — base64-encoded path segments. Implementation
  will reverse this once and provide a tiny helper that constructs the encoded URL.

Smoke + probe scripts that produced these findings live at `tests/scratch/`
(gitignored output dir; the scripts themselves are credential-free and read
`WINDY_USER` / `WINDY_PASS` from env vars).

## Open questions

None at design time.

## Files touched (summary)

- **NEW** — `src/weather4d/sources/windy_point.py`
- **NEW** — `tests/viewer/test_densify.py`
- **NEW** — `tests/sources/test_windy_point.py`
- **NEW** — `tests/viewer/test_chart_payload_dual_source.py`
- **NEW** — `tests/ui/test_splitter_presets.py`
- **NEW** — `tests/fixtures/windy/point_forecast_sample.json`
- **EDIT** — `src/weather4d/viewer/gpx_io.py` (densify_route)
- **EDIT** — `src/weather4d/viewer/types.py` (Waypoint.synthetic)
- **EDIT** — `src/weather4d/viewer/library.py` (densify on registration)
- **EDIT** — `src/weather4d/ui/viewer/viewer_tab.py` (preset buttons + new chooser dropdown)
- **EDIT** — `src/weather4d/ui/viewer/chooser_row.py` (Long-range ECMWF dropdown)
- **EDIT** — `src/weather4d/ui/viewer/wind_chart.html` (dual right y-axis + Precip+CAPE toggle)
- **EDIT** — `src/weather4d/config.py` (last-used splitter preset)
- **EDIT** — `pyproject.toml` (camoufox dep)
- **EDIT** — `README.md` (Windy section + Premium-account note)

## Risks

- **Windy API shape may differ from the public docs** — first task in the implementation plan is to record one real point-forecast response into `tests/fixtures/windy/` and shape the parser to that, not to a guessed schema.
- **Cloudflare aggressiveness varies by IP/region** — if vanilla Camoufox cookies don't work, may need to keep the browser context alive across the whole fetch session rather than persisting+reloading cookies. Plan can absorb this with a small refactor.
- **eccodes vs the new chart payload merger** — merging PredictWind GRIB samples with Windy NetCDF samples in `_build_chart_payload` re-opens both files in the same process; the existing eccodes process-state issue could re-surface. Mitigation: open the NetCDF first (cfgrib path is identical for both since cfgrib delegates to xarray for `.nc`), close before opening the GRIB.
