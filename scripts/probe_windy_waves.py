"""Probe: navigate Camoufox to Windy with the waves layer active, click a
sea point, sniff the resulting /forecast/.../point/.../<lat>/<lon>/...
request to discover (a) the wave model segment name, (b) the response's
variable shape (which fields contain swh / mwd / mwp etc).
"""
from __future__ import annotations

import json
import os
import sys
from base64 import urlsafe_b64decode, urlsafe_b64encode
from pathlib import Path
from urllib.parse import parse_qs, urlparse

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))


def b64url_dec(s: str) -> str:
    pad = "=" * (-len(s) % 4)
    return urlsafe_b64decode((s + pad).encode("ascii")).decode("utf-8", errors="replace")


def b64url_enc(s: str) -> str:
    return urlsafe_b64encode(s.encode("utf-8")).decode("ascii").rstrip("=")


def main() -> None:
    user = os.environ["WINDY_USER"]
    pwd = os.environ["WINDY_PASS"]

    from camoufox.sync_api import Camoufox
    from browserforge.fingerprints.generator import Screen

    captured: list[dict] = []

    def on_resp(resp):
        url = resp.url
        if "node.windy.com" not in url:
            return
        try:
            parts = urlparse(url).path.lstrip("/").split("/")
            if len(parts) < 2:
                return
            seg0 = b64url_dec(parts[0])
            seg1 = b64url_dec(parts[1])
            if seg0 != "forecast":
                return
            # Decode last segment (query)
            q_plain = b64url_dec(parts[-1])
            params = parse_qs(q_plain)
            try:
                body = resp.body()
                ts_count = None
                data_keys = None
                try:
                    obj = json.loads(body)
                    ts_count = len(obj.get("data", {}).get("ts", []))
                    data_keys = sorted(obj.get("data", {}).keys())
                except Exception:
                    pass
                captured.append({
                    "model": seg1,
                    "url_decoded_path": "/".join(b64url_dec(p) if i < len(parts) - 1 else q_plain
                                                  for i, p in enumerate(parts)),
                    "ts_count": ts_count,
                    "data_keys": data_keys,
                    "body_len": len(body) if isinstance(body, bytes) else None,
                    "params": {k: v[0] if v else None for k, v in params.items()},
                })
            except Exception as e:
                captured.append({"error": str(e), "model": seg1})
        except Exception:
            pass

    with Camoufox(
        headless=True, os="windows", humanize=False,
        screen=Screen(min_width=1920, max_width=1920, min_height=1080, max_height=1080),
        window=(1920, 1080), locale="en-US",
    ) as browser:
        page = browser.new_page()
        page.on("response", on_resp)

        # Login
        page.goto("https://account.windy.com/", wait_until="domcontentloaded", timeout=60_000)
        page.wait_for_timeout(2500)
        try:
            page.locator("input[autocomplete='email']").first.fill(user, timeout=15_000)
            page.locator("input[type='password']").first.fill(pwd, timeout=15_000)
            page.locator("button[type='submit']").first.click(timeout=15_000)
            page.wait_for_function("() => !location.pathname.includes('/login')", timeout=15_000)
            page.wait_for_timeout(2500)
        except Exception as e:
            print(f"login warning: {e}")

        # Open Windy with the WAVES layer active and click a sea point.
        page.goto("https://www.windy.com/-30.000/160.000?waves",
                  wait_until="networkidle", timeout=60_000)
        page.wait_for_timeout(5000)
        # Click a sea point to summon point-forecast
        for x, y in [(960, 540), (700, 400), (1100, 600)]:
            page.mouse.click(x, y)
            page.wait_for_timeout(3000)
        # Try clicking a "Waves" detail tab if present
        try:
            page.locator("text=Waves").first.click(timeout=3000)
            page.wait_for_timeout(3500)
        except Exception:
            pass

    # Summary
    print(f"\n=== {len(captured)} forecast responses ===")
    by_model: dict[str, list] = {}
    for c in captured:
        by_model.setdefault(c.get("model", "?"), []).append(c)
    for m, items in sorted(by_model.items()):
        print(f"\n--- model: {m} ({len(items)} responses) ---")
        sample = items[0]
        print(f"  ts_count: {sample.get('ts_count')}")
        print(f"  data_keys: {sample.get('data_keys')}")
        print(f"  body_len: {sample.get('body_len')}")

    out = ROOT / "tmp" / "logs" / "wave_probe.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(captured, indent=2, default=str))
    print(f"\nfull dump -> {out}")


if __name__ == "__main__":
    main()
