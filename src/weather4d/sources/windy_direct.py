"""Direct Windy point-forecast fetcher — callable from the viewer.

Uses Camoufox (forced desktop Windows fingerprint) to:
  1. Log into Windy.
  2. Sniff one real outgoing /forecast/ request — capture token2, uid, v,
     poc, refTime AND the live Accept header (build-versioned magic that
     unlocks the long timeseries).
  3. Fetch every waypoint via httpx using the captured cookies + headers.
  4. Parse + write a NetCDF.

Public API (used by the viewer's QThread worker and by ``weather4d-fetch``):
    fetch_route_to_netcdf(gpx_path, *, on_progress=None) -> Path

Env: WINDY_USER, WINDY_PASS required.
"""
from __future__ import annotations

import logging
import os
import time
from base64 import urlsafe_b64decode, urlsafe_b64encode
from collections.abc import Callable
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

import httpx

from .windy_point import parse_point_forecast, write_route_forecast_nc
from ..viewer.gpx_io import parse_route

log = logging.getLogger(__name__)

THROTTLE_S = 0.25
TIMEOUT_S = 30.0
MAX_WAYPOINTS = 200

ProgressCb = Callable[[str, dict[str, Any]], None]


def _b64url(s: str) -> str:
    return urlsafe_b64encode(s.encode("utf-8")).decode("ascii").rstrip("=")


def _capture_creds(user: str, pwd: str, on_progress: ProgressCb | None = None) -> dict:
    """Spin up headless Camoufox with desktop-Windows fingerprint, log in,
    sniff the first outgoing forecast request to extract live token2 / uid /
    v / poc / refTime / Accept header. Returns creds dict + cookies."""
    from camoufox.sync_api import Camoufox
    from browserforge.fingerprints.generator import Screen

    captured: dict = {}
    forecast_b64 = _b64url("forecast")  # Windy paths are base64url-encoded.

    def _on_req(req):
        url = req.url
        if "node.windy.com" not in url:
            return
        parts = urlparse(url).path.lstrip("/").split("/")
        if not parts or parts[0] != forecast_b64:
            return
        try:
            last = url.rstrip("/").split("/")[-1]
            pad = "=" * (-len(last) % 4)
            plain = urlsafe_b64decode((last + pad).encode("ascii")).decode("utf-8")
        except Exception:
            return
        params = parse_qs(plain)
        tok = (params.get("token2") or [""])[0]
        if not tok or tok == "pending" or captured.get("token2"):
            return
        captured.update({
            "token2": tok,
            "uid": (params.get("uid") or [""])[0],
            "v": (params.get("v") or ["50.0.1"])[0],
            "poc": (params.get("poc") or ["5"])[0],
            "refTime": (params.get("refTime") or [""])[0],
            "accept": (req.headers.get("accept") or "application/json"),
            "ua": req.headers.get("user-agent") or "",
        })
        if on_progress:
            on_progress("creds", {"refTime": captured["refTime"]})
        log.info("captured creds (refTime=%s, accept=%s)",
                 captured["refTime"], captured["accept"])

    if on_progress:
        on_progress("login", {"stage": "starting Camoufox"})
    log.info("launching Camoufox (desktop Windows fingerprint)...")
    with Camoufox(
        headless=True,
        os="windows",
        humanize=False,
        screen=Screen(min_width=1920, max_width=1920,
                      min_height=1080, max_height=1080),
        window=(1920, 1080),
        locale="en-US",
    ) as browser:
        page = browser.new_page()
        page.on("request", _on_req)
        try:
            page.goto("https://account.windy.com/",
                      wait_until="domcontentloaded", timeout=60_000)
            page.wait_for_timeout(2500)
        except Exception as e:
            log.warning("account page load: %s", e)
        if on_progress:
            on_progress("login", {"stage": "submitting form"})
        try:
            page.locator("input[autocomplete='email']").first.fill(user, timeout=15_000)
            page.locator("input[type='password']").first.fill(pwd, timeout=15_000)
            page.locator("button[type='submit']").first.click(timeout=15_000)
            try:
                page.wait_for_function(
                    "() => !location.pathname.includes('/login')",
                    timeout=15_000,
                )
            except Exception:
                pass
            page.wait_for_timeout(2500)
        except Exception as e:
            log.warning("login: %s", e)
        if on_progress:
            on_progress("login", {"stage": "loading map"})
        try:
            page.goto("https://www.windy.com/-30.0/160.0",
                      wait_until="networkidle", timeout=60_000)
        except Exception as e:
            log.warning("windy goto: %s", e)
        # Wait for auto-fired forecast request to populate creds.
        for _ in range(20):
            if captured.get("token2"):
                break
            page.wait_for_timeout(1000)
        if not captured.get("token2"):
            # Fallback: click around to force a forecast request.
            for x, y in [(960, 540), (700, 400), (1100, 600), (800, 450),
                         (960, 700), (1200, 500), (600, 650)]:
                if captured.get("token2"):
                    break
                try:
                    page.mouse.click(x, y)
                except Exception:
                    pass
                page.wait_for_timeout(1500)
        page.wait_for_timeout(2000)
        cookies = page.context.cookies()

    if "token2" not in captured:
        raise RuntimeError(
            "Could not capture token2 from a live Windy request — login "
            "may have failed. Check WINDY_USER / WINDY_PASS."
        )
    captured["cookies"] = cookies
    return captured


