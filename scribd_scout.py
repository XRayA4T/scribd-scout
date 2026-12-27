#!/usr/bin/env python3
"""
Scribd Scout  —  find possible infringers of Funky Friends Factory material.

What it does
------------
1. Searches Scribd for each of your key terms (your pattern/product names).
2. Collects the documents that come up and opens each one's PUBLIC preview.
3. Scores each against "fingerprints" (your brand, titles, distinctive wording).
4. Skips your own / authorised accounts.
5. Saves a screenshot + the preview text as evidence for every flagged hit.
6. Writes a ranked CSV you can paste into your infringement tracker.

What it does NOT do
-------------------
- It does NOT bypass paywalls, logins, or DRM to download full paid documents.
  It only reads the free, publicly visible preview + search results.
- It does NOT decide who is infringing. It ranks CANDIDATES for YOU to review.

Read the README before first use. Run it on YOUR OWN computer with YOUR OWN
Scribd login (use `--login` once), gently, and review Scribd's Terms first.
"""

import argparse
import csv
import datetime as dt
import os
import random
import re
import sys
import time

# ----------------------------------------------------------------------
# Scoring engine  (pure functions — no network, unit-tested via --selftest)
# ----------------------------------------------------------------------

DOC_ID_RE = re.compile(r"/(?:document|doc|presentation|book)/(\d+)", re.I)
USER_RE = re.compile(r"/user/\d+/([^/?#\"']+)", re.I)


def doc_id(url: str):
    m = DOC_ID_RE.search(url or "")
    return m.group(1) if m else None


def score_candidate(title, text, author, terms, fingerprints, my_accounts):
    """Return (score, matched_terms, fp_hits, is_own_account).

    score: higher = more likely to be your material.
      +3 per search term found in the TITLE
      +1 per search term found in the body text
      +5 per fingerprint phrase found anywhere (brand / distinctive wording)
    """
    title_l = (title or "").lower()
    text_l = (text or "").lower()
    blob = title_l + "\n" + text_l

    matched_terms = sorted({t for t in terms if t and t.lower() in blob})
    fp_hits = sorted({f for f in fingerprints if f and f.lower() in blob})

    score = 0
    for t in terms:
        if not t:
            continue
        tl = t.lower()
        if tl in title_l:
            score += 3
        elif tl in text_l:
            score += 1
    score += 5 * len(fp_hits)

    author_l = (author or "").strip().lower()
    is_own = bool(author_l) and any(author_l == a.strip().lower() for a in my_accounts)
    return score, matched_terms, fp_hits, is_own


# ----------------------------------------------------------------------
# Config / file helpers
# ----------------------------------------------------------------------

def load_lines(path):
    if not path or not os.path.exists(path):
        return []
    out = []
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if line and not line.startswith("#"):
                out.append(line)
    return out


def safe_slug(s, n=60):
    return re.sub(r"[^A-Za-z0-9._-]+", "_", (s or "untitled"))[:n].strip("_") or "untitled"


# ----------------------------------------------------------------------
# Scraping  (Playwright — only imported when actually scraping)
# ----------------------------------------------------------------------

SEARCH_URL = "https://www.scribd.com/search?query={q}&content_type=documents&page={page}"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")


def human_pause(lo=1.5, hi=4.0):
    time.sleep(random.uniform(lo, hi))


def make_browser(p, args):
    launch_kwargs = {"headless": not args.headful}
    exe = os.environ.get("CHROMIUM_PATH")  # e.g. /opt/pw-browsers/chromium
    if exe:
        launch_kwargs["executable_path"] = exe
    browser = p.chromium.launch(**launch_kwargs)
    ctx_kwargs = {"user_agent": UA, "viewport": {"width": 1280, "height": 1600}}
    if args.session and os.path.exists(args.session):
        ctx_kwargs["storage_state"] = args.session
        print(f"[session] loaded {args.session}")
    ctx = browser.new_context(**ctx_kwargs)
    return browser, ctx


def do_login(args):
    """Open a real browser, let the user log in, save the session."""
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        args.headful = True
        browser, ctx = make_browser(p, args)
        page = ctx.new_page()
        page.goto("https://www.scribd.com/login", timeout=60000)
        print("\n>>> Log in to Scribd in the browser window that just opened.")
        input(">>> When you are fully logged in, come back here and press ENTER... ")
        ctx.storage_state(path=args.session)
        print(f"[session] saved to {args.session}")
        browser.close()


