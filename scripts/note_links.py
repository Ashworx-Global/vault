#!/usr/bin/env python3
"""Refresh a Daily note's link properties from its current name and reading link.

The Daily Reading template fills `site:`, `logos:` and `bible_gateway:` when the note is made,
but renaming the note afterwards (or leaving the passage prompt blank) leaves them stale or
empty. This sets:

  site:           https://manofgod.online/daily/<slug of the file name>/  (same slug as build-site.py)
  logos:          the first ref.ly link in the note, when the field is empty
  bible_gateway:  NIV and ESV side by side for that link's reference, when the field is empty

Fields that are not in the frontmatter are left out; nothing else in the note changes.

Usage:
    python3 scripts/note_links.py "Daily/<note>.md" [--dry-run]
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path
from urllib.parse import quote

REPO = Path(__file__).resolve().parent.parent
SITE = "https://manofgod.online"
LINK_RE = re.compile(r"\[([^\]]+)\]\((https://ref\.ly/[^)\s]+)\)")


def slugify(name: str) -> str:  # keep in step with scripts/build-site.py
    s = name.strip().lower().replace("–", "-").replace("—", "-")
    s = re.sub(r"[^a-z0-9]+", "-", s)
    return re.sub(r"-+", "-", s).strip("-")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("note")
    ap.add_argument("--dry-run", action="store_true", help="show the changes; write nothing")
    a = ap.parse_args()
    note = Path(a.note)
    if not note.is_absolute():
        note = REPO / note
    if not note.is_file():
        sys.exit(f"no such note: {a.note}")
    text = note.read_text(encoding="utf-8")
    m = re.match(r"---\n(.*?\n)---\n", text, re.S)
    if not m:
        sys.exit("the note has no frontmatter at line 1")
    fm, body = m.group(1), text[m.end():]

    want = {"site": f"{SITE}/daily/{slugify(note.stem)}/"}
    link = LINK_RE.search(body)
    if link:
        ref, url = link.group(1).strip(), link.group(2)
        want["logos"] = url
        want["bible_gateway"] = f"https://www.biblegateway.com/passage/?search={quote(ref)}&version=NIV%3BESV"

    changes = []
    for field, value in want.items():
        fm_re = re.compile(rf"^{field}:[ \t]*(.*)$", re.M)
        cur = fm_re.search(fm)
        if not cur:
            continue
        old = cur.group(1).strip()
        if field != "site" and old:  # keep a link the author set by hand
            continue
        if old != value:
            fm = fm[:cur.start()] + f"{field}: {value}" + fm[cur.end():]
            changes.append(f"{field}: {old or '(empty)'} -> {value}")

    print(f"note: {note.relative_to(REPO) if note.is_relative_to(REPO) else note}")
    for c in changes or ["no changes"]:
        print(f"  {c}")
    if changes and not a.dry_run:
        note.write_text(f"---\n{fm}---\n{body}", encoding="utf-8")


if __name__ == "__main__":
    main()
