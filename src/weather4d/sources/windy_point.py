"""Windy point-forecast source — URL builder + JWT helpers + per-waypoint fetcher.

Reverse-engineered from a live www.windy.com network capture on 2026-04-28.
The node service obfuscates paths with base64url segment-by-segment; the
query string is bundled into the 4th path segment (also base64url-encoded).
See the design doc at
docs/superpowers/specs/2026-04-28-weather4d-phase2.2-design.md for context.

This module is pure-Python (no network) for the URL/parser layer; the network
+ Camoufox auth lives in ``windy_session.py``.
"""

from __future__ import annotations

import base64
from datetime import datetime

_HOST = "https://node.windy.com"


def _b64url(s: str) -> str:
    """Base64url encode a string with no padding (Windy strips '=')."""
    return base64.urlsafe_b64encode(s.encode("utf-8")).decode("ascii").rstrip("=")


def _b64url_decode(s: str) -> str:
    """Inverse of ``_b64url`` — pads back to a multiple of 4."""
    pad = "=" * (-len(s) % 4)
    return base64.urlsafe_b64decode((s + pad).encode("ascii")).decode("utf-8")


def build_point_forecast_url(
    *,
    lat: float,
    lon: float,
    model_segment: str,
    version: str,
    run: datetime,
    token2: str,
    extended: bool = True,
    step: int = 3,
) -> str:
    """Construct the full obfuscated point-forecast URL for one waypoint.

    Path layout (decoded): ``forecast/<model>/point/<model>/<version>/<lat>/<lon>``
    Query (encoded inside seg4): ``extended, refTime, source=detail, step,
    pr=0, sc=0, token2``.
    """
    # Three decimal places mirrors the live capture. Windy uses signed numerics.
    lat_s = f"{lat:.3f}"
    lon_s = f"{lon:.3f}"

    seg1 = _b64url("forecast")
    seg2 = _b64url(model_segment)
    seg3_plain = f"point/{model_segment}/{version}/{lat_s}/{lon_s}"
    seg3 = _b64url(seg3_plain)

    run_iso = run.strftime("%Y-%m-%dT%H:%M:%SZ")
    query_plain = (
        f"extended={'true' if extended else 'false'}"
        f"&refTime={run_iso}"
        f"&source=detail"
        f"&step={step}"
        f"&pr=0&sc=0"
        f"&token2={token2}"
    )
    seg4 = _b64url(query_plain)

    return f"{_HOST}/{seg1}/{seg2}/{seg3}/{seg4}"


def decode_obfuscated_path(url: str) -> str:
    """Round-trip a built URL back to its plaintext form (for tests / logs)."""
    if not url.startswith(_HOST + "/"):
        raise ValueError(f"not a node.windy.com url: {url!r}")
    rest = url[len(_HOST) + 1:]
    parts = rest.split("/")
    decoded = []
    for p in parts:
        try:
            decoded.append(_b64url_decode(p))
        except Exception:
            decoded.append(p)
    return "/".join(decoded)
