"""Parse GPX routes (PredictWind convention) into RouteFile records."""

from __future__ import annotations

import re
from datetime import UTC, datetime
from math import asin, cos, radians, sin, sqrt
from pathlib import Path

import gpxpy

from .types import RouteFile, Waypoint

# Name pattern: 20260502-0151-TWS11.6-TWD171-TWA34S-Pres1017
# TWA can be negative: TWA-6P, TWA-138P etc.
_NAME_RE = re.compile(
    r"^(?P<date>\d{8})-(?P<time>\d{4})-TWS(?P<tws>[\d.]+)-TWD(?P<twd>\d+)-"
    r"TWA(?P<twa>-?\d+[PSC]?)-Pres(?P<pres>\d+)"
)

# Earth radius in nautical miles for great-circle distance.
_R_NM = 3440.065


class GpxParseError(ValueError):
    """Raised when a GPX file cannot be parsed into a route."""


def parse_route(path: Path) -> RouteFile:
    """Parse a GPX file into a RouteFile. Expects PredictWind's structure:
    one <rte> element with <rtept>s whose <name> encodes time + wind data."""
    with path.open(encoding="utf-8") as f:
        gpx = gpxpy.parse(f)
    if not gpx.routes:
        raise GpxParseError(f"No <rte> in {path.name}")
    rte = gpx.routes[0]
    if not rte.points:
        raise GpxParseError(f"Route in {path.name} has no points")

    waypoints = tuple(_parse_point(p, path.name) for p in rte.points)
    source_model = (rte.source or rte.name or "unknown").strip()
    label = _build_label(path, source_model, waypoints[0].time)
    total_nm = _total_great_circle_nm(waypoints)
    return RouteFile(
        path=path,
        label=label,
        source_model=source_model,
        departure=waypoints[0].time,
        eta=waypoints[-1].time,
        total_nm=total_nm,
        waypoints=waypoints,
    )


def _parse_point(p, source_filename: str) -> Waypoint:
    name = p.name or ""
    m = _NAME_RE.match(name)
    if not m:
        raise GpxParseError(
            f"Waypoint name does not match PredictWind format in {source_filename}: {name!r}"
        )
    t = datetime.strptime(m.group("date") + m.group("time"), "%Y%m%d%H%M").replace(tzinfo=UTC)
    cog = _extract_extension_float(p, "brg", default=0.0)
    twd_ext = _extract_extension_float(p, "twd", default=float(m.group("twd")))
    return Waypoint(
        lat=p.latitude,
        lon=p.longitude,
        time=t,
        cog_deg=cog,
        twd_deg=twd_ext,
        tws_kt_baked=float(m.group("tws")),
        twa_baked=m.group("twa"),
        pres_hpa_baked=float(m.group("pres")),
    )


def _extract_extension_float(point, tag: str, *, default: float) -> float:
    """gpxpy stores extensions as a list of lxml Elements. Find one whose
    local-name matches `tag` (e.g. brg, twd) and return its float text."""
    for ext in (point.extensions or []):
        # lxml Element — tag is "{namespace}local". Match on local-name.
        local = ext.tag.rsplit("}", 1)[-1] if "}" in ext.tag else ext.tag
        if local == tag and ext.text:
            try:
                return float(ext.text)
            except ValueError:
                continue
    return default


def _build_label(path: Path, source_model: str, departure: datetime) -> str:
    """E.g. 'Offshore Route GFS 02 May 01:51Z' from filename Offshore_Route_GFS_*.gpx."""
    stem_words = path.stem.replace("_", " ").split()
    dep_str = departure.strftime("%d %b %H:%M") + "Z"
    is_offshore = (
        len(stem_words) >= 2
        and stem_words[0].lower() == "offshore"
        and stem_words[1].lower() == "route"
    )
    if is_offshore:
        return f"{stem_words[0]} {stem_words[1]} {source_model} {dep_str}"
    return f"{source_model} {dep_str}"


def _total_great_circle_nm(waypoints: tuple[Waypoint, ...]) -> float:
    total = 0.0
    for a, b in zip(waypoints[:-1], waypoints[1:], strict=True):
        total += _great_circle_nm(a.lat, a.lon, b.lat, b.lon)
    return total


def _great_circle_nm(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    dlat = radians(lat2 - lat1)
    dlon = radians(lon2 - lon1)
    a = sin(dlat / 2) ** 2 + cos(radians(lat1)) * cos(radians(lat2)) * sin(dlon / 2) ** 2
    return 2 * _R_NM * asin(sqrt(a))
