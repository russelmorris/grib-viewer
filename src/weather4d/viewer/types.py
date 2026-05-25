"""Phase 2 viewer types: registries + active selection."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Literal

from ..sources.base import BBox, Variable

GribKind = Literal["weather", "waves", "currents", "mixed"]


@dataclass(frozen=True)
class GribFile:
    """Metadata for one loaded GRIB on disk. Pure data — no I/O methods."""

    path: Path
    label: str
    model: str
    kind: GribKind
    run: datetime
    bbox: BBox
    horizon_h: int
    step_h: int
    variables: frozenset[Variable]


@dataclass(frozen=True)
class Waypoint:
    """A single GPX route point with PredictWind name-encoded metadata.

    Set ``synthetic=True`` for waypoints inserted by route densification
    (bisected midpoints between original GPX waypoints).

    ``motoring`` flags the leg arriving at this waypoint as motored (the
    polar simulation switched to the fixed motoring speed because the wind
    was too light). The first waypoint of a route is always ``False``.
    """

    lat: float
    lon: float
    time: datetime
    cog_deg: float
    twd_deg: float
    tws_kt_baked: float
    twa_baked: str
    pres_hpa_baked: float
    synthetic: bool = False
    motoring: bool = False


@dataclass(frozen=True)
class RouteFile:
    """Metadata for one loaded GPX route."""

    path: Path
    label: str
    source_model: str
    departure: datetime
    eta: datetime
    total_nm: float
    waypoints: tuple[Waypoint, ...]


@dataclass(frozen=True)
class InterpolatedWaypoint:
    """Result of `interpolate_route(route, t)` — base waypoint fields plus
    derived `bsp_kt` from leg timing. ``motoring`` is the flag of the leg
    containing the query time (taken from that leg's destination waypoint)."""

    lat: float
    lon: float
    time: datetime
    cog_deg: float
    twd_deg: float
    bsp_kt: float
    motoring: bool = False


@dataclass
class ActiveSelection:
    """The three chooser dropdowns + the playhead. Mutable so widgets can
    update fields and re-emit a single 'selection changed' signal."""

    weather: GribFile | None
    waves_currents: GribFile | None
    route: RouteFile | None
    playhead_time: datetime
