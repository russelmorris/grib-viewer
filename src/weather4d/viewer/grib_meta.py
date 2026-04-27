"""Extract metadata from on-disk GRIB files.

Two paths:
1. Filename pattern (PredictWind convention) — fast, no file I/O.
2. cfgrib fallback — open the file and inspect variable shortNames + GRIB
   message keys to infer kind, run, bbox, horizon, step.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from ..sources.base import BBox, Variable
from .types import GribFile, GribKind

# Maps PredictWind model token (extracted from filename) to (model, kind).
_MODEL_KIND: dict[str, tuple[str, GribKind]] = {
    "GFS_WRPaG": ("GFS", "weather"),
    "ECMWF_WRPaG": ("ECMWF", "weather"),
    "PWG_WRP": ("PWG", "weather"),
    "PWE_WRP": ("PWE", "weather"),
    "PWA_WRP": ("PWA", "weather"),
    "ECMWF_Wave": ("ECMWF_Wave", "waves"),
}

# Filename: 20260427_0120_GFS_WRPaG_100k_15d_3h_-8N_-51S_-166E_118W.grb
# Optional ` (2)` etc. dedupe suffix between bbox and extension.
#
# Coordinate encoding notes:
#   -8N   -> north = -8.0   (N suffix, negative value = Southern hemisphere)
#   -51S  -> south = -51.0  (S suffix, negative value)
#   -166E -> east  = -166.0 (E suffix → east edge; signed value; -166 = 166°W = 194° in 0-360)
#   118W  -> west  = 118.0  (W suffix → west edge; signed value; 118 = 118°E)
#
# This bbox crosses the antimeridian (east=-166 < west=118) — the file spans
# from Australia eastward across the dateline into the Pacific.
_FILENAME_RE = re.compile(
    r"^(?P<date>\d{8})_(?P<time>\d{4})_(?P<model_token>[A-Za-z_]+?)_"
    r"(?P<res>\d+k)_(?P<horizon>\d+)d_(?P<step>\d+)h_"
    r"(?P<n>-?\d+)N_(?P<s>-?\d+)S_(?P<e>-?\d+)E_(?P<w>-?\d+)W"
    r"(?: \(\d+\))?\.grb2?$"
)


class GribMetaError(ValueError):
    """Raised when a file's metadata cannot be determined."""


@dataclass(frozen=True)
class _ParsedName:
    model: str
    kind: GribKind
    run: datetime
    bbox: BBox
    horizon_h: int
    step_h: int


def parse_predictwind_filename(name: str) -> _ParsedName:
    """Parse a PredictWind GRIB filename into structured metadata."""
    m = _FILENAME_RE.match(name)
    if not m:
        raise GribMetaError(f"Filename does not match PredictWind pattern: {name!r}")
    token = m.group("model_token")
    if token not in _MODEL_KIND:
        # Try matching the longest known prefix in case the token has trailing parts.
        for known in sorted(_MODEL_KIND, key=len, reverse=True):
            if token.startswith(known):
                token = known
                break
        else:
            raise GribMetaError(f"Unknown PredictWind model token: {token!r}")
    model, kind = _MODEL_KIND[token]
    run = datetime.strptime(m.group("date") + m.group("time"), "%Y%m%d%H%M").replace(
        tzinfo=UTC
    )
    bbox = BBox(
        north=float(m.group("n")),
        south=float(m.group("s")),
        east=float(m.group("e")),   # E suffix → east edge, signed value
        west=float(m.group("w")),   # W suffix → west edge, signed value
    )
    horizon_h = int(m.group("horizon")) * 24
    step_h = int(m.group("step"))
    return _ParsedName(
        model=model,
        kind=kind,
        run=run,
        bbox=bbox,
        horizon_h=horizon_h,
        step_h=step_h,
    )


def extract_grib_meta(path: Path) -> GribFile:
    """Extract metadata for a single GRIB file.

    Tries filename parsing first (fast, no I/O); falls back to cfgrib for
    files whose names don't follow the PredictWind convention.
    """
    name = path.name
    try:
        parsed = parse_predictwind_filename(name)
    except GribMetaError:
        return _extract_via_cfgrib(path)

    label = _build_label(parsed.model, parsed.run)
    variables = _variables_for_model(parsed.model)
    return GribFile(
        path=path,
        label=label,
        model=parsed.model,
        kind=parsed.kind,
        run=parsed.run,
        bbox=parsed.bbox,
        horizon_h=parsed.horizon_h,
        step_h=parsed.step_h,
        variables=variables,
    )


def _build_label(model: str, run: datetime) -> str:
    """Format: 'GFS 27 Apr 01:20Z'"""
    return f"{model} {run.strftime('%d %b %H:%M')}Z"


