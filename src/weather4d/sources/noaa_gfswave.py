"""NOAA GFS-Wave (0.25°) via NOMADS g2sub."""

from __future__ import annotations

import urllib.parse
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx

from .base import BBox, FileSpec, GribSource, RunTime, Variable, fmt_coord

_FILTER_URL = "https://nomads.ncep.noaa.gov/cgi-bin/filter_gfswave.pl"

_VAR_MAP: dict[Variable, str] = {
    Variable.HS: "HTSGW",
    Variable.MWD: "MWDIR",
    Variable.MWP: "MWPER",
}


class NoaaGfsWave(GribSource):
    name = "noaa_gfswave"
    supported_variables = frozenset(_VAR_MAP)
    max_horizon_h = 384
    valid_step_intervals_h = (1, 3, 6)
    valid_run_hours = (0, 6, 12, 18)

    def latest_run(self) -> RunTime:
        """Probe NOMADS for the most recent GFS-Wave run with f000 published.

        Walks back up to 48h. Worst-case ~120s under network failure — invoke
        from a worker thread, never the GUI event loop.
        """
        candidate = datetime.now(UTC).replace(minute=0, second=0, microsecond=0)
        while candidate.hour not in self.valid_run_hours:
            candidate -= timedelta(hours=1)
        for _ in range(8):
            params = {
                "file": f"gfswave.t{candidate.hour:02d}z.global.0p25.f000.grib2",
                "dir": f"/gfs.{candidate.strftime('%Y%m%d')}/{candidate.hour:02d}/wave/gridded",
            }
            try:
                if httpx.head(_FILTER_URL, params=params, timeout=15.0).status_code == 200:
                    return RunTime(candidate.year, candidate.month, candidate.day, candidate.hour)
            except httpx.HTTPError:
                pass
            candidate -= timedelta(hours=6)
        raise RuntimeError("No GFS-Wave run with f000 found in the last 48h")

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
                f"NoaaGfsWave does not provide: {sorted(v.value for v in unsupported)}"
            )
        run_dir = out_dir / self.name / run.folder() / bbox.folder_name()
        run_dir.mkdir(parents=True, exist_ok=True)

        sorted_variables = tuple(sorted(variables, key=lambda v: v.value))
        var_label = "+".join(v.value for v in sorted_variables)
        var_names = sorted({_VAR_MAP[v] for v in sorted_variables})

        files: list[FileSpec] = []
        for step in steps_h:
            params: dict[str, str] = {
                "file": f"gfswave.t{run.hour:02d}z.global.0p25.f{step:03d}.grib2",
                "dir": f"/gfs.{run.to_datetime().strftime('%Y%m%d')}/{run.hour:02d}/wave/gridded",
                "subregion": "",
                "leftlon": fmt_coord(bbox.west),
                "rightlon": fmt_coord(bbox.east),
                "toplat": fmt_coord(bbox.north),
                "bottomlat": fmt_coord(bbox.south),
            }
            for var in var_names:
                params[f"var_{var}"] = "on"
            url = _FILTER_URL + "?" + urllib.parse.urlencode(params, safe="/")
            files.append(
                FileSpec(
                    url=url,
                    variable=sorted_variables[0],
                    variables=sorted_variables,
                    step_h=step,
                    target=run_dir / f"{var_label}_f{step:03d}.grib2",
                )
            )
        return files
