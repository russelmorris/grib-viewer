"""Probe citytile via httpx with cookies extracted from Camoufox session.
Camoufox's evaluate blocks TypedArray access; httpx has no such issue."""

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
    import httpx

    cookies_dict: dict[str, str] = {}
    token2: str = ""

    try:
        with WindySession(username=user, password=pwd, headless=True,
                           cookies_path=Path(OUT) / "probe_cookies.json") as sess:
            sess.ensure_logged_in()
            token2 = sess.token2 or ""
            for c in sess._page.context.cookies():
                cookies_dict[c["name"]] = c["value"]
            print(f"token2 len={len(token2)}, cookies={list(cookies_dict.keys())}")
    except Exception as e:
        print(f"session setup failed: {e}")
        traceback.print_exc()
        return 1

    run_iso = datetime.now(UTC).replace(
        hour=0, minute=0, second=0, microsecond=0
    ).strftime("%Y-%m-%dT%H:%M:%SZ")

    tiles = [
        (7, 105, 75),
        (7, 105, 76),
    ]

    headers = {
        "Accept": "*/*",
        "Origin": "https://www.windy.com",
        "Referer": "https://www.windy.com/",
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:135.0) "
            "Gecko/20100101 Firefox/135.0"
        ),
    }

    with httpx.Client(cookies=cookies_dict, headers=headers, http2=True,
                      timeout=30.0, follow_redirects=False) as client:
        for z, x, y in tiles:
            url = (
                f"https://node.windy.com/citytile/v1.0/ecmwf-hres/"
                f"{z}/{x}/{y}?hours=368&labelsVersion=v2.0"
                f"&refTime={run_iso}&step=3&pr=0&sc=0&token2={token2}"
            )
            print(f"\n=== tile z={z} x={x} y={y} ===")
            try:
                r = client.get(url)
            except Exception as e:
                print(f"  request failed: {e}")
                continue
            print(f"  status={r.status_code}  content-type={r.headers.get('content-type')!r}  "
                  f"content-encoding={r.headers.get('content-encoding')!r}  "
                  f"size={len(r.content)}")
            body = r.content
            fname = OUT / f"citytile_{z}_{x}_{y}.bin"
            fname.write_bytes(body)
            print(f"  saved {len(body)} bytes to {fname}")
            head = body[:64].hex(" ")
            print(f"  head[0:64]: {head}")
            # Identify
            if body[:2] == b"\x1f\x8b":
                import gzip
                d = gzip.decompress(body)
                print(f"  -> gzip; decoded={len(d)} bytes; head={d[:200]!r}")
            elif body[:4] in (b"\x78\x9c", b"\x78\xda"):
                import zlib
                d = zlib.decompress(body)
                print(f"  -> zlib; decoded={len(d)} bytes; head={d[:200]!r}")
            elif body[:1] == b"{":
                print(f"  -> json; head={body[:300]!r}")
            elif body[:1] == b"[":
                print(f"  -> json array; head={body[:300]!r}")
            else:
                # Maybe ascii base64?
                try:
                    import base64
                    s = body.decode("ascii", errors="strict").strip()
                    pad = "=" * (-len(s) % 4)
                    raw = base64.urlsafe_b64decode(s + pad)
                    print(f"  -> base64; decoded={len(raw)} bytes; head={raw[:200]!r}")
                    # Try if decoded is gzip / zlib / json
                    if raw[:2] == b"\x1f\x8b":
                        import gzip
                        dd = gzip.decompress(raw)
                        print(f"     decoded2(gzip): {len(dd)} bytes; head={dd[:200]!r}")
                except Exception as e:
                    print(f"  -> unknown ({e}); head={body[:120]!r}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
