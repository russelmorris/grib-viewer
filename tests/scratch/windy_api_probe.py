"""Follow-up to windy_login_smoke.py: log in, then probe whether the
point-forecast API endpoint and ECMWF ENS model are reachable with the
session cookies.  Confirms feasibility of the Phase 2.2 design before any
implementation work begins.

Outputs to tests/scratch/_out/:
  - subscriptions.html / subscriptions.png   (subscription tier)
  - point_forecast_ecmwf.json                 (raw API response, ECMWF det)
  - point_forecast_ecmwf_ens.json             (raw API response, ECMWF ENS)
  - api_probe_log.txt
"""

from __future__ import annotations

import json
import os
import sys
import traceback
from pathlib import Path

OUT = Path(__file__).parent / "_out"
OUT.mkdir(exist_ok=True)
LOG_PATH = OUT / "api_probe_log.txt"
LOG = LOG_PATH.open("w", encoding="utf-8")


def log(msg: str) -> None:
    print(msg)
    LOG.write(msg + "\n")
    LOG.flush()


def main() -> int:
    user = os.environ.get("WINDY_USER")
    pwd = os.environ.get("WINDY_PASS")
    if not user or not pwd:
        log("ERROR: set WINDY_USER and WINDY_PASS env vars before running")
        return 4
    log(f"API probe — user={user!r}")

    try:
        from camoufox.sync_api import Camoufox
    except Exception as e:
        log(f"FAILED to import camoufox: {e}")
        return 2

    try:
        with Camoufox(headless=True, humanize=True) as browser:
            page = browser.new_page()
            ctx = page.context

            # Re-login (cleaner than reloading cookies for first probe).
            page.goto(
                "https://account.windy.com/", wait_until="domcontentloaded", timeout=45_000
            )
            page.wait_for_timeout(2500)
            page.locator("input[autocomplete='email']").first.fill(user)
            page.locator("input[type='password']").first.fill(pwd)
            page.locator("button[type='submit']").first.click()
            page.wait_for_timeout(4000)
            log(f"after login: url={page.url!r}, title={page.title()!r}")

            # 1) subscriptions tier.
            page.goto(
                "https://account.windy.com/subscriptions",
                wait_until="domcontentloaded", timeout=30_000,
            )
            page.wait_for_timeout(2500)
            page.screenshot(path=str(OUT / "subscriptions.png"))
            sub_html = page.content()
            (OUT / "subscriptions.html").write_text(sub_html[:200_000], encoding="utf-8")
            sub_text = page.locator("body").inner_text()[:5000]
            (OUT / "subscriptions.txt").write_text(sub_text, encoding="utf-8")
            log(f"subscriptions page text (first 800 chars):\n{sub_text[:800]}")

            # 2) Navigate to www.windy.com so subsequent fetches happen from
            # that origin (account.windy.com fetches get CORS-blocked).
            log("navigating to https://www.windy.com/ (CORS origin) ...")
            page.goto(
                "https://www.windy.com/-31.95/115.86",
                wait_until="domcontentloaded", timeout=45_000,
            )
            page.wait_for_timeout(4000)
            page.screenshot(path=str(OUT / "main_map_logged_in.png"))
            log(f"  url={page.url!r}, title={page.title()!r}")

            # Sniff network: capture all backend requests for ~6s while we
            # interact with the map.  This lets us see what Windy's own JS
            # calls for ECMWF point data.
            captured: list[dict] = []
            def _on_req(req):
                u = req.url
                if any(host in u for host in (
                    "node.windy.com", "api.windy.com", "/forecast", "/point"
                )):
                    captured.append({
                        "url": u, "method": req.method,
                        "post_data": req.post_data[:500] if req.post_data else None,
                    })
            page.on("request", _on_req)
            # Click roughly center of map to open a forecast popup.
            try:
                page.mouse.click(640, 400)
                page.wait_for_timeout(3000)
                page.screenshot(path=str(OUT / "after_map_click.png"))
            except Exception as e:
                log(f"  map click failed: {e}")
            log(f"  captured {len(captured)} forecast-related requests")
            (OUT / "captured_requests.json").write_text(
                json.dumps(captured, indent=2), encoding="utf-8"
            )
            for c in captured[:20]:
                log(f"    {c['method']} {c['url']}")

            # 3) Probe likely endpoints from this (correct) origin.
            log("probing endpoints from www.windy.com origin ...")

            # The browser-internal endpoint Windy itself uses lives under
            # /node/forecast.  Hit it with the page's fetch so the cookies +
            # CSRF context come along.
            for endpoint, label in (
                ("https://node.windy.com/forecast/point/-31.95/115.86?model=ecmwf",
                 "ecmwf-det-node"),
                ("https://node.windy.com/forecast/point/-31.95/115.86?model=ecmwfWaves",
                 "ecmwf-waves-node"),
                ("https://node.windy.com/forecast/point/-31.95/115.86?model=ecmwfEns",
                 "ecmwf-ens-node"),
                ("https://api.windy.com/api/point-forecast/v2",
                 "public-api-v2"),
            ):
                try:
                    log(f"  GET {endpoint}")
                    resp = page.evaluate(f"""
                        async () => {{
                            const r = await fetch({json.dumps(endpoint)}, {{
                                method: 'GET',
                                credentials: 'include',
                                headers: {{ 'Accept': 'application/json' }},
                            }});
                            const text = await r.text();
                            return {{ status: r.status, body: text.slice(0, 8000) }};
                        }}
                    """)
                    log(f"    status={resp['status']}, body[0:300]={resp['body'][:300]!r}")
                    (OUT / f"probe_{label}.json").write_text(
                        json.dumps(resp, indent=2), encoding="utf-8"
                    )
                except Exception as e:
                    log(f"    failed: {e}")

            # Capture one real ECMWF point-forecast response for fixture use.
            # Replay an obfuscated URL we already captured during the click sniff.
            log("dumping real ECMWF point-forecast for fixture...")
            try:
                # The obfuscated point-forecast URL starts with the base64 of
                # "forecast" → "Zm9yZWNhc3Q".  That uniquely identifies it
                # among the many node.windy.com requests captured per page load.
                pf = next(
                    (c for c in captured
                     if "node.windy.com/Zm9yZWNhc3Q/" in (c.get("url") or "")),
                    None,
                )
                if pf is not None:
                    url = pf["url"]
                    log(f"  replaying captured PF URL (truncated): {url[:140]}...")
                    resp = page.evaluate(f"""
                        async () => {{
                            const r = await fetch({json.dumps(url)}, {{
                                method: 'GET', credentials: 'include',
                            }});
                            return {{ status: r.status, body: await r.text() }};
                        }}
                    """)
                    log(f"  PF status={resp['status']}, body bytes={len(resp['body'])}")
                    if resp["status"] == 200:
                        fixture_dir = Path(__file__).resolve().parents[1] / "fixtures" / "windy"
                        fixture_dir.mkdir(parents=True, exist_ok=True)
                        (fixture_dir / "point_forecast_sample.json").write_text(
                            resp["body"], encoding="utf-8"
                        )
                        log(f"  wrote fixture to {fixture_dir / 'point_forecast_sample.json'}")
                else:
                    log("  no node.windy.com forecast URL in captured list")
            except Exception as e:
                log(f"  PF capture failed: {e}")

            # Grab the cookies for design-doc reference.
            cookies = ctx.cookies()
            (OUT / "cookies_after_probe.json").write_text(
                json.dumps(cookies, indent=2), encoding="utf-8"
            )
            log(f"cookie names: {[c['name'] for c in cookies]}")
            return 0

    except Exception as e:
        log(f"EXCEPTION: {e}")
        log(traceback.format_exc())
        return 1


if __name__ == "__main__":
    code = main()
    LOG.close()
    sys.exit(code)
