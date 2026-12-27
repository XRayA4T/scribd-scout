# Scribd Scout

A tool to help **Funky Friends Factory** find Scribd documents that may be
pirated copies of your sewing patterns. It searches Scribd for your terms,
opens each result's **public preview**, scores how likely it is to be your
material, saves screenshot + text evidence, and writes a ranked CSV you can
paste straight into your infringement tracker.

> **It finds *candidates*. You confirm them.** The tool ranks likelihood; a
> human decides what is actually infringing before you file a takedown.

---

## Important — please read first

- **Run it on your own computer, with your own Scribd login.** Scribd blocks
  anonymous bots. Logging in once (see `--login`) and running gently gives the
  best results.
- **Public preview content only.** This tool does **not** bypass paywalls,
  logins, or DRM, and does not download full paid documents. It reads the free,
  publicly visible preview and search results — the same things any visitor sees.
- **Scribd's Terms of Service restrict automated access.** As the rights holder
  documenting infringement of your *own* work, this is a defensible purpose, but
  it is your decision to make. Keep usage modest and respectful (the built-in
  delays help).
- **This is a practical tool, not legal advice.**

---

## One-time setup

You need Python 3.9+ installed. Then, in a terminal, from this folder:

```bash
pip install -r requirements.txt
playwright install chromium
```

(`playwright install chromium` downloads the browser the tool drives. You only
do this once.)

---

## Configure (edit three text files)

1. **`search_terms.txt`** — your pattern names + brand. One per line.
2. **`fingerprints.txt`** — distinctive phrases that mark your work (brand,
   exact titles, signature wording). Each hit adds a lot to the score.
3. **`my_accounts.txt`** — your own Scribd usernames, so they're never flagged.

The files come pre-filled with examples — just replace them with your real ones.
The better your fingerprints, the fewer false alarms.

---

## Run it

**Step 1 — log in once (recommended):**

```bash
python scribd_scout.py --login
```

A browser opens. Log in to Scribd, then press ENTER in the terminal. Your
session is saved to `session.json` and reused on later runs.

**Step 2 — scout.** This is built for a slow, steady cadence — a term or two a
day. Just name today's term(s):

```bash
python scribd_scout.py --term "Bella Bunny"
```

or run two:

```bash
python scribd_scout.py --term "Bella Bunny" --term "Monty Monkey"
```

(Run with no `--term` to use everything in `search_terms.txt` at once.)

The tool **remembers every document it has ever found**, so running a term today
and another tomorrow never makes you review the same document twice — each run
only shows you what's genuinely new.

Useful options:

| Option | What it does | Default |
|---|---|---|
| `--term "X"` | run just this term (repeatable). Overrides the terms file | — |
| `--pages N` | search result pages to read per term | 2 |
| `--max-docs N` | most **new** documents to open per run | 60 |
| `--threshold N` | score at/above which a doc is flagged `Y` | 3 |
| `--headful` | show the browser window (helps with bot challenges) | off |
| `--recheck` | also re-open docs already on record (refresh evidence) | off |
| `--min-delay` / `--max-delay` | seconds between documents | 6 / 14 |
| `--debug` | save raw search HTML (for fixing selectors) | off |
| `--no-evidence` | don't save screenshots/text | off |

The default timing is deliberately gentle (6–14s between documents). **Slow is
good** — it looks human and keeps you under Scribd's radar. There's no reason to
rush; the ledger means progress accumulates day by day.

---

## The daily routine (suggested)

1. `python scribd_scout.py --term "<today's pattern name>"`
2. Open **`output/new_<today's date>.csv`** — that's just today's new finds.
3. Eyeball the `Y` rows; open their folders in `output/evidence/` to confirm.
4. Paste the confirmed ones into your **FFF Scribd Infringement Tracker**.
5. File takedowns using the DMCA template. Tomorrow, do the next term.

Over a few weeks you'll have worked through your whole catalogue, with a complete
record building up in `master_results.csv`.

---

## What you get (in the `output/` folder)

- **`new_<date>.csv`** — **your review list for that run**: only the documents
  found for the first time, flagged candidates first. This is the file you work
  from each day.
- **`master_results.csv`** — the tool's **complete running record** of every
  document it has ever found, deduped. This is its memory — leave it alone (don't
  hand-edit it); do your editing in the tracker spreadsheet. Columns line up with
  the tracker: Date Found (first seen) · Scribd URL · Document Title · Uploader
  Username · Uploader Profile URL · Matched Terms · Fingerprint Hits · Score ·
  Likely Infringer (`Y` / `?` / `OWN ACCOUNT`) · Evidence Folder · Notes.
- **`output/evidence/<docid>/`** — `screenshot.png` (full page) and
  `preview.txt` (captured text, URL, author, timestamp) for each document.
  Captured **before** you file — uploaders often delete once a notice lands.

Paste the `Y` rows into your tracker, review the evidence, and fire your DMCA
notices.

---

## How the scoring works

For each document:

- **+3** for each search term found in the **title**
- **+1** for each search term found in the **body preview**
- **+5** for each **fingerprint** phrase found anywhere

A document scoring **at or above the threshold** (default 3) is flagged `Y`.
Documents from your own accounts are marked `OWN ACCOUNT` and skipped. You can
check the logic any time without touching the internet:

```bash
python scribd_scout.py --selftest
```

---

## Troubleshooting

- **Blocked / CAPTCHA / "press and hold":** run with `--headful`, log in first
  (`--login`), and slow down (`--min-delay 5 --max-delay 10`). Run fewer pages.
- **No documents found, or titles look wrong:** Scribd may have changed its page
  layout. Run with `--debug`, which saves the raw search HTML to
  `output/debug/`. Send me one of those files and I'll update the selectors.
- **"playwright not found":** re-run `pip install -r requirements.txt` and
  `playwright install chromium`.

---

## Also worth checking

Scribd also powers **Everand** and **SlideShare**, and your patterns sometimes
surface on other document sites (Yumpu, docslib, etc.). The same approach works
there — ask and I can adapt the tool.
