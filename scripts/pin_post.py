#!/usr/bin/env python3
"""Get a generated pin ready to publish on Pinterest, with a clickable link to a Patreon post.

  python3 scripts/pin_post.py genesis-3-9/night --link https://manofgod.online/posts/...   # check, print the request
  python3 scripts/pin_post.py genesis-3-9/night --link <same url> --done <pin id>            # record it as posted

Pinterest fetches the picture from a public address, so the image must already be pushed to this
public GitHub repository; the script checks that the pushed copy is the same picture. It prints the
JSON body for POST https://api.pinterest.com/v5/pins (without board_id). The /pin-post command sends
that through the Pinterest connection in Zapier. This script itself never posts anything.

Posted pins are kept in .published-pins.json so the same picture and link are not posted twice.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import urllib.parse
import urllib.request
from datetime import date
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
PINS = REPO / "Resources" / "Pinterest-Pins"
LEDGER = REPO / ".published-pins.json"
HOSTS = ("manofgod.online", "www.manofgod.online", "patreon.com", "www.patreon.com")
LIMITS = {"title": 100, "description": 500, "alt_text": 500}


def find_image(name: str) -> Path:
    for p in (Path(name), PINS / name, PINS / f"{name}.jpg"):
        if p.is_file():
            return p.resolve()
    have = sorted(str(p.relative_to(PINS).with_suffix("")) for p in PINS.glob("*/*.jpg") if p.stem != "all-styles")
    sys.exit(f"No pin called {name}. Pins you have: {', '.join(have) or 'none yet (use /pin)'}")


def check_link(link: str) -> str:
    u = urllib.parse.urlsplit(link)
    if u.scheme != "https" or u.hostname not in HOSTS:
        sys.exit(f"The link must be an https address on {HOSTS[0]} or {HOSTS[2]}: {link}")
    if re.search(r"/(edit|login|checkout)(/|$)", u.path):
        sys.exit(f"That is not the public address of a post: {link}")
    if u.path in ("", "/"):
        print("note: this link opens the home page. A link to one post usually suits a pin better.", file=sys.stderr)
    return link


def cut(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[:limit - 1].rsplit(" ", 1)[0].rstrip(",;:") + "…"


def read_text(pin_txt: Path) -> dict:
    """The TITLE, DESCRIPTION and ALT TEXT parts of pin.txt."""
    parts = re.split(r"^(TITLE|DESCRIPTION|ALT TEXT|LINK)\n", pin_txt.read_text(encoding="utf-8"), flags=re.M)
    found = {k.lower().replace(" ", "_"): v.strip() for k, v in zip(parts[1::2], parts[2::2])}
    missing = [k for k in LIMITS if not found.get(k)]
    if missing:
        sys.exit(f"{pin_txt} has no {', '.join(missing)}")
    return {k: cut(found[k], n) for k, n in LIMITS.items()}


def git(*args: str) -> str:
    return subprocess.run(["git", "-C", str(REPO), *args], capture_output=True, text=True, check=True).stdout.strip()


def public_url(image: Path) -> str:
    """Address of the pushed copy, fixed to its commit so the picture can never change under the pin."""
    rel = image.relative_to(REPO).as_posix()
    pushed = git("ls-tree", "origin/main", "--", rel).split()
    if not pushed or pushed[2] != git("hash-object", str(image)):
        sys.exit(f"NOT PUSHED: {rel} is not on GitHub yet (or is an older version). Commit and push it first.")
    repo = re.search(r"github\.com[:/](.+?)(?:\.git)?$", git("remote", "get-url", "origin")).group(1)
    url = f"https://raw.githubusercontent.com/{repo}/{git('rev-parse', 'origin/main')}/{urllib.parse.quote(rel)}"
    try:
        with urllib.request.urlopen(urllib.request.Request(url, method="HEAD"), timeout=20) as r:
            if not r.headers.get("Content-Type", "").startswith("image/"):
                sys.exit(f"{url} is not served as a picture.")
    except OSError as e:
        sys.exit(f"The picture is not public yet ({e}): {url}")
    return url


def ledger() -> dict:
    return json.loads(LEDGER.read_text(encoding="utf-8")) if LEDGER.is_file() else {}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("image", help='passage folder and style, for example "genesis-3-9/night", or a path')
    ap.add_argument("--link", required=True, help="the post the pin opens when clicked")
    ap.add_argument("--title")
    ap.add_argument("--description")
    ap.add_argument("--done", metavar="PIN_ID", help="record that this pin was posted")
    ap.add_argument("--force", action="store_true", help="allow the same picture and link again")
    a = ap.parse_args()

    image, link = find_image(a.image), check_link(a.link)
    if not image.is_relative_to(REPO):
        sys.exit("The picture must be inside the vault.")
    key, posted = f"{image.relative_to(REPO).as_posix()} -> {link}", ledger()
    if a.done:
        posted[key] = {"id": a.done, "date": date.today().isoformat()}
        LEDGER.write_text(json.dumps(posted, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"recorded: https://www.pinterest.com/pin/{a.done}/")
        return 0
    if key in posted and not a.force:
        sys.exit(f"ALREADY POSTED on {posted[key]['date']}: https://www.pinterest.com/pin/{posted[key]['id']}/ (--force to repeat)")

    text = read_text(image.parent / "pin.txt")
    for k in ("title", "description"):
        if getattr(a, k):
            text[k] = cut(getattr(a, k), LIMITS[k])
    print(json.dumps({**text, "link": link, "media_source": {"source_type": "image_url", "url": public_url(image)}},
                     indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
