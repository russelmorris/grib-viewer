"""Probe a single ECMWF-HRES citytile to see the response format.
Goal: figure out whether we can decode it client-side and extract a
15-day per-point forecast for any (lat, lon) within the tile."""

from __future__ import annotations

import io
import os
import sys
import traceback
from datetime import UTC, datetime
from pathlib import Path

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

OUT = Path(__file__).parent / "_out"
OUT.mkdir(exist_ok=True)


def main() -> int:
    user = os.environ.get("WINDY_USER")
    pwd = os.environ.get("WINDY_PASS")
    if not user or not pwd:
        print("ERROR")
        return 4

    here = Path(__file__).resolve()
    sys.path.insert(0, str(here.parents[2] / "src"))

    from weather4d.sources.windy_session import WindySession

    try:
        with WindySession(username=user, password=pwd, headless=True,
                           cookies_path=Path(OUT) / "probe_cookies.json") as sess:
            sess.ensure_logged_in()
            tok = sess.token2
            print(f"token2 captured (len={len(tok or '')})")

            run_iso = datetime.now(UTC).replace(
                hour=0, minute=0, second=0, microsecond=0
            ).strftime("%Y-%m-%dT%H:%M:%SZ")

            # Tile (z=7, x=105, y=75) covers roughly 115-117°E, 29-31°S
            # — let's also try y=76 which extends further south to include
            # Perth (~32°S).
            tiles = [
                (7, 105, 75),
                (7, 105, 76),
                (7, 104, 75),
                (5, 26, 18),  # zoomed-out tile — more area, fewer points
            ]
            for z, x, y in tiles:
                url = (
                    f"https://node.windy.com/citytile/v1.0/ecmwf-hres/"
                    f"{z}/{x}/{y}?hours=368&labelsVersion=v2.0"
                    f"&refTime={run_iso}&step=3&pr=0&sc=0&token2={tok}"
                )
                print(f"\n=== tile z={z} x={x} y={y} ===")
                # Use the page directly so we can get binary bytes (json.loads
                # would fail).  Hit the URL via fetch and base64-encode the
                # response body to ferry it back through page.evaluate.
                page = sess._require_page()
                try:
                    resp = page.evaluate(f"""
                        async () => {{
                            const r = await fetch({url!r}, {{
                                method: 'GET', credentials: 'include',
                            }});
                            const buf = await r.arrayBuffer();
                            const bytes = new Uint8Array(buf);
                            let bin = '';
                            for (let i = 0; i < bytes.byteLength; i++) {{
                                bin += String.fromCharCode(bytes[i]);
                            }}
                            return {{
                                status: r.status,
                                ct: r.headers.get('content-type'),
                                ce: r.headers.get('content-encoding'),
                                cl: r.headers.get('content-length'),
                                size: bytes.byteLength,
                                b64: btoa(bin),
                            }};
                        }}
                    """)
                except Exception as e:
                    print(f"  fetch failed: {e}")
                    continue
                print(f"  status={resp['status']}  content-type={resp['ct']!r}  "
                      f"content-encoding={resp['ce']!r}  size={resp['size']}")
                # Save body for offline inspection
                import base64
                body = base64.b64decode(resp["b64"])
                fname = OUT / f"citytile_{z}_{x}_{y}.bin"
                fname.write_bytes(body)
                print(f"  saved {len(body)} bytes to {fname}")
                # First 32 bytes hex
                head = body[:64].hex(" ")
                print(f"  head[0:64]: {head}")
                # Try to identify magic
                if body[:2] == b"\x1f\x8b":
                    print("  -> looks like gzip")
                    try:
                        import gzip
                        decoded = gzip.decompress(body)
                        print(f"     gunzipped: {len(decoded)} bytes")
                        print(f"     decoded head: {decoded[:200]!r}")
                    except Exception as e:
                        print(f"     gunzip failed: {e}")
                elif body[:1] == b"{":
                    print("  -> looks like JSON")
                    try:
                        import json as _json
                        obj = _json.loads(body)
                        print(f"     keys: {list(obj.keys())[:10]}")
                    except Exception as e:
                        print(f"     json failed: {e}")
                else:
                    # Try base64-decoded JSON wrap
                    try:
                        import base64 as _b
                        import json as _json
                        s = body.strip().decode("ascii")
                        pad = "=" * (-len(s) % 4)
                        obj = _json.loads(_b.urlsafe_b64decode(s + pad))
                        print(f"  -> base64 wrapped JSON; keys: {list(obj.keys())[:10]}")
                        if "data" in obj and isinstance(obj["data"], dict):
                            data_keys = list(obj["data"].keys())[:30]
                            print(f"     data keys: {data_keys}")
                            ts = obj["data"].get("ts", [])
                            print(f"     ts_count: {len(ts)}")
                    except Exception as e:
                        print(f"  -> unknown format ({e})")

        return 0

    except Exception as e:
        print(f"EXCEPTION: {e}")
        print(traceback.format_exc())
        return 1


if __name__ == "__main__":
    sys.exit(main())
