#!/usr/bin/env python3
"""Generate one header picture for a Daily note and embed it under the note's frontmatter.

The picture illustrates the verse named in the note's heading (for example
"2026-11-06 (Genesis 1 v 1-2)"). It is saved to Daily/Pixel-Headers/<note-slug>.png (the folder
keeps its old name so existing embeds and the site build keep working) and embedded as the
first line of the note body:

    ![[Daily/Pixel-Headers/2026-11-06-genesis-1-v-1-2.png|Illustration: Genesis 1:1–2]]

scripts/build-site.py shows that embed centred above the daily page's title.

Providers (--provider):
  banner    (default from 2026-12-22) no picture model: the verse itself, drawn as a typographic
            banner (1600x640) in a scene chosen from the verse (scripts/verse_banner.py: dusk
            over Eden, a garden morning, sunrise, sea, night sky or parchment) - the ESV text under the note's "## ESV" heading (verse numbers
            removed, long passages cut at a sentence end) with the reference beneath. No API key.
  gemini    (default 2026-12-17 to 2026-12-21) a painted biblical illustration, 1280x720, from Google's
            Gemini image model. The prompt names the passage and, when the note has it, quotes
            the ESV text, and asks for the scene the verses actually describe. Key:
            GEMINI_API_KEY (https://aistudio.google.com/apikey). Model: --gemini-model or
            GEMINI_IMAGE_MODEL, default gemini-3.1-flash-image-preview.
  pixellab  the earlier pixel-art headers (400x224). Key: PIXELLAB_API_KEY
            (https://www.pixellab.ai/account).
Keys are read from the environment or the vault's git-ignored .env.

Usage:
    python3 scripts/pixel_header.py "Daily/<note>.md" [--dry-run] [--force]
                                    [--provider gemini|pixellab] [--gemini-model NAME]
                                    [--size 400x224] [--model pixflux|pixen] [--seed N]
                                    [--prompt "verse text"] [--ref "Genesis 2:7"] [--overlay "verse text"]
                                    [--scene "what to show"]

--prompt replaces the note's verse text in the image prompt, and --ref the reference shown with it.
--scene adds your own description of what the picture should show.
--overlay writes that text (with the reference) over the bottom of the finished picture to promote
the verse. Image models garble lettering, so the text is drawn afterwards with Pillow (pixel art
on a 2x nearest-neighbour copy so both the pixels and the letters stay sharp on the site).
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
GEMINI_API = "https://generativelanguage.googleapis.com/v1beta/models"
GEMINI_MODEL = "gemini-3.1-flash-image-preview"
PAINTED_SIZE = (1280, 720)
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
    m = re.match(r"^((?:[1-3]\s?)?[A-Za-z]+(?: [A-Za-z]+)*)\.?\s+(\d+)\s*(?:v|:)\s*(\d+(?:\s*(?:[-–]|to)\s*\d+)?)$", ref)
    if not m:
        return ref
    book, ch, vs = m.groups()
    book = BOOKS.get(book.lower().replace(" ", ""), book)
    return f"{book} {ch}:{re.sub(r'\s*(?:[-–]|to)\s*', '–', vs)}"


def heading_ref(note: Path, body: str) -> str | None:
    """The verse in the note's heading, else the first reading callout or link line."""
    title = re.sub(r"^\d{4}-\d{2}-\d{2}\s*", "", note.stem).strip("() ")
    m = re.search(r"(?:^|\s)((?:[1-3]\s?)?[A-Z][a-z]+\.?\s+\d+\s*(?:v|:)\s*\d+(?:\s*(?:[-–]|to)\s*\d+)?)\s*$", title)
    if m:   # "Blame - Genesis 3 v 11 to 13" -> the reference at the end
        return pretty_ref(m.group(1))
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
                    t = re.sub(r"%%.*?%%", "", nxt).strip()   # template placeholder ("%% Paste the ESV text here. %%")
                    if t:
                        out.append(t)
                elif nxt.strip():   # the block ends at the first unindented line (an empty block
                    break           # must not borrow a quote from the reflection further down)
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
    (r"\bformed (?:a|the) man\b.*\bdust\b|\bdust of the ground\b",
     "one man, newly shaped from reddish-brown earth, lying on the bare ground in a quiet misty land "
     "beside a gentle stream; a soft beam of golden light and a gentle glowing breath descend from the "
     "sky onto his face as he comes to life; no explosion, no fire, no smoke cloud, no mushroom cloud"),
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


