"""Vary refTime via WindySession to see if shifting the run forward
yields contiguous later windows (so we can stitch 14 days)."""

from __future__ import annotations

import base64
import json
import os
import sys
import traceback
from datetime import UTC, datetime, timedelta
from pathlib import Path

# Force stdout to utf-8 on Windows
import io
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

OUT = Path(__file__).parent / "_out"
OUT.mkdir(exist_ok=True)
LOG = (OUT / "reftime_probe2_log.txt").open("w", encoding="utf-8")


def log(msg: str):
    print(msg)
    LOG.write(msg + "\n")
    LOG.flush()


def main() -> int:
    user = os.environ.get("WINDY_USER")
    pwd = os.environ.get("WINDY_PASS")
    if not user or not pwd:
        log("ERROR: set WINDY_USER / WINDY_PASS")
        return 4

    # Add project src to path
    here = Path(__file__).resolve()
    src = here.parents[2] / "src"
    sys.path.insert(0, str(src))

    from weather4d.sources.windy_point import build_point_forecast_url
    from weather4d.sources.windy_session import WindySession

    try:
        with WindySession(username=user, password=pwd, headless=True,
                           cookies_path=Path(OUT) / "probe_cookies.json") as sess:
            sess.ensure_logged_in()
            log(f"token2 captured (len={len(sess.token2 or '')})")

            lat, lon = -31.950, 115.860
            now = datetime.now(UTC)
            run_base = now.replace(hour=0, minute=0, second=0, microsecond=0)

            for offset_d in [0, 3, 6, 9, 12, 14]:
                run = run_base + timedelta(days=offset_d)
                url = build_point_forecast_url(
                    lat=lat, lon=lon,
                    model_segment="ecmwf", version="v2.9",
                    run=run, token2=sess.token2,
                )
                log(f"\nrefTime offset +{offset_d}d => {run.strftime('%Y-%m-%dT%H:%M:%SZ')}")
                try:
                    obj = sess.fetch_json(url)
                except Exception as e:
                    log(f"  fetch failed: {e}")
                    continue
                ts = obj.get("data", {}).get("ts", [])
                hdr = obj.get("header", {})
                if ts:
                    first = datetime.fromtimestamp(ts[0]/1000, tz=UTC)
                    last = datetime.fromtimestamp(ts[-1]/1000, tz=UTC)
                    span_h = (ts[-1]-ts[0])/3600000
                    log(f"  ts_count={len(ts)}  span={span_h:.1f}h "
                        f"first={first.strftime('%Y-%m-%d %H:%M')} "
                        f"last={last.strftime('%Y-%m-%d %H:%M')}")
                else:
                    log(f"  ts_count=0")
                log(f"  header.refTime={hdr.get('refTime')}  "
                    f"daysAvail={hdr.get('daysAvail')}  "
                    f"step={hdr.get('step')}")

        return 0
    except Exception as e:
        log(f"EXCEPTION: {e}")
        log(traceback.format_exc())
        return 1


if __name__ == "__main__":
    code = main()
    LOG.close()
    sys.exit(code)
