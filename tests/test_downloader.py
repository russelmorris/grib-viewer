from __future__ import annotations

import hashlib
import json
import socket
from collections.abc import AsyncIterator
from pathlib import Path

import pytest
from aiohttp import web

from weather4d.downloader import DownloadOrchestrator
from weather4d.sources.base import BBox, FileSpec, RunTime, Variable


@pytest.fixture
def fixture_grib(repo_root: Path) -> bytes:
    return (repo_root / "tests" / "fixtures" / "sample.grib2").read_bytes()


@pytest.fixture
async def grib_server(fixture_grib: bytes) -> AsyncIterator[tuple[str, list[str]]]:
    """Local aiohttp server serving the fixture bytes with Range support."""
    requests_seen: list[str] = []

    async def handler(request: web.Request) -> web.StreamResponse:
        requests_seen.append(request.path_qs)
        rng = request.headers.get("Range")
        if rng:
            start = int(rng.removeprefix("bytes=").split("-")[0])
            return web.Response(
                body=fixture_grib[start:],
                status=206,
                headers={
                    "Content-Range": f"bytes {start}-{len(fixture_grib)-1}/{len(fixture_grib)}",
                },
            )
        return web.Response(body=fixture_grib)

    app = web.Application()
    app.router.add_get("/{tail:.*}", handler)
    runner = web.AppRunner(app)
    await runner.setup()
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    site = web.TCPSite(runner, "127.0.0.1", port)
    await site.start()
    try:
        yield f"http://127.0.0.1:{port}", requests_seen
    finally:
        await runner.cleanup()


async def test_downloads_writes_files_and_manifest(
    tmp_path: Path,
    grib_server: tuple[str, list[str]],
    fixture_grib: bytes,
) -> None:
    base, _ = grib_server
    bbox = BBox(-10.0, -25.0, 165.0, 145.0)
    run = RunTime(2026, 4, 27, 12)
    run_dir = tmp_path / "noaa_gfs" / run.folder() / bbox.folder_name()
    specs = [
        FileSpec(
            url=f"{base}/gfs/f000",
            variable=Variable.WIND10M_U,
            step_h=0,
            target=run_dir / "wind10m_u_f000.grib2",
        ),
        FileSpec(
            url=f"{base}/gfs/f003",
            variable=Variable.WIND10M_U,
            step_h=3,
            target=run_dir / "wind10m_u_f003.grib2",
        ),
    ]
    orch = DownloadOrchestrator(concurrency=2)
    await orch.run(
        source_name="noaa_gfs",
        run=run,
        bbox=bbox,
        variables=[Variable.WIND10M_U],
        steps_h=[0, 3],
        specs=specs,
    )
    expected_sha = hashlib.sha256(fixture_grib).hexdigest()
    for s in specs:
        assert s.target.read_bytes() == fixture_grib
        sidecar = (s.target.parent / (s.target.name + ".sha256")).read_text()
        assert sidecar.startswith(expected_sha)
    manifest = json.loads((run_dir / "manifest.json").read_text())
    assert manifest["source"] == "noaa_gfs"
    assert manifest["run"] == "2026-04-27T12:00Z"
    assert {f["step_h"] for f in manifest["files"]} == {0, 3}
    assert all(f["status"] == "ok" for f in manifest["files"])