def collect_search_results(ctx, term, pages, debug_dir=None):
    """Return list of dicts: {url, card_title} for one search term."""
    found = {}
    page = ctx.new_page()
    for pg in range(1, pages + 1):
        url = SEARCH_URL.format(q=term.replace(" ", "+"), page=pg)
        try:
            page.goto(url, timeout=60000, wait_until="domcontentloaded")
        except Exception as e:  # noqa: BLE001
            print(f"  ! search page {pg} failed: {e}")
            continue
        human_pause()
        try:
            page.mouse.wheel(0, 4000)
            human_pause(0.8, 1.5)
        except Exception:  # noqa: BLE001
            pass
        if debug_dir:
            with open(os.path.join(debug_dir, f"search_{safe_slug(term)}_p{pg}.html"),
                      "w", encoding="utf-8") as fh:
                fh.write(page.content())
        # Resilient: grab every anchor that looks like a document link.
        anchors = page.eval_on_selector_all(
            "a[href]",
            "els => els.map(e => ({href: e.href, text: (e.innerText||'').trim()}))",
        )
        for a in anchors:
            if doc_id(a["href"]):
                did = doc_id(a["href"])
                if did not in found:
                    found[did] = {"url": a["href"].split("?")[0], "card_title": a["text"]}
        print(f"  page {pg}: {len(found)} unique docs so far")
    page.close()
    return list(found.values())


def inspect_document(ctx, url, out_dir, save_evidence):
    """Open a doc preview, return {title, text, author, author_url}."""
    page = ctx.new_page()
    info = {"title": "", "text": "", "author": "", "author_url": ""}
    try:
        page.goto(url, timeout=60000, wait_until="domcontentloaded")
        human_pause()
        try:
            page.mouse.wheel(0, 3000)
            human_pause(0.8, 1.5)
        except Exception:  # noqa: BLE001
            pass
        info["title"] = (page.title() or "").strip()
        try:
            info["text"] = page.inner_text("body")[:20000]
        except Exception:  # noqa: BLE001
            info["text"] = ""
        # author: first /user/ link on the page
        authors = page.eval_on_selector_all(
            "a[href*='/user/']",
            "els => els.map(e => ({href: e.href, text:(e.innerText||'').trim()}))",
        )
        for a in authors:
            m = USER_RE.search(a["href"])
            if m:
                info["author"] = a["text"] or m.group(1)
                info["author_url"] = a["href"].split("?")[0]
                break
        if save_evidence:
            did = doc_id(url) or safe_slug(url)
            ev = os.path.join(out_dir, "evidence", did)
            os.makedirs(ev, exist_ok=True)
            try:
                page.screenshot(path=os.path.join(ev, "screenshot.png"), full_page=True)
            except Exception:  # noqa: BLE001
                page.screenshot(path=os.path.join(ev, "screenshot.png"))
            with open(os.path.join(ev, "preview.txt"), "w", encoding="utf-8") as fh:
                fh.write(f"URL: {url}\nTitle: {info['title']}\n"
                         f"Author: {info['author']} ({info['author_url']})\n"
                         f"Captured: {dt.datetime.now().isoformat()}\n\n{info['text']}")
            info["evidence_dir"] = ev
    except Exception as e:  # noqa: BLE001
        print(f"  ! could not open {url}: {e}")
    finally:
        page.close()
    return info


# ----------------------------------------------------------------------
# Main run
# ----------------------------------------------------------------------

CSV_COLS = ["Date Found", "Scribd URL", "Document Title", "Uploader Username",
            "Uploader Profile URL", "Matched Terms", "Fingerprint Hits",
            "Score", "Likely Infringer", "Evidence Folder", "Notes"]


def load_ledger(path):
    """The tool's running memory of documents already found (keyed by doc id).

    This is what lets you run a term today and another next week without ever
    re-reviewing the same document twice.
    """
    seen = {}
    if os.path.exists(path):
        with open(path, newline="", encoding="utf-8") as fh:
            for row in csv.DictReader(fh):
                did = doc_id(row.get("Scribd URL", ""))
                if did:
                    seen[did] = row
    return seen


