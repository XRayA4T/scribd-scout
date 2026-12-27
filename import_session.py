#!/usr/bin/env python3
"""
Import your Scribd login from your everyday browser into Scribd Scout.

Instead of logging in through the tool's small browser window, just log in to
Scribd normally in your own browser (Chrome, Chromium, Firefox, Edge, Brave,
Opera), leave that tab logged in, and run this. It copies the Scribd cookies
into session.json, which scribd_scout.py then reuses.

    .venv/bin/python import_session.py                 # auto-detect browser
    .venv/bin/python import_session.py --browser chrome

Notes:
- You must already be logged in to scribd.com in that browser.
- On Linux/macOS this reads the browser's own cookie store (it may ask your
  system keyring for permission to decrypt — that's expected).
- On Windows, close the browser first if it refuses to read the cookie file.
"""
import argparse
import json
import sys


def to_playwright_cookie(c):
    """Convert an http.cookiejar.Cookie to a Playwright storage_state cookie."""
    rest = getattr(c, "_rest", {}) or {}
    http_only = any(k.lower() == "httponly" for k in rest.keys())
    try:
        expires = float(c.expires) if c.expires else -1
    except (TypeError, ValueError):
        expires = -1
    return {
        "name": c.name,
        "value": c.value,
        "domain": c.domain,
        "path": c.path or "/",
        "expires": expires,
        "httpOnly": http_only,
        "secure": bool(c.secure),
        "sameSite": "Lax",  # safe default Playwright accepts
    }


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--browser", default="auto",
                    choices=["auto", "chrome", "chromium", "firefox",
                             "edge", "brave", "opera"])
    ap.add_argument("--session", default="session.json")
    args = ap.parse_args()

    try:
        import browser_cookie3 as bc
    except ImportError:
        sys.exit("Missing dependency. Run:\n"
                 "  .venv/bin/python -m pip install browser_cookie3")

    order = ([args.browser] if args.browser != "auto"
             else ["chrome", "chromium", "brave", "edge", "opera", "firefox"])

    cookies, tried = [], []
    for name in order:
        loader = getattr(bc, name, None)
        if loader is None:
            tried.append(f"{name}: not supported by browser_cookie3")
            continue
        try:
            raw = list(loader(domain_name="scribd.com"))
            if raw:
                cookies = raw
                print(f"[import] found {len(raw)} Scribd cookie(s) in {name}")
                break
            tried.append(f"{name}: logged-in? no Scribd cookies found")
        except Exception as e:  # noqa: BLE001
            tried.append(f"{name}: {e}")

    if not cookies:
        print("\nCould not find any Scribd cookies. Checklist:")
        print("  1. Are you logged in to https://www.scribd.com in that browser?")
        print("  2. Try naming the browser explicitly, e.g. --browser chrome")
        print("  3. On Windows, close the browser and try again.")
        print("\nDetails per browser tried:")
        for t in tried:
            print("   -", t)
        sys.exit(1)

    pw_cookies = [to_playwright_cookie(c) for c in cookies]
    state = {"cookies": pw_cookies, "origins": []}
    with open(args.session, "w", encoding="utf-8") as fh:
        json.dump(state, fh, indent=2)

    # A quick sanity signal: Scribd's logged-in cookies usually include these.
    names = {c["name"] for c in pw_cookies}
    signed_in = bool(names & {"_scribd_session", "logged_in", "scribd_session_v2"})
    print(f"[import] wrote {len(pw_cookies)} cookie(s) to {args.session}")
    if not signed_in:
        print("[import] NOTE: didn't see a typical Scribd login cookie — if the "
              "scout still hits a login wall, make sure you're fully logged in "
              "and re-run this.")
    print("\nNow try:\n  .venv/bin/python scribd_scout.py --headful --term \"Funky Friends\"")


if __name__ == "__main__":
    main()
