"""Phase-A passage downloader.

One call kicks off:
  - NOAA GFS atmospheric (0-384 h, 3 h cadence, U/V/gust/precip/CAPE)
  - NOAA GFS Wavewatch III (0-180 h, 3 h cadence, swh/mwd/mwp)
  - CMEMS surface currents (0-240 h, 6 h cadence, uo/vo)

Bbox is computed from the route's waypoints + a 10° margin in every
direction, with antimeridian-crossing detection so a Fiji→Hawaii route
doesn't get a 340°-wide box.

Output layout:
    <out_dir>/<route_stem>/<source.name>/<run_folder>/<bbox_folder>/...

Run-blocking from the caller's perspective; the viewer wraps it in a
QThread so the UI stays responsive.
"""
from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from .downloader import DownloadOrchestrator, FileResult
from .sources.base import BBox, FileSpec, GribSource, RunTime, Variable
from .sources.copernicus_cmems import CopernicusCmems
from .sources.ecmwf_opendata import (
    EcmwfOpenData, EcmwfOpenDataEnsAtm, EcmwfOpenDataEnsWave,
    EcmwfOpenDataWave,
    ens_atm_steps, ens_wave_steps, hres_atm_steps, hres_wave_steps,
)
from .sources.noaa_gfs import NoaaGfs
from .sources.noaa_gfswave import NoaaGfsWave
from .viewer.types import RouteFile

log = logging.getLogger(__name__)

ProgressCb = Callable[[str, dict], None]


def compute_route_bbox(route: RouteFile, *, margin_deg: float = 10.0) -> BBox:
    """Bbox = (min/max of waypoint lat/lon) ± margin in each direction.

    Lat clamps to [-90, 90]. Antimeridian-crossing is detected by checking
    whether the route's longitude span exceeds 180° — if so, we wrap the
    bbox via signed longitudes so ``east < west`` (the convention the
    project's BBox.crosses_antimeridian uses)."""
    if not route.waypoints:
        raise ValueError("route has no waypoints")
    lats = [wp.lat for wp in route.waypoints]
    lons = [wp.lon for wp in route.waypoints]

    south = max(-90.0, min(lats) - margin_deg)
    north = min(90.0, max(lats) + margin_deg)
    if north <= south:
        # Single-point degenerate route — guarantee a non-zero box.
        north = min(90.0, south + 0.5)

    lo_min, lo_max = min(lons), max(lons)
    span = lo_max - lo_min
    if span <= 180.0:
        west = lo_min - margin_deg
        east = lo_max + margin_deg
    else:
        # Route crosses the antimeridian — switch to "the short way" by
        # taking the rotation that makes (max - min) <= 180. In signed
        # longitudes, that's east = max-360, west = min, plus margin.
        west = max(-180.0, lo_min - margin_deg)  # actually the EASTERN-most
        east = min(180.0, lo_max + margin_deg) - 360.0  # the WESTERN-most across dateline
        # NOTE: the BBox convention is east < west when crossing, where
        # "east" is the eastern boundary in the [-180, 180] system. So we
        # need east_bound = the smaller signed value (after wrap), west_bound
        # = the larger signed value.
        west, east = lo_max - margin_deg, lo_min + margin_deg
        # Clamp to valid range while preserving wrap semantics.
        west = max(-180.0, min(180.0, west))
        east = max(-180.0, min(180.0, east))

    # Ensure non-zero width.
    if west == east:
        west = max(-180.0, west - 0.5)
        east = min(180.0, east + 0.5)

    # Final clamps for the non-crossing case.
    if not (lo_max - lo_min > 180.0):
        west = max(-180.0, west)
        east = min(180.0, east)

    return BBox(north=north, south=south, east=east, west=west)


def _gfs_atm_steps(horizon_h: int = 384) -> list[int]:
    """NOMADS GFS atmospheric publishes 1 h cadence to f120, then 3 h to f384.
    For a passage download we want 3 h granularity throughout — sufficient
    for chart-time interpolation, half the file count of 1 h."""
    if horizon_h <= 120:
        return list(range(0, horizon_h + 1, 3))
    return list(range(0, 121, 3)) + list(range(123, horizon_h + 1, 3))


def _gfs_wave_steps(horizon_h: int = 180) -> list[int]:
    return list(range(0, horizon_h + 1, 3))


