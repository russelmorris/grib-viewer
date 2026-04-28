"""Try several Windy URL hints to switch the active product to ECMWF ENS,
then click the map and sniff the resulting endpoint signature."""

from __future__ import annotations

import base64
import json
import os
import sys
import traceback
from pathlib import Path

OUT = Path(__file__).parent / "_out"
OUT.mkdir(exist_ok=True)
LOG_PATH = OUT / "ens_log.txt"
LOG = LOG_PATH.open("w", encoding="utf-8")


def log(msg: str) -> None:
    print(msg)
    LOG.write(msg + "\n")
    LOG.flush()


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
        log("ERROR: set WINDY_USER and WINDY_PASS")
        return 4

    try:
        from camoufox.sync_api import Camoufox
    except Exception as e:
        log(f"FAILED import: {e}")
        return 2

    # Try several URL hints for ECMWF ENS / extended forecast.
    # Real Windy URL conventions look like:
    #   /?ecmwf,2026-04-28-12,detail
    #   /?ecmwfEnsExt,...
    #   /-31.95,115.86,5,d:detail,p:ecmwfEns
    # We'll try a portfolio of forms and see what each triggers.
    candidates = [
        "https://www.windy.com/?ecmwfEns",
        "https://www.windy.com/?ecmwfEnsExt",
        "https://www.windy.com/?ecmwf,d:explore",
        "https://www.windy.com/-31.95/115.86?ecmwfEns",
        "https://www.windy.com/-31.95/115.86?ecmwfEnsExt",
        "https://www.windy.com/-31.95/115.86?d:ecmwfEnsExt,2026-04-28-12,detail",
    ]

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

            for i, url in enumerate(candidates):
                log(f"\n=== candidate {i}: {url} ===")
                captured: list[dict] = []

                def _on_req(req, captured=captured):
                    if "node.windy.com" in req.url:
                        captured.append({
                            "url": req.url,
                            "decoded": _decode_path(req.url),
                        })
                page.on("request", _on_req)

                try:
                    page.goto(url, wait_until="domcontentloaded", timeout=45_000)
                    page.wait_for_timeout(3500)
                    page.mouse.click(640, 360)
                    page.wait_for_timeout(3500)
                except Exception as e:
                    log(f"  navigate/click failed: {e}")
                finally:
                    page.remove_listener("request", _on_req)

                # Find unique forecast endpoint signatures.
                fc_paths = sorted({
                    "/".join(c["decoded"].split("/")[:5])
                    for c in captured
                    if "forecast" in c["decoded"]
                })
                log(f"  forecast endpoints: {fc_paths}")

                # For each unique forecast URL, fetch and report ts count.
                for c in captured:
                    if "/forecast/" not in c["decoded"] and "Zm9yZWNhc3Q" not in c["url"]:
                        continue
                    # Skip duplicates by decoded prefix
                    decoded = c["decoded"]
                    pfx = "/".join(decoded.split("/")[:6])
                    try:
                        resp = page.evaluate(f"""
                            async () => {{
                                const r = await fetch({json.dumps(c['url'])}, {{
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
                                model = obj.get("header", {}).get("model")
                                step = obj.get("header", {}).get("step")
                                log(f"  -> {pfx} ts_count={n_ts} model={model!r} step={step}")
                            except Exception as e:
                                log(f"  -> {pfx} status=200 decode fail: {e}")
                        else:
                            log(f"  -> {pfx} status={resp['status']}")
                    except Exception as e:
                        log(f"  -> fetch failed: {e}")
                    break  # only first per candidate

            return 0

    except Exception as e:
        log(f"EXCEPTION: {e}")
        log(traceback.format_exc())
        return 1


if __name__ == "__main__":
    code = main()
    LOG.close()
    sys.exit(code)
