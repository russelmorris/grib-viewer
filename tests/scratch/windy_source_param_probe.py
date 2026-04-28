"""Vary the `source` query param on Windy's point-forecast endpoint to find
the value that unlocks the full 15-day ENS-extended forecast.

The header field ``daysAvail: 15`` confirms the data is there; the response
length is governed by query params we haven't fully enumerated yet.
"""

from __future__ import annotations

import base64
import json
import os
import sys
import traceback
from pathlib import Path
from urllib.parse import quote

OUT = Path(__file__).parent / "_out"
OUT.mkdir(exist_ok=True)
LOG = (OUT / "source_probe_log.txt").open("w", encoding="utf-8")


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
        log("ERROR: set WINDY_USER / WINDY_PASS")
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

            # Land on www.windy.com to capture a token2.
            captured: list[str] = []

            def _on_req(req):
                u = req.url
                if "node.windy.com" in u and "token2=" in u:
                    import re
                    m = re.search(r"[?&]token2=([^&]+)", u)
                    if m:
                        captured.append(m.group(1))

            page.on("request", _on_req)
            page.goto(
                "https://www.windy.com/-31.95/115.86?-32.0,116.0,8",
                wait_until="domcontentloaded", timeout=45_000,
            )
            page.wait_for_timeout(4000)
            page.mouse.click(640, 360)
            page.wait_for_timeout(2500)
            page.remove_listener("request", _on_req)

            if not captured:
                log("FAILED to capture token2")
                return 3
            token2 = captured[0]
            log(f"token2 captured (len={len(token2)})")

            # Probe variants.  Same path; vary source / step / extra params.
            lat, lon = -31.950, 115.860
            run = "2026-04-27T12:00:00Z"
            base_path = f"point/ecmwf/v2.9/{lat:.3f}/{lon:.3f}"
            seg1 = _b64url("forecast")
            seg2 = _b64url("ecmwf")
            seg3 = _b64url(base_path)

            variants = [
                # Vary source values
                {"source": "detail",   "step": 3, "extended": "true"},
                {"source": "multi",    "step": 3, "extended": "true"},
                {"source": "mfa",      "step": 3, "extended": "true"},
                {"source": "table",    "step": 3, "extended": "true"},
                {"source": "tab",      "step": 3, "extended": "true"},
                {"source": "extended", "step": 3, "extended": "true"},
                {"source": "tab",      "step": 3, "extended": "true", "days": "15"},
                {"source": "detail",   "step": 6, "extended": "true"},
                {"source": "detail",   "step": 1, "extended": "true"},
                # No source param at all
                {"step": 3, "extended": "true"},
                # Try days param
                {"source": "detail", "step": 3, "extended": "true", "days": "15"},
                {"source": "detail", "step": 3, "extended": "true", "horizon": "15"},
                {"source": "detail", "step": 3, "extended": "true", "len": "15"},
            ]

            for i, params in enumerate(variants):
                qs = "&".join(f"{k}={v}" for k, v in params.items())
                qs += f"&refTime={run}&pr=0&sc=0&token2={token2}"
                seg4 = _b64url(qs)
                url = f"https://node.windy.com/{seg1}/{seg2}/{seg3}/{seg4}"

                params_summary = {k: v for k, v in params.items() if k != "extended"}
                log(f"\n[{i}] params={params_summary}")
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
                        try:
                            pad = "=" * (-len(body) % 4)
                            obj = json.loads(base64.urlsafe_b64decode(body + pad))
                            n_ts = len(obj.get("data", {}).get("ts", []))
                            hdr = obj.get("header", {})
                            log(f"   -> ts_count={n_ts}, daysAvail={hdr.get('daysAvail')}, "
                                f"step={hdr.get('step')}, model={hdr.get('model')}")
                        except Exception as e:
                            log(f"   -> 200 but decode fail: {e}")
                            log(f"      first 200 bytes: {body[:200]!r}")
                    else:
                        log(f"   -> status={resp['status']}, body[0:200]={resp['body'][:200]!r}")
                except Exception as e:
                    log(f"   -> fetch failed: {e}")

            return 0

    except Exception as e:
        log(f"EXCEPTION: {e}")
        log(traceback.format_exc())
        return 1


if __name__ == "__main__":
    code = main()
    LOG.close()
    sys.exit(code)
