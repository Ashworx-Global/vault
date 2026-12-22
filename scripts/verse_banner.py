"""Typographic verse banners for Daily-note headers (used by pixel_header.py --provider banner).

Each banner is a small scene drawn with Pillow, chosen from what the verse is about:

  fall       serpent, naked, ashamed, ate, hid, curse ...   dusk over Eden: violet-to-ember sky,
                                                            first stars, two dark trees
  eden       garden, tree, fruit, river ...                 golden morning garden: light rays,
                                                            trees, rolling hills
  light      light, sun, day, glory, shine ...              sunrise: a glowing sun and long rays
  sea        sea, waters, deep, waves, fish ...             ocean at twilight: layered waves
  night      night, stars, moon, darkness ...               starfield with a crescent moon
  parchment  anything else                                  aged scroll, dark ink, red accent

The verse is set in a large italic serif with one key phrase in the accent colour (the first
sentence someone speaks, or --highlight), inside a double frame with corner ornaments, and the
reference sits beneath between two rules. Random details (stars, branches) are seeded by the
reference, so the same verse always gives the same banner.
"""
from __future__ import annotations

import io
import math
import random
import re
import zlib
from pathlib import Path

SIZE = (1600, 640)
MAX_CHARS = 560

FONTS = {
    "verse": ["/usr/share/fonts/truetype/noto/NotoSerifDisplay-Italic.ttf",
              "/usr/share/fonts/truetype/noto/NotoSerif-Italic.ttf",
              "/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf",
              "/Library/Fonts/Georgia Italic.ttf", "C:/Windows/Fonts/georgiai.ttf"],
    "bold": ["/usr/share/fonts/truetype/noto/NotoSerifDisplay-BoldItalic.ttf",
             "/usr/share/fonts/truetype/noto/NotoSerif-BoldItalic.ttf",
             "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf",
             "/Library/Fonts/Georgia Bold Italic.ttf", "C:/Windows/Fonts/georgiaz.ttf"],
    "ref": ["/usr/share/fonts/truetype/noto/NotoSerifDisplay-Bold.ttf",
            "/usr/share/fonts/truetype/noto/NotoSerif-Bold.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf",
            "/Library/Fonts/Georgia Bold.ttf", "C:/Windows/Fonts/georgiab.ttf"],
}

THEMES = {
    "fall": {"sky": [(16, 14, 34), (58, 30, 60), (150, 70, 46), (214, 128, 58)],
             "ink": (252, 242, 226), "accent": (240, 186, 92), "frame": (222, 170, 96),
             "silhouette": (10, 8, 14), "panel": 120,
             "motifs": ["stars", "glow", "hills", "trees", "grain", "vignette"]},
    "eden": {"sky": [(20, 44, 40), (52, 92, 62), (170, 160, 90), (236, 206, 130)],
             "ink": (252, 248, 232), "accent": (246, 214, 120), "frame": (230, 200, 120),
             "silhouette": (12, 26, 18), "panel": 110,
             "motifs": ["rays", "hills", "trees", "grain", "vignette"]},
    "light": {"sky": [(22, 30, 70), (110, 70, 110), (232, 140, 80), (255, 214, 150)],
              "ink": (255, 250, 238), "accent": (255, 226, 140), "frame": (250, 214, 140),
              "silhouette": (30, 20, 40), "panel": 110,
              "motifs": ["sun", "rays", "hills", "grain", "vignette"]},
    "sea": {"sky": [(8, 18, 40), (20, 52, 86), (52, 110, 136), (150, 178, 170)],
            "ink": (244, 250, 252), "accent": (250, 212, 130), "frame": (200, 214, 210),
            "silhouette": (6, 20, 36), "panel": 110,
            "motifs": ["stars", "glow", "waves", "grain", "vignette"]},
    "night": {"sky": [(4, 6, 20), (12, 18, 46), (30, 36, 80), (60, 54, 100)],
              "ink": (244, 244, 252), "accent": (236, 210, 140), "frame": (200, 190, 150),
              "silhouette": (4, 6, 14), "panel": 90,
              "motifs": ["stars", "moon", "hills", "grain", "vignette"]},
    "parchment": {"sky": [(238, 222, 186), (226, 204, 160), (214, 188, 142), (198, 168, 120)],
                  "ink": (56, 34, 20), "accent": (142, 30, 24), "frame": (120, 76, 40),
                  "silhouette": (120, 80, 40), "panel": 0,
                  "motifs": ["grain", "stains", "burn"]},
}

