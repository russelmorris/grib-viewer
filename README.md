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

## ECMWF Open Data outputs

The ECMWF Open Data free endpoint does not support server-side bbox. The downloader fetches the full global GRIB, slices it locally with `cfgrib`+`xarray`, and writes the sliced result as **NetCDF** (`.nc`) — the GRIB writer is not available in the Python ecosystem. NOAA outputs remain as `.grib2` per their respective servers.
