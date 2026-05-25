"""Capture Windy creds once, then brute-force a list of plausible wave-model
URL segments. Report which return 200 with wave-shaped data."""
from __future__ import annotations

import base64
import json
import os
import sys
from base64 import urlsafe_b64decode, urlsafe_b64encode
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import httpx

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))


def b64url(s: str) -> str:
    return urlsafe_b64encode(s.encode("utf-8")).decode("ascii").rstrip("=")


def build_url(*, model: str, lat: float, lon: float, refTime: str,
              token2: str, uid: str, v: str, poc: str) -> str:
    seg1 = b64url("forecast")
    seg2 = b64url(model)
    seg3 = b64url(f"point/{model}/v2.9/{lat:.3f}/{lon:.3f}")
    q = (f"extended=true&refTime={refTime}&source=detail&step=3"
         f"&pr=0&sc=0&token2={token2}&uid={uid}&v={v}&poc={poc}")
    return f"https://node.windy.com/{seg1}/{seg2}/{seg3}/{b64url(q)}"


def parse_body(body: bytes) -> dict | None:
    if not body:
        return None
    try:
        return json.loads(body)
    except Exception:
        pass
    try:
        pad = b"=" * (-len(body) % 4)
        return json.loads(urlsafe_b64decode(body + pad))
    except Exception:
        return None


def main() -> None:
    user = os.environ["WINDY_USER"]
    pwd = os.environ["WINDY_PASS"]

    # First: capture live creds via the existing direct-fetch capture.
    from weather4d.sources.windy_direct import _capture_creds
    creds = _capture_creds(user, pwd)
    print(f"creds captured (refTime={creds['refTime']}, accept={creds['accept']})")

    cookies = {c["name"]: c["value"] for c in creds["cookies"]}
    headers = {
        "Accept": creds["accept"],
        "Origin": "https://www.windy.com",
        "Referer": "https://www.windy.com/",
        "User-Agent": creds.get("ua") or
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:135.0) Gecko/20100101 Firefox/135.0",
        "Accept-Language": "en-US,en;q=0.5",
    }

    # Test point: -30.0, 160.0 (offshore Australia, wave coverage area)
    candidates = [
        "ecmwfWaves",   # ECMWF wave model (most likely)
        "gfsWaves",     # GFS wave
        "ecmwfwave",
        "ecmwfwaves",
        "ECMWFWaves",
        "waves",
        "wave",
        "ecmwf-wave",
        "ecmwfWave",
    ]

    print("\nProbing wave-model URL segments:")
    with httpx.Client(cookies=cookies, headers=headers, timeout=15.0,
                      http2=False) as client:
        for model in candidates:
            url = build_url(model=model, lat=-30.0, lon=160.0,
                             refTime=creds["refTime"], token2=creds["token2"],
                             uid=creds["uid"], v=creds["v"], poc=creds["poc"])
            try:
                r = client.get(url)
            except httpx.HTTPError as e:
                print(f"  {model:18s}  HTTP error: {e}")
                continue
            obj = parse_body(r.content) if r.status_code == 200 else None
            keys = sorted(obj.get("data", {}).keys()) if obj else None
            ts_count = len(obj.get("data", {}).get("ts", [])) if obj else 0
            wave_fields = [k for k in (keys or []) if "wave" in k.lower() or k in
                           ("waves", "wavesDir", "wavesPeriod", "swh", "mwd", "mwp",
                            "wwaves", "wWavesDir", "swaves", "sWavesDir")]
            print(f"  {model:18s}  HTTP {r.status_code}  body={len(r.content):>6d}  ts={ts_count:>3d}  wave-fields={wave_fields}")
            if wave_fields and r.status_code == 200:
                print(f"    ALL DATA KEYS: {keys}")
                print(f"    HEADER       : {obj.get('header')}")


if __name__ == "__main__":
    main()