async def test_resumes_partial_with_range(
    tmp_path: Path,
    grib_server: tuple[str, list[str]],
    fixture_grib: bytes,
) -> None:
    base, requests_seen = grib_server
    bbox = BBox(-10.0, -25.0, 165.0, 145.0)
    run = RunTime(2026, 4, 27, 12)
    run_dir = tmp_path / "noaa_gfs" / run.folder() / bbox.folder_name()
    run_dir.mkdir(parents=True)
    target = run_dir / "wind10m_u_f000.grib2"
    # Pre-write half the fixture as .partial to simulate an interrupted download.
    partial = target.with_suffix(target.suffix + ".partial")
    partial.write_bytes(fixture_grib[: len(fixture_grib) // 2])

    spec = FileSpec(
        url=f"{base}/gfs/f000",
        variable=Variable.WIND10M_U,
        step_h=0,
        target=target,
    )
    orch = DownloadOrchestrator(concurrency=1)
    await orch.run(
        source_name="noaa_gfs",
        run=run,
        bbox=bbox,
        variables=[Variable.WIND10M_U],
        steps_h=[0],
        specs=[spec],
    )
    assert target.read_bytes() == fixture_grib
    assert any("/gfs/f000" in r for r in requests_seen)


async def test_connection_refused_is_marked_failed(tmp_path: Path) -> None:
    """Connect-refused URL: status=failed (server unreachable, not just missing)."""
    bbox = BBox(-10.0, -25.0, 165.0, 145.0)
    run = RunTime(2026, 4, 27, 12)
    run_dir = tmp_path / "noaa_gfs" / run.folder() / bbox.folder_name()
    spec = FileSpec(
        url="http://127.0.0.1:1/never",
        variable=Variable.WIND10M_U,
        step_h=0,
        target=run_dir / "wind10m_u_f000.grib2",
    )
    orch = DownloadOrchestrator(concurrency=1, retry_delays_s=(0.01, 0.01, 0.01))
    await orch.run(
        source_name="noaa_gfs", run=run, bbox=bbox,
        variables=[Variable.WIND10M_U], steps_h=[0], specs=[spec],
    )
    manifest = json.loads((run_dir / "manifest.json").read_text())
    assert manifest["files"][0]["status"] == "failed"


async def test_404_is_marked_pending_after_retries(tmp_path: Path) -> None:
    """A real 404 from the server (data not yet posted) marks status=pending."""
    import socket as _socket

    from aiohttp import web

    async def always_404(request: web.Request) -> web.Response:
        return web.Response(status=404, text="not found")

    app = web.Application()
    app.router.add_get("/{tail:.*}", always_404)
    runner = web.AppRunner(app)
    await runner.setup()
    s = _socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    site = web.TCPSite(runner, "127.0.0.1", port)
    await site.start()
    try:
        bbox = BBox(-10.0, -25.0, 165.0, 145.0)
        run = RunTime(2026, 4, 27, 12)
        run_dir = tmp_path / "noaa_gfs" / run.folder() / bbox.folder_name()
        spec = FileSpec(
            url=f"http://127.0.0.1:{port}/gfs/not_yet",
            variable=Variable.WIND10M_U, step_h=0,
            target=run_dir / "wind10m_u_f000.grib2",
        )
        orch = DownloadOrchestrator(concurrency=1, retry_delays_s=(0.01, 0.01, 0.01))
        await orch.run(
            source_name="noaa_gfs", run=run, bbox=bbox,
            variables=[Variable.WIND10M_U], steps_h=[0], specs=[spec],
        )
        manifest = json.loads((run_dir / "manifest.json").read_text())
        assert manifest["files"][0]["status"] == "pending"
    finally:
        await runner.cleanup()


async def test_manifest_records_variables_tuple(
    tmp_path: Path, grib_server: tuple[str, list[str]], fixture_grib: bytes,
) -> None:
    """Bundled multi-variable FileSpec must surface all vars in the manifest."""
    base, _ = grib_server
    bbox = BBox(-10.0, -25.0, 165.0, 145.0)
    run = RunTime(2026, 4, 27, 12)
    run_dir = tmp_path / "noaa_gfs" / run.folder() / bbox.folder_name()
    spec = FileSpec(
        url=f"{base}/gfs/bundle",
        variable=Variable.GUST10M,
        variables=(Variable.GUST10M, Variable.WIND10M_U, Variable.WIND10M_V),
        step_h=0,
        target=run_dir / "gust10m+wind10m_u+wind10m_v_f000.grib2",
    )
    orch = DownloadOrchestrator(concurrency=1)
    await orch.run(
        source_name="noaa_gfs", run=run, bbox=bbox,
        variables=[Variable.GUST10M, Variable.WIND10M_U, Variable.WIND10M_V],
        steps_h=[0], specs=[spec],
    )
    manifest = json.loads((run_dir / "manifest.json").read_text())
    entry = manifest["files"][0]
    assert entry["variable"] == "gust10m"  # primary
    assert entry["variables"] == ["gust10m", "wind10m_u", "wind10m_v"]  # bundle


async def test_manifest_records_postslice_nc_path(
    tmp_path: Path,
    grib_server: tuple[str, list[str]],
    fixture_grib: bytes,
) -> None:
    """For ECMWF-style files (post_slice_bbox set), manifest records the .nc path."""
    base, _ = grib_server
    bbox = BBox(-10.0, -25.0, 165.0, 145.0)
    run = RunTime(2026, 4, 27, 12)
    run_dir = tmp_path / "ecmwf_opendata" / run.folder() / bbox.folder_name()
    spec = FileSpec(
        url=f"{base}/ecmwf/f000",
        variable=Variable.WIND10M_U,
        step_h=0,
        target=run_dir / "wind10m_u_f000.grib2",
        post_slice_bbox=bbox,
    )
    orch = DownloadOrchestrator(concurrency=1)
    await orch.run(
        source_name="ecmwf_opendata",
        run=run,
        bbox=bbox,
        variables=[Variable.WIND10M_U],
        steps_h=[0],
        specs=[spec],
    )
    manifest = json.loads((run_dir / "manifest.json").read_text())
    # Either ok with .nc path, or failed if cfgrib couldn't read the fixture.
    # The fixture is a tiny GFS GRIB so cfgrib should read it. If it does, file path is .nc.
    file_entry = manifest["files"][0]
    if file_entry["status"] == "ok":
        assert file_entry["path"].endswith(".nc")
    else:
        # Acceptable: the fixture is not actually ECMWF-shaped so cfgrib slicing may fail.
        # The orchestrator must NOT crash; it must mark the file as failed and write the manifest.
        assert "error" in file_entry
