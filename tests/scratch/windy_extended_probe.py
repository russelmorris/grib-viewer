"""Discover Windy's 14-day ECMWF ENS endpoint by driving the time scroller
to the far right and capturing the resulting network calls.

The standard detail-popup endpoint (`/forecast/ecmwf/point/ecmwf/v2.9/...`)
returns 48 timesteps × 3h = 6 days.  To get the +4-day extension we need to
either:
  (a) discover a different model_segment (e.g. "ecmwfEns") that returns
      the longer ensemble forecast, or
  (b) discover that the same endpoint returns more steps when refTime is
      further forward, or
  (c) see Windy serve a different URL pattern when the time scroller is
      past day 6.

Strategy: log in, navigate to www.windy.com, click on the map to open the
detail popup, then drag the time scroller all the way to the right.  Sniff
all node.windy.com traffic during that interaction.

Outputs to tests/scratch/_out/:
  - extended_captured.json       — all captured node.windy.com URLs (decoded paths)
  - extended_responses/<i>.json  — body of each unique-path response (base64-decoded)
  - extended_log.txt             — narrative
"""

from __future__ import annotations

import base64
import json
import os
import sys
import traceback
from pathlib import Path

OUT = Path(__file__).parent / "_out"
OUT.mkdir(exist_ok=True)
RESPS = OUT / "extended_responses"
RESPS.mkdir(exist_ok=True)
LOG_PATH = OUT / "extended_log.txt"
LOG = LOG_PATH.open("w", encoding="utf-8")


def log(msg: str) -> None:
    print(msg)
    LOG.write(msg + "\n")
    LOG.flush()


def _decode_path(url: str) -> str:
    """Best-effort base64-segment-by-segment decode of a node.windy.com URL."""
    if not url.startswith("https://node.windy.com/"):
        return url
    rest = url[len("https://node.windy.com/"):]
    parts = rest.split("/")
    decoded = []
    for p in parts:
        try:
            pad = "=" * (-len(p) % 4)
            decoded.append(base64.urlsafe_b64decode(p + pad).decode("utf-8"))
        except Exception:
            decoded.append(p)
    return "/".join(decoded)


