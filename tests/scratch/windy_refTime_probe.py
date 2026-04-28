"""Vary refTime to confirm the endpoint paginates a 15-day forecast across
multiple 6-day windows.  If shifting refTime forward yields contiguous
later data, we can stitch 3 calls per waypoint to reach day 14+."""

from __future__ import annotations

import base64
import json
import os
import sys
import traceback
from datetime import UTC, datetime, timedelta
from pathlib import Path

OUT = Path(__file__).parent / "_out"
OUT.mkdir(exist_ok=True)
LOG = (OUT / "reftime_probe_log.txt").open("w", encoding="utf-8")


def log(msg: str):
    print(msg)
    LOG.write(msg + "\n")
    LOG.flush()


def _b64url(s: str) -> str:
    return base64.urlsafe_b64encode(s.encode("utf-8")).decode("ascii").rstrip("=")


def main() -> int:
    user = os.environ.get("WINDY_USER")
    pwd = os.environ.get("WINDY_PASS")
    if not user or not pwd:
        log("ERROR")
        return 4

    try:
        from camoufox.sync_api import Camoufox
    except Exception as e:
        log(f"FAILED import: {e}")
        return 2

    try:
        with Camoufox(headless=True, humanize=True) as browser:
            page = browser.new_page()

            log("login")
            page.goto("https://account.windy.com/", wait_until="domcontentloaded", timeout=45_000)
            page.wait_for_timeout(2500)
            page.locator("input[autocomplete='email']").first.fill(user)
            page.locator("input[type='password']").first.fill(pwd)
            page.locator("button[type='submit']").first.click()
            page.wait_for_timeout(5000)

            # Capture a real token2 by navigating to www.windy.com.
            captured: list[str] = []

            def _on_req(req):
                u = req.url
                # Look for an OBFUSCATED forecast URL — the token2 lives inside seg4
                if "node.windy.com/Zm9yZWNhc3Q/" in u:
                    # Decode seg4 to extract token2
                    rest = u.split("node.windy.com/", 1)[1]
                    parts = rest.split("/")
                    if len(parts) >= 4:
                        seg4 = parts[3]
                        try:
                            pad = "=" * (-len(seg4) % 4)
                            qs = base64.urlsafe_b64decode(seg4 + pad).decode("utf-8")
                            import re
                            m = re.search(r"[?&]?token2=([^&]+)", qs)
                            if m:
                                captured.append(m.group(1))
                        except Exception:
                            pass

            page.on("request", _on_req)
            page.goto(
                "https://www.windy.com/-31.95/115.86?-32.0,116.0,8",
                wait_until="domcontentloaded", timeout=45_000,
            )
            page.wait_for_timeout(4000)
            page.mouse.click(640, 360)
            page.wait_for_timeout(3500)
            page.remove_listener("request", _on_req)

            if not captured:
                log("FAILED to capture real token2 from obfuscated URL")
                return 3
            token2 = captured[0]
            log(f"token2 captured (len={len(token2)})")

            # Now probe with several refTime values.
            lat, lon = -31.950, 115.860
            now = datetime.now(UTC)
            run_base = now.replace(hour=0, minute=0, second=0, microsecond=0)

            # Six refTimes spanning -1 day through +14 days to see how the
            # endpoint paginates.
            ref_times = [
                run_base + timedelta(days=offset_d)
                for offset_d in [-1, 0, 1, 3, 6, 9, 12, 14]
            ]

            for i, run in enumerate(ref_times):
                run_iso = run.strftime("%Y-%m-%dT%H:%M:%SZ")
                base_path = f"point/ecmwf/v2.9/{lat:.3f}/{lon:.3f}"
                seg1 = _b64url("forecast")
                seg2 = _b64url("ecmwf")
                seg3 = _b64url(base_path)
                qs = (
                    f"extended=true&refTime={run_iso}"
                    f"&source=detail&step=3&pr=0&sc=0&token2={token2}"
                )
                seg4 = _b64url(qs)
                url = f"https://node.windy.com/{seg1}/{seg2}/{seg3}/{seg4}"

                log(f"\n[{i}] refTime={run_iso}")
                try:
                    resp = page.evaluate(f"""
                        async () => {{
                            const r = await fetch({json.dumps(url)}, {{
                                method: 'GET', credentials: 'include',
                            }});
                            return {{ status: r.status, body: await r.text() }};
                        }}
                    """)
                    if resp["status"] != 200:
                        log(f"   status={resp['status']}, body[0:200]={resp['body'][:200]!r}")
                        continue
                    body = resp["body"].strip()
                    pad = "=" * (-len(body) % 4)
                    obj = json.loads(base64.urlsafe_b64decode(body + pad))
                    ts = obj.get("data", {}).get("ts", [])
                    if ts:
                        first = datetime.fromtimestamp(ts[0]/1000, tz=UTC)
                        last = datetime.fromtimestamp(ts[-1]/1000, tz=UTC)
                        log(f"   ts_count={len(ts)}, range={first.strftime('%Y-%m-%d %H:%M')} → "
                            f"{last.strftime('%Y-%m-%d %H:%M')}, span={(ts[-1]-ts[0])/3600000:.1f}h")
                    else:
                        log(f"   ts_count=0")
                    hdr = obj.get("header", {})
                    log(f"   header.refTime={hdr.get('refTime')}, daysAvail={hdr.get('daysAvail')}")
                except Exception as e:
                    log(f"   fetch failed: {e}")

            return 0

    except Exception as e:
        log(f"EXCEPTION: {e}")
        log(traceback.format_exc())
        return 1


if __name__ == "__main__":
    code = main()
    LOG.close()
    sys.exit(code)
