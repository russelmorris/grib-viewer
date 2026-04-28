"""Try multiple model_segment values to see which return more timesteps.
GFS at NOAA goes to 16 days; if Windy serves it at the same URL shape,
we'd get a usable horizon."""

from __future__ import annotations

import io
import json
import os
import sys
import traceback
from datetime import UTC, datetime
from pathlib import Path

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

OUT = Path(__file__).parent / "_out"
OUT.mkdir(exist_ok=True)
LOG = (OUT / "model_probe_log.txt").open("w", encoding="utf-8")


def log(msg: str):
    print(msg)
    LOG.write(msg + "\n")
    LOG.flush()


def main() -> int:
    user = os.environ.get("WINDY_USER")
    pwd = os.environ.get("WINDY_PASS")
    if not user or not pwd:
        log("ERROR")
        return 4

    here = Path(__file__).resolve()
    sys.path.insert(0, str(here.parents[2] / "src"))

    from weather4d.sources.windy_point import build_point_forecast_url
    from weather4d.sources.windy_session import WindySession

    try:
        with WindySession(username=user, password=pwd, headless=True,
                           cookies_path=Path(OUT) / "probe_cookies.json") as sess:
            sess.ensure_logged_in()
            log(f"token2 captured (len={len(sess.token2 or '')})")

            lat, lon = -31.950, 115.860
            run = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)

            # Try a portfolio of model segments + version combinations.
            combos = [
                ("ecmwf", "v2.9"),     # baseline
                ("gfs", "v2.9"),       # NOAA GFS 16d
                ("gfs", "v2.10"),
                ("gfs", "v3.0"),
                ("gfsWaves", "v2.9"),
                ("ecmwfWaves", "v2.9"),
                ("ecmwfHres", "v2.9"),
                ("ecmwfEns", "v2.9"),
                ("ens", "v2.9"),
                ("icon", "v2.9"),
                ("nems", "v2.9"),
                ("nam", "v2.9"),
            ]
            for model_seg, version in combos:
                url = build_point_forecast_url(
                    lat=lat, lon=lon,
                    model_segment=model_seg, version=version,
                    run=run, token2=sess.token2,
                )
                log(f"\n[{model_seg}/{version}]")
                try:
                    obj = sess.fetch_json(url)
                except Exception as e:
                    log(f"  fetch failed: {e}")
                    continue
                if not isinstance(obj, dict) or "data" not in obj:
                    log(f"  unexpected shape: {type(obj).__name__}, keys={list(obj.keys()) if isinstance(obj, dict) else None}")
                    continue
                ts = obj.get("data", {}).get("ts", [])
                hdr = obj.get("header", {})
                if ts:
                    span_h = (ts[-1]-ts[0])/3600000
                    log(f"  ts_count={len(ts)}  span={span_h:.1f}h ({span_h/24:.1f}d)  "
                        f"model={hdr.get('model')}  daysAvail={hdr.get('daysAvail')}")
                else:
                    log(f"  empty ts; header={hdr}")

        return 0
    except Exception as e:
        log(f"EXCEPTION: {e}")
        log(traceback.format_exc())
        return 1


if __name__ == "__main__":
    code = main()
    LOG.close()
    sys.exit(code)