def _cmems_steps(horizon_h: int = 240) -> list[int]:
    return list(range(0, horizon_h + 1, 6))


@dataclass
class _SourceJob:
    label: str  # human-readable
    source: GribSource
    variables: list[Variable]
    steps_h: list[int]


def _build_jobs() -> list[_SourceJob]:
    return [
        _SourceJob(
            label="GFS atmospheric",
            source=NoaaGfs(),
            variables=[
                Variable.WIND10M_U, Variable.WIND10M_V,
                Variable.GUST10M, Variable.PRECIP, Variable.CAPE,
            ],
            steps_h=_gfs_atm_steps(384),
        ),
        _SourceJob(
            label="GFS waves (Wavewatch III)",
            source=NoaaGfsWave(),
            variables=[Variable.HS, Variable.MWD, Variable.MWP],
            steps_h=_gfs_wave_steps(180),
        ),
        _SourceJob(
            label="ECMWF HRES atmospheric",
            source=EcmwfOpenData(),
            variables=[
                Variable.WIND10M_U, Variable.WIND10M_V,
                Variable.GUST10M, Variable.PRECIP,
                Variable.MSLP, Variable.TEMP2M,
            ],
            steps_h=hres_atm_steps(240),
        ),
        _SourceJob(
            label="ECMWF HRES waves (WAM)",
            source=EcmwfOpenDataWave(),
            variables=[Variable.HS, Variable.MWD, Variable.MWP],
            steps_h=hres_wave_steps(240),
        ),
        _SourceJob(
            label="ECMWF ENS atmospheric (mean, day 6-15)",
            source=EcmwfOpenDataEnsAtm(),
            variables=[
                Variable.WIND10M_U, Variable.WIND10M_V,
                Variable.MSLP, Variable.TEMP2M,
            ],
            steps_h=ens_atm_steps(144, 360),
        ),
        _SourceJob(
            label="ECMWF ENS waves (mean, day 6-15)",
            source=EcmwfOpenDataEnsWave(),
            variables=[Variable.HS, Variable.MWD, Variable.MWP],
            steps_h=ens_wave_steps(144, 360),
        ),
        _SourceJob(
            label="CMEMS surface currents",
            source=CopernicusCmems(),
            variables=[Variable.U_CURRENT, Variable.V_CURRENT],
            steps_h=_cmems_steps(240),
        ),
    ]


async def _run_one_job(
    *,
    job: _SourceJob,
    bbox: BBox,
    run: RunTime,
    out_dir: Path,
    progress_cb: ProgressCb | None,
    concurrency: int | None = None,
) -> tuple[str, list[FileResult]]:
    # ECMWF Open Data rate-limits aggressively at concurrency >= 4;
    # NOMADS handles 4 fine. CMEMS is single-stream by design. Pick a
    # sensible default per source.
    if concurrency is None:
        if job.source.name.startswith("ecmwf_"):
            concurrency = 2
        elif job.source.name == "copernicus_cmems":
            concurrency = 1
        else:
            concurrency = 4
    if progress_cb:
        progress_cb("source_started", {"label": job.label})
    specs = job.source.list_files(
        bbox=bbox, run=run, steps_h=job.steps_h,
        variables=job.variables, out_dir=out_dir,
    )

    completed = 0
    total = len(specs)
    # The orchestrator fires progress_cb per 64KB chunk, not per file. Dedup
    # via id(spec) and only count when the streaming reaches the file's
    # known size (or a chunk lands when total is unknown — both situations
    # produce one increment per file).
    seen_spec_ids: set[int] = set()

    def _on_file(spec: FileSpec, written: int, file_total: int | None) -> None:
        nonlocal completed
        key = id(spec)
        if key in seen_spec_ids:
            return
        if file_total is not None and written < file_total:
            return  # streaming, not done
        seen_spec_ids.add(key)
        completed += 1
        if progress_cb:
            progress_cb("file_done", {
                "label": job.label,
                "completed": completed,
                "total": total,
                "filename": spec.target.name,
            })

    orch = DownloadOrchestrator(
        concurrency=concurrency,
        # Default delays (60/120/240s) target "file not yet published" 404s.
        # NOMADS' rate-limit-induced 302s clear in seconds, so a much faster
        # retry profile keeps a single throttled file from stalling the
        # whole job.
        retry_delays_s=(5.0, 15.0, 30.0, 60.0),
        progress_cb=_on_file,
    )
    results = await orch.run(
        source_name=job.source.name,
        run=run,
        bbox=bbox,
        variables=job.variables,
        steps_h=job.steps_h,
        specs=specs,
    )
    if progress_cb:
        n_ok = sum(1 for r in results if r.status == "ok")
        progress_cb("source_done", {
            "label": job.label, "ok": n_ok, "total": total,
        })
    return job.label, results


