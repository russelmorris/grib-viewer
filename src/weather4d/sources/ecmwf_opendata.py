"""ECMWF Open Data (HRES 0.25°) via the official `ecmwf-opendata` client.

The free endpoint has no server-side bbox; the downloader (T11) slices each
file locally with cfgrib/xarray after it lands. Because there is no GRIB
writer in the Python ecosystem outside of awkward eccodes C bindings, the
sliced result is persisted as NetCDF (`.nc`) and the original GRIB deleted.
The manifest records the actual on-disk filename.
"""

from __future__ import annotations

from pathlib import Path

import xarray as xr
from ecmwf.opendata import Client

from .base import BBox, FileSpec, GribSource, RunTime, Variable

# variable -> ECMWF param shortName (open-data uses the operational HRES IFS catalog)
_VAR_MAP: dict[Variable, str] = {
    Variable.WIND10M_U: "10u",
    Variable.WIND10M_V: "10v",
    Variable.GUST10M: "10fg",
    Variable.PRECIP: "tp",
    Variable.CAPE: "cape",
}


class EcmwfOpenData(GribSource):
    name = "ecmwf_opendata"
    supported_variables = frozenset(_VAR_MAP)
    max_horizon_h = 144
    valid_step_intervals_h = (3, 6)
    valid_run_hours = (0, 6, 12, 18)

    def __init__(self) -> None:
        self._client = Client(source="ecmwf", model="ifs", resol="0p25")

    def latest_run(self) -> RunTime:
        latest = self._client.latest()
        return RunTime(latest.year, latest.month, latest.day, latest.hour)

    def list_files(
        self,
        bbox: BBox,
        run: RunTime,
        steps_h: list[int],
        variables: list[Variable],
        out_dir: Path,
    ) -> list[FileSpec]:
        unsupported = set(variables) - self.supported_variables
        if unsupported:
            raise ValueError(
                f"EcmwfOpenData does not provide: {sorted(v.value for v in unsupported)}"
            )
        run_dir = out_dir / self.name / run.folder() / bbox.folder_name()
        run_dir.mkdir(parents=True, exist_ok=True)
        sorted_variables = tuple(sorted(variables, key=lambda v: v.value))
        var_label = "+".join(v.value for v in sorted_variables)
        params = sorted({_VAR_MAP[v] for v in sorted_variables})

        files: list[FileSpec] = []
        for step in steps_h:
            # NOTE: _get_urls is the only way to obtain URLs without triggering
            # a download in ecmwf-opendata 0.3.x — there is no public URL-only
            # method. The client auto-corrects stream="oper" to "scda" for 06Z
            # and 18Z runs on dates before the IFS-50R1 cutover (2026-05-12).
            # Pin a tight version range in pyproject.toml and revisit if a
            # public alternative ships in a future release.
            result = self._client._get_urls(
                request=None,
                use_index=False,
                date=run.to_datetime().strftime("%Y%m%d"),
                time=run.hour,
                step=step,
                stream="oper",
                type="fc",
                param=params,
                levtype="sfc",
            )
            if not result.urls:
                raise RuntimeError(
                    f"ECMWF returned no URL for run={run.iso()} step={step}"
                )
            target = run_dir / f"{var_label}_f{step:03d}.grib2"
            files.append(
                FileSpec(
                    url=result.urls[0],
                    variable=sorted_variables[0],
                    variables=sorted_variables,
                    step_h=step,
                    target=target,
                    post_slice_bbox=bbox,
                )
            )
        return files


def postslice_to_netcdf(grib_path: Path, bbox: BBox) -> Path:
    """Open a downloaded ECMWF GRIB, slice to bbox, write NetCDF, delete GRIB.

    Returns the NetCDF path. ECMWF stores latitudes North->South, so the lat
    slice goes from `north` to `south` (descending). Longitude convention can
    be 0-360 or -180-180 depending on dataset; detected and normalised.

    The write is atomic via a tmp file + rename so a partial NetCDF can never
    appear at the final path (e.g. on disk-full or process kill mid-write).
    The dataset handle is closed before unlinking the GRIB — Windows will
    raise PermissionError otherwise. cfgrib's `.{hash}.idx` sidecars are
    cleaned up via glob since the hash isn't predictable.
    """
    ds = xr.open_dataset(grib_path, engine="cfgrib")
    try:
        lons = ds["longitude"]
        if float(lons.min()) >= 0 and bbox.west < 0:
            west = bbox.west + 360
            east = bbox.east + 360
        else:
            west, east = bbox.west, bbox.east
        sliced = ds.sel(
            latitude=slice(bbox.north, bbox.south),  # ECMWF is N->S
            longitude=slice(west, east),
        )
        sliced.load()  # materialise into memory so ds can be closed safely
    finally:
        ds.close()

    nc_path = grib_path.with_suffix(".nc")
    tmp_path = nc_path.with_suffix(".nc.partial")
    sliced.to_netcdf(tmp_path)
    tmp_path.replace(nc_path)  # atomic on the same filesystem

    grib_path.unlink()
    # cfgrib's index sidecar pattern is `{path}.{8-char-hash}.idx` — hash is
    # data-dependent so we glob rather than predict it.
    for idx in grib_path.parent.glob(grib_path.name + ".*.idx"):
        idx.unlink()
    return nc_path
