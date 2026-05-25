"""Common types and the GribSource ABC."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path

# Quantization for bbox folder names. 4 dp ≈ 11 m precision, exceeds every
# source grid (GFS 0.25°, CMEMS 0.083° ≈ 9 km). Stops floating-point noise
# from a Leaflet draw event producing two folders for the "same" bbox.
_BBOX_DP = 4


class Variable(StrEnum):
    WIND10M_U = "wind10m_u"
    WIND10M_V = "wind10m_v"
    GUST10M = "gust10m"
    PRECIP = "precip"
    CAPE = "cape"
    TEMP2M = "temp2m"
    MSLP = "mslp"
    HS = "hs"
    MWD = "mwd"
    MWP = "mwp"
    U_CURRENT = "u_current"
    V_CURRENT = "v_current"


@dataclass(frozen=True)
class BBox:
    """Geographic bounding box, lat/lon in degrees.

    Longitude convention: signed values in [-180, 180]. When ``east < west``
    the bbox crosses the antimeridian (e.g. east=-166, west=118 covers a
    Pacific span from Australia through the dateline to Hawaii).
    """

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
        # east == west would be a zero-width box — still reject that.
        if self.east == self.west:
            raise ValueError("east must not equal west (zero-width box)")

    @property
    def crosses_antimeridian(self) -> bool:
        return self.east < self.west

    def folder_name(self) -> str:
        return f"N{_fmt(self.north)}_S{_fmt(self.south)}_E{_fmt(self.east)}_W{_fmt(self.west)}"


def fmt_coord(v: float) -> str:
    """Format a lat/lon for URLs and folder names.

    Quantizes to _BBOX_DP decimal places so two semantically-equal bboxes
    (e.g. one drawn in Leaflet with float-noise) collapse to the same string.
    Whole numbers render without a decimal point.
    """
    rounded = round(v, _BBOX_DP)
    if float(rounded).is_integer():
        return str(int(rounded))
    return f"{rounded:.{_BBOX_DP}f}".rstrip("0").rstrip(".")


# Back-compat alias — internal callers were using _fmt before T6 review.
_fmt = fmt_coord


@dataclass(frozen=True)
class RunTime:
    """A UTC model-run anchor (e.g. 2026-04-27 12Z)."""

    year: int
    month: int
    day: int
    hour: int

    def __post_init__(self) -> None:
        # Eager validation so a bad hour/day surfaces at construction, not
        # during downstream URL building or manifest serialization.
        datetime(self.year, self.month, self.day, self.hour, tzinfo=UTC)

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
    variable: Variable  # primary variable; for bundled files see `variables` field below
    step_h: int
    target: Path
    headers: dict[str, str] | None = None
    params: dict[str, str] | None = None
    # Set when local post-download bbox clipping is required (e.g. ECMWF
    # full-globe download — the free endpoint has no server-side subset).
    post_slice_bbox: BBox | None = None
    # Set when the downloader must use the copernicusmarine client instead
    # of httpx (CMEMS does not expose direct URLs). The shape is stable as
    # of T10 — replace with a TypedDict in a future cleanup pass to give
    # mypy/IDE coverage of key names.
    cmems_request: dict | None = None
    # Populated when one downloaded file contains multiple variables (e.g.
    # NOMADS g2sub bundles UGRD+VGRD+GUST in one GRIB). Defaults to None;
    # the manifest writer falls back to (variable,) when None.
    variables: tuple[Variable, ...] | None = None
    # Byte-range list for index-based fetching (ECMWF Open Data only).
    # Each (offset, length) pair is one GRIB message inside the source file
    # at ``url``. Concatenating the fetched ranges in offset-order produces
    # a valid multi-message GRIB at ``target``. ~17× smaller per timestep
    # than downloading the full-globe-all-vars file.
    byte_ranges: tuple[tuple[int, int], ...] | None = None


class GribSource(ABC):
    """Abstract base for a GRIB provider.

    Subclasses must define five class attributes (name, supported_variables,
    max_horizon_h, valid_step_intervals_h, valid_run_hours). __init_subclass__
    enforces this at class definition time so a missing attr fails fast
    instead of producing AttributeError mid-download.
    """

    name: str
    supported_variables: frozenset[Variable]
    max_horizon_h: int
    valid_step_intervals_h: tuple[int, ...]
    valid_run_hours: tuple[int, ...]

    _REQUIRED_ATTRS = (
        "name",
        "supported_variables",
        "max_horizon_h",
        "valid_step_intervals_h",
        "valid_run_hours",
    )

    def __init_subclass__(cls, **kwargs: object) -> None:
        super().__init_subclass__(**kwargs)
        missing = [a for a in cls._REQUIRED_ATTRS if a not in cls.__dict__]
        if missing:
            raise TypeError(
                f"{cls.__name__} must define class attrs: {missing}"
            )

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