def main() -> int:
    user = os.environ.get("WINDY_USER")
    pwd = os.environ.get("WINDY_PASS")
    if not user or not pwd:
        log("ERROR: set WINDY_USER and WINDY_PASS env vars")
        return 4

    log(f"extended-horizon probe — user={user!r}")

    try:
        from camoufox.sync_api import Camoufox
    except Exception as e:
        log(f"FAILED to import camoufox: {e}")
        return 2

    captured: list[dict] = []

    try:
        with Camoufox(headless=True, humanize=True) as browser:
            page = browser.new_page()

            # 1) login
            log("1) login via account.windy.com")
            page.goto(
                "https://account.windy.com/", wait_until="domcontentloaded", timeout=45_000
            )
            page.wait_for_timeout(2500)
            page.locator("input[autocomplete='email']").first.fill(user)
            page.locator("input[type='password']").first.fill(pwd)
            page.locator("button[type='submit']").first.click()
            page.wait_for_timeout(5000)
            log(f"   post-login: {page.url}")

            # 2) navigate to www.windy.com so subsequent fetches share the
            #    right CORS origin
            log("2) navigate to www.windy.com")
            page.goto(
                "https://www.windy.com/-31.95/115.86?-32.0,116.0,8",
                wait_until="domcontentloaded", timeout=45_000,
            )
            page.wait_for_timeout(4000)

            # 3) start sniffing every node.windy.com request
            def _on_req(req):
                u = req.url
                if "node.windy.com" not in u:
                    return
                captured.append({
                    "url": u,
                    "decoded": _decode_path(u),
                    "method": req.method,
                })

            page.on("request", _on_req)

            # 4) Click the map to open the detail popup (this is what shows
            #    a daily-forecast strip with a time scrubber).
            log("4) click map to open detail popup")
            try:
                page.mouse.click(640, 400)
                page.wait_for_timeout(3500)
                page.screenshot(path=str(OUT / "extended_after_click.png"))
            except Exception as e:
                log(f"   map click failed: {e}")

            # 5) Drag the bottom time-scroller all the way to the right.
            #    Windy renders the scrubber at the very bottom of the
            #    viewport.  Let's get the page size and try multiple
            #    interaction strategies.
            try:
                viewport = page.viewport_size
                log(f"5) viewport: {viewport}")
                if viewport:
                    w, h = viewport["width"], viewport["height"]

                    # Strategy A: drag the scrubber thumb (typically near the
                    # left edge of the bar at startup).  The bar is roughly
                    # at y ≈ h-32, spanning x = 200 to w-200.
                    log("   strategy A: drag scrubber from left to far right")
                    try:
                        page.mouse.move(220, h - 32)
                        page.mouse.down()
                        for step_x in range(220, w - 220, 60):
                            page.mouse.move(step_x, h - 32)
                            page.wait_for_timeout(80)
                        page.mouse.move(w - 220, h - 32)
                        page.mouse.up()
                        page.wait_for_timeout(4000)
                    except Exception as e:
                        log(f"   strategy A failed: {e}")

                    # Strategy B: click the rightmost area of the scrubber
                    # repeatedly to step forward.
                    log("   strategy B: click far-right of scrubber 8 times")
                    try:
                        for _ in range(8):
                            page.mouse.click(w - 240, h - 32)
                            page.wait_for_timeout(800)
                    except Exception as e:
                        log(f"   strategy B failed: {e}")

                    # Strategy C: keyboard right-arrow many times — Windy
                    # binds Right to "next timestep" in the map view.
                    log("   strategy C: keyboard right arrow 60 times (advances timestep)")
                    try:
                        page.locator("body").click()
                        for _ in range(60):
                            page.keyboard.press("ArrowRight")
                            page.wait_for_timeout(150)
                    except Exception as e:
                        log(f"   strategy C failed: {e}")

                    page.screenshot(path=str(OUT / "extended_after_scrub.png"))
            except Exception as e:
                log(f"5) viewport step failed: {e}")
                log(traceback.format_exc())

            page.remove_listener("request", _on_req)
            log(f"captured {len(captured)} node.windy.com requests")

            # 6) Save full capture list and summarise.
            (OUT / "extended_captured.json").write_text(
                json.dumps(captured, indent=2), encoding="utf-8"
            )

            # Group by decoded-path-prefix to find unique endpoints.
            seen_prefixes: dict[str, list[dict]] = {}
            for c in captured:
                # Use the first 3 decoded segments as the "endpoint signature"
                parts = c["decoded"].split("/")
                key = "/".join(parts[:3])
                seen_prefixes.setdefault(key, []).append(c)

            log("\n== unique endpoint signatures (first 3 decoded segments) ==")
            for key, items in sorted(seen_prefixes.items(),
                                     key=lambda kv: -len(kv[1])):
                log(f"  [{len(items):3d}x] {key}")
                # Show one example of the full decoded URL
                log(f"          example: {items[0]['decoded'][:200]}")

            # 7) For each endpoint that looks forecast-related, fetch one
            #    response body and save it for inspection.
            log("\n== fetching one body per forecast-looking endpoint ==")
            forecast_keys = [k for k in seen_prefixes if "forecast" in k]
            log(f"   forecast endpoints: {forecast_keys}")
            for i, key in enumerate(forecast_keys):
                example = seen_prefixes[key][0]
                url = example["url"]
                log(f"   [{i}] GET {key}")
                try:
                    resp = page.evaluate(f"""
                        async () => {{
                            const r = await fetch({json.dumps(url)}, {{
                                method: 'GET', credentials: 'include',
                            }});
                            return {{ status: r.status, body: await r.text() }};
                        }}
                    """)
                    if resp["status"] == 200:
                        body = resp["body"].strip()
                        # Try base64 decode for json
                        try:
                            pad = "=" * (-len(body) % 4)
                            decoded_json = json.loads(
                                base64.urlsafe_b64decode(body + pad)
                            )
                            n_ts = len(decoded_json.get("data", {}).get("ts", []))
                            model = decoded_json.get("header", {}).get("model")
                            log(f"     status=200, ts_count={n_ts}, model={model!r}")
                            (RESPS / f"{i}_{key.replace('/', '_')}.json").write_text(
                                json.dumps({
                                    "url": url,
                                    "decoded_path": example["decoded"],
                                    "n_timesteps": n_ts,
                                    "model": model,
                                    "header": decoded_json.get("header"),
                                    "data_keys": list(decoded_json.get("data", {}).keys())
                                              if isinstance(decoded_json.get("data"), dict)
                                              else [],
                                }, indent=2),
                                encoding="utf-8",
                            )
                        except Exception as e:
                            log(f"     status=200 but not base64+json: {e}, body[0:200]={body[:200]!r}")
                    else:
                        log(f"     status={resp['status']}, body[0:200]={resp['body'][:200]!r}")
                except Exception as e:
                    log(f"     fetch failed: {e}")

            return 0

    except Exception as e:
        log(f"EXCEPTION: {e}")
        log(traceback.format_exc())
        return 1


if __name__ == "__main__":
    code = main()
    LOG.close()
    sys.exit(code)
