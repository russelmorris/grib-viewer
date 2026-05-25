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
_HRES_ATM_VAR_MAP: dict[Variable, str] = {
    Variable.WIND10M_U: "10u",
    Variable.WIND10M_V: "10v",
    Variable.GUST10M: "10fg",
    Variable.PRECIP: "tp",
    Variable.CAPE: "cape",
    Variable.TEMP2M: "2t",
    Variable.MSLP: "msl",
}
_VAR_MAP = _HRES_ATM_VAR_MAP  # back-compat alias

_WAVE_VAR_MAP: dict[Variable, str] = {
    Variable.HS: "swh",
    Variable.MWD: "mwd",
    Variable.MWP: "mwp",
}

# ENS extension covers atmospheric variables only — CAPE / GUST aren't in
# the ENS-mean stream's open-data feed.
_ENS_ATM_VAR_MAP: dict[Variable, str] = {
    Variable.WIND10M_U: "10u",
    Variable.WIND10M_V: "10v",
    Variable.MSLP: "msl",
    Variable.TEMP2M: "2t",
}


def hres_atm_steps(horizon_h: int = 240) -> list[int]:
    """ECMWF HRES IFS open-data step layout: 3h cadence to 90h, 6h to 240h."""
    if horizon_h <= 90:
        return list(range(0, horizon_h + 1, 3))
    return list(range(0, 91, 3)) + list(range(96, horizon_h + 1, 6))


def hres_wave_steps(horizon_h: int = 240) -> list[int]:
    """Same step layout as HRES atmospheric."""
    return hres_atm_steps(horizon_h)


def ens_atm_steps(start_h: int = 144, end_h: int = 360) -> list[int]:
    """ENS extension steps — every 6h from ``start_h`` to ``end_h``. The
    default 144→360 covers exactly the days 6–15 portion that HRES alone
    misses, which is how we splice the two together."""
    return list(range(start_h, end_h + 1, 6))


def ens_wave_steps(start_h: int = 144, end_h: int = 360) -> list[int]:
    return ens_atm_steps(start_h, end_h)


class EcmwfOpenData(GribSource):
    """ECMWF HRES IFS atmospheric (oper / scda) — 0..240h."""

    name = "ecmwf_opendata"
    supported_variables = frozenset(_HRES_ATM_VAR_MAP)
    max_horizon_h = 240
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


# Whether to post-slice each downloaded ECMWF GRIB into a bbox-clipped
# NetCDF. The slice is correct but cfgrib's open is slow on multi-level
# ECMWF files (~25s per timestep), turning a multi-source download into
# a multi-hour wait. The viewer's GRIB reader handles full-globe ECMWF
# files natively, so keeping the original is faster end-to-end. Toggle
# here if disk usage becomes a concern.
_POST_SLICE_ECMWF = False


def _ecmwf_list_files(
    *,
    client: Client,
    name: str,
    var_map: dict[Variable, str],
    bbox: BBox,
    run: RunTime,
    steps_h: list[int],
    variables: list[Variable],
    out_dir: Path,
    stream: str,
    type_: str = "fc",
    levtype: str = "sfc",
) -> list[FileSpec]:
    """Shared list_files implementation for the four ECMWF open-data
    flavours (HRES atm, HRES wave, ENS atm mean, ENS wave mean). They differ
    only in (var_map, stream, type_, levtype)."""
    unsupported = set(variables) - set(var_map)
    if unsupported:
        raise ValueError(
            f"{name} does not provide: {sorted(v.value for v in unsupported)}"
        )
    run_dir = out_dir / name / run.folder() / bbox.folder_name()
    run_dir.mkdir(parents=True, exist_ok=True)
    sorted_variables = tuple(sorted(variables, key=lambda v: v.value))
    var_label = "+".join(v.value for v in sorted_variables)
    params = sorted({var_map[v] for v in sorted_variables})

    files: list[FileSpec] = []
    for step in steps_h:
        # use_index=True returns (url, ((offset, length), ...)) tuples — one
        # tuple per source file, where the byte ranges identify just the
        # GRIB messages for our requested params. ~17× smaller per step
        # than downloading the full file with all parameters.
        result = client._get_urls(
            request=None,
            use_index=True,
            date=run.to_datetime().strftime("%Y%m%d"),
            time=run.hour,
            step=step,
            stream=stream,
            type=type_,
            param=params,
            levtype=levtype,
        )
        if not result.urls:
            raise RuntimeError(
                f"ECMWF {name} returned no URL for run={run.iso()} step={step}"
            )
        # use_index=True yields list[(url, tuple[(offset, length), ...])];
        # we expect exactly one source file per step.
        url_entry = result.urls[0]
        if isinstance(url_entry, tuple):
            url, ranges = url_entry
            byte_ranges: tuple[tuple[int, int], ...] | None = tuple(ranges)
        else:
            url = url_entry
            byte_ranges = None
        target = run_dir / f"{var_label}_f{step:03d}.grib2"
        files.append(
            FileSpec(
                url=url,
                variable=sorted_variables[0],
                variables=sorted_variables,
                step_h=step,
                target=target,
                # Skip post-slice for byte-range fetches — we already only
                # have the requested params, no global file to clip.
                post_slice_bbox=(bbox if _POST_SLICE_ECMWF and byte_ranges is None
                                  else None),
                byte_ranges=byte_ranges,
            )
        )
    return files


