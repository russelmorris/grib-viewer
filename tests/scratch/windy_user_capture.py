"""Open Camoufox visibly with the user's session pre-authenticated, then
idle for up to 20 minutes while every node.windy.com request streams to
a JSONL file the controller can tail in real time.

The user's job:
1. Click on the map to open the detail popup.
2. Drag the time scrubber at the bottom all the way to the right (day 14).
3. Click on the map again at that future time.
4. Optionally interact with the right-hand multi-day forecast strip.

The script exits when:
- The sentinel file `tests/scratch/_out/STOP_CAPTURE` is created, OR
- 20 minutes have elapsed.
"""

from __future__ import annotations

import base64
import io
import json
import os
import sys
import time
import traceback
from pathlib import Path

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

OUT = Path(__file__).parent / "_out"
OUT.mkdir(exist_ok=True)
SENTINEL = OUT / "STOP_CAPTURE"
if SENTINEL.exists():
    SENTINEL.unlink()  # fresh run

JSONL = (OUT / "user_capture.jsonl").open("w", encoding="utf-8")


def _decode_path(url: str) -> str:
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
        print("ERROR: set WINDY_USER and WINDY_PASS")
        return 4

    try:
        from camoufox.sync_api import Camoufox
    except Exception as e:
        print(f"FAILED import: {e}")
        return 2

    counter = {"n": 0}
    MAX_MINUTES = 20

    try:
        with Camoufox(headless=False, humanize=True) as browser:
            page = browser.new_page()

            print("Step 1: logging in via account.windy.com (auto)...", flush=True)
            page.goto(
                "https://account.windy.com/", wait_until="domcontentloaded", timeout=45_000
            )
            page.wait_for_timeout(2500)
            page.locator("input[autocomplete='email']").first.fill(user)
            page.locator("input[type='password']").first.fill(pwd)
            page.locator("button[type='submit']").first.click()
            page.wait_for_timeout(5000)
            print(f"  logged in: {page.url}", flush=True)

            def _on_req(req):
                u = req.url
                if "node.windy.com" not in u:
                    return
                counter["n"] += 1
                rec = {
                    "n": counter["n"],
                    "url": u,
                    "decoded": _decode_path(u),
                    "ts": time.time(),
                }
                JSONL.write(json.dumps(rec) + "\n")
                JSONL.flush()
                # Brief stdout (sig only, with #count)
                sig = "/".join(rec["decoded"].split("/")[:3])
                short = rec["decoded"][:120]
                print(f"  [{counter['n']:4d}] {sig:32s}  {short}", flush=True)

            page.on("request", _on_req)

            print("Step 2: navigating to www.windy.com (Perth area).", flush=True)
            page.goto(
                "https://www.windy.com/-31.95/115.86?-32.0,116.0,7",
                wait_until="domcontentloaded", timeout=45_000,
            )
            page.wait_for_timeout(3500)

            print("", flush=True)
            print("==================================================================", flush=True)
            print(f"  BROWSER READY.  Capturing for up to {MAX_MINUTES} minutes.", flush=True)
            print("  Drag the time scrubber to day 14.  Click on the map there.", flush=True)
            print(f"  Stop early by `touch {SENTINEL}` (or just wait).", flush=True)
            print("==================================================================", flush=True)

            deadline = time.time() + MAX_MINUTES * 60
            while time.time() < deadline:
                if SENTINEL.exists():
                    print("(sentinel detected — closing)", flush=True)
                    break
                # Pump the browser event loop in 250ms slices.
                page.wait_for_timeout(250)

            page.remove_listener("request", _on_req)
            print(f"\n=== captured {counter['n']} requests; closing browser ===", flush=True)

        return 0
    except Exception as e:
        print(f"EXCEPTION: {e}", flush=True)
        print(traceback.format_exc(), flush=True)
        return 1
    finally:
        JSONL.close()


if __name__ == "__main__":
    sys.exit(main())
