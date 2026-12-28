#!/usr/bin/env python3
"""Get a generated pin ready to publish on Pinterest, with a clickable link to a Patreon post.

  python3 scripts/pin_post.py genesis-3-9/night --link https://manofgod.online/posts/...   # check, print the pin
  python3 scripts/pin_post.py genesis-3-9/night --link <same url> --done <pin id>            # record it as posted
  python3 scripts/pin_post.py genesis-3-9/night --link <same url> --facebook                 # the Facebook photo post
  python3 scripts/pin_post.py genesis-3-9/night --link <same url> --linkedin                 # the LinkedIn company post

Pinterest fetches the picture from a public address, so the image must already be pushed to this
public GitHub repository; the script checks that the pushed copy is the same picture. It prints the
pin's title, description, alt text, link and picture. The /pin-post command sends those to Pinterest
through Buffer. This script itself never posts anything.

Pins link to the post's patreon.com address: on 2026-12-28 Pinterest refused manofgod.online links and
accepted the patreon.com address of the same post.

With --facebook or --linkedin it prints the picture and message for that site instead: the same
picture, the verse as text, the post link and a "join free" line (/facebook-post, /linkedin-post).
Links get utm_ tags naming the site and the picture, so visits can be told apart in reports.
Each site is recorded separately: add --done <post id> to the same command.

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
JOIN = "https://www.patreon.com/c/ManOfGodSA/membership"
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


def patreon_link(link: str) -> str:
    """The patreon.com address of a post given by its manofgod.online address, without its query."""
    u = urllib.parse.urlsplit(link)
    path = u.path.rstrip("/")
    if u.hostname.endswith("patreon.com"):
        return f"https://www.patreon.com{path}"
    if path and not re.fullmatch(r"/posts/[\w-]+", path):
        sys.exit(f"A pin needs the address of one post (.../posts/...): {link}")
    return f"https://www.patreon.com/ManOfGodSA{path}"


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


def tracked(link: str, site: str, campaign: str) -> str:
    """The same address with tags that say which site and which picture sent the visitor."""
    u = urllib.parse.urlsplit(link)
    query = [(k, v) for k, v in urllib.parse.parse_qsl(u.query, keep_blank_values=True) if not k.startswith("utm_")]
    query += [("utm_source", site), ("utm_medium", "social"), ("utm_campaign", campaign)]
    return urllib.parse.urlunsplit(u._replace(query=urllib.parse.urlencode(query)))


def social_message(folder: Path, link: str, site: str) -> str:
    """The verse exactly as it is on the picture, then where to read more and how to join."""
    text = (folder / "pin.txt").read_text(encoding="utf-8")
    found = re.search(r"^ALT TEXT\nTypographic design of ([^\n]*?\d+:[\d–-]+): (.+?)\n\nLINK$", text, re.M | re.S)
    if not found:
        sys.exit(f"{folder / 'pin.txt'} has no verse in its ALT TEXT")
    ref, verse = found.groups()
    label = re.search(re.escape(ref) + r" \((\w+)\)", text)
    verse = verse if "“" in verse else f"“{verse}”"
    version = "" if not label else f" · {label.group(1)}" if site == "linkedin" else f" ({label.group(1)})"
    return (f"{verse}\n{ref}{version}\n\n"      # LinkedIn treats brackets as mark-up, so it gets a dot
            f"Read today’s reflection: {tracked(link, site, folder.name)}\n\n"
            f"Join Man of God free on Patreon and get each reading by email: {tracked(JOIN, site, folder.name)}")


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
    ap.add_argument("--facebook", action="store_const", const="facebook", dest="site", help="prepare the Facebook photo post")
    ap.add_argument("--linkedin", action="store_const", const="linkedin", dest="site", help="prepare the LinkedIn company post")
    ap.add_argument("--force", action="store_true", help="allow the same picture and link again")
    a = ap.parse_args()

    image, link = find_image(a.image), check_link(a.link)
    if not image.is_relative_to(REPO):
        sys.exit("The picture must be inside the vault.")
    if not a.site:
        link = patreon_link(link)       # before the key, so both addresses of a post count as the same pin
    key, posted = f"{image.relative_to(REPO).as_posix()} -> {link}", ledger()
    if a.site:
        key = f"{a.site}: {key}"
    if a.done:
        posted[key] = {"id": a.done, "date": date.today().isoformat()}
        LEDGER.write_text(json.dumps(posted, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"recorded: {a.done if a.site else f'https://www.pinterest.com/pin/{a.done}/'}")
        return 0
    if key in posted and not a.force:
        where = posted[key]["id"] if a.site else f"https://www.pinterest.com/pin/{posted[key]['id']}/"
        sys.exit(f"ALREADY POSTED on {posted[key]['date']}: {where} (--force to repeat)")

    if a.site:
        if image.stat().st_size > 4_000_000:
            sys.exit("The picture is over Facebook's 4 MB limit.")
        print(json.dumps({"source": public_url(image), "message": social_message(image.parent, link, a.site),
                          "alt_text": read_text(image.parent / "pin.txt")["alt_text"]},
                         indent=2, ensure_ascii=False))
        return 0

    text = read_text(image.parent / "pin.txt")
    for k in ("title", "description"):
        if getattr(a, k):
            text[k] = cut(getattr(a, k), LIMITS[k])
    print(json.dumps({**text, "link": tracked(link, "pinterest", image.parent.name), "image": public_url(image)},
                     indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