def build_prompt(ref: str, verse: str | None, show_ref: bool = True, overlay: bool = False) -> str:
    """show_ref=False keeps the reference out of the prompt (models tend to letter it into the
    picture); overlay=True keeps the subject clear of the bottom third, where the text goes."""
    hints = subject_clause(verse)
    if verse:
        if len(verse) > MAX_VERSE_CHARS:
            verse = verse[:MAX_VERSE_CHARS].rsplit(" ", 1)[0] + "…"
        scene = f'{ref}: "{verse.rstrip(". ")}"' if show_ref else f'the Bible verse "{verse.rstrip(". ")}"'
    else:
        scene = ref
    layout = " Keep the main subject in the upper two thirds of the picture." if overlay else ""
    return (f"Pixel art illustration of {scene}.{hints} Reverent, majestic biblical scene, "
            f"rich colours, soft dramatic light, wide cinematic landscape composition.{layout} "
            f"No text, no letters, no words, no signature, no watermark.")


def build_painted_prompt(ref: str, verse: str | None, scene: str | None = None, overlay: bool = False) -> str:
    """Prompt for a capable general image model: name the passage so the model can draw on what
    it says, quote the note's text when there is one, and ask for the events it describes."""
    if verse and len(verse) > MAX_VERSE_CHARS:
        verse = verse[:MAX_VERSE_CHARS].rsplit(" ", 1)[0] + "…"
    text = f' The passage reads: "{verse.rstrip(". ")}".' if verse else ""
    own = f" Show this: {scene.rstrip('. ')}." if scene else ""
    layout = " Keep the main subject in the upper two thirds; the bottom third is calmer, for a caption." if overlay else ""
    return (f"A painted biblical illustration of {ref} (ESV).{text}{own} Depict faithfully and literally the "
            "people, places and events this passage describes, as in a classic illustrated Bible: "
            "accurate to the text and its ancient Near Eastern setting, no modern objects, modest and "
            "reverent (figures in Eden are modestly covered by foliage or simple garments). "
            "Rich oil-painting style, warm natural light, wide cinematic 16:9 landscape composition."
            f"{layout} Absolutely no text, letters, words, captions, signature or watermark in the image.")


def api_key(name: str = "PIXELLAB_API_KEY") -> str | None:
    key = os.environ.get(name)
    env = REPO / ".env"
    if not key and env.is_file():
        for ln in env.read_text(encoding="utf-8").splitlines():
            m = re.match(rf"\s*(?:export\s+)?{name}\s*=\s*(.+?)\s*$", ln)
            if m:
                key = m.group(1).strip().strip('"').strip("'")
    return key or None