KEYWORDS = [  # first match wins
    ("fall", r"\b(serpent|naked|ashamed|shame|ate|eaten|hid|hide|curse[ds]?|deceived|sin|fig leaves|afraid)\b"),
    ("eden", r"\b(garden|eden|trees?|fruit|river|plant(ed|s)?|grow|seed)\b"),
    ("light", r"\b(light|sun|day|glory|shine|shone|dawn|morning)\b"),
    ("sea", r"\b(seas?|waters?|deep|waves?|fish|flood|rain)\b"),
    ("night", r"\b(night|stars?|moon|darkness|heavens)\b"),
]


def pick_theme(text: str) -> str:
    low = text.lower()
    for name, pattern in KEYWORDS:
        if re.search(pattern, low):
            return name
    return "parchment"


def shorten(text: str, limit: int = MAX_CHARS) -> str:
    if len(text) <= limit:
        return text
    cut = text[:limit]
    m = re.search(r"^.*[.!?;][”’\"']?(?=\s)", cut, re.S)
    cut = m.group(0) if m and len(m.group(0)) > limit * 0.5 else cut.rsplit(" ", 1)[0]
    return cut.rstrip(" ,;:") + " …"


def key_phrase(text: str) -> str | None:
    """The first sentence someone speaks ('Who told you that you were naked?'), if it is short
    and only part of the verse (a gold verse is no highlight)."""
    for q in re.findall(r"“([^”]+)”?", text):
        m = re.match(r"\s*(.+?[.!?,])(?=[\s”]|$)", q)
        phrase = (m.group(1) if m else q).strip().rstrip(",")
        if 8 <= len(phrase) <= 70 and len(phrase) <= 0.6 * len(text):
            return phrase
    return None


def _font(kind: str, size: int):
    from PIL import ImageFont
    for path in FONTS[kind]:
        if Path(path).is_file():
            return ImageFont.truetype(path, size)
    return ImageFont.load_default(size)


# ---- background layers ---------------------------------------------------------------------

def _sky(size, stops):
    from PIL import Image
    w, h = size
    col = Image.new("RGB", (1, h))
    n = len(stops) - 1
    for y in range(h):
        t = y / (h - 1) * n
        i = min(int(t), n - 1)
        f = t - i
        col.putpixel((0, y), tuple(round(stops[i][k] + (stops[i + 1][k] - stops[i][k]) * f) for k in range(3)))
    return col.resize(size, Image.BILINEAR).convert("RGBA")


def _layer(size):
    from PIL import Image
    return Image.new("RGBA", size, (0, 0, 0, 0))