# Conservative variable inventory per model (matches what PredictWind ships).
_MODEL_VARIABLES: dict[str, frozenset[Variable]] = {
    "GFS": frozenset(
        {Variable.WIND10M_U, Variable.WIND10M_V, Variable.GUST10M, Variable.PRECIP, Variable.CAPE}
    ),
    "ECMWF": frozenset(
        {Variable.WIND10M_U, Variable.WIND10M_V, Variable.GUST10M, Variable.PRECIP, Variable.CAPE}
    ),
    "PWG": frozenset(
        {Variable.WIND10M_U, Variable.WIND10M_V, Variable.GUST10M, Variable.PRECIP}
    ),
    "PWE": frozenset(
        {Variable.WIND10M_U, Variable.WIND10M_V, Variable.GUST10M, Variable.PRECIP}
    ),
    "PWA": frozenset(
        {Variable.WIND10M_U, Variable.WIND10M_V, Variable.GUST10M, Variable.PRECIP}
    ),
    "ECMWF_Wave": frozenset({Variable.HS, Variable.MWD, Variable.MWP}),
}


def _variables_for_model(model: str) -> frozenset[Variable]:
    return _MODEL_VARIABLES.get(model, frozenset())


def _extract_via_cfgrib(path: Path) -> GribFile:
    """Fallback: open with cfgrib and infer everything we can.

    Used for Phase-1-downloaded files whose names follow a different
    convention (e.g. NOAA outputs/gribs/).
    """
    import numpy as np
    import xarray as xr

    # Suppress cfgrib's `.{hash}.idx` sidecar in the GRIB directory — it
    # would otherwise pollute folders the library scans/watches.
    ds = xr.open_dataset(
        path, engine="cfgrib", backend_kwargs={"indexpath": ""}
    )
    try:
        var_shortnames = set(ds.data_vars)
        kind = _infer_kind_from_shortnames(var_shortnames)
        # GRIB time coords give us the run anchor (first step is f000).
        if "time" in ds.coords:
            run = _to_datetime_utc(ds["time"].values.flatten()[0])
        else:
            run = datetime.now(UTC)
        # bbox from coordinate min/max — normalise to [-180, 180] first, then
        # detect antimeridian crossing by checking for values near both ±180.
        lat = ds["latitude"].values
        lon = ds["longitude"].values
        norm_lons = np.where(lon > 180, lon - 360, lon)
        near_pos_180 = bool((norm_lons > 170).any())
        near_neg_180 = bool((norm_lons < -170).any())
        if near_pos_180 and near_neg_180:
            # Antimeridian-crossing: positive lons are the western side, negative
            # lons are the eastern side (e.g. [118..180, -180..-166]).
            west = float(norm_lons[norm_lons >= 0].min())
            east = float(norm_lons[norm_lons < 0].max())
        else:
            west = float(norm_lons.min())
            east = float(norm_lons.max())
        bbox = BBox(
            north=float(lat.max()),
            south=float(lat.min()),
            west=west,
            east=east,
        )
        # horizon + step from step coord
        if "step" in ds.coords:
            steps = np.atleast_1d(ds["step"].values.astype("int64"))
            horizon_h = int(steps.max() / 3_600_000_000_000)  # ns -> hours
            step_h = (
                int((steps[1] - steps[0]) / 3_600_000_000_000) if len(steps) > 1 else 3
            )
        else:
            horizon_h = 0
            step_h = 3
        variables = _infer_variables_from_shortnames(var_shortnames)
        label = path.stem[:24]
    finally:
        ds.close()
    return GribFile(
        path=path,
        label=label,
        model="unknown",
        kind=kind,
        run=run,
        bbox=bbox,
        horizon_h=horizon_h,
        step_h=step_h,
        variables=variables,
    )


def _infer_kind_from_shortnames(names: set[str]) -> GribKind:
    if names & {"swh", "mwd", "mwp", "HTSGW", "MWDIR", "MWPER"}:
        return "waves"
    if names & {"uo", "vo", "UOGRD", "VOGRD"}:
        return "currents"
    if names & {"10u", "10v", "UGRD", "VGRD"}:
        return "weather"
    return "mixed"


_GRIB_TO_VARIABLE: dict[str, Variable] = {
    "10u": Variable.WIND10M_U,
    "10v": Variable.WIND10M_V,
    "UGRD": Variable.WIND10M_U,
    "VGRD": Variable.WIND10M_V,
    "10fg": Variable.GUST10M,
    "GUST": Variable.GUST10M,
    "tp": Variable.PRECIP,
    "APCP": Variable.PRECIP,
    "cape": Variable.CAPE,
    "CAPE": Variable.CAPE,
    "swh": Variable.HS,
    "HTSGW": Variable.HS,
    "mwd": Variable.MWD,
    "MWDIR": Variable.MWD,
    "mwp": Variable.MWP,
    "MWPER": Variable.MWP,
    "uo": Variable.U_CURRENT,
    "UOGRD": Variable.U_CURRENT,
    "vo": Variable.V_CURRENT,
    "VOGRD": Variable.V_CURRENT,
}


def _infer_variables_from_shortnames(names: set[str]) -> frozenset[Variable]:
    return frozenset({v for k, v in _GRIB_TO_VARIABLE.items() if k in names})


def _to_datetime_utc(npdt: object) -> datetime:
    """Convert a numpy datetime64 to a UTC-aware datetime."""
    import numpy as np

    return datetime.fromtimestamp(np.datetime64(npdt, "s").astype(int), tz=UTC)