def generate_gemini(prompt: str, model: str, key: str, size: tuple[int, int] = PAINTED_SIZE) -> bytes:
    """One picture from the Gemini API (generateContent with an image response), returned as a
    PNG centre-cropped and resized to `size` (the model may ignore the requested aspect ratio)."""
    import io
    from PIL import Image

    body = {"contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"responseModalities": ["IMAGE"], "imageConfig": {"aspectRatio": "16:9"}}}
    req = urllib.request.Request(f"{GEMINI_API}/{model}:generateContent", data=json.dumps(body).encode(),
                                 method="POST", headers={"x-goog-api-key": key, "Content-Type": "application/json"})
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=240) as r:
                data = json.load(r)
            break
        except urllib.error.HTTPError as e:
            detail = e.read().decode(errors="replace")[:400]
            quota = "quota" in detail.lower()   # out of quota (e.g. the free tier, which has no image
            if e.code in (429, 500, 503) and attempt < 3 and not quota:   # quota): retrying won't help
                time.sleep(15 * (attempt + 1))
                continue
            if quota:
                sys.exit("Gemini error 429: this key has no image quota. Image models need billing: "
                         "turn it on for the key's project at https://aistudio.google.com/apikey "
                         f"(\"Set up billing\"), then run again. {detail[:200]}")
            hint = {400: "request rejected (check the model name with --gemini-model)",
                    403: "API key rejected or the API is not enabled - check GEMINI_API_KEY",
                    404: "model not found - pass a current one with --gemini-model",
                    429: "rate limit or quota reached (billing may need enabling at aistudio.google.com)"}.get(e.code, "")
            sys.exit(f"Gemini error {e.code} {hint}: {detail}")
    raw = None
    for cand in data.get("candidates") or []:
        for part in (cand.get("content") or {}).get("parts") or []:
            inline = part.get("inlineData") or part.get("inline_data")
            if inline and inline.get("data"):
                raw = base64.b64decode(inline["data"])
                break
        if raw:
            break
    if not raw:
        reason = (data.get("promptFeedback") or {}).get("blockReason") or \
                 [c.get("finishReason") for c in data.get("candidates") or []]
        sys.exit(f"Gemini returned no image ({reason}); try --scene to describe it differently: {str(data)[:300]}")
    if data.get("usageMetadata"):
        print(f"usage: {data['usageMetadata']}")
    img = Image.open(io.BytesIO(raw)).convert("RGB")
    tw, th = size
    scale = max(tw / img.width, th / img.height)
    img = img.resize((round(img.width * scale), round(img.height * scale)), Image.LANCZOS)
    left, top = (img.width - tw) // 2, (img.height - th) // 2
    img = img.crop((left, top, left + tw, top + th))
    out = io.BytesIO()
    img.save(out, "PNG", optimize=True)
    return out.getvalue()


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


OVERLAY_FONTS = [
    "/usr/share/fonts/truetype/noto/NotoSerif-Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSerif-Bold.ttf",
    "/Library/Fonts/Georgia Bold.ttf", "C:/Windows/Fonts/georgiab.ttf",
]


def _font(size: int):
    from PIL import ImageFont
    for path in OVERLAY_FONTS:
        if Path(path).is_file():
            return ImageFont.truetype(path, size)
    return ImageFont.load_default(size)


