# Changelog

## v0.3.0 — 2026-04-28 — Phase 2.2

### Added

- **Route densification** — any GPX leg longer than 30 nm is recursively
  bisected on load; densified midpoints are tagged ``Waypoint.synthetic=True``.
  ``Library.add_file`` now densifies routes on registration. The on-disk
  GPX is untouched.
- **Chart sizing presets** — three buttons (``Map ▣`` / ``50/50`` /
  ``Chart ▣``) plus ``Ctrl+1`` / ``Ctrl+2`` / ``Ctrl+3`` keyboard
  shortcuts that snap the chart-vs-map splitter. Last-used preset
  persists across sessions.
- **Convective overlay** — precip and CAPE now render on dedicated right
  y-axes (``mm/h``, ``J/kg``) so neither distorts the wind scale. A
  combined ⛈ Precip+CAPE button toggles both layers in one click.
- **Windy long-range plumbing (BETA — hidden)** — Camoufox-driven Windy
  Premium login, base64-obfuscated URL builder, JSON parser, NetCDF
  writer, per-route fetcher, chart-payload merger, and a long-range
  chooser dropdown. The full pipeline works end-to-end against the live
  Windy API but currently returns only ~5.5 days per fetch, which adds
  nothing past PredictWind's 10-day ECMWF horizon. Hidden behind
  ``WEATHER4D_WINDY_BETA=1`` env var until the response-elevation
  mechanism (currently only fires for browser-elevated tokens) is
  reverse-engineered. See ``docs/superpowers/specs/2026-04-28-...`` for
  the full saga.

### Changed

- ``Library.add_file`` now densifies routes at 30 nm on registration.
- ``WindySession.fetch_json`` switched from in-page ``fetch()`` to
  ``httpx`` with the discovered magic Accept header.

### Deps

- Added ``camoufox`` (anti-detect Firefox controller) and ``netcdf4``
  (NetCDF write).
