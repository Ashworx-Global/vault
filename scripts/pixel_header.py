#!/usr/bin/env python3
"""Generate one PixelLab pixel-art header for a Daily note and embed it under the note's frontmatter.

The picture illustrates the verse named in the note's heading (for example
"2026-11-06 (Genesis 1 v 1-2)"). The prompt uses the note's ESV text for that reading when it
is there. It is saved to Daily/Pixel-Headers/<note-slug>.png and embedded as the first line
of the note body:

    ![[Daily/Pixel-Headers/2026-11-06-genesis-1-v-1-2.png|Pixel art: Genesis 1:1–2]]

scripts/build-site.py shows that embed centred above the daily page's title.

The API key is read from PIXELLAB_API_KEY in the environment or in the vault's .env
(git-ignored). Get it from https://www.pixellab.ai/account.

Usage:
    python3 scripts/pixel_header.py "Daily/<note>.md" [--dry-run] [--force] [--size 400x224]
                                    [--model pixflux|pixen] [--seed N]
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
HEADER_DIR = REPO / "Daily" / "Pixel-Headers"
API = "https://api.pixellab.ai/v2"
HEADER_RE = re.compile(r"^[ \t]*!\[\[(?:Daily/)?Pixel-Headers/[^\]]+\]\][ \t]*$", re.M)
MAX_VERSE_CHARS = 700

BOOKS = {  # short refs used in link lines / callouts -> full name
    "gen": "Genesis", "ex": "Exodus", "exod": "Exodus", "lev": "Leviticus", "num": "Numbers",
    "deut": "Deuteronomy", "dt": "Deuteronomy", "josh": "Joshua", "judg": "Judges", "ps": "Psalm",
    "psa": "Psalm", "prov": "Proverbs", "pr": "Proverbs", "eccl": "Ecclesiastes", "isa": "Isaiah",
    "jer": "Jeremiah", "lam": "Lamentations", "eze": "Ezekiel", "ezek": "Ezekiel", "dan": "Daniel",
    "hos": "Hosea", "zec": "Zechariah", "zech": "Zechariah", "mal": "Malachi", "mt": "Matthew",
    "matt": "Matthew", "mk": "Mark", "lk": "Luke", "jn": "John", "ac": "Acts", "rom": "Romans",
    "gal": "Galatians", "eph": "Ephesians", "phil": "Philippians", "col": "Colossians",
    "heb": "Hebrews", "jas": "James", "rev": "Revelation",
}


def slugify(s: str) -> str:
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")


def split_frontmatter(text: str) -> tuple[str, str]:
    """(frontmatter block including both --- lines and trailing newline, body)."""
    m = re.match(r"---\n.*?\n---[ \t]*\n", text, re.S)
    return (m.group(0), text[m.end():]) if m else ("", text)


def pretty_ref(ref: str) -> str:
    """'Genesis 1 v 1-2' -> 'Genesis 1:1–2'; 'Gen 1:1-2' -> 'Genesis 1:1–2'."""
    ref = ref.strip()
    m = re.match(r"^((?:[1-3]\s?)?[A-Za-z]+(?: [A-Za-z]+)*)\.?\s+(\d+)\s*(?:v|:)\s*(\d+(?:\s*[-–]\s*\d+)?)$", ref)
    if not m:
        return ref
    book, ch, vs = m.groups()
    book = BOOKS.get(book.lower().replace(" ", ""), book)
    return f"{book} {ch}:{re.sub(r'\s*[-–]\s*', '–', vs)}"


def heading_ref(note: Path, body: str) -> str | None:
    """The verse in the note's heading, else the first reading callout or link line."""
    title = re.sub(r"^\d{4}-\d{2}-\d{2}\s*", "", note.stem).strip("() ")
    if re.search(r"\d+\s*(?:v|:)\s*\d+", title):
        return pretty_ref(title)
    m = re.search(r">\s*\[!bible\][+-]?\s*\[([^\]]+?)\s+-\s+[^\]]+\]", body)
    if m:
        return pretty_ref(m.group(1))
    m = re.search(r"\[((?:[1-3]\s?)?[A-Z][a-z]+\.?\s+\d+:\d+(?:[-–]\d+)?)\]\(", body)
    return pretty_ref(m.group(1)) if m else None


