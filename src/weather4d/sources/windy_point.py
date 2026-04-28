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
from dataclasses import dataclass
from datetime import UTC, datetime as _datetime
from typing import Any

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