def write_sorted(path, rows):
    """Write rows flagged-first, then by score descending."""
    rank = {"Y": 0, "?": 1, "OWN ACCOUNT": 2}
    rows = sorted(rows, key=lambda r: (rank.get(r.get("Likely Infringer"), 3),
                                       -int(r.get("Score") or 0)))
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=CSV_COLS)
        w.writeheader()
        w.writerows(rows)


def run(args):
    terms = args.term if args.term else load_lines(args.terms)
    fingerprints = load_lines(args.fingerprints)
    my_accounts = load_lines(args.accounts)
    if not terms:
        sys.exit(f"No search terms. Add them to {args.terms} or pass --term \"...\".")

    os.makedirs(args.out, exist_ok=True)
    debug_dir = None
    if args.debug:
        debug_dir = os.path.join(args.out, "debug")
        os.makedirs(debug_dir, exist_ok=True)

    master_path = os.path.join(args.out, "master_results.csv")
    ledger = load_ledger(master_path)

    print(f"Terms this run: {terms}")
    print(f"Fingerprints: {len(fingerprints)} | Own accounts: {len(my_accounts)} | "
          f"Already on record: {len(ledger)} document(s)")

    from playwright.sync_api import sync_playwright
    today = dt.date.today().isoformat()
    new_rows = []

    with sync_playwright() as p:
        browser, ctx = make_browser(p, args)
        try:
            candidates = {}
            for ti, term in enumerate(terms):
                print(f"\n[search] {term!r}")
                for d in collect_search_results(ctx, term, args.pages, debug_dir):
                    did = doc_id(d["url"])
                    if did and did not in candidates:
                        candidates[did] = d
                if ti < len(terms) - 1:
                    human_pause(args.min_delay, args.max_delay)

            # Skip documents already on record, unless --recheck.
            todo = [(did, d) for did, d in candidates.items()
                    if args.recheck or did not in ledger]
            known = len(candidates) - len(todo)
            cap = min(len(todo), args.max_docs)
            print(f"\n{len(candidates)} document(s) found: {known} already on record, "
                  f"{len(todo)} to inspect (opening up to {cap}).\n")

            for i, (did, d) in enumerate(todo[: args.max_docs], 1):
                already = did in ledger
                print(f"[{i}/{cap}] {d['url']}  ({'re-check' if already else 'NEW'})")
                info = inspect_document(ctx, d["url"], args.out, not args.no_evidence)
                title = info["title"] or d.get("card_title", "")
                score, mt, fp, is_own = score_candidate(
                    title, info["text"], info["author"],
                    terms, fingerprints, my_accounts)
                likely = "OWN ACCOUNT" if is_own else ("Y" if score >= args.threshold else "?")
                # Keep the ORIGINAL discovery date and any Notes you'd saved.
                prev = ledger.get(did, {})
                first_seen = prev.get("Date Found") or today
                print(f"    score={score} terms={mt} fp={fp} -> {likely}")
                row = {
                    "Date Found": first_seen,
                    "Scribd URL": d["url"],
                    "Document Title": title,
                    "Uploader Username": info["author"],
                    "Uploader Profile URL": info["author_url"],
                    "Matched Terms": "; ".join(mt),
                    "Fingerprint Hits": "; ".join(fp),
                    "Score": score,
                    "Likely Infringer": likely,
                    "Evidence Folder": info.get("evidence_dir", ""),
                    "Notes": prev.get("Notes", ""),
                }
                ledger[did] = row
                if not already:
                    new_rows.append(row)
                human_pause(args.min_delay, args.max_delay)
        finally:
            if args.session:
                try:
                    ctx.storage_state(path=args.session)
                except Exception:  # noqa: BLE001
                    pass
            browser.close()

    # Master = the tool's full running record (don't hand-edit; it's the memory).
    write_sorted(master_path, list(ledger.values()))
    # Today's NEW finds = your review list for the day.
    new_path = os.path.join(args.out, f"new_{today}.csv")
    write_sorted(new_path, new_rows)

    flagged = sum(1 for r in new_rows if r["Likely Infringer"] == "Y")
    print(f"\nDONE. {len(new_rows)} NEW document(s) this run, {flagged} flagged 'Y'.")
    print(f"  Review today's finds : {new_path}")
    print(f"  Full running record  : {master_path}  ({len(ledger)} total)")
    print(f"  Evidence             : {os.path.join(args.out, 'evidence')}")
    if not new_rows:
        print("  (Nothing new — everything found was already on record.)")