def verse_text(body: str) -> tuple[str | None, str | None]:
    """(text, translation): ESV first, else the first other translation block or callout."""
    for label in ("ESV", r"[A-Z][A-Z0-9]+(?:-[A-Z0-9]+)*"):
        text = _translation_text(body, label)
        if text:
            return text
    return None, None


def _translation_text(body: str, label: str) -> tuple[str, str] | None:
    """Verse text from a translation heading block (indented lines) or a [!bible] callout."""
    lines = body.splitlines()
    for i, ln in enumerate(lines):
        hm = re.match(rf"^#{{1,6}}\s*({label})\s*$", ln.strip())
        if hm:
            out = []
            for nxt in lines[i + 1:]:
                if nxt.startswith(("\t", "    ")):
                    out.append(nxt.strip())
                elif nxt.strip() and out:
                    break
                elif nxt.strip().startswith("#"):
                    break
            if out:
                return " ".join(out), hm.group(1)
        cm = re.match(rf"^\s*>\s*\[!bible\].*?\s-\s({label})\]", ln)
        if cm:
            out = []
            for nxt in lines[i + 1:]:
                if not nxt.lstrip().startswith(">"):
                    break
                t = re.sub(r"^\s*>\s?", "", nxt)
                t = re.sub(r"\[\[[^\]|]*\|([^\]]*)\]\]\.?", "", t)   # verse-number links
                t = re.sub(r"%%.*?%%|<[^>]+>", "", t).strip()
                if t:
                    out.append(t)
            if out:
                return " ".join(out), cm.group(1)
    return None


SUBJECT_HINTS = [
    (r"\bmale and female\b", "exactly two human figures only, a bearded man and a woman with long hair, standing together in the lush Garden of Eden surrounded by wild trees, vines and tall grass; they are unclothed but modestly covered by the surrounding vines and grass, not by fig leaves, since that has not happened yet in the story; no robes, no modern clothing, no houses, no farm buildings, no fences, no crop rows"),
    (r"\bsea creatures?\b|\bgreat sea creatures?\b", "sea creatures such as whales and dolphins swimming in the water"),
    (r"\bbirds?\b|\bwinged\b|\bfowl\b", "birds flying across the sky"),
    (r"\blivestock\b|\bcattle\b", "a few wild grazing animals, not farm livestock and not a farm"),
    (r"\bbeasts? of the earth\b|\bwild animals\b|\bcreeping things?\b", "wild animals on the land"),
    (r"\bfish\b", "fish in the water"),
    (r"\bstars?\b", "stars in the sky"),
    (r"\bsun\b", "the sun"),
    (r"\bmoon\b", "the moon"),
    (r"\btrees?\b", "trees"),
    (r"\bplants?\b|\bvegetation\b|\bseed\b", "plants and vegetation"),
]


def subject_clause(verse: str | None) -> str:
    if not verse:
        return ""
    low = verse.lower()
    subjects = [hint for pattern, hint in SUBJECT_HINTS if re.search(pattern, low)]
    if not subjects:
        return ""
    return " The scene must clearly show " + "; and ".join(subjects) + "."


def build_prompt(ref: str, verse: str | None) -> str:
    hints = subject_clause(verse)
    if verse:
        if len(verse) > MAX_VERSE_CHARS:
            verse = verse[:MAX_VERSE_CHARS].rsplit(" ", 1)[0] + "…"
        scene = f'{ref}: "{verse.rstrip(". ")}"'
    else:
        scene = ref
    return (f"Pixel art illustration of {scene}.{hints} Reverent, majestic biblical scene, "
            f"rich colours, soft dramatic light, wide cinematic landscape composition. "
            f"No text, no letters, no words.")


def api_key() -> str | None:
    key = os.environ.get("PIXELLAB_API_KEY")
    env = REPO / ".env"
    if not key and env.is_file():
        for ln in env.read_text(encoding="utf-8").splitlines():
            m = re.match(r"\s*(?:export\s+)?PIXELLAB_API_KEY\s*=\s*(.+?)\s*$", ln)
            if m:
                key = m.group(1).strip().strip('"').strip("'")
    return key or None


