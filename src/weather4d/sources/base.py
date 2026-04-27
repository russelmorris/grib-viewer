"""Common types and the GribSource ABC."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path


class Variable(StrEnum):
    WIND10M_U = "wind10m_u"
    WIND10M_V = "wind10m_v"
    GUST10M = "gust10m"
    PRECIP = "precip"
    CAPE = "cape"
    HS = "Hs"
    MWD = "MWD"
    MWP = "MWP"
    U_CURRENT = "u_current"
    V_CURRENT = "v_current"


@dataclass(frozen=True)
class BBox:
    """Geographic bounding box, lat/lon in degrees."""

    north: float
    south: float
    east: float
    west: float

    def __post_init__(self) -> None:
        if not (-90.0 <= self.south <= 90.0 and -90.0 <= self.north <= 90.0):
            raise ValueError("latitude out of range [-90, 90]")
        if not (-180.0 <= self.west <= 180.0 and -180.0 <= self.east <= 180.0):
            raise ValueError("longitude out of range [-180, 180]")
        if self.north <= self.south:
            raise ValueError("north must be > south")
        if self.east <= self.west:
            raise ValueError("east must be > west (no antimeridian crossing in MVP)")

    def folder_name(self) -> str:
        return f"N{_fmt(self.north)}_S{_fmt(self.south)}_E{_fmt(self.east)}_W{_fmt(self.west)}"


def _fmt(v: float) -> str:
    return str(int(v)) if float(v).is_integer() else str(v)


@dataclass(frozen=True)
class RunTime:
    year: int
    month: int
    day: int
    hour: int

    def to_datetime(self) -> datetime:
        return datetime(self.year, self.month, self.day, self.hour, tzinfo=UTC)

    def iso(self) -> str:
        return self.to_datetime().strftime("%Y-%m-%dT%H:00Z")

    def folder(self) -> str:
        return self.to_datetime().strftime("%Y-%m-%dT%HZ")


@dataclass(frozen=True)
class FileSpec:
    """Single download unit."""

    url: str
    variable: Variable
    step_h: int
    target: Path
    headers: dict[str, str] | None = None
    params: dict[str, str] | None = None
    post_slice_bbox: BBox | None = None  # set when source can't subset server-side
    cmems_request: dict | None = None  # set when downloader must use copernicusmarine


class GribSource(ABC):
    """Abstract base for a GRIB provider."""

    name: str  # e.g. "noaa_gfs"
    supported_variables: frozenset[Variable]
    max_horizon_h: int
    valid_step_intervals_h: tuple[int, ...]
    valid_run_hours: tuple[int, ...]

    @abstractmethod
    def latest_run(self) -> RunTime:
        """Return the most recent run available from the upstream."""

    @abstractmethod
    def list_files(
        self,
        bbox: BBox,
        run: RunTime,
        steps_h: list[int],
        variables: list[Variable],
        out_dir: Path,
    ) -> list[FileSpec]:
        """Return the FileSpecs to download for the given request."""