class EcmwfOpenDataWave(GribSource):
    """ECMWF HRES wave (WAM) — 0..240h, swh / mwd / mwp."""

    name = "ecmwf_opendata_wave"
    supported_variables = frozenset(_WAVE_VAR_MAP)
    max_horizon_h = 240
    valid_step_intervals_h = (3, 6)
    valid_run_hours = (0, 6, 12, 18)

    def __init__(self) -> None:
        self._client = Client(source="ecmwf", model="ifs", resol="0p25")

    def latest_run(self) -> RunTime:
        latest = self._client.latest()
        return RunTime(latest.year, latest.month, latest.day, latest.hour)

    def list_files(self, bbox, run, steps_h, variables, out_dir):
        return _ecmwf_list_files(
            client=self._client, name=self.name, var_map=_WAVE_VAR_MAP,
            bbox=bbox, run=run, steps_h=steps_h, variables=variables,
            out_dir=out_dir, stream="wave", type_="fc", levtype="sfc",
        )


class EcmwfOpenDataEnsAtm(GribSource):
    """ECMWF ENS extension — ensemble-mean atmospheric, 144..360h.

    The 0–144h block overlaps HRES, so we only download 144–360h to
    extend HRES out to 15 days. ``levtype`` is `sfc`; the stream is
    `enfo` and the type is `em` (ensemble mean)."""

    name = "ecmwf_opendata_ens_atm"
    supported_variables = frozenset(_ENS_ATM_VAR_MAP)
    max_horizon_h = 360
    valid_step_intervals_h = (6,)
    valid_run_hours = (0, 12)  # ENS extension only at 00z/12z

    def __init__(self) -> None:
        self._client = Client(source="ecmwf", model="ifs", resol="0p25")

    def latest_run(self) -> RunTime:
        latest = self._client.latest()
        return RunTime(latest.year, latest.month, latest.day, latest.hour)

    def list_files(self, bbox, run, steps_h, variables, out_dir):
        return _ecmwf_list_files(
            client=self._client, name=self.name, var_map=_ENS_ATM_VAR_MAP,
            bbox=bbox, run=run, steps_h=steps_h, variables=variables,
            out_dir=out_dir, stream="enfo", type_="em", levtype="sfc",
        )


class EcmwfOpenDataEnsWave(GribSource):
    """ECMWF ENS-mean wave extension — 144..360h, swh / mwd / mwp."""

    name = "ecmwf_opendata_ens_wave"
    supported_variables = frozenset(_WAVE_VAR_MAP)
    max_horizon_h = 360
    valid_step_intervals_h = (6,)
    valid_run_hours = (0, 12)

    def __init__(self) -> None:
        self._client = Client(source="ecmwf", model="ifs", resol="0p25")

    def latest_run(self) -> RunTime:
        latest = self._client.latest()
        return RunTime(latest.year, latest.month, latest.day, latest.hour)

    def list_files(self, bbox, run, steps_h, variables, out_dir):
        return _ecmwf_list_files(
            client=self._client, name=self.name, var_map=_WAVE_VAR_MAP,
            bbox=bbox, run=run, steps_h=steps_h, variables=variables,
            out_dir=out_dir, stream="waef", type_="em", levtype="sfc",
        )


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
