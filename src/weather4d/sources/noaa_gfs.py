"""NOAA GFS atmospheric (0.25°) via the NOMADS g2sub filter endpoint."""

from __future__ import annotations

import urllib.parse
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx

from .base import BBox, FileSpec, GribSource, RunTime, Variable, fmt_coord

_FILTER_URL = "https://nomads.ncep.noaa.gov/cgi-bin/filter_gfs_0p25.pl"

# variable -> (NOMADS var name, level checkbox)
_VAR_MAP: dict[Variable, tuple[str, str]] = {
    Variable.WIND10M_U: ("UGRD", "lev_10_m_above_ground"),
    Variable.WIND10M_V: ("VGRD", "lev_10_m_above_ground"),
    Variable.GUST10M: ("GUST", "lev_surface"),
    Variable.PRECIP: ("APCP", "lev_surface"),
    Variable.CAPE: ("CAPE", "lev_surface"),
}


def valid_steps_for_horizon(horizon_h: int, interval_h: int) -> list[int]:
    """GFS atmospheric step list for a given horizon and interval.

    NOMADS publishes f000–f120 at 1h cadence and f123–f384 at 3h cadence.
    Asking for a 1h or 6h interval that crosses f120 is rejected because
    NOMADS will not serve those steps; pick 3h instead.
    """
    if interval_h not in (1, 3, 6):
        raise ValueError(f"interval_h must be 1, 3, or 6; got {interval_h}")
    if horizon_h < 0 or horizon_h > 384:
        raise ValueError("horizon_h must be in [0, 384]")
    if interval_h == 1 and horizon_h > 120:
        raise ValueError(
            "GFS only supports 1h cadence up to f120; pick 3h for longer horizons"
        )
    if interval_h == 6 and horizon_h > 120:
        raise ValueError(
            "GFS only supports 6h cadence up to f120 (no 6h alignment past f120 on NOMADS); "
            "pick 3h for longer horizons"
        )
    return list(range(0, horizon_h + 1, interval_h))


class NoaaGfs(GribSource):
    name = "noaa_gfs"
    supported_variables = frozenset(_VAR_MAP)
    max_horizon_h = 384
    valid_step_intervals_h = (1, 3, 6)
    valid_run_hours = (0, 6, 12, 18)

    def latest_run(self) -> RunTime:
        """Probe NOMADS for the most recent run with f000 published.

        Walks back up to 8×6h = 48h, with a 15s HEAD per probe — worst-case
        latency under total network failure is ~120s. The GUI (T13/T16) must
        invoke this from a worker thread, never on the event loop.
        """
        candidate = datetime.now(UTC).replace(minute=0, second=0, microsecond=0)
        # Snap back to the nearest valid run hour at-or-before now.
        while candidate.hour not in self.valid_run_hours:
            candidate -= timedelta(hours=1)
        for _ in range(8):  # check up to 48h back
            if self._run_has_f000(candidate):
                return RunTime(candidate.year, candidate.month, candidate.day, candidate.hour)
            candidate -= timedelta(hours=6)
        raise RuntimeError("No GFS run with f000 found in the last 48h")

    def _run_has_f000(self, dt: datetime) -> bool:
        params = {
            "file": f"gfs.t{dt.hour:02d}z.pgrb2.0p25.f000",
            "dir": f"/gfs.{dt.strftime('%Y%m%d')}/{dt.hour:02d}/atmos",
        }
        try:
            r = httpx.head(_FILTER_URL, params=params, timeout=15.0)
            return r.status_code == 200
        except httpx.HTTPError:
            return False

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
                f"NoaaGfs does not provide: {sorted(v.value for v in unsupported)}"
            )
        run_dir = out_dir / self.name / run.folder() / bbox.folder_name()
        run_dir.mkdir(parents=True, exist_ok=True)

        # Group all variables into one g2sub request per step (server allows multi-var).
        # Sort the label so caller-order doesn't change the on-disk filename.
        sorted_variables = tuple(sorted(variables, key=lambda v: v.value))
        var_names = sorted({_VAR_MAP[v][0] for v in sorted_variables})
        levels = sorted({_VAR_MAP[v][1] for v in sorted_variables})
        var_label = "+".join(v.value for v in sorted_variables)

        files: list[FileSpec] = []
        for step in steps_h:
            params: dict[str, str] = {
                "file": f"gfs.t{run.hour:02d}z.pgrb2.0p25.f{step:03d}",
                "dir": f"/gfs.{run.to_datetime().strftime('%Y%m%d')}/{run.hour:02d}/atmos",
                "subregion": "",
                "leftlon": fmt_coord(bbox.west),
                "rightlon": fmt_coord(bbox.east),
                "toplat": fmt_coord(bbox.north),
                "bottomlat": fmt_coord(bbox.south),
            }
            for var in var_names:
                params[f"var_{var}"] = "on"
            for lev in levels:
                params[lev] = "on"
            url = _FILTER_URL + "?" + urllib.parse.urlencode(params, safe="/")
            target = run_dir / f"{var_label}_f{step:03d}.grib2"
            files.append(
                FileSpec(
                    url=url,
                    variable=sorted_variables[0],
                    variables=sorted_variables,
                    step_h=step,
                    target=target,
                )
            )
        return files