def add_overlay(png: bytes, text: str, ref: str, scale: int = 2) -> bytes:
    """Write the verse and reference across the bottom (pixel art: upscaled first, nearest neighbour)."""
    import io
    from PIL import Image, ImageDraw

    img = Image.open(io.BytesIO(png)).convert("RGBA")
    if scale > 1:
        img = img.resize((img.width * scale, img.height * scale), Image.NEAREST)
    w, h = img.size
    pad = round(w * 0.035)
    quote = f"“{' '.join(text.split()).strip('“”\" ')}”"

    def wrap(font) -> list[str]:
        lines, line = [], ""
        for word in quote.split():
            trial = f"{line} {word}".strip()
            if font.getlength(trial) <= w - 2 * pad:
                line = trial
            else:
                lines.append(line)
                line = word
        return lines + [line]

    # Keep the text a low, compact band so it covers as little of the picture as possible:
    # two lines if the verse fits at a readable size, otherwise three, shrinking to fit.
    size, lines = 12, [quote]
    for max_lines, floor in ((2, round(h * 0.048)), (3, 12)):
        for s in range(round(h * 0.066), floor - 1, -1):
            if len(wrap(_font(s))) <= max_lines:
                size, lines = s, wrap(_font(s))
                break
        else:
            continue
        break
    font = _font(size)
    ref_font = _font(max(12, round(size * 0.72)))
    line_h = round(size * 1.25)
    block_h = line_h * len(lines) + round(size * 1.1)
    top = h - pad * 0.6 - block_h

    # darken just the strip behind the text so it reads on any picture
    shade = Image.new("RGBA", img.size, (0, 0, 0, 0))
    sd = ImageDraw.Draw(shade)
    fade_start = max(0, int(top - h * 0.07))
    for y in range(fade_start, h):
        a = int(205 * min(1, (y - fade_start) / max(1, top - fade_start + h * 0.05)))
        sd.line([(0, y), (w, y)], fill=(12, 8, 4, a))
    img = Image.alpha_composite(img, shade)

    d = ImageDraw.Draw(img)
    y = top
    for ln in lines:
        d.text((w / 2, y), ln, font=font, anchor="ma", fill=(255, 248, 232),
               stroke_width=max(1, size // 12), stroke_fill=(20, 12, 4))
        y += line_h
    d.text((w / 2, y + round(size * 0.15)), f"— {ref}", font=ref_font, anchor="ma",
           fill=(234, 192, 98), stroke_width=max(1, size // 14), stroke_fill=(20, 12, 4))

    out = io.BytesIO()
    img.convert("RGB").save(out, "PNG", optimize=True)
    return out.getvalue()


BANNER_SIZE = (1600, 640)
BANNER_MAX_CHARS = 560   # longer passages are cut at a sentence end and marked with …


def banner_verse_text(body: str) -> tuple[str | None, str | None]:
    """(text, translation) for the banner: everything under the ESV heading (else the first
    translation heading) up to the next heading, verse numbers removed; else verse_text()."""
    lines = body.splitlines()
    for label in ("ESV", r"[A-Z][A-Z0-9]+(?:-[A-Z0-9]+)*"):
        for i, ln in enumerate(lines):
            hm = re.match(rf"^#{{1,6}}\s*({label})\s*$", ln.strip())
            if not hm:
                continue
            out = []
            for nxt in lines[i + 1:]:
                if re.match(r"^\s*#{1,6}\s", nxt):
                    break
                t = re.sub(r"%%.*?%%|<[^>]+>", "", nxt).strip()
                t = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", t)   # leftover markdown links
                if t:
                    out.append(t)
            text = clean_verse(" ".join(out))
            if text:
                return text, hm.group(1)
    text, version = verse_text(body)
    return (clean_verse(text), version) if text else (None, None)


def clean_verse(text: str) -> str:
    """Drop verse numbers ('11 He said … 12 The man said') and squeeze spaces."""
    text = re.sub(r"(^|(?<=[\s.,;:!?”’\"']))\d{1,3}\s+(?=[“‘\"'(A-Za-z])", "", text)
    return " ".join(text.split())


def shorten(text: str, limit: int = BANNER_MAX_CHARS) -> str:
    import verse_banner
    return verse_banner.shorten(text, limit)


def make_banner(text: str, ref: str, translation: str | None = None,
                size: tuple[int, int] = BANNER_SIZE, theme: str | None = None,
                highlight: str | None = None) -> bytes:
    """The verse as a themed typographic banner (scripts/verse_banner.py)."""
    import verse_banner
    return verse_banner.make_banner(text, ref, translation, size, theme, highlight)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("note")
    ap.add_argument("--dry-run", action="store_true", help="show the prompt and plan; call nothing, write nothing")
    ap.add_argument("--force", action="store_true", help="regenerate even if the note already has a header")
    ap.add_argument("--provider", choices=["banner", "gemini", "pixellab"], default="banner",
                    help="banner: the verse as a typographic graphic (default, no API key); "
                         "gemini: painted illustration; pixellab: the earlier pixel art")
    ap.add_argument("--gemini-model", default=os.environ.get("GEMINI_IMAGE_MODEL", GEMINI_MODEL))
    ap.add_argument("--scene", help="your own description of what the picture should show (gemini)")
    ap.add_argument("--size", help="WIDTHxHEIGHT (gemini default 1280x720; pixellab default 400x224, "
                                   "pixflux max 400 a side, pixen max 512x512 area)")
    ap.add_argument("--model", choices=["pixflux", "pixen"], default="pixflux", help="PixelLab model")
    ap.add_argument("--seed", type=int)
    ap.add_argument("--theme", choices=["fall", "eden", "light", "sea", "night", "parchment"],
                    help="banner scene (default: chosen from the verse's words)")
    ap.add_argument("--highlight", help="banner: the phrase to set in gold (default: the first sentence spoken; '' for none)")
    ap.add_argument("--prompt", help="verse text to use (banner: the words shown) instead of the note's translation block")
    ap.add_argument("--ref", help="reference for the prompt, overlay and alt text (default: the note's heading)")
    ap.add_argument("--overlay", help="text to write over the bottom of the picture (with the reference)")
    a = ap.parse_args()

    note = Path(a.note)
    if not note.is_absolute():
        note = REPO / note
    if not note.is_file():
        sys.exit(f"no such note: {a.note}")
    text = note.read_text(encoding="utf-8")
    fm, body = split_frontmatter(text)
    banner = a.provider == "banner"
    painted = a.provider == "gemini"
    size = a.size or ("{}x{}".format(*BANNER_SIZE) if banner else
                      "{}x{}".format(*PAINTED_SIZE) if painted else "400x224")
    w, h = (int(x) for x in size.lower().split("x"))

    ref = pretty_ref(a.ref) if a.ref else heading_ref(note, body)
    if not ref:
        sys.exit("no verse found in the note's heading, reading callouts or link line; nothing generated")
    if a.prompt:
        verse, version = " ".join(a.prompt.split()), "--prompt"
    elif banner:
        verse, version = banner_verse_text(body)
    else:
        verse, version = verse_text(body)
    if banner:
        if not verse:
            sys.exit(f"no verse text found under a translation heading for {ref}; pass it with --prompt")
        import verse_banner
        prompt = (f"banner ({a.theme or verse_banner.pick_theme(verse)} scene, gold: "
                  f"{a.highlight if a.highlight is not None else verse_banner.key_phrase(shorten(verse))}): "
                  f"{shorten(verse)} — {ref} ({version})")
    elif painted:
        prompt = build_painted_prompt(ref, verse, a.scene, overlay=bool(a.overlay))
    else:
        prompt = build_prompt(ref, verse, show_ref=not a.prompt, overlay=bool(a.overlay))
    img = HEADER_DIR / f"{slugify(note.stem)}.png"
    rel = img.relative_to(REPO).as_posix()
    alt = f"{'Illustration' if painted else 'Pixel art'}: {ref}"
    if banner:   # the verse is the picture, so the alt text carries it
        alt = f"{ref}: {shorten(verse)}"
    elif a.overlay:  # the verse is in the picture, so screen readers and search need it in the alt text
        alt += f" — “{' '.join(a.overlay.split()).strip('“”\" ')}”"
    embed = f"![[{rel}|{alt.replace(']', '')}]]"
    has_embed = bool(HEADER_RE.search(body))

    print(f"note:   {note.relative_to(REPO)}")
    print(f"verse:  {ref} ({'text from --prompt' if a.prompt else f'{version} text from the note' if verse else 'no verse text found - reference only'})")
    print(f"prompt: {prompt}")
    print(f"image:  {rel} ({w}x{h}, {'text banner' if banner else a.gemini_model if painted else 'pixellab ' + a.model})")
    if a.overlay:
        print(f"overlay: “{' '.join(a.overlay.split())}” — {ref}"
              + ("" if painted else f" (picture saved at 2x, {w * 2}x{h * 2})"))
    if has_embed and img.is_file() and not a.force:
        print("skip:   note already has a header picture (use --force to regenerate)")
        return
    if a.dry_run:
        print("dry run - nothing generated or written")
        return
    if banner:
        png = make_banner(verse, ref, None if version == "--prompt" else version, (w, h), a.theme, a.highlight)
    elif painted:
        key = api_key("GEMINI_API_KEY")
        if not key:
            sys.exit("GEMINI_API_KEY is not set (environment or .env in the vault root); "
                     "get a key at https://aistudio.google.com/apikey")
        png = generate_gemini(prompt, a.gemini_model, key, (w, h))
    else:
        key = api_key()
        if not key:
            sys.exit("PIXELLAB_API_KEY is not set (environment or .env in the vault root); "
                     "get a key at https://www.pixellab.ai/account")
        png = generate(prompt, (w, h), a.model, a.seed, key)
    if a.overlay and not banner:
        raw = REPO / ".cache" / "pixel-headers" / img.name  # clean picture, so the overlay can be redone
        raw.parent.mkdir(parents=True, exist_ok=True)
        raw.write_bytes(png)
        png = add_overlay(png, a.overlay, ref, scale=1 if painted else 2)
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
