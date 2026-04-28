"""Windy point-forecast source — URL builder + JWT helpers + per-waypoint fetcher.

Reverse-engineered from a live www.windy.com network capture on 2026-04-28.
The node service obfuscates paths with base64url segment-by-segment; the
query string is bundled into the 4th path segment (also base64url-encoded).
See the design doc at
docs/superpowers/specs/2026-04-28-weather4d-phase2.2-design.md for context.

This module is pure-Python (no network) for the URL/parser layer; the network
+ Camoufox auth lives in ``windy_session.py``.
"""

from __future__ import annotations

import base64
import json as _json
import math as _math
import time as _time
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime as _datetime
from pathlib import Path
from typing import Any

import numpy as np
import xarray as xr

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
    run: _datetime,
    token2: str,
    extended: bool = True,
    step: int = 3,
) -> str:
    """Construct the full obfuscated point-forecast URL for one waypoint.

    Path layout (decoded): ``forecast/<model>/point/<model>/<version>/<lat>/<lon>``
    Query (encoded inside seg4): ``extended, refTime, source=detail, step,
    pr=0, sc=0, token2``.
    """
    # Three decimal places mirrors the live capture. Windy uses signed numerics.
    lat_s = f"{lat:.3f}"
    lon_s = f"{lon:.3f}"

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


@dataclass(frozen=True)
class PointForecast:
    """Parsed Windy node-API point-forecast for one waypoint.

    Attributes:
        times: UTC datetimes, one per timestep, monotonically increasing.
        variables: mapping of canonical short-name → list[float], aligned to ``times``.
            Names match GRIB conventions used elsewhere in weather4d:
            ``u10``, ``v10`` (m/s, derived from wind+windDir), ``msl`` (Pa),
            ``prate`` (kg/m²/s ≈ mm/s, derived from mm/3h).  Variables not
            present in the response are absent from this dict.
        run: Model run time (UTC).
        model: Header's ``model`` field, e.g. "ECMWF".
    """

    times: list[_datetime]
    variables: dict[str, list[float]]
    run: _datetime
    model: str


def parse_point_forecast(raw: bytes | str | dict) -> PointForecast:
    """Parse a Windy node-API point-forecast response.

    Accepts:
        - bytes / str: base64-encoded JSON (the raw HTTP response body).
        - dict: already-decoded dict (caller pre-handled the base64 step).

    Conversion rules:
        - wind speed `wind` (m/s) + `windDir` (deg, FROM convention) →
          u10 = -speed*sin(rad(dir)), v10 = -speed*cos(rad(dir))
        - pressure: pass through (Windy returns Pa; matches GRIB `msl`).
        - mm/3h precip: divide by (3*3600) → instantaneous-equivalent rate
          in kg/m²/s, matching GRIB `prate`.
    """
    obj: dict[str, Any]
    if isinstance(raw, dict):
        obj = raw
    else:
        if isinstance(raw, str):
            raw = raw.encode("utf-8")
        raw_bytes = raw.strip()
        # Heuristic: if it parses as JSON directly, use that.  Otherwise
        # assume base64 wrapper.
        try:
            obj = _json.loads(raw_bytes)
        except Exception:
            pad = b"=" * (-len(raw_bytes) % 4)
            obj = _json.loads(base64.b64decode(raw_bytes + pad))

    if "data" not in obj or "header" not in obj:
        raise ValueError("Windy response missing 'data' or 'header'")
    data = obj["data"]
    header = obj["header"]

    if "ts" not in data:
        raise KeyError("Windy data missing 'ts' array")
    ts_ms: list[int] = list(data["ts"])
    times = [_datetime.fromtimestamp(ms / 1000, tz=UTC) for ms in ts_ms]
    n = len(times)

    variables: dict[str, list[float]] = {}

    # u10 / v10 from wind + windDir
    wind = data.get("wind")
    wdir = data.get("windDir")
    if isinstance(wind, list) and isinstance(wdir, list) and len(wind) == n and len(wdir) == n:
        u: list[float] = []
        v: list[float] = []
        for s, d in zip(wind, wdir, strict=True):
            if s is None or d is None:
                u.append(float("nan"))
                v.append(float("nan"))
                continue
            rad = _math.radians(float(d))
            u.append(-float(s) * _math.sin(rad))
            v.append(-float(s) * _math.cos(rad))
        variables["u10"] = u
        variables["v10"] = v

    # Pressure (Pa) → msl
    pres = data.get("pressure")
    if isinstance(pres, list) and len(pres) == n:
        variables["msl"] = [float(p) if p is not None else float("nan") for p in pres]

    # mm/3h → prate (kg/m²/s)
    mm = data.get("mm")
    if isinstance(mm, list) and len(mm) == n:
        variables["prate"] = [float(m) / (3.0 * 3600.0) if m is not None else float("nan") for m in mm]

    # Optional gust passthrough (not currently consumed by the chart but cheap to retain)
    gust = data.get("gust")
    if isinstance(gust, list) and len(gust) == n:
        variables["i10fg"] = [float(g) if g is not None else float("nan") for g in gust]

    # Run time from header
    run_iso = header.get("refTime")
    if not run_iso:
        raise ValueError("Windy header missing 'refTime'")
    run = _datetime.strptime(run_iso, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
    model = str(header.get("model", "unknown"))

    return PointForecast(times=times, variables=variables, run=run, model=model)


def write_route_forecast_nc(
    out_path: Path,
    *,
    waypoint_forecasts: Iterable[tuple[float, float, PointForecast]],
    run: _datetime,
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

    # Use the first PF's time axis as canonical; assume all are aligned.
    base = items[0][2]
    times_np = np.array(
        [t.replace(tzinfo=None) for t in base.times], dtype="datetime64[ns]"
    )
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
            "created": _datetime.now(tz=UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        },
    )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    ds.to_netcdf(out_path)


def fetch_route_forecast(
    *,
    session,  # WindySession (lazy reference to avoid circular import)
    waypoints: list[tuple[float, float]],
    run: _datetime,
    model_segment: str = "ecmwf",
    version: str = "v2.9",
    sleep_ms: int = 250,
    max_waypoints: int = 200,
) -> list[tuple[float, float, PointForecast]]:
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
