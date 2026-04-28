"""Windy auth session — Camoufox-driven login + cookie/JWT lifecycle.

Exposes ``WindySession`` (context manager) for live use, plus a handful of
pure-logic helpers that are easy to unit-test."""

from __future__ import annotations

import base64
import json
import logging
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import platformdirs

log = logging.getLogger(__name__)


def _cookies_path() -> Path:
    return Path(platformdirs.user_config_dir("weather4d", appauthor=False)) / "windy_cookies.json"


# ---------- pure-logic helpers (covered by test_windy_session.py) ----------


def save_cookies(cookies: list[dict], path: Path | None = None) -> None:
    p = path or _cookies_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(cookies, indent=2), encoding="utf-8")


def load_cookies(path: Path | None = None) -> list[dict]:
    p = path or _cookies_path()
    if not p.exists():
        return []
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return []


def cookies_are_fresh(path: Path | None = None, *, max_age_hours: int = 24) -> bool:
    p = path or _cookies_path()
    if not p.exists():
        return False
    age_s = datetime.now(tz=timezone.utc).timestamp() - p.stat().st_mtime
    return age_s < max_age_hours * 3600


_TOKEN2_RE = re.compile(r"[?&]token2=([^&]+)")


def extract_token2_from_url(url: str) -> str | None:
    """Pull the ``token2`` query param out of a Windy node URL.  Returns None
    when absent."""
    m = _TOKEN2_RE.search(url)
    return m.group(1) if m else None


def decode_token2_payload(token2: str) -> dict[str, Any]:
    """Decode the JWT payload (middle segment); does NOT verify the signature."""
    parts = token2.split(".")
    if len(parts) != 3:
        raise ValueError(f"not a JWT: {token2[:20]}...")
    payload_b64 = parts[1]
    pad = "=" * (-len(payload_b64) % 4)
    raw = base64.urlsafe_b64decode((payload_b64 + pad).encode("ascii"))
    return json.loads(raw)


# ---------- live session (covered by test_windy_live.py) ----------


class WindySession:
    """Context manager owning a Camoufox browser + cookies + live token2.

    Usage::

        with WindySession(username="...", password="...") as sess:
            sess.ensure_logged_in()
            token = sess.token2  # JWT string, valid ~48h
            data = sess.fetch_json(url)  # cookies + windy.com origin attached

    """

    def __init__(self, *, username: str, password: str,
                 cookies_path: Path | None = None, headless: bool = True) -> None:
        self.username = username
        self.password = password
        self._cookies_path = cookies_path or _cookies_path()
        self._headless = headless
        self._cm = None
        self._browser = None
        self._page = None
        self.token2: str | None = None

    def __enter__(self) -> "WindySession":
        from camoufox.sync_api import Camoufox

        self._cm = Camoufox(headless=self._headless, humanize=True)
        self._browser = self._cm.__enter__()
        self._page = self._browser.new_page()

        # Restore cookies if fresh.
        if cookies_are_fresh(self._cookies_path):
            cookies = load_cookies(self._cookies_path)
            if cookies:
                try:
                    self._page.context.add_cookies(cookies)
                except Exception as e:
                    log.warning("add_cookies failed (probably stale schema): %s", e)

        return self

    def __exit__(self, *exc) -> None:
        try:
            if self._page is not None:
                cookies = self._page.context.cookies()
                save_cookies(cookies, self._cookies_path)
        except Exception as e:
            log.warning("save_cookies failed: %s", e)
        if self._cm is not None:
            self._cm.__exit__(*exc)

    def ensure_logged_in(self) -> None:
        """Land on www.windy.com and confirm the session is logged-in.
        If not, run the interactive login flow once."""
        page = self._require_page()
        page.goto("https://www.windy.com/", wait_until="domcontentloaded", timeout=45_000)
        page.wait_for_timeout(2500)
        body = page.locator("body").inner_text()
        if "Sign out" in body or "Premium" in body:
            self._capture_token2()
            return

        # Not logged in — go to account.windy.com (more reliable than the
        # in-app modal which depends on map JS being fully booted).
        log.info("not logged in; running login flow against account.windy.com")
        page.goto(
            "https://account.windy.com/", wait_until="domcontentloaded", timeout=45_000,
        )
        page.wait_for_timeout(2500)
        page.locator("input[autocomplete='email']").first.fill(self.username)
        page.locator("input[type='password']").first.fill(self.password)
        page.locator("button[type='submit']").first.click()
        page.wait_for_timeout(5000)
        # Bounce back to www.windy.com so subsequent fetches are same-origin.
        self._capture_token2()

    def _capture_token2(self) -> None:
        """Sniff one outgoing node.windy.com request to extract a live token2."""
        page = self._require_page()
        captured: list[str] = []

        def _on_req(req):
            tok = extract_token2_from_url(req.url)
            if tok:
                captured.append(tok)

        page.on("request", _on_req)
        try:
            page.goto(
                "https://www.windy.com/-31.95/115.86",
                wait_until="domcontentloaded", timeout=30_000,
            )
            page.wait_for_timeout(3500)
        finally:
            page.remove_listener("request", _on_req)
        if not captured:
            raise RuntimeError("could not capture token2 from windy.com requests")
        self.token2 = captured[0]
        log.info("captured token2 (length %d)", len(self.token2))

    def fetch_json(self, url: str) -> dict:
        """Issue a GET against ``url`` and return the parsed JSON.

        Uses ``httpx`` directly with cookies extracted from the Camoufox
        session, NOT the in-page ``fetch()`` API.  This is because browser
        fetch silently filters the magic ``Accept: application/json
        binary/hcacac$indd299`` header value (it's not a valid MIME), and
        WITHOUT that header the forecast endpoint returns only the truncated
        5.5-day window.  WITH that header (which Windy's own frontend emits
        from a non-fetch code path), the same URL returns the full 15-day
        timeseries.  Reverse-engineered from the live web app on 2026-04-28.

        Handles both raw-JSON and base64-wrapped JSON responses.
        """
        import httpx

        page = self._require_page()
        cookies = {c["name"]: c["value"] for c in page.context.cookies()}
        headers = {
            "Accept": "application/json binary/hcacac$indd299",
            "Accept-Language": "en-US,en;q=0.5",
            "Origin": "https://www.windy.com",
            "Referer": "https://www.windy.com/",
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:135.0) "
                "Gecko/20100101 Firefox/135.0"
            ),
        }
        with httpx.Client(cookies=cookies, headers=headers, timeout=30.0,
                           follow_redirects=False) as client:
            r = client.get(url)
        if r.status_code >= 400:
            raise RuntimeError(
                f"windy fetch {r.status_code}: {r.text[:200]}"
            )
        body = r.content.strip()
        try:
            return json.loads(body)
        except Exception:
            pad = b"=" * (-len(body) % 4)
            return json.loads(base64.urlsafe_b64decode(body + pad))

    def _require_page(self):
        if self._page is None:
            raise RuntimeError("WindySession used outside of context-manager")
        return self._page
