"""Copernicus Marine global currents — analysis + forecast, surface."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

from .base import BBox, FileSpec, GribSource, RunTime, Variable

# Global Ocean Physics Analysis & Forecast, surface currents, 6-hourly instantaneous.
# 1/12° resolution, ~10-day forecast horizon.
_DATASET_ID = "cmems_mod_glo_phy-cur_anfc_0.083deg_PT6H-i"

_VAR_MAP: dict[Variable, str] = {
    Variable.U_CURRENT: "uo",
    Variable.V_CURRENT: "vo",
}


class CopernicusCmems(GribSource):
    """Copernicus CMEMS global ocean surface currents (analysis + forecast).

    Note on `latest_run`: it always anchors to today's 00Z. CMEMS analysis
    ingests daily around 12 UTC, so calling this before 12 UTC returns
    today's 00Z label but the actual data may not yet include the current
    day. The label is consistent across the day and valid for subsetting;
    do not infer real-time analysis currency from it.

    Note on bundled files: `list_files` returns ONE FileSpec covering the
    full time range from min(steps_h) to max(steps_h) — CMEMS subset() is
    range-based, not per-step. T11's manifest writer treats this as a
    single entry; downstream tools that need per-step records must inspect
    the NetCDF time dimension directly.
    """

    name = "copernicus_cmems"
    supported_variables = frozenset(_VAR_MAP)
    max_horizon_h = 240  # 10-day forecast for this dataset
    valid_step_intervals_h = (6,)
    valid_run_hours = (0,)

    def latest_run(self) -> RunTime:
        # CMEMS analysis updates daily ~12:00 UTC. Use today's 00Z as the run anchor.
        now = datetime.now(UTC)
        return RunTime(now.year, now.month, now.day, 0)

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
                f"CopernicusCmems does not provide: {sorted(v.value for v in unsupported)}"
            )
        run_dir = out_dir / self.name / run.folder() / bbox.folder_name()
        run_dir.mkdir(parents=True, exist_ok=True)

        sorted_variables = tuple(sorted(variables, key=lambda v: v.value))
        var_label = "+".join(v.value for v in sorted_variables)
        cmems_vars = [_VAR_MAP[v] for v in sorted_variables]

        start = run.to_datetime() + timedelta(hours=min(steps_h))
        end = run.to_datetime() + timedelta(hours=max(steps_h))
        target = run_dir / f"{var_label}_f{min(steps_h):03d}-f{max(steps_h):03d}.nc"
        request = {
            "dataset_id": _DATASET_ID,
            "variables": cmems_vars,
            "minimum_longitude": bbox.west,
            "maximum_longitude": bbox.east,
            "minimum_latitude": bbox.south,
            "maximum_latitude": bbox.north,
            "minimum_depth": 0.0,
            "maximum_depth": 1.0,
            "start_datetime": start.strftime("%Y-%m-%dT%H:%M:%S"),
            "end_datetime": end.strftime("%Y-%m-%dT%H:%M:%S"),
        }
        return [
            FileSpec(
                url=f"cmems://{_DATASET_ID}",
                variable=sorted_variables[0],
                variables=sorted_variables,
                step_h=min(steps_h),
                target=target,
                cmems_request=request,
            )
        ]