def _fetch_one_model(*, model: str, label: str, waypoints: list[tuple[float, float]],
                     creds: dict, headers: dict, cookies: dict,
                     on_progress: ProgressCb | None,
                     stage_prefix: str) -> tuple[list[tuple[float, float, Any]], int, int]:
    """Fetch every waypoint for one Windy model. Returns (parsed, n_ok, n_err)."""
    parsed: list[tuple[float, float, Any]] = []
    n_ok = n_err = 0
    total = len(waypoints)
    with httpx.Client(cookies=cookies, headers=headers, timeout=TIMEOUT_S,
                      http2=False) as client:
        for i, (lat, lon) in enumerate(waypoints):
            url = _build_url_for_model(
                model=model, lat=lat, lon=lon, refTime=creds["refTime"],
                token2=creds["token2"], uid=creds["uid"],
                v=creds["v"], poc=creds["poc"],
            )
            try:
                r = client.get(url)
            except httpx.HTTPError as e:
                log.warning("[%s] wp[%d] http error: %s", label, i, e)
                n_err += 1
                time.sleep(THROTTLE_S)
                continue
            if r.status_code >= 400:
                if n_err < 3:
                    log.warning("[%s] wp[%d] HTTP %d: %s",
                                label, i, r.status_code, r.text[:200])
                n_err += 1
            else:
                try:
                    pf = parse_point_forecast(r.content)
                    parsed.append((lat, lon, pf))
                    n_ok += 1
                except Exception as e:
                    log.warning("[%s] wp[%d] parse error: %s", label, i, e)
                    n_err += 1
            if on_progress:
                on_progress(stage_prefix, {"total": total, "done": i + 1,
                                            "ok": n_ok, "err": n_err,
                                            "model": label})
            time.sleep(THROTTLE_S)
    return parsed, n_ok, n_err


def _build_url_for_model(*, model: str, lat: float, lon: float, refTime: str,
                          token2: str, uid: str, v: str, poc: str) -> str:
    seg1 = _b64url("forecast")
    seg2 = _b64url(model)
    seg3 = _b64url(f"point/{model}/v2.9/{lat:.3f}/{lon:.3f}")
    q = (
        f"extended=true&refTime={refTime}&source=detail&step=3"
        f"&pr=0&sc=0&token2={token2}&uid={uid}&v={v}&poc={poc}"
    )
    return f"https://node.windy.com/{seg1}/{seg2}/{seg3}/{_b64url(q)}"