async def _download_async(
    route: RouteFile,
    out_root: Path,
    *,
    enabled_jobs: set[str],
    progress_cb: ProgressCb | None,
) -> dict[str, list[FileResult]]:
    bbox = compute_route_bbox(route, margin_deg=10.0)
    if progress_cb:
        progress_cb("bbox", {"north": bbox.north, "south": bbox.south,
                              "east": bbox.east, "west": bbox.west})
    # One timestamped sub-folder per ⬇ click so each bundle is self-contained
    # and easy to delete/share. Format: `YYYYMMDD_HHMM_<route_stem>`.
    from datetime import datetime as _dt
    bundle_id = (
        _dt.now(tz=UTC).strftime("%Y%m%d_%H%M") + "_" + route.path.stem
    )
    bundle_dir = out_root / bundle_id
    bundle_dir.mkdir(parents=True, exist_ok=True)
    if progress_cb:
        progress_cb("bundle_dir", {"path": str(bundle_dir),
                                    "bundle_id": bundle_id})

    jobs = [j for j in _build_jobs() if j.label in enabled_jobs or not enabled_jobs]
    results: dict[str, list[FileResult]] = {}

    # Each source picks its own latest_run — they're independent timelines.
    for job in jobs:
        try:
            run = job.source.latest_run()
        except Exception as e:
            log.warning("[%s] latest_run failed: %s", job.label, e)
            if progress_cb:
                progress_cb("source_error", {"label": job.label, "error": str(e)})
            continue
        try:
            label, files = await _run_one_job(
                job=job, bbox=bbox, run=run, out_dir=bundle_dir,
                progress_cb=progress_cb,
            )
            results[label] = files
        except Exception as e:
            log.warning("[%s] download failed: %s", job.label, e)
            if progress_cb:
                progress_cb("source_error", {"label": job.label, "error": str(e)})

    # Write a bundle manifest summarising what landed.
    _write_bundle_manifest(bundle_dir, bundle_id, route, bbox, results)
    return results


# Need this for the timestamping above.
from datetime import UTC


def _write_bundle_manifest(
    bundle_dir: Path,
    bundle_id: str,
    route: RouteFile,
    bbox: BBox,
    results: dict[str, list[FileResult]],
) -> None:
    """Write `bundle.json` at the bundle root summarising every file that
    landed, grouped by source. The library scanner uses this to register
    the whole bundle as a single unit."""
    import json
    from datetime import datetime as _dt2

    sources: list[dict] = []
    for label, file_results in results.items():
        ok_paths = [
            str(fr.final_path)
            for fr in file_results if fr.status == "ok" and fr.final_path is not None
        ]
        sources.append({
            "label": label,
            "n_ok": len(ok_paths),
            "n_total": len(file_results),
            "files": ok_paths,
        })
    manifest = {
        "bundle_id": bundle_id,
        "created": _dt2.now(tz=UTC).isoformat(),
        "route_path": str(route.path),
        "route_label": route.label,
        "departure": route.departure.isoformat(),
        "eta": route.eta.isoformat(),
        "bbox": {
            "north": bbox.north, "south": bbox.south,
            "east": bbox.east, "west": bbox.west,
        },
        "sources": sources,
    }
    (bundle_dir / "bundle.json").write_text(
        json.dumps(manifest, indent=2), encoding="utf-8"
    )


def download_passage(
    route: RouteFile,
    out_root: Path,
    *,
    enabled_jobs: set[str] | None = None,
    progress_cb: ProgressCb | None = None,
) -> dict[str, list[FileResult]]:
    """Synchronous wrapper around the async orchestrator. ``enabled_jobs``
    accepts the set of human-readable source labels to run (None = all)."""
    return asyncio.run(_download_async(
        route, out_root,
        enabled_jobs=enabled_jobs or set(),
        progress_cb=progress_cb,
    ))


def list_job_labels() -> list[str]:
    return [j.label for j in _build_jobs()]
