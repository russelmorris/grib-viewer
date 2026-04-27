# Backlog: Augmenting PredictWind routes with Windy's 14-day ECMWF ENS

**Captured:** 2026-04-27
**Status:** Idea — not committed to any phase
**Owner:** ryan@altarecapital.com.au

## The user's idea

> "Is there a way of scraping euro data from windy using my camoufox account so that we can augment a euro route from predict wind with longer term windy data?"

The motivation: PredictWind ships **10 days** of ECMWF (HRES operational limit) and **14 days** of GFS (truncated from GFS-16d). Windy.com displays the **ECMWF ENS** (ensemble mean) out to ~14 days. So the actual win for the user is **+4 days of ECMWF** (10d → 14d via ENS) — GFS horizon is matched. A Windy Premium subscription gives access to ECMWF deterministic + ENS in their map UI; the data itself is licensed from ECMWF and Windy's TOS forbids redistribution.

## Technical reality (what we can vs can't get)

### What Windy serves to the browser

| Data path | Format | Useful for our viewer? |
|---|---|---|
| Map tile PNGs (per timestep, per variable) | Pre-rasterised tiles | ❌ Can't recover GRIB precision from a colour ramp |
| Point-forecast JSON API (`api.windy.com`) | Hourly/3h forecast values at one lat/lon | ✅ Yes — at the cost of one API call per route waypoint per timestep |
| GRIB downloads | Not exposed | — |
| MapForecast API (official) | JSON, paid commercial subscription | ✅ Yes but costs €€€ |

**Conclusion:** with a Windy Premium account, the viable path is to hit the **point-forecast endpoint** at each route waypoint at the timestep we want. We get per-point 14-day ECMWF ENS values without ever touching a GRIB.

### Why Camoufox?

Windy uses Cloudflare bot protection. A vanilla `httpx.get()` from Python will likely get challenged. Camoufox (an anti-detect Firefox fork) spoofs canvas, WebGL, fonts, and TLS fingerprints to look like a real browser session. You'd:

1. Log into Windy via Camoufox interactively (one-time, captures session cookies)
2. Export the cookies / use `CamoufoxRemote` from the camoufox Python lib
3. Hit `api.windy.com/api/point-forecast/v3` with the cookies

This is feasible but requires careful TOS reading — Windy's terms typically allow personal use but forbid systematic data extraction. Doing this for personal route planning is in the grey zone; redistributing the data would not be.

## Proposed implementation shape (if pursued)

A new GRIB-source-like provider that doesn't return a GRIB:

```
src/weather4d/sources/windy_point.py    # NEW
- WindyPointSource(GribSource):
    - latest_run() — returns the model run Windy is currently serving
    - list_files(bbox, run, steps_h, variables, out_dir) — returns
      FileSpecs whose `cmems_request`-equivalent is a "windy_request"
      dict telling the downloader to call the Windy point-forecast API
      per route waypoint and write the result as a NetCDF point series
- The downloader (Phase 1's DownloadOrchestrator) needs a new branch
  that handles `windy_request` analogous to how it handles `cmems_request`
  for Copernicus
```

For the **viewer specifically**, a more pragmatic alternative: load a route file, for each waypoint hit the Windy point API at the waypoint's timestamp, build a time-series in memory without ever materialising a GRIB. Then it's just another data source for the time-series dash + instrument strip — no map raster (since we have no field data).

## Effort estimate

- **Reverse-engineering Windy's API + Camoufox session handling**: 1–2 days research
- **`WindyPointSource` + downloader integration**: 2–3 days
- **Time-series-only viewer mode (no map raster)**: 1 day
- **Total**: roughly a week of focused work

## Recommendation

**Defer until after Phase 2 viewer ships and you have a usability baseline.** Three considerations:

1. **The actual win is the +4 days of ECMWF coverage** (PredictWind ECMWF stops at day 10; Windy ENS goes to day 14). GFS coverage is matched at 14 days either way.
2. If you want **longer-than-14-days for GFS**, GEFS (free, NOMADS) goes to 16d at 0.5° — that's a much lower-effort extension and Phase 1's downloader could pull it with a small new source class.
3. Windy's point-forecast values are spatially sparse compared to a GRIB — the route gets covered but the map stays blank, which limits the visualization story (you'd extend the time-series dash to day 14, but the map view caps at PredictWind's 10-day ECMWF or GFS-14).

If after using Phase 2 you specifically want **ECMWF ENS at every route point out to 14 days**, this is the cleanest way to get it without €€€ for an ECMWF MARS subscription. Worth revisiting then.

## TOS / risk note

Personal use of Windy data via your own browser session is between you and Windy. Building a tool that automates this is closer to "use of Windy data outside the Windy interface", which their TOS may not permit. Worth reading their current terms before building anything that ships externally.
