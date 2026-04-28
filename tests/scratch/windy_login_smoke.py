"""Smoke test: can Camoufox reach windy.com without Cloudflare challenge,
and can it complete a login round-trip with the user's credentials?

Run:
  python tests/scratch/windy_login_smoke.py

Outputs:
  - tests/scratch/_out/01_landing.png         (page after first load)
  - tests/scratch/_out/02_login_form.png      (page with login dialog open)
  - tests/scratch/_out/03_after_submit.png    (page after submit)
  - tests/scratch/_out/cookies.json           (cookies if login succeeded)
  - tests/scratch/_out/log.txt                (everything we tried)

The script does NOT redistribute or cache forecast data — it only verifies
that auth works.  Credentials must be supplied via WINDY_USER / WINDY_PASS
env vars; the script aborts if they're missing.
"""

from __future__ import annotations

import json
import os
import sys
import traceback
from pathlib import Path

OUT = Path(__file__).parent / "_out"
OUT.mkdir(exist_ok=True)

LOG_PATH = OUT / "log.txt"
LOG = LOG_PATH.open("w", encoding="utf-8")


def log(msg: str) -> None:
    print(msg)
    LOG.write(msg + "\n")
    LOG.flush()


def main() -> int:
    user = os.environ.get("WINDY_USER")
    pwd = os.environ.get("WINDY_PASS")
    if not user or not pwd:
        log("ERROR: set WINDY_USER and WINDY_PASS env vars before running")
        return 4

    log(f"Camoufox login smoke test — user={user!r}")

    try:
        from camoufox.sync_api import Camoufox
    except Exception as e:
        log(f"FAILED to import camoufox: {e}")
        return 2

    try:
        with Camoufox(headless=True, humanize=True) as browser:
            page = browser.new_page()

            log("1) goto https://www.windy.com/")
            page.goto("https://www.windy.com/", wait_until="domcontentloaded", timeout=45_000)
            page.wait_for_timeout(2000)
            page.screenshot(path=str(OUT / "01_landing.png"))
            title = page.title()
            log(f"   landed: title={title!r}, url={page.url!r}")

            cf_check = page.locator("text=Just a moment").count() > 0
            if cf_check:
                log("   WARNING: Cloudflare challenge text detected on landing page")

            log("2) goto https://account.windy.com/")
            page.goto(
                "https://account.windy.com/", wait_until="domcontentloaded", timeout=45_000
            )
            page.wait_for_timeout(2500)
            page.screenshot(path=str(OUT / "02_login_form.png"))
            log(f"   account page: title={page.title()!r}, url={page.url!r}")

            # Look for common Windy login form fields.  Account page typically has
            # an email/username input and a password input.
            log("3) attempt to fill login form")
            filled_user = False
            for sel in (
                "input[autocomplete='email']",
                "input[type='email']",
                "input[name='email']",
                "input[name='username']",
                "input[autocomplete='username']",
            ):
                try:
                    el = page.locator(sel).first
                    if el.count() > 0:
                        el.fill(user)
                        filled_user = True
                        log(f"   filled username via {sel!r}")
                        break
                except Exception as e:
                    log(f"   selector {sel!r} failed: {e}")

            filled_pwd = False
            for sel in (
                "input[type='password']",
                "input[name='password']",
                "input[autocomplete='current-password']",
            ):
                try:
                    el = page.locator(sel).first
                    if el.count() > 0:
                        el.fill(pwd)
                        filled_pwd = True
                        log(f"   filled password via {sel!r}")
                        break
                except Exception as e:
                    log(f"   selector {sel!r} failed: {e}")

            if not filled_user or not filled_pwd:
                log(f"   could not find login inputs (user={filled_user}, pwd={filled_pwd})")
                # Dump some HTML to help diagnose.
                html = page.content()
                (OUT / "02b_dom.html").write_text(html[:200_000], encoding="utf-8")
                log(f"   wrote {OUT / '02b_dom.html'} ({len(html)} chars)")
                return 3

            # Submit.
            log("4) submit login form")
            submitted = False
            for sel in (
                "button[type='submit']",
                "button:has-text('Log in')",
                "button:has-text('Login')",
                "button:has-text('Sign in')",
                "input[type='submit']",
            ):
                try:
                    el = page.locator(sel).first
                    if el.count() > 0:
                        el.click()
                        submitted = True
                        log(f"   clicked submit via {sel!r}")
                        break
                except Exception as e:
                    log(f"   submit {sel!r} failed: {e}")

            if not submitted:
                page.keyboard.press("Enter")
                log("   no submit button found; pressed Enter")

            page.wait_for_timeout(5000)
            page.screenshot(path=str(OUT / "03_after_submit.png"))
            log(f"   post-submit: title={page.title()!r}, url={page.url!r}")

            # Save cookies regardless of apparent success — caller can decide.
            ctx = page.context
            cookies = ctx.cookies()
            (OUT / "cookies.json").write_text(json.dumps(cookies, indent=2), encoding="utf-8")
            log(f"   wrote {len(cookies)} cookies to {OUT / 'cookies.json'}")

            # Heuristic success check: presence of 'token' or 'session' cookie at
            # a windy.com domain, or URL change off /login.
            session_like = [
                c for c in cookies
                if "windy" in (c.get("domain") or "").lower()
                and any(
                    k in (c.get("name") or "").lower()
                    for k in ("token", "session", "sid", "auth")
                )
            ]
            log(f"   session-like cookies: {len(session_like)} -> "
                f"{[c['name'] for c in session_like]}")

            # Try to fetch /api/me or similar to confirm.
            log("5) confirm logged-in state via account page")
            page.goto("https://account.windy.com/", wait_until="domcontentloaded", timeout=30_000)
            page.wait_for_timeout(2000)
            page.screenshot(path=str(OUT / "04_account_after_login.png"))
            body_text = page.locator("body").inner_text()
            (OUT / "04_account_body.txt").write_text(
                body_text[:50_000], encoding="utf-8"
            )
            log(f"   account body length: {len(body_text)}")
            log(f"   first 400 chars:\n{body_text[:400]}")

            return 0

    except Exception as e:
        log(f"EXCEPTION: {e}")
        log(traceback.format_exc())
        return 1


if __name__ == "__main__":
    code = main()
    LOG.close()
    sys.exit(code)