def _stars(img, rnd):
    from PIL import ImageDraw
    w, h = img.size
    lay = _layer(img.size)
    d = ImageDraw.Draw(lay)
    for _ in range(170):
        x, y = rnd.uniform(0, w), rnd.uniform(0, h) ** 1.6 / h ** 0.6 * 0.7   # denser near the top
        r = rnd.choice([0.8, 1, 1.2, 1.5, 2, 2.6])
        a = rnd.randint(90, 230)
        d.ellipse((x - r, y - r, x + r, y + r), fill=(255, 248, 230, a))
        if r > 2.2:   # a few bright stars with a glint
            d.line((x - r * 4, y, x + r * 4, y), fill=(255, 248, 230, a // 2))
            d.line((x, y - r * 4, x, y + r * 4), fill=(255, 248, 230, a // 2))
    img.alpha_composite(lay)
    return img


def _glow(img, rnd, colour=(255, 170, 90), alpha=120):
    from PIL import ImageDraw, ImageFilter
    w, h = img.size
    lay = _layer(img.size)
    ImageDraw.Draw(lay).ellipse((w * 0.2, h * 0.55, w * 0.8, h * 1.35), fill=(*colour, alpha))
    img.alpha_composite(lay.filter(ImageFilter.GaussianBlur(h * 0.16)))
    return img


def _sun(img, rnd):
    from PIL import ImageDraw, ImageFilter
    w, h = img.size
    _glow(img, rnd, (255, 200, 120), 170)
    lay = _layer(img.size)
    cx, cy, r = w * 0.8, h * 0.74, h * 0.1   # low on the right, clear of the text and reference
    ImageDraw.Draw(lay).ellipse((cx - r, cy - r, cx + r, cy + r), fill=(255, 236, 180, 230))
    img.alpha_composite(lay.filter(ImageFilter.GaussianBlur(6)))
    return img


def _rays(img, rnd):
    from PIL import ImageDraw, ImageFilter
    w, h = img.size
    lay = _layer(img.size)
    d = ImageDraw.Draw(lay)
    ox, oy = w * rnd.uniform(0.42, 0.58), -h * 0.35
    for i in range(14):
        ang = math.radians(rnd.uniform(25, 155))
        spread = math.radians(rnd.uniform(1.5, 4))
        far = h * 2.2
        pts = [(ox, oy),
               (ox + far * math.cos(ang - spread), oy + far * math.sin(ang - spread)),
               (ox + far * math.cos(ang + spread), oy + far * math.sin(ang + spread))]
        d.polygon(pts, fill=(255, 238, 190, rnd.randint(14, 30)))
    img.alpha_composite(lay.filter(ImageFilter.GaussianBlur(10)))
    return img


def _moon(img, rnd):
    from PIL import Image, ImageDraw, ImageFilter
    w, h = img.size
    cx, cy, r = w * 0.84, h * 0.24, h * 0.09
    glow = _layer(img.size)
    ImageDraw.Draw(glow).ellipse((cx - r * 2.4, cy - r * 2.4, cx + r * 2.4, cy + r * 2.4), fill=(220, 220, 255, 50))
    img.alpha_composite(glow.filter(ImageFilter.GaussianBlur(r)))
    mask = Image.new("L", img.size, 0)
    md = ImageDraw.Draw(mask)
    md.ellipse((cx - r, cy - r, cx + r, cy + r), fill=255)
    md.ellipse((cx - r * 0.55, cy - r * 1.15, cx + r * 1.45, cy + r * 0.85), fill=0)   # crescent
    img.paste((246, 238, 210, 255), mask=mask)
    return img


def _hills(img, rnd, colour):
    from PIL import ImageDraw
    w, h = img.size
    for layer, (base, amp, shade) in enumerate(((0.80, 0.05, 0.55), (0.88, 0.04, 1.0))):
        lay = _layer(img.size)
        ph1, ph2 = rnd.uniform(0, 6.3), rnd.uniform(0, 6.3)
        pts = [(x, h * base + h * amp * (math.sin(x / w * 5 + ph1) + 0.5 * math.sin(x / w * 11 + ph2)))
               for x in range(0, w + 20, 20)]
        c = tuple(round(v * shade + 40 * (1 - shade)) for v in colour)
        ImageDraw.Draw(lay).polygon(pts + [(w, h), (0, h)], fill=(*c, 255 if layer else 170))
        img.alpha_composite(lay)
    return img


def _tree(d, rnd, x, y, ang, length, width, depth, colour):
    x2, y2 = x + length * math.cos(ang), y - length * math.sin(ang)
    d.line((x, y, x2, y2), fill=colour, width=max(1, round(width)))
    if depth == 0:
        for _ in range(3):   # leaf cluster
            r = rnd.uniform(5, 11)
            lx, ly = x2 + rnd.uniform(-8, 8), y2 + rnd.uniform(-8, 8)
            d.ellipse((lx - r, ly - r, lx + r, ly + r), fill=colour)
        return
    for sign in (-1, 1):
        _tree(d, rnd, x2, y2, ang + sign * math.radians(rnd.uniform(16, 34)),
              length * rnd.uniform(0.66, 0.8), width * 0.68, depth - 1, colour)
    if rnd.random() < 0.3:
        _tree(d, rnd, x2, y2, ang + math.radians(rnd.uniform(-8, 8)), length * 0.7, width * 0.6, depth - 1, colour)


def _trees(img, rnd, colour):
    from PIL import ImageDraw
    w, h = img.size
    lay = _layer(img.size)
    d = ImageDraw.Draw(lay)
    c = (*colour, 255)
    _tree(d, rnd, w * 0.075, h * 0.97, math.radians(84), h * 0.2, h * 0.04, 8, c)
    _tree(d, rnd, w * 0.93, h * 0.97, math.radians(97), h * 0.17, h * 0.034, 8, c)
    img.alpha_composite(lay)
    return img


def _waves(img, rnd, colour):
    from PIL import ImageDraw
    w, h = img.size
    for i in range(7):
        lay = _layer(img.size)
        base = h * (0.72 + i * 0.045)
        ph, amp, freq = rnd.uniform(0, 6.3), h * rnd.uniform(0.008, 0.02), rnd.uniform(6, 14)
        pts = [(x, base + amp * math.sin(x / w * freq * math.pi + ph)) for x in range(0, w + 10, 10)]
        t = i / 6
        c = tuple(round(v * (1 - t * 0.6)) for v in (40, 96, 130))
        d = ImageDraw.Draw(lay)
        d.polygon(pts + [(w, h), (0, h)], fill=(*c, 235))
        d.line(pts, fill=(200, 230, 240, 70), width=2)   # foam line
        img.alpha_composite(lay)
    return img


def _grain(img, rnd, strength=9):
    from PIL import Image
    noise = Image.effect_noise(img.size, 40).convert("RGBA")
    noise.putalpha(strength)
    img.alpha_composite(noise)
    return img


def _vignette(img, rnd, strength=170):
    from PIL import Image, ImageDraw, ImageFilter
    w, h = img.size
    mask = Image.new("L", img.size, strength)
    ImageDraw.Draw(mask).ellipse((-w * 0.1, -h * 0.25, w * 1.1, h * 1.25), fill=0)
    mask = mask.filter(ImageFilter.GaussianBlur(h * 0.2))
    dark = Image.new("RGBA", img.size, (0, 0, 0, 255))
    dark.putalpha(mask)
    img.alpha_composite(dark)
    return img


def _stains(img, rnd):
    from PIL import ImageDraw, ImageFilter
    w, h = img.size
    lay = _layer(img.size)
    d = ImageDraw.Draw(lay)
    for _ in range(9):
        x, y, r = rnd.uniform(0, w), rnd.uniform(0, h), rnd.uniform(h * 0.08, h * 0.3)
        d.ellipse((x - r, y - r * 0.7, x + r, y + r * 0.7), fill=(120, 80, 30, rnd.randint(12, 30)))
    img.alpha_composite(lay.filter(ImageFilter.GaussianBlur(h * 0.06)))
    return img


def _burn(img, rnd):
    from PIL import Image, ImageDraw, ImageFilter
    w, h = img.size
    mask = Image.new("L", img.size, 255)
    ImageDraw.Draw(mask).rounded_rectangle((w * 0.03, h * 0.06, w * 0.97, h * 0.94), radius=h * 0.1, fill=0)
    mask = mask.filter(ImageFilter.GaussianBlur(h * 0.07))
    edge = Image.new("RGBA", img.size, (90, 50, 18, 255))
    edge.putalpha(mask.point(lambda v: v * 0.85))
    img.alpha_composite(edge)
    return img


# ---- frame and text ------------------------------------------------------------------------

def _corner(d, x, y, sx, sy, s, colour):
    """A small flourish: two arcs curling out of the corner and a diamond."""
    d.arc(_box(x, y, s * sx, s * sy), *_arc_angles(sx, sy), fill=colour, width=2)
    d.arc(_box(x + s * 0.35 * sx, y + s * 0.35 * sy, s * 0.55 * sx, s * 0.55 * sy),
          *_arc_angles(sx, sy), fill=colour, width=2)
    cx, cy, r = x + s * 0.18 * sx, y + s * 0.18 * sy, s * 0.11
    d.polygon([(cx, cy - r), (cx + r, cy), (cx, cy + r), (cx - r, cy)], fill=colour)


def _box(x, y, dx, dy):
    xs, ys = sorted((x, x + dx)), sorted((y, y + dy))
    return (xs[0], ys[0], xs[1], ys[1])


def _arc_angles(sx, sy):
    # draw the quarter of the circle that faces into the banner
    return {(1, 1): (180, 270), (-1, 1): (270, 360), (1, -1): (90, 180), (-1, -1): (0, 90)}[(sx, sy)]


def _frame(img, th):
    from PIL import ImageDraw
    w, h = img.size
    d = ImageDraw.Draw(img)
    c = (*th["frame"], 255)
    m1, m2 = round(h * 0.045), round(h * 0.065)
    d.rectangle((m1, m1, w - m1, h - m1), outline=c, width=3)
    d.rectangle((m2, m2, w - m2, h - m2), outline=(*th["frame"], 170), width=1)
    s = h * 0.14
    for x, sx in ((m2, 1), (w - m2, -1)):
        for y, sy in ((m2, 1), (h - m2, -1)):
            _corner(d, x, y, sx, sy, s, c)
    return m2


def _panel(img, box, alpha):
    from PIL import ImageDraw, ImageFilter
    if not alpha:
        return
    lay = _layer(img.size)
    ImageDraw.Draw(lay).rounded_rectangle(box, radius=40, fill=(0, 0, 0, alpha))
    img.alpha_composite(lay.filter(ImageFilter.GaussianBlur(40)))


def _width(ln, font, bold):
    """Width of a line of (word, highlighted) pairs, each word in its own font."""
    space = font.getlength(" ")
    return sum((bold if on else font).getlength(t) for t, on in ln) + space * (len(ln) - 1)


def _layout(words, font, bold, max_w):
    lines, line = [], []
    for wd in words:
        if line and _width(line + [wd], font, bold) > max_w:
            lines.append(line)
            line = [wd]
        else:
            line.append(wd)
    return lines + [line]


def make_banner(text: str, ref: str, translation: str | None = None, size=SIZE,
                theme: str | None = None, highlight: str | None = None) -> bytes:
    from PIL import ImageDraw, ImageFilter

    w, h = size
    text = shorten(text)
    name = theme or pick_theme(text)
    th = THEMES[name]
    rnd = random.Random(zlib.crc32(ref.encode()))

    img = _sky(size, th["sky"])
    for motif in th["motifs"]:
        fn = {"stars": _stars, "glow": _glow, "sun": _sun, "rays": _rays, "moon": _moon,
              "grain": _grain, "vignette": _vignette, "stains": _stains, "burn": _burn}.get(motif)
        if fn:
            fn(img, rnd)
        elif motif == "hills":
            _hills(img, rnd, th["silhouette"])
        elif motif == "trees":
            _trees(img, rnd, th["silhouette"])
        elif motif == "waves":
            _waves(img, rnd, th["silhouette"])

    inner = _frame(img, th)

    # words, with the key phrase marked
    phrase = highlight if highlight is not None else key_phrase(text)
    hl_start = text.find(phrase) if phrase else -1
    hl_end = hl_start + len(phrase) if hl_start >= 0 else -1
    words = []
    for m in re.finditer(r"\S+", text):
        on = hl_start >= 0 and m.start() < hl_end and m.end() > hl_start
        words.append((m.group(0), on))

    pad_x = round(w * 0.13)
    ref_size = round(h * 0.055)
    ref_font = _font("ref", ref_size)
    area_top, area_bottom = h * 0.17, h - inner - ref_size * 2.9
    for s in range(round(h * 0.105), 15, -1):
        font, bold = _font("verse", s), _font("bold", s)
        lines = _layout(words, font, bold, w - 2 * pad_x)
        line_h = round(s * 1.34)
        if line_h * len(lines) <= area_bottom - area_top:
            break
    block_h = line_h * len(lines)
    top = area_top + (area_bottom - area_top - block_h) / 2
    widest = max(_width(ln, font, bold) for ln in lines)
    _panel(img, (w / 2 - widest / 2 - 60, top - 40, w / 2 + widest / 2 + 60, h - inner - ref_size * 0.6),
           th["panel"])

    # soft shadow, then the text
    shadow = _layer(img.size)
    sd, d = ImageDraw.Draw(shadow), ImageDraw.Draw(img)
    dark = th["panel"] > 0
    for pass_ in ("shadow", "text"):
        y = top
        for ln in lines:
            xi = w / 2 - _width(ln, font, bold) / 2
            for t, on in ln:
                f = bold if on else font
                if pass_ == "shadow":
                    sd.text((xi + 2, y + 3), t, font=f, fill=(0, 0, 0, 200 if dark else 40))
                else:
                    d.text((xi, y), t, font=f, fill=th["accent"] if on else th["ink"])
                xi += f.getlength(t) + font.getlength(" ")
            y += line_h
        if pass_ == "shadow":
            img.alpha_composite(shadow.filter(ImageFilter.GaussianBlur(4)))
            d = ImageDraw.Draw(img)

    # ornament above the text: rule — diamond — rule
    oy = top - h * 0.055
    acc = th["frame"]
    d.line((w / 2 - 90, oy, w / 2 - 14, oy), fill=acc, width=2)
    d.line((w / 2 + 14, oy, w / 2 + 90, oy), fill=acc, width=2)
    d.polygon([(w / 2, oy - 8), (w / 2 + 8, oy), (w / 2, oy + 8), (w / 2 - 8, oy)], fill=acc)

    # reference between two rules
    ref_text = ref.upper() + (f"  ·  {translation}" if translation else "")
    ry = h - inner - ref_size * 1.6
    d.text((w / 2, ry), ref_text, font=ref_font, anchor="mm", fill=th["accent"])
    half, rule = ref_font.getlength(ref_text) / 2, round(w * 0.06)
    for sx in (-1, 1):
        x0 = w / 2 + sx * (half + ref_size * 0.8)
        d.line((x0, ry, x0 + sx * rule, ry), fill=acc, width=2)
        d.ellipse((x0 + sx * rule - 4, ry - 4, x0 + sx * rule + 4, ry + 4), fill=acc)

    out = io.BytesIO()
    # 256 dithered colours keep the PNG small (grain and gradients make a full-colour one ~1 MB)
    img.convert("RGB").quantize(256, dither=1).save(out, "PNG", optimize=True)
    return out.getvalue()
