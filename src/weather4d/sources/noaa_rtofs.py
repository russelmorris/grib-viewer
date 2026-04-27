"""NOAA RTOFS surface currents via NOMADS g2sub.

RTOFS publishes ONCE PER DAY at 00Z, so the walk-back goes day-by-day, not 6h-by-6h.
"""

from __future__ import annotations

import urllib.parse
from datetime import datetime
from pathlib import Path

import httpx

from ._nomads import walk_back_for_run
from .base import BBox, FileSpec, GribSource, RunTime, Variable, fmt_coord

_FILTER_URL = "https://nomads.ncep.noaa.gov/cgi-bin/filter_rtofs_2dgrib.pl"

_VAR_MAP: dict[Variable, str] = {
    Variable.U_CURRENT: "UOGRD",
    Variable.V_CURRENT: "VOGRD",
}


class NoaaRtofs(GribSource):
    name = "noaa_rtofs"
    supported_variables = frozenset(_VAR_MAP)
    max_horizon_h = 192
    valid_step_intervals_h = (3, 6)
    valid_run_hours = (0,)

    def latest_run(self) -> RunTime:
        """Most recent RTOFS 00Z run with f000 published. Walks up to 3 days back."""
        return walk_back_for_run(
            self.valid_run_hours,
            self._run_has_f000,
            max_steps_back=3,
            step_back_h=24,
        )

    def _run_has_f000(self, dt: datetime) -> bool:
        params = {
            "file": "rtofs_glo_2ds_f000_prog.grib2",
            "dir": f"/rtofs.{dt.strftime('%Y%m%d')}",
        }
        try:
            return httpx.head(_FILTER_URL, params=params, timeout=15.0).status_code == 200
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
                f"NoaaRtofs does not provide: {sorted(v.value for v in unsupported)}"
            )
        run_dir = out_dir / self.name / run.folder() / bbox.folder_name()
        run_dir.mkdir(parents=True, exist_ok=True)

        sorted_variables = tuple(sorted(variables, key=lambda v: v.value))
        var_label = "+".join(v.value for v in sorted_variables)
        var_names = sorted({_VAR_MAP[v] for v in sorted_variables})

        files: list[FileSpec] = []
        for step in steps_h:
            params: dict[str, str] = {
                "file": f"rtofs_glo_2ds_f{step:03d}_prog.grib2",
                "dir": f"/rtofs.{run.to_datetime().strftime('%Y%m%d')}",
                "subregion": "",
                "leftlon": fmt_coord(bbox.west),
                "rightlon": fmt_coord(bbox.east),
                "toplat": fmt_coord(bbox.north),
                "bottomlat": fmt_coord(bbox.south),
                "lev_1_m_below_sea_level": "on",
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
