"""Pure-logic tests for WindySession — no Camoufox launch.

The session manager has two parts: cookie persistence (file IO, easy to test)
and the live-browser flow (covered by tests/sources/test_windy_live.py)."""

from __future__ import annotations

import json
import os
import time

from weather4d.sources.windy_session import (
    cookies_are_fresh,
    decode_token2_payload,
    extract_token2_from_url,
    save_cookies,
    load_cookies,
)


def test_save_and_load_cookies(tmp_path):
    cookies = [
        {"name": "_account_sid", "value": "abc", "domain": ".windy.com"},
        {"name": "GCLB", "value": "xyz", "domain": ".windy.com"},
    ]
    path = tmp_path / "windy_cookies.json"
    save_cookies(cookies, path)
    loaded = load_cookies(path)
    assert loaded == cookies


def test_load_cookies_missing_file_returns_empty(tmp_path):
    assert load_cookies(tmp_path / "nope.json") == []


def test_cookies_are_fresh_within_24h(tmp_path):
    path = tmp_path / "c.json"
    path.write_text(json.dumps([{"name": "x", "value": "y"}]))
    assert cookies_are_fresh(path, max_age_hours=24)


def test_cookies_are_fresh_too_old(tmp_path):
    path = tmp_path / "c.json"
    path.write_text(json.dumps([{"name": "x", "value": "y"}]))
    old = time.time() - 25 * 3600
    os.utime(path, (old, old))
    assert not cookies_are_fresh(path, max_age_hours=24)


def test_extract_token2_from_url():
    url = (
        "https://node.windy.com/forecast?token2=eyJhbGciOiJIUzI1NiJ9."
        "eyJzdWIiOiIxIn0.SflKxwRJSMeKKF2QT4fwpMeJf36POk6yJV_adQssw5c"
        "&other=stuff"
    )
    assert extract_token2_from_url(url) == (
        "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxIn0.SflKxwRJSMeKKF2QT4fwpMeJf36POk6yJV_adQssw5c"
    )


def test_extract_token2_absent():
    assert extract_token2_from_url("https://node.windy.com/x?foo=bar") is None


def test_decode_token2_payload():
    # eyJzdWJzY3JpcHRpb25UaWVycyI6WyJwcmVtaXVtIl19 = {"subscriptionTiers":["premium"]}
    token = (
        "header." + "eyJzdWJzY3JpcHRpb25UaWVycyI6WyJwcmVtaXVtIl19" + ".sig"
    )
    payload = decode_token2_payload(token)
    assert payload == {"subscriptionTiers": ["premium"]}
