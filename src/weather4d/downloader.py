"""Async download orchestrator: parallel httpx, range-resume, sha256, manifest."""

from __future__ import annotations

import asyncio
import hashlib
import json
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import httpx

from .sources.base import BBox, FileSpec, RunTime, Variable


@dataclass
class FileResult:
    spec: FileSpec
    status: str  # "ok" | "pending" | "failed"
    sha256: str | None
    error: str | None
    final_path: Path | None = None  # may differ from spec.target after ECMWF post-slice


class DownloadOrchestrator:
    """Drives parallel downloads, writes per-file sha256 sidecars and manifest.json."""

    def __init__(
        self,
        concurrency: int = 4,
        retry_delays_s: tuple[float, ...] = (60.0, 120.0, 240.0),
        progress_cb: Callable[[FileSpec, int, int | None], None] | None = None,
    ) -> None:
        self.concurrency = concurrency
        self.retry_delays_s = retry_delays_s
        self.progress_cb = progress_cb

    async def run(
        self,
        *,
        source_name: str,
        run: RunTime,
        bbox: BBox,
        variables: list[Variable],
        steps_h: list[int],
        specs: list[FileSpec],
    ) -> list[FileResult]:
        sem = asyncio.Semaphore(self.concurrency)
        async with httpx.AsyncClient(timeout=httpx.Timeout(300.0, connect=15.0)) as client:
            results = await asyncio.gather(
                *(self._download_one(client, sem, s) for s in specs),
                return_exceptions=False,
            )
        if specs:
            run_dir = specs[0].target.parent
            self._write_manifest(
                run_dir=run_dir,
                source_name=source_name,
                run=run,
                bbox=bbox,
                variables=variables,
                steps_h=steps_h,
                results=results,
            )
        return results

    async def _download_one(
        self, client: httpx.AsyncClient, sem: asyncio.Semaphore, spec: FileSpec
    ) -> FileResult:
        # CMEMS uses its own client — dispatch to a thread.
        if spec.cmems_request is not None:
            return await self._download_cmems(spec)

        async with sem:
            target = spec.target
            target.parent.mkdir(parents=True, exist_ok=True)
            partial = target.with_suffix(target.suffix + ".partial")
            last_err: Exception | None = None
            last_was_pending = False  # True if last failure was 404 (data not yet posted)
            for delay in (0.0,) + self.retry_delays_s:
                if delay:
                    await asyncio.sleep(delay)
                try:
                    return await self._stream_to_partial(client, spec, partial)
                except _Pending as e:
                    last_err = e
                    last_was_pending = True
                    continue
                except _Failed as e:
                    return FileResult(spec, "failed", None, str(e), final_path=None)
                except httpx.HTTPError as e:
                    last_err = e
                    last_was_pending = False
                    continue
            # Distinguish "the server keeps returning 404, file probably not yet
            # published" (pending — caller may want to retry later) from "the
            # server is down or the connection is broken" (failed).
            return FileResult(
                spec,
                "pending" if last_was_pending else "failed",
                None,
                str(last_err) if last_err else "exhausted",
                final_path=None,
            )

    async def _stream_to_partial(
        self, client: httpx.AsyncClient, spec: FileSpec, partial: Path
    ) -> FileResult:
        # ECMWF Open Data byte-range fetch path: download N small ranges
        # instead of the full file. Drops per-step bytes ~17×.
        if spec.byte_ranges:
            return await self._fetch_byte_ranges(client, spec, partial)
        target = spec.target
        existing = partial.stat().st_size if partial.exists() else 0
        headers = dict(spec.headers or {})
        if existing:
            headers["Range"] = f"bytes={existing}-"
        async with client.stream(
            "GET", spec.url, headers=headers, params=spec.params, follow_redirects=True
        ) as resp:
            if resp.status_code == 404:
                raise _Pending(f"404 {spec.url}")
            if resp.status_code in (401, 403):
                raise _Failed(f"auth {resp.status_code} {spec.url}")
            resp.raise_for_status()
            total_remaining = int(resp.headers.get("Content-Length", 0))
            total = (total_remaining + existing) or None
            mode = "ab" if existing else "wb"
            written = existing
            with partial.open(mode) as f:
                async for chunk in resp.aiter_bytes(chunk_size=64 * 1024):
                    f.write(chunk)
                    written += len(chunk)
                    if self.progress_cb:
                        self.progress_cb(spec, written, total)

        if spec.post_slice_bbox is not None:
            from .sources.ecmwf_opendata import postslice_to_netcdf

            partial.replace(target)
            try:
                final = postslice_to_netcdf(target, spec.post_slice_bbox)
            except Exception as e:
                # Don't leave an orphaned full-globe .grib2 on disk after a
                # post-slice failure — the manifest says failed but a partial
                # .grib2 lying around would mislead any tool inspecting the dir.
                target.unlink(missing_ok=True)
                msg = f"post-slice failed: {e!r}"
                return FileResult(spec, "failed", None, msg, final_path=None)
        else:
            partial.replace(target)
            final = target

        sha = _sha256(final)
        (final.parent / (final.name + ".sha256")).write_text(f"{sha}  {final.name}\n")
        return FileResult(spec, "ok", sha, None, final_path=final)

    async def _fetch_byte_ranges(
        self, client: httpx.AsyncClient, spec: FileSpec, partial: Path,
    ) -> FileResult:
        """Download just the GRIB messages identified by ``spec.byte_ranges``
        and concatenate them in offset-order into a single multi-message
        GRIB at ``spec.target``. Used for ECMWF Open Data where there is
        no server-side bbox or var-subset endpoint."""
        target = spec.target
        target.parent.mkdir(parents=True, exist_ok=True)
        # Sort ranges by offset so the resulting file is monotonic — sequential
        # cfgrib reads are slightly faster on a sorted file (fewer skips).
        ranges = sorted(spec.byte_ranges, key=lambda r: r[0])
        total_bytes = sum(length for _, length in ranges)

        # Fetch each range separately (could be parallel but they share the
        # same file URL so server-side throughput is the bottleneck either way).
        written = 0
        with partial.open("wb") as f:
            for offset, length in ranges:
                end = offset + length - 1
                headers = {"Range": f"bytes={offset}-{end}"}
                async with client.stream(
                    "GET", spec.url, headers=headers,
                    follow_redirects=True,
                ) as resp:
                    if resp.status_code == 404:
                        raise _Pending(f"404 {spec.url} byte-range {offset}-{end}")
                    if resp.status_code in (401, 403):
                        raise _Failed(f"auth {resp.status_code} {spec.url}")
                    if resp.status_code not in (200, 206):
                        raise httpx.HTTPStatusError(
                            f"unexpected {resp.status_code} on byte-range fetch",
                            request=resp.request, response=resp,
                        )
                    async for chunk in resp.aiter_bytes(chunk_size=64 * 1024):
                        f.write(chunk)
                        written += len(chunk)
                        if self.progress_cb:
                            self.progress_cb(spec, written, total_bytes)

        partial.replace(target)
        sha = _sha256(target)
        (target.parent / (target.name + ".sha256")).write_text(
            f"{sha}  {target.name}\n"
        )
        return FileResult(spec, "ok", sha, None, final_path=target)

    async def _download_cmems(self, spec: FileSpec) -> FileResult:
        import copernicusmarine

        from . import config

        creds = config.get_cmems_credentials()
        if not creds:
            return FileResult(
                spec, "failed", None, "missing CMEMS credentials", final_path=None
            )
        if spec.cmems_request is None:
            return FileResult(
                spec, "failed", None, "cmems_request is None", final_path=None
            )
        req = dict(spec.cmems_request)
        req["output_directory"] = str(spec.target.parent)
        req["output_filename"] = spec.target.name
        req["username"] = creds[0]
        req["password"] = creds[1]
        spec.target.parent.mkdir(parents=True, exist_ok=True)
        try:
            await asyncio.to_thread(copernicusmarine.subset, **req)
        except Exception as e:
            return FileResult(spec, "failed", None, repr(e), final_path=None)
        if not spec.target.exists():
            return FileResult(
                spec, "failed", None, "CMEMS subset produced no file", final_path=None
            )
        sha = _sha256(spec.target)
        (spec.target.parent / (spec.target.name + ".sha256")).write_text(
            f"{sha}  {spec.target.name}\n"
        )
        return FileResult(spec, "ok", sha, None, final_path=spec.target)

    def _write_manifest(
        self,
        *,
        run_dir: Path,
        source_name: str,
        run: RunTime,
        bbox: BBox,
        variables: list[Variable],
        steps_h: list[int],
        results: list[FileResult],
    ) -> None:
        manifest = {
            "source": source_name,
            "run": run.iso(),
            "bbox": {"n": bbox.north, "s": bbox.south, "e": bbox.east, "w": bbox.west},
            "variables": [v.value for v in variables],
            "steps_h": steps_h,
            "files": [
                {
                    "variable": r.spec.variable.value,
                    "variables": [v.value for v in (r.spec.variables or (r.spec.variable,))],
                    "step_h": r.spec.step_h,
                    "path": (r.final_path or r.spec.target).name,
                    "sha256": r.sha256,
                    "status": r.status,
                    "error": r.error,
                }
                for r in results
            ],
            "generated_at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        }
        run_dir.mkdir(parents=True, exist_ok=True)
        (run_dir / "manifest.json").write_text(json.dumps(manifest, indent=2))


class _Pending(Exception):
    pass


class _Failed(Exception):
    pass


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(64 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()