def generate(prompt: str, size: tuple[int, int], model: str, seed: int | None, key: str) -> bytes:
    body: dict = {"description": prompt, "image_size": {"width": size[0], "height": size[1]}}
    if model == "pixflux":
        body.update({"text_guidance_scale": 8, "detail": "highly detailed", "shading": "detailed shading"})
        path = "/create-image-pixflux"
    else:
        body.update({"detail": "highly detailed"})
        path = "/create-image-pixen"
    if seed is not None:
        body["seed"] = seed
    req = urllib.request.Request(API + path, data=json.dumps(body).encode(), method="POST",
                                 headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"})
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=180) as r:
                data = json.load(r)
            break
        except urllib.error.HTTPError as e:
            detail = e.read().decode(errors="replace")[:300]
            if e.code in (429, 529) and attempt < 3:
                time.sleep(10 * (attempt + 1))
                continue
            hint = {401: "API key rejected - check PIXELLAB_API_KEY",
                    402: "not enough PixelLab credits - top up at https://www.pixellab.ai/account",
                    422: "request rejected (validation)"}.get(e.code, "")
            sys.exit(f"PixelLab error {e.code} {hint}: {detail}")
    b64 = (data.get("image") or {}).get("base64", "")
    b64 = b64.split(",", 1)[1] if b64.startswith("data:") else b64
    if not b64:
        sys.exit(f"PixelLab returned no image: {str(data)[:300]}")
    usage = data.get("usage") or {}
    if usage:
        print(f"usage: {usage}")
    return base64.b64decode(b64)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("note")
    ap.add_argument("--dry-run", action="store_true", help="show the prompt and plan; call nothing, write nothing")
    ap.add_argument("--force", action="store_true", help="regenerate even if the note already has a header")
    ap.add_argument("--size", default="400x224", help="WIDTHxHEIGHT (pixflux max 400 a side; pixen max 512x512 area)")
    ap.add_argument("--model", choices=["pixflux", "pixen"], default="pixflux")
    ap.add_argument("--seed", type=int)
    a = ap.parse_args()

    note = Path(a.note)
    if not note.is_absolute():
        note = REPO / note
    if not note.is_file():
        sys.exit(f"no such note: {a.note}")
    text = note.read_text(encoding="utf-8")
    fm, body = split_frontmatter(text)
    w, h = (int(x) for x in a.size.lower().split("x"))

    ref = heading_ref(note, body)
    if not ref:
        sys.exit("no verse found in the note's heading, reading callouts or link line; nothing generated")
    verse, version = verse_text(body)
    prompt = build_prompt(ref, verse)
    img = HEADER_DIR / f"{slugify(note.stem)}.png"
    rel = img.relative_to(REPO).as_posix()
    embed = f"![[{rel}|Pixel art: {ref}]]"
    has_embed = bool(HEADER_RE.search(body))

    print(f"note:   {note.relative_to(REPO)}")
    print(f"verse:  {ref} ({f'{version} text from the note' if verse else 'no verse text found - reference only'})")
    print(f"prompt: {prompt}")
    print(f"image:  {rel} ({w}x{h}, {a.model})")
    if has_embed and img.is_file() and not a.force:
        print("skip:   note already has a pixel header (use --force to regenerate)")
        return
    if a.dry_run:
        print("dry run - nothing generated or written")
        return
    key = api_key()
    if not key:
        sys.exit("PIXELLAB_API_KEY is not set (environment or .env in the vault root); "
                 "get a key at https://www.pixellab.ai/account")

    png = generate(prompt, (w, h), a.model, a.seed, key)
    HEADER_DIR.mkdir(parents=True, exist_ok=True)
    img.write_bytes(png)
    print(f"saved:  {rel} ({len(png) // 1024} KB)")

    if has_embed:
        body = HEADER_RE.sub(embed, body, count=1)
    else:
        body = embed + "\n\n" + body.lstrip("\n")
    note.write_text(fm + body, encoding="utf-8")
    print(f"note:   {'updated' if has_embed else 'added'} header embed")


if __name__ == "__main__":
    main()
