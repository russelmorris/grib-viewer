"""Quick probe: connect to the existing Camoufox session via the cookies
file and capture every outgoing request domain to see where the dense
wind-field map tiles come from."""

from __future__ import annotations

import io
import json
import os
import sys
import time
from collections import Counter
from pathlib import Path

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

OUT = Path(__file__).parent / "_out"


def main():
    user = os.environ.get("WINDY_USER")
    pwd = os.environ.get("WINDY_PASS")
    if not user or not pwd:
        print("ERROR")
        return 4

    from camoufox.sync_api import Camoufox

    domains: Counter = Counter()
    paths: list[str] = []

    with Camoufox(headless=False, humanize=True) as browser:
        page = browser.new_page()

        page.goto("https://account.windy.com/", wait_until="domcontentloaded", timeout=45_000)
        page.wait_for_timeout(2500)
        page.locator("input[autocomplete='email']").first.fill(user)
        page.locator("input[type='password']").first.fill(pwd)
        page.locator("button[type='submit']").first.click()
        page.wait_for_timeout(5000)

        def _on_req(req):
            from urllib.parse import urlparse
            d = urlparse(req.url).netloc
            domains[d] += 1
            paths.append(req.url)

        page.on("request", _on_req)

        page.goto(
            "https://www.windy.com/-31.95/115.86?-32.0,116.0,7",
            wait_until="domcontentloaded", timeout=45_000,
        )
        page.wait_for_timeout(8000)
        # Click on the map to trigger forecast popup
        page.mouse.click(640, 360)
        page.wait_for_timeout(5000)

    print("=== domains by request count ===")
    for d, n in domains.most_common():
        print(f"  {n:5d}  {d}")

    print("\n=== sample path per non-windy.com domain ===")
    seen = set()
    from urllib.parse import urlparse
    for u in paths:
        d = urlparse(u).netloc
        if d not in seen:
            seen.add(d)
            print(f"  {d}: {u[:200]}")

    print("\n=== unique 1st-segment-after-host paths on node-style domains ===")
    by_segment: dict[str, set] = {}
    for u in paths:
        p = urlparse(u)
        if not p.netloc.endswith("windy.com"):
            continue
        seg = p.path.split("/", 2)[1] if p.path.startswith("/") else ""
        by_segment.setdefault(p.netloc, set()).add(seg)
    for d, segs in by_segment.items():
        print(f"  {d}: {sorted(segs)[:30]}")

    Path(OUT / "alldomain_capture.json").write_text(
        json.dumps({"domains": dict(domains), "paths": paths[:300]}, indent=2),
        encoding="utf-8"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