# ----------------------------------------------------------------------
# Self-test (no network) — proves the scoring/parsing logic works
# ----------------------------------------------------------------------

def selftest():
    terms = ["Bella Bunny", "Dinky Dinosaur"]
    fps = ["Funky Friends Factory", "funkyfriendsfactory.com"]
    mine = ["funkyfriendsfactory"]

    cases = [
        # title, text, author, expected_flag(Y/?/own)
        ("Bella Bunny Pattern",
         "A softie sewing pattern by Funky Friends Factory. www.funkyfriendsfactory.com",
         "sewing_pirate_99", "Y"),
        ("Random cooking recipes", "How to bake bread.", "chef_anna", "?"),
        ("Bella Bunny Softie Pattern", "Official pattern from Funky Friends Factory",
         "funkyfriendsfactory", "own"),
        # title exactly matches a product name -> worth flagging for review
        ("Dinky Dinosaur", "cute dino plush", "someone", "Y"),
        # product name only mentioned in passing in the body -> low score, review
        ("My sewing diary", "I once made a dinky dinosaur toy", "someone", "?"),
    ]
    ok = True
    for title, text, author, expect in cases:
        score, mt, fp, is_own = score_candidate(title, text, author, terms, fps, mine)
        if is_own:
            got = "own"
        elif score >= 3:
            got = "Y"
        else:
            got = "?"
        status = "PASS" if got == expect else "FAIL"
        if got != expect:
            ok = False
        print(f"  [{status}] {title!r:40} score={score:<3} terms={mt} fp={fp} -> {got} (want {expect})")

    assert doc_id("https://www.scribd.com/document/123456789/Bella-Bunny") == "123456789"
    assert doc_id("https://www.scribd.com/user/55/someone") is None
    print("  [PASS] doc_id() url parsing")
    print("\nSELFTEST:", "OK" if ok else "FAILURES — check scoring")
    return 0 if ok else 1


# ----------------------------------------------------------------------
# CLI
# ----------------------------------------------------------------------

def main():
    ap = argparse.ArgumentParser(
        description="Scribd Scout — find possible infringers of your material.",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter)
    ap.add_argument("--terms", default="search_terms.txt",
                    help="file: one search term per line")
    ap.add_argument("--term", action="append", default=[],
                    help="run just this term (repeatable); overrides --terms file. "
                         "Handy for '1-2 terms a day'.")
    ap.add_argument("--fingerprints", default="fingerprints.txt",
                    help="file: distinctive phrases that mark your work")
    ap.add_argument("--accounts", default="my_accounts.txt",
                    help="file: your own Scribd usernames to skip")
    ap.add_argument("--out", default="output", help="output folder")
    ap.add_argument("--pages", type=int, default=2, help="search result pages per term")
    ap.add_argument("--max-docs", type=int, default=60,
                    help="max NEW documents to open per run")
    ap.add_argument("--recheck", action="store_true",
                    help="also re-open documents already on record (refresh "
                         "evidence/score). Normally they are skipped.")
    ap.add_argument("--threshold", type=int, default=3,
                    help="score at/above which a doc is flagged 'Y'")
    ap.add_argument("--session", default="session.json",
                    help="file to load/save your logged-in Scribd session")
    ap.add_argument("--headful", action="store_true",
                    help="show the browser window (helps with bot challenges)")
    ap.add_argument("--min-delay", type=float, default=6.0,
                    help="min seconds between documents (gentle by default)")
    ap.add_argument("--max-delay", type=float, default=14.0,
                    help="max seconds between documents (gentle by default)")
    ap.add_argument("--no-evidence", action="store_true",
                    help="skip saving screenshots/text")
    ap.add_argument("--debug", action="store_true",
                    help="dump raw search HTML to output/debug for selector fixing")
    ap.add_argument("--login", action="store_true",
                    help="open a browser to log in once and save the session, then exit")
    ap.add_argument("--selftest", action="store_true",
                    help="run offline logic tests and exit")
    args = ap.parse_args()

    if args.selftest:
        sys.exit(selftest())
    if args.login:
        do_login(args)
        return
    run(args)


if __name__ == "__main__":
    main()