def fetch_route_to_netcdf(
    gpx_path: Path,
    *,
    on_progress: ProgressCb | None = None,
    user: str | None = None,
    pwd: str | None = None,
    fetch_waves: bool = True,
) -> list[Path]:
    """Fetch Windy point-forecasts for every waypoint in ``gpx_path``.

    ALWAYS fetches the ECMWF wind/pressure/precip forecast (model=``ecmwf``).
    If ``fetch_waves`` is True (default), ALSO fetches ECMWF-WAM waves
    (model=``waves``) using the same Camoufox session.

    Writes one NetCDF per model under ``<gpx_dir>/_windy_cache/`` and returns
    the list of written paths.

    ``on_progress(stage, info)`` is called for UI updates. Stages:
        ``"login"`` (Camoufox boot/login),
        ``"creds"`` (token captured),
        ``"fetch_wind"`` / ``"fetch_waves"`` (per-waypoint progress),
        ``"write"`` / ``"done"`` (final).
    """
    user = user or os.environ.get("WINDY_USER")
    pwd = pwd or os.environ.get("WINDY_PASS")
    if not user or not pwd:
        raise RuntimeError("WINDY_USER / WINDY_PASS not set")

    route = parse_route(gpx_path)
    waypoints = [(wp.lat, wp.lon) for wp in route.waypoints]
    if len(waypoints) > MAX_WAYPOINTS:
        raise ValueError(
            f"refusing to fetch {len(waypoints)} waypoints (cap={MAX_WAYPOINTS})"
        )
    if on_progress:
        on_progress("fetch_wind", {"total": len(waypoints), "done": 0})
    log.info("parsed %d waypoints from %s", len(waypoints), gpx_path.name)

    creds = _capture_creds(user, pwd, on_progress=on_progress)

    cookies = {c["name"]: c["value"] for c in creds.get("cookies") or []}
    headers = {
        "User-Agent": creds.get("ua") or (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:135.0) "
            "Gecko/20100101 Firefox/135.0"
        ),
        "Accept": creds["accept"],
        "Origin": "https://www.windy.com",
        "Referer": "https://www.windy.com/",
        "Accept-Language": "en-US,en;q=0.5",
    }

    cache_dir = gpx_path.parent / "_windy_cache"
    cache_dir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []

    # --- ECMWF wind/pressure/precip ---
    parsed, n_ok, n_err = _fetch_one_model(
        model="ecmwf", label="wind", waypoints=waypoints,
        creds=creds, headers=headers, cookies=cookies,
        on_progress=on_progress, stage_prefix="fetch_wind",
    )
    if not parsed:
        raise RuntimeError(f"no wind waypoints parsed (errors: {n_err})")
    base_run = parsed[0][2].run
    out_wind = cache_dir / f"{gpx_path.stem}.{base_run.strftime('%Y%m%d_%H%MZ')}.ecmwf.nc"
    write_route_forecast_nc(out_wind, waypoint_forecasts=parsed,
                            run=base_run, model_label="ECMWF")
    log.info("wrote %s (%d waypoints, %d timesteps each, %d bytes)",
             out_wind, len(parsed), len(parsed[0][2].times),
             out_wind.stat().st_size)
    written.append(out_wind)

    # --- ECMWF-WAM waves ---
    if fetch_waves:
        if on_progress:
            on_progress("fetch_waves", {"total": len(waypoints), "done": 0})
        parsed_w, w_ok, w_err = _fetch_one_model(
            model="waves", label="waves", waypoints=waypoints,
            creds=creds, headers=headers, cookies=cookies,
            on_progress=on_progress, stage_prefix="fetch_waves",
        )
        if parsed_w:
            wave_run = parsed_w[0][2].run
            out_waves = cache_dir / f"{gpx_path.stem}.{wave_run.strftime('%Y%m%d_%H%MZ')}.waves.nc"
            write_route_forecast_nc(out_waves, waypoint_forecasts=parsed_w,
                                    run=wave_run, model_label="ECMWF-WAM")
            log.info("wrote %s (%d waypoints, %d timesteps each, %d bytes)",
                     out_waves, len(parsed_w), len(parsed_w[0][2].times),
                     out_waves.stat().st_size)
            written.append(out_waves)
        else:
            log.warning("no wave waypoints parsed (errors: %d) — skipping wave NC", w_err)

    if on_progress:
        on_progress("done", {"paths": [str(p) for p in written]})
    return written
