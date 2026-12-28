#!/usr/bin/env python3
"""Make a tall, word-based Pinterest pin (2000x3000) from a Bible passage.

  python3 scripts/verse_pin.py "Joshua 1:9"                      # style picked from the verse
  python3 scripts/verse_pin.py "Joshua 1:9" --style all          # every style, plus a contact sheet
  python3 scripts/verse_pin.py "Genesis 3:9" --text "But the Lord God called to the man, *Where are you?*"

The verse is set as word art: the words between *stars* are huge, the rest is small italic between
them. --big "be strong|your God" marks phrases in the verse it found; without either, the script
picks key words itself.

Where the words come from: --text, else a page in Bible/ for exactly that passage (ESV, then NIV),
else the World English Bible (public domain) from bible-api.com, kept in .cache/verse-pins/.

Styles: sunrise, olive, night, arch, poster, sea, window. The art is drawn as SVG here and rendered
by Google Chrome (headless), so there is no image API and no cost. Random details are seeded by
the reference: the same verse always gives the same pin, and --seed gives another arrangement.

Pins are saved in Resources/Pinterest-Pins/<passage>/ with pin.txt (title, description, alt text
and link to paste into Pinterest). Nothing is posted.
"""
from __future__ import annotations

import argparse
import json
import math
import random
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.parse
import urllib.request
import zlib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "scripts"))
from pixel_header import pretty_ref, slugify  # noqa: E402

OUT = REPO / "Resources" / "Pinterest-Pins"
CACHE = REPO / ".cache" / "verse-pins"
SITE = "manofgod.online"
W, H = 1000, 1500
MAX_CHARS = 330
CHROMES = ["google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "microsoft-edge",
           "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
           "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
           "C:/Program Files/Google/Chrome/Application/chrome.exe"]


# ---------------------------------------------------------------- the words

def vault_verse(ref: str, bible: Path = REPO / "Bible") -> tuple[str, str] | None:
    """(text, translation) from the Bible/ page for exactly this passage."""
    for page in bible.glob(f"{ref.split(':')[0]} v *.md"):
        if pretty_ref(page.stem) != ref:
            continue
        body = page.read_text(encoding="utf-8")
        for tr in ("ESV", "NIV"):
            m = re.search(rf"^> \*\*{tr}\*\* — (?!_paste)(.+)$", body, re.M)
            if m:
                return m.group(1).strip(), tr
    return None


def web_verse(ref: str) -> tuple[str, str]:
    cached = CACHE / f"{slugify(ref)}.json"
    if cached.is_file():
        data = json.loads(cached.read_text(encoding="utf-8"))
    else:
        url = f"https://bible-api.com/{urllib.parse.quote(ref.replace('–', '-'))}?translation=web"
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "verse-pin"})
            with urllib.request.urlopen(req, timeout=20) as r:
                data = json.load(r)
        except (OSError, ValueError) as e:
            sys.exit(f"Could not fetch {ref} ({e}). Check the reference, or pass the words with --text.")
        CACHE.mkdir(parents=True, exist_ok=True)
        cached.write_text(json.dumps(data), encoding="utf-8")
    return data["text"], "WEB"


def clean(text: str) -> str:
    """One line, without quote marks left unbalanced by cutting the verse out of its paragraph."""
    text = re.sub(r"\s+", " ", text).strip()
    if text.count("“") != text.count("”"):
        text = re.sub(r"[“”]", "", text)
    if re.fullmatch(r"“[^“”]*”", text):
        text = text[1:-1]
    return text.strip()


def shorten(text: str, limit: int = MAX_CHARS) -> str:
    if len(text) <= limit:
        return text
    ends = [m.end() for m in re.finditer(r"[.!?;][”’]?(?=\s)", text[:limit])]
    return (text[:ends[-1] - 1] + "…" if text[ends[-1] - 1] == ";" else text[:ends[-1]]) if ends else text[:limit].rsplit(" ", 1)[0] + "…"


STRONG = set("""god lord jesus christ spirit love loved faith hope grace mercy peace joy light life strength strong
courage courageous fear afraid saved salvation glory holy righteousness truth word heart soul mind shepherd rock
refuge fortress shield armor cross blood lamb king kingdom heaven earth eternal everlasting forever new creation
power victory freedom free forgive forgiven rest trust wait pray prayer worship praise rejoice seek knock ask
believe born rise risen way wings eagles run walk weary beginning created good death sin serpent where still know
nothing impossible beloved son father dust water waters living bread vine fire""".split())
# Taken in with the strong word: BE STILL, MY SHEPHERD. "Don't" and "not" must be big too, or
# "Don't BE AFRAID" says the opposite at a glance.
GLUE = set("the be my your his our no not don’t don't do never".split())


def auto_emphasis(text: str) -> str:
    """Put *stars* round about four key phrases: strong Bible words plus the small words glued to them."""
    words = text.split()
    bare = [re.sub(r"[^\w’']", "", w).lower() for w in words]
    hits = [i for i, b in enumerate(bare) if b in STRONG]
    if not hits:
        longest = sorted(range(len(words)), key=lambda i: -len(bare[i]))[:3]
        hits = sorted(longest)
    want = 2 if len(words) < 12 else 3 if len(words) < 26 else 4
    chosen, seen = [], set()
    for i in hits:
        if bare[i] in seen or (chosen and i - chosen[-1] == 1):
            continue
        chosen.append(i)
        seen.add(bare[i])
    if len(chosen) > want:  # keep them spread through the verse
        step = (len(chosen) - 1) / (want - 1)
        chosen = [chosen[round(k * step)] for k in range(want)]
    out = list(words)
    def stops(k):
        return bool(re.search(r"[,.;:!?…]”?$", words[k]))
    done = -1
    for i in chosen:
        if i <= done:
            continue
        j = i
        while j + 1 < len(words) and not stops(j):
            if bare[j + 1] in STRONG:
                j += 1
            elif bare[j + 1] == "and" and j + 2 < len(words) and bare[j + 2] in STRONG:
                j += 2
            else:
                break
        while i - 1 > done and bare[i - 1] in GLUE and not stops(i - 1):
            i -= 1
        out[i] = "*" + out[i]
        out[j] += "*"
        done = j
    return " ".join(out)


def mark(text: str, phrases: str) -> str:
    """Put *stars* round the phrases ('be strong|your God') where they first appear in the verse."""
    for phrase in filter(None, (p.strip() for p in phrases.split("|"))):
        pattern = re.escape(phrase).replace("'", "[’']")
        spans = [m.span() for m in re.finditer(r"\*[^*]*\*", text)]
        hit = next((m for m in re.finditer(rf"(?<!\w){pattern}(?!\w)", text, re.I)
                    if not any(a < m.end() and m.start() < b for a, b in spans)), None)
        if not hit:
            sys.exit(f"--big: “{phrase}” is not in the verse: {text.replace('*', '')}")
        text = f"{text[:hit.start()]}*{hit.group(0)}*{text[hit.end():]}"
    return text


def segments(marked: str) -> list[dict]:
    """'I am *the way*, and' -> [{t, big}]; punctuation after a star stays with the big words."""
    marked = re.sub(r"\*([,.;:!?…”’]+)", r"\1*", marked)
    marked = re.sub(r"([“‘])\*(?=\w)", r"*\1", marked)
    parts = marked.split("*")
    if len(parts) % 2 == 0:
        sys.exit("The *stars* round the big words are unbalanced.")
    return [{"t": p.strip(), "big": i % 2 == 1} for i, p in enumerate(parts) if p.strip()]


# ---------------------------------------------------------------- the art

def ridge(rng, y, amp, rough=1.0, step=8):
    ph = [rng.uniform(0, 6.28) for _ in range(5)]
    f = [0.004, 0.009, 0.021, 0.047, 0.11]
    a = [1, .5, .22 * rough, .1 * rough, .035 * rough]
    pts = [(x, y + amp * sum(k * math.sin(x * q + p) for k, q, p in zip(a, f, ph))) for x in range(-10, W + 20, step)]
    return "M" + " L".join(f"{x},{v:.1f}" for x, v in pts) + f" L{W+10},{H+10} L-10,{H+10} Z"


def stars(rng, n, y1, color="#fff", big=.05):
    out = []
    for _ in range(n):
        x, y, r = rng.uniform(0, W), y1 * rng.random() ** 1.15, rng.choice([.6, .8, 1, 1.3, 1.7])
        o = rng.uniform(.25, .95)
        if rng.random() < big:
            s = rng.uniform(5, 11)
            out.append(f'<path d="M{x-s:.1f},{y:.1f}Q{x:.1f},{y:.1f} {x:.1f},{y-s:.1f}Q{x:.1f},{y:.1f} {x+s:.1f},{y:.1f}'
                       f'Q{x:.1f},{y:.1f} {x:.1f},{y+s:.1f}Q{x:.1f},{y:.1f} {x-s:.1f},{y:.1f}Z" fill="{color}" opacity="{o:.2f}"/>')
        else:
            out.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{r}" fill="{color}" opacity="{o:.2f}"/>')
    return "".join(out)


def grad(id_, stops, radial=False, **kw):
    tag = "radialGradient" if radial else "linearGradient"
    at = {"x1": 0, "y1": 0, "x2": 0, "y2": 1} if not radial else {}
    at.update(kw)
    a = " ".join(f'{k}="{v}"' for k, v in at.items())
    s = "".join(f'<stop offset="{o}" stop-color="{c}"' + (f' stop-opacity="{p[0]}"' if p else "") + "/>" for o, c, *p in stops)
    return f'<{tag} id="{id_}" {a}>{s}</{tag}>'


def rect(fill, extra=""):
    return f'<rect width="{W}" height="{H}" fill="{fill}" {extra}/>'


def art_sunrise(rng):
    cx, cy = rng.choice([360, 500, 640]), 1120
    defs = grad("sky", [(0, "#1b1740"), (.28, "#4b2a63"), (.5, "#a8476a"), (.66, "#ee8a5b"), (.8, "#ffd08a")]) \
        + grad("halo", [(0, "#fff3cf", 1), (.18, "#ffe2a0", .75), (.5, "#ffb56b", .28), (1, "#ff9a5a", 0)], True) \
        + grad("ray", [(0, "#ffe9b8", .34), (1, "#ffe9b8", 0)], True, cx=cx, cy=cy, r=1050, gradientUnits="userSpaceOnUse")
    g = [rect("url(#sky)"), stars(rng, 170, 560, "#fff4dc", .04)]
    for i in range(26):
        a = math.pi + math.pi * (i + rng.uniform(.1, .5)) / 26
        b = a + rng.uniform(.02, .07)
        g.append(f'<path d="M{cx},{cy} L{cx+1500*math.cos(a):.0f},{cy+1500*math.sin(a):.0f} '
                 f'L{cx+1500*math.cos(b):.0f},{cy+1500*math.sin(b):.0f}Z" fill="url(#ray)"/>')
    g.append(f'<circle cx="{cx}" cy="{cy}" r="520" fill="url(#halo)"/><circle cx="{cx}" cy="{cy}" r="92" fill="#fff6dc"/>')
    for i, (y, amp, c) in enumerate([(1130, 34, "#d9756a"), (1185, 36, "#a9506a"), (1245, 34, "#733a62"),
                                     (1310, 30, "#44264f"), (1385, 26, "#1f1535")]):
        g.append(f'<path d="{ridge(rng, y, amp, 1.3)}" fill="{c}"/>')
        g.append(f'<rect y="{y+10}" width="{W}" height="90" fill="#ffcf9a" opacity="{.07-.012*i:.3f}" filter="url(#soft)"/>')
    for _ in range(7):
        x, y, s = cx + rng.uniform(-240, 240), rng.uniform(905, 1010), rng.uniform(9, 17)
        g.append(f'<path d="M{x-s:.0f},{y-s*.45:.0f}Q{x-s*.4:.0f},{y-s*.6:.0f} {x:.0f},{y:.0f}Q{x+s*.4:.0f},{y-s*.6:.0f} {x+s:.0f},{y-s*.45:.0f}" '
                 'fill="none" stroke="#3a1f45" stroke-width="2.4" stroke-linecap="round"/>')
    return defs, "".join(g)


def leaf(x, y, ang, ln, wd, fill, vein):
    return (f'<g transform="translate({x:.1f},{y:.1f}) rotate({ang:.1f})"><path d="M0,0C{ln*.28:.1f},{-wd:.1f} {ln*.72:.1f},{-wd*.8:.1f} {ln:.1f},0'
            f'C{ln*.72:.1f},{wd*.8:.1f} {ln*.28:.1f},{wd:.1f} 0,0Z" fill="{fill}"/><path d="M0,0L{ln*.92:.1f},0" stroke="{vein}" stroke-width="1" opacity=".55"/></g>')


def branch(rng, x, y, ang, length, curl, size, greens, vein="#f4ecdd", fruit="#3d3a4a"):
    """An olive branch: a curving stem with paired leaves that shrink to the tip, and a few olives."""
    leaves, pts, n = [], [(x, y)], int(length / 15)
    for i in range(n):
        ang += curl + rng.uniform(-1.6, 1.6)
        x += 15 * math.cos(math.radians(ang))
        y += 15 * math.sin(math.radians(ang))
        pts.append((x, y))
        t = i / n
        if i > 1 and i % 2 == 0:
            ln = size * (1 - .55 * t) * rng.uniform(.85, 1.15)
            for side in (-1, 1):
                leaves.append(leaf(x, y, ang + side * rng.uniform(34, 58), ln, ln * .17, rng.choice(greens), vein))
        if i % 7 == 4 and t < .8:
            s = rng.choice([-1, 1])
            ox, oy = x + 24 * math.cos(math.radians(ang + s * 80)), y + 24 * math.sin(math.radians(ang + s * 80))
            leaves.append(f'<path d="M{x:.0f},{y:.0f}L{ox:.0f},{oy:.0f}" stroke="#6b6a45" stroke-width="2"/>'
                          f'<ellipse cx="{ox:.0f}" cy="{oy:.0f}" rx="10" ry="13" fill="{fruit}"/><ellipse cx="{ox-3:.0f}" cy="{oy-4:.0f}" rx="2.6" ry="4" fill="#fff" opacity=".35"/>')
    leaves.append(leaf(x, y, ang, size * .5, size * .08, greens[0], vein))
    d = "M" + " L".join(f"{a:.1f},{b:.1f}" for a, b in pts)
    return f'<path d="{d}" fill="none" stroke="#6b6a45" stroke-width="4" stroke-linecap="round"/>' + "".join(leaves)


def art_olive(rng):
    greens = ["#5f7350", "#7d8f69", "#48603f", "#93a27c", "#6c8060", "#b59a55"]
    defs = grad("pap", [(0, "#fbf5e9"), (.6, "#f5ecda"), (1, "#e9dcc1")], True, cx=".5", cy=".45", r=".8")
    g = [rect("url(#pap)")]
    for flip in ("", f'transform="rotate(180 {W/2} {H/2})"'):
        b = branch(rng, -20, 290, -60, 430, 2.4, 98, greens) + branch(rng, 1010, 30, 176, 440, -1.5, 92, greens) \
            + branch(rng, 1015, 150, 118, 330, -1.2, 80, greens)
        g.append(f"<g {flip}>{b}</g>")
    return defs, "".join(g)


def art_night(rng):
    cx, cy = rng.choice([500, 380, 620]), 250
    defs = grad("sky", [(0, "#1d2c63"), (.4, "#10194a"), (1, "#060a22")], True, cx=".5", cy=".2", r="1") \
        + grad("hor", [(0, "#0a0f30", 0), (.5, "#2d3a78", .55), (.82, "#c98f5a", .75), (1, "#c98f5a", .75)]) \
        + grad("glow", [(0, "#ffe9b0", .5), (.3, "#d9b46a", .14), (1, "#d9b46a", 0)], True)
    g = [rect("url(#sky)"), f'<rect y="760" width="{W}" height="740" fill="url(#hor)"/>', stars(rng, 420, 1250, "#e9edff", .02)]
    r = 34.0
    while r < 1250:  # star trails: broken gold arcs round the pole star
        a = rng.uniform(0, 360)
        for _ in range(rng.choice([1, 2, 2, 3])):
            sweep = rng.uniform(24, 78)
            a0, a1 = math.radians(a), math.radians(a + sweep)
            o = rng.uniform(.10, .42) * (1 if r < 520 else .7)
            g.append(f'<path d="M{cx+r*math.cos(a0):.1f},{cy+r*math.sin(a0):.1f}A{r:.1f},{r:.1f} 0 0 1 {cx+r*math.cos(a1):.1f},{cy+r*math.sin(a1):.1f}" '
                     f'fill="none" stroke="{rng.choice(["#f2cf83", "#f7e6bd", "#a9b8f0", "#e6b765"])}" stroke-width="{rng.choice([1, 1.3, 1.8, 2.4])}" stroke-linecap="round" opacity="{o:.2f}"/>')
            a += sweep + rng.uniform(40, 120)
        r += rng.uniform(9, 19)
    g.append(f'<circle cx="{cx}" cy="{cy}" r="300" fill="url(#glow)"/>')
    g.append(f'<path d="{ridge(rng, 1335, 34, 1.6)}" fill="#0a0e2a"/><path d="{ridge(rng, 1400, 26, 2.2)}" fill="#04061a"/>')
    return defs, "".join(g)


def art_arch(rng):
    pal = rng.choice([("#f3e4d0", "#a94f34", ["#e9b98f", "#d98a5f", "#c56a45"], "#e8a94a"),
                      ("#f1e7d6", "#3f5a4d", ["#d9c49a", "#b9a26e", "#7f8f6a"], "#d58a4a"),
                      ("#f4e6dc", "#6b2f45", ["#e6b8a8", "#cf8b84", "#a5596a"], "#e3a857")])
    bg, panel, rings, sun = pal
    defs = grad("pan", [(0, panel), (1, "#00000055")])
    g = [rect(bg)]
    for i in range(40):  # sun rays behind the arch
        a = math.radians(180 + i * 180 / 39)
        r0, r1 = 520, 640 + (60 if i % 2 else 0)
        g.append(f'<path d="M{500+r0*math.cos(a):.1f},{560+r0*math.sin(a):.1f}L{500+r1*math.cos(a):.1f},{560+r1*math.sin(a):.1f}" stroke="{sun}" stroke-width="7" stroke-linecap="round"/>')
    for i, c in enumerate(rings):
        r = 478 - i * 24
        g.append(f'<path d="M{500-r},{H+10}V560A{r},{r} 0 0 1 {500+r},560V{H+10}Z" fill="{c}"/>')
    r = 406
    g.append(f'<path d="M{500-r},{H+10}V560A{r},{r} 0 0 1 {500+r},560V{H+10}Z" fill="{panel}"/>')
    r = 384
    g.append(f'<path d="M{500-r},{H+10}V560A{r},{r} 0 0 1 {500+r},560V{H+10}" fill="none" stroke="{sun}" stroke-width="2.5" stroke-dasharray="1 11" stroke-linecap="round"/>')
    for side in (-1, 1):  # wheat growing up each side of the panel
        for k in range(4):
            x, y = 500 + side * (478 - k * 34), 1520
            top, lean = 1080 + k * 62 + rng.uniform(-24, 24), -side * rng.uniform(6, 26)
            g.append(f'<path d="M{x:.0f},{y}Q{x:.0f},{(y+top)/2:.0f} {x+lean:.0f},{top:.0f}" fill="none" stroke="{sun}" stroke-width="3.4"/>')
            for j in range(9):
                yy, xx = top + j * 17, x + lean * (1 - j * .045)
                for s in (-1, 1):
                    g.append(leaf(xx, yy + 8, -90 + s * 32, 30, 6.5, sun, bg))
            g.append(leaf(x + lean, top + 4, -90, 32, 6.5, sun, bg))
    return defs, "".join(g), {"accent": sun, "ink": bg, "foot": bg}


def art_poster(rng):
    bg, ink, acc, ray = rng.choice([("#b3311f", "#fff1da", "#ffc857", "#c23d29"), ("#12362f", "#f6ecd6", "#e9b44c", "#184239"),
                                    ("#1c2a4a", "#f7ecd9", "#f08a4b", "#23345a"), ("#e3a52d", "#2a1a14", "#8f1f1a", "#eab244")])
    g = [rect(bg)]
    for i in range(0, 72, 2):
        a, b = math.radians(i * 5), math.radians(i * 5 + 5)
        g.append(f'<path d="M500,750L{500+1400*math.cos(a):.0f},{750+1400*math.sin(a):.0f}L{500+1400*math.cos(b):.0f},{750+1400*math.sin(b):.0f}Z" fill="{ray}"/>')
    g.append(f'<rect x="34" y="34" width="{W-68}" height="{H-68}" fill="none" stroke="{ink}" stroke-width="7"/>'
             f'<rect x="50" y="50" width="{W-100}" height="{H-100}" fill="none" stroke="{acc}" stroke-width="2.5"/>')
    return "", "".join(g), {"accent": acc, "ink": ink, "foot": ink}


def art_sea(rng):
    defs = grad("sky", [(0, "#f7efe0"), (.4, "#fbdcb8"), (.62, "#f4ae86")]) \
        + grad("halo", [(0, "#fff8e4", 1), (.25, "#ffe6b5", .7), (1, "#ffd9a0", 0)], True)
    cx = rng.choice([300, 500, 700])
    g = [rect("url(#sky)"), f'<circle cx="{cx}" cy="1010" r="380" fill="url(#halo)"/><circle cx="{cx}" cy="1010" r="118" fill="#ef6f4c"/>']
    cols = ["#7fb6b0", "#4f9a9b", "#2f7f88", "#1d6474", "#134b5f", "#0d374b", "#082536"]
    for i, c in enumerate(cols):
        y, amp, wl, ph = 1035 + i * 62, 15 + i * 3.4, 260 + i * 34, rng.uniform(0, 6.28)
        def wave(dy, a=amp, w=wl, p=ph, y0=y):
            return " L".join(f"{x},{y0+dy+a*(abs(math.sin(x*math.pi/w+p))**.75*-1.7+.8):.1f}" for x in range(-10, W + 12, 5))
        g.append(f'<path d="M{wave(0)} L{W+10},{H+10} L-10,{H+10}Z" fill="{c}"/>')
        g.append(f'<path d="M{wave(3)}" fill="none" stroke="#fff6e6" stroke-width="3.6" opacity=".85"/>')
        for k in range(1, 5):
            g.append(f'<path d="M{wave(3+k*11)}" fill="none" stroke="#fff6e6" stroke-width="1.5" opacity="{.42-k*.08:.2f}"/>')
    g.append('<rect y="1300" width="1000" height="200" fill="url(#deep)"/>')  # calm water behind the reference
    return defs + grad("deep", [(0, "#082536", 0), (.35, "#082536", .92), (1, "#082536", 1)]), "".join(g)


def art_window(rng):
    """A stained-glass rose window above the words."""
    cx, cy, R = 500, 372, 318
    jewel = rng.choice([["#1f4e9e", "#2f7bc4", "#b3202c", "#e0a526", "#1c7a5a", "#6a2a86"],
                        ["#7b1230", "#c4313a", "#e58a2b", "#f0c14a", "#274b8f", "#176d6a"],
                        ["#0f5c63", "#1f8f8a", "#e2a93a", "#c8452f", "#28407f", "#7d3a7e"]])
    n = rng.choice([12, 16])
    defs = grad("wall", [(0, "#2a2440"), (.45, "#171327"), (1, "#0b0914")], True, cx=".5", cy=".25", r=".9") \
        + grad("shine", [(0, "#fff7d6", .75), (.35, "#ffe9a8", .2), (1, "#000", .28)], True) \
        + grad("beam", [(0, "#ffe3a0", .30), (1, "#ffe3a0", 0)]) + grad("aura", [(.5, "#ffd98a", .5), (1, "#ffd98a", 0)], True)
    g = [rect("url(#wall)"), f'<circle cx="{cx}" cy="{cy}" r="560" fill="url(#aura)"/>',
         f'<path d="M{cx-250},{cy+120}L-60,{H}H{W+60}L{cx+250},{cy+120}Z" fill="url(#beam)" filter="url(#soft)"/>']
    lead = 'stroke="#0d0a16" stroke-width="7" stroke-linejoin="round"'

    def cell(r0, r1, a0, a1, c, round_=False):
        p = [(cx + r * math.cos(a), cy + r * math.sin(a)) for r, a in ((r0, a0), (r1, a0), (r1, a1), (r0, a1))]
        rr = (r1 * math.sin((a1 - a0) / 2)) if round_ else r1
        return (f'<path d="M{p[0][0]:.1f},{p[0][1]:.1f}L{p[1][0]:.1f},{p[1][1]:.1f}A{rr:.1f},{rr:.1f} 0 0 1 {p[2][0]:.1f},{p[2][1]:.1f}'
                f'L{p[3][0]:.1f},{p[3][1]:.1f}A{r0},{r0} 0 0 0 {p[0][0]:.1f},{p[0][1]:.1f}Z" fill="{c}" {lead}/>')
    g.append(f'<circle cx="{cx}" cy="{cy}" r="{R+16}" fill="#0d0a16"/>')
    for i in range(n * 2):  # outer ring
        a = math.pi * i / n
        g.append(cell(258, R, a, a + math.pi / n, jewel[(i * 5 + i // 3) % len(jewel)]))
    g.append(f'<circle cx="{cx}" cy="{cy}" r="258" fill="{jewel[0]}" {lead}/>')
    for i in range(n):  # long petals, two colours turn about
        a = 2 * math.pi * i / n
        g.append(cell(92, 206, a, a + 2 * math.pi / n, jewel[2] if i % 2 else jewel[3], True))
        m = a + math.pi / n
        g.append(f'<circle cx="{cx+168*math.cos(m):.1f}" cy="{cy+168*math.sin(m):.1f}" r="19" fill="{jewel[1] if i % 2 else jewel[5]}" {lead}/>')
        g.append(f'<circle cx="{cx+243*math.cos(a):.1f}" cy="{cy+243*math.sin(a):.1f}" r="9" fill="{jewel[3]}" stroke="#0d0a16" stroke-width="4"/>')
    g.append(f'<circle cx="{cx}" cy="{cy}" r="92" fill="{jewel[4]}" {lead}/>')
    for i in range(8):
        a = i * 45
        g.append(f'<g transform="translate({cx},{cy}) rotate({a})"><path d="M0,0C22,-30 58,-26 80,0C58,26 22,30 0,0Z" fill="{jewel[3] if i % 2 else "#fbe9b7"}" stroke="#0d0a16" stroke-width="4"/></g>')
    g.append(f'<circle cx="{cx}" cy="{cy}" r="20" fill="{jewel[2]}" stroke="#0d0a16" stroke-width="5"/>')
    g.append(f'<circle cx="{cx}" cy="{cy}" r="{R}" fill="url(#shine)"/><circle cx="{cx}" cy="{cy}" r="{R+16}" fill="none" stroke="#c9a55a" stroke-width="5"/>')
    return defs, "".join(g)


SERIF, SCRIPT = "'Noto Serif Display','Playfair Display','Didot',Georgia,serif", "'Z003','Zapfino','Apple Chancery',cursive"
NARROW = "PosterNarrow,'Arial Narrow','Oswald','Impact',sans-serif"
GEO = "'URW Gothic','Century Gothic','Futura',sans-serif"
# box: where the words go (x, y, width, height). accent "gold" is a metallic gradient.
STYLES = {
    "sunrise": dict(art=art_sunrise, box=(90, 150, 820, 730), big=SERIF, ink="#fff3df", accent="gold", foot="#ffe9c9", glow=.55),
    "olive": dict(art=art_olive, box=(150, 385, 700, 700), big=SERIF, ink="#3f4a35", accent="#2f4a30", foot="#3f4a35", foot_y=1160, hook_y=335, glow=0),
    "night": dict(art=art_night, box=(90, 190, 820, 980), big=SERIF, ink="#eef0ff", accent="gold", foot="#f0d9a4", glow=.75),
    "arch": dict(art=art_arch, box=(178, 400, 644, 830), hook_y=320, big=SERIF, ink="#fff", accent="#fff", foot="#fff", glow=0),
    "poster": dict(art=art_poster, box=(95, 150, 810, 1130), big=NARROW, ink="#fff", accent="#fff", foot="#fff", glow=0, max=330),
    "sea": dict(art=art_sea, box=(90, 130, 820, 730), big=SERIF, ink="#1d4152", accent="#0d374b", foot="#fff1dc", glow=0),
    "window": dict(art=art_window, box=(100, 785, 800, 520), hook_y=752, big=SERIF, ink="#f6ecd9", accent="gold", foot="#e9cf94", glow=.6),
}
KEYWORDS = [  # first match wins; anything else is picked by the reference
    ("sea", r"\b(seas?|waters?|deep|waves?|storm|flood|fish|river)\b"),
    ("night", r"\b(night|stars?|moon|darkness|heavens?|created|dust)\b"),
    ("olive", r"\b(peace|vine|branch(es)?|trees?|garden|fruit|leaves|leaf|still|rest|pastures)\b"),
    ("sunrise", r"\b(light|sun|morning|dawn|glory|shine|new|hope|mercies)\b"),
    ("poster", r"\b(strong|courage(ous)?|stand|fight|armou?r|power|afraid)\b"),
    ("window", r"\b(lord|holy|christ|jesus|grace|cross|blood|king|church)\b"),
]


def pick_style(text: str, ref: str) -> str:
    for name, pattern in KEYWORDS:
        if re.search(pattern, text.lower()):
            return "night" if name == "window" and len(text) > 200 else name  # the window leaves less room
    return ("arch", "poster", "sunrise", "olive")[zlib.crc32(ref.encode()) % 4]


# ---------------------------------------------------------------- the page

PAGE = """<!DOCTYPE html><html><head><meta charset="utf-8"><style>
@font-face{font-family:PosterNarrow;font-weight:bold;src:local('Nimbus Sans Narrow Bold'),local('NimbusSansNarrow-Bold'),local('Arial Narrow Bold'),local('Oswald Bold')}
*{margin:0;padding:0}html,body{width:1000px;height:1500px;overflow:hidden;background:#000}svg{display:block}</style></head><body>
<svg id="s" xmlns="http://www.w3.org/2000/svg" width="1000" height="1500" viewBox="0 0 1000 1500"><defs>@@DEFS@@
<linearGradient id="gold" gradientUnits="userSpaceOnUse" x1="0" y1="0" x2="260" y2="420" spreadMethod="reflect">
<stop offset="0" stop-color="#fff0c0"/><stop offset=".3" stop-color="#f3cd7c"/><stop offset=".55" stop-color="#dba648"/><stop offset=".8" stop-color="#f8dc98"/><stop offset="1" stop-color="#fff4d2"/></linearGradient>
<filter id="soft" x="-20%" y="-50%" width="140%" height="200%"><feGaussianBlur stdDeviation="22"/></filter>
<filter id="lift" x="-10%" y="-10%" width="120%" height="120%"><feDropShadow dx="0" dy="3" stdDeviation="9" flood-color="#000" flood-opacity="@@GLOW@@"/></filter>
<filter id="grain"><feTurbulence type="fractalNoise" baseFrequency=".8" numOctaves="3" seed="@@SEED@@"/><feColorMatrix values="0 0 0 0 .5 0 0 0 0 .5 0 0 0 0 .5 .9 0 0 0 -.12"/></filter>
</defs>@@ART@@<rect width="1000" height="1500" filter="url(#grain)" opacity=".16" style="mix-blend-mode:overlay"/><g id="t" @@LIFT@@></g></svg>
<script>(async()=>{
await document.fonts.load('bold 100px PosterNarrow').catch(()=>{});
const C=@@CONF@@, NS="http://www.w3.org/2000/svg", cx=document.createElement("canvas").getContext("2d");
const [BX,BY,BW,BH]=C.box, MID=BX+BW/2, MAX=C.max||230;
const SM="'Noto Serif Display','Playfair Display',Didot,Georgia,serif";
const m=(t,font,sp=0,size=1)=>{cx.font=font;return cx.measureText(t).width+sp*size*t.length};
const bigFont=s=>`bold ${s}px ${C.big}`, smFont=s=>`italic ${s}px ${SM}`;
cx.font=bigFont(100);const CAP=cx.measureText("H").actualBoundingBoxAscent/100;
function splitEven(words,n){ // break a phrase into n lines as even as possible
  let best=null;(function go(i,left,acc){if(left===1){const L=[...acc,words.slice(i).join(" ")];
    const w=Math.max(...L.map(x=>m(x,bigFont(100))));if(!best||w<best.w)best={w,L};return}
    for(let j=i+1;j<=words.length-left+1;j++)go(j,left-1,[...acc,words.slice(i,j).join(" ")])})(0,n,[]);return best.L}
function wrap(t,s,w){const n=wrap1(t,s,w).length;while(n>1&&w>200&&wrap1(t,s,w-12).length===n)w-=12;return wrap1(t,s,w)}
function wrap1(t,s,w){const out=[];let l="";for(const x of t.split(" ")){const n=l?l+" "+x:x;if(m(n,smFont(s))>w&&l){out.push(l);l=x}else l=n}out.push(l);
  if(out.length>1&&!out.at(-1).includes(" ")){const p=out.at(-2).split(" ");if(p.length>2){out[out.length-1]=p.pop()+" "+out.at(-1);out[out.length-2]=p.join(" ")}}return out}
function layout(k){const rows=[];let y=0;
  C.segs.forEach((g,i)=>{
    if(g.big){const words=g.t.toUpperCase().split(" ");let lines,n=1;
      for(;;n++){const L=splitEven(words,n);if(n>1&&L.some(l=>l.length<4)&&lines)break;lines=L;const small=Math.min(...lines.map(l=>BW/m(l,bigFont(1))));if(small>=118*k||n>=words.length)break}
      for(const l of lines){const s=Math.min(MAX*k,BW/m(l,bigFont(1)));y+=CAP*s;rows.push({t:l,s,y,big:1});y+=Math.max(20*k,s*.15)}
      y+=6*k}
    else{const s=58*k,ls=wrap(g.t,s,BW*.94);y+=i?8*k:0;for(const l of ls){y+=s*.86;rows.push({t:l,s,y,rule:ls.length===1});y+=s*.36}y+=17*k}});
  const last=rows.at(-1);return{rows,h:last.y+(last.big?0:last.s*.25)}}
let k=1.35,L;for(;k>.3;k-=.01){L=layout(k);if(L.h<=BH)break}
const top=BY+(BH-L.h)/2, T=document.getElementById("t");
const el=(n,a,t)=>{const e=document.createElementNS(NS,n);for(const q in a)e.setAttribute(q,a[q]);if(t)e.textContent=t;T.append(e);return e};
const acc=C.accent==="gold"?"url(#gold)":C.accent, line=C.accent==="gold"?"#e9bf6c":C.accent;
for(const r of L.rows){const y=top+r.y;
  el("text",{x:MID,y,"text-anchor":"middle",fill:r.big?acc:C.ink,style:`font:${r.big?bigFont(r.s):smFont(r.s)}`},r.t);
  if(r.rule){const w=m(r.t,smFont(r.s)),gap=22,len=(BW-w)/2-gap;if(len>46){const n=Math.min(len,190);for(const s of[-1,1]){const x=MID+s*(w/2+gap);
    el("line",{x1:x,x2:x+s*n,y1:y-r.s*.26,y2:y-r.s*.26,stroke:line,"stroke-width":2.2});el("circle",{cx:x+s*n,cy:y-r.s*.26,r:4,fill:line})}}}}
const sans=(t,y,s,sp,f,o=1)=>el("text",{x:500+s*sp/2,y,"text-anchor":"middle",fill:f,opacity:o,style:`font:600 ${s}px 'URW Gothic','Century Gothic',Futura,sans-serif;letter-spacing:${sp}em`},t);
const fy=C.foot_y||1392, rw=m(C.ref,`600 34px 'URW Gothic'`)+34*.16*C.ref.length;
sans(C.ref,fy,34,.16,C.foot);
for(const s of[-1,1]){const x=500+s*(rw/2+24);el("line",{x1:x,x2:x+s*70,y1:fy-12,y2:fy-12,stroke:C.foot,"stroke-width":2,opacity:.8})}
if(C.brand)sans(C.brand,fy+48,20,.22,C.foot,.85);
if(C.hook)sans(C.hook,C.hook_y||96,24,.2,C.hook_c||C.ink,.95);
})();</script></body></html>"""


def build_html(style: str, segs: list[dict], ref: str, translation: str, brand: str, hook: str, seed: int) -> str:
    st = dict(STYLES[style])
    rng = random.Random(seed)
    made = st.pop("art")(rng)
    defs, art = made[0], made[1]
    if len(made) > 2:
        st.update(made[2])
    conf = {**st, "segs": segs, "ref": ref.upper() + (f" · {translation}" if translation else ""),
            "brand": brand.upper(), "hook": hook.upper()}
    glow = st.get("glow", 0)
    page = (PAGE.replace("@@DEFS@@", defs).replace("@@ART@@", art).replace("@@GLOW@@", str(glow))
            .replace("@@LIFT@@", 'filter="url(#lift)"' if glow else "").replace("@@SEED@@", str(seed % 997)))
    return page.replace("@@CONF@@", json.dumps(conf, ensure_ascii=False).replace("</", "<\\/"))


def find_chrome() -> str:
    for c in CHROMES:
        p = shutil.which(c) or (c if Path(c).is_file() else None)
        if p:
            return p
    sys.exit("Google Chrome, Chromium or Edge is needed to draw the pins.")


def render(page: str, out: Path) -> None:
    from PIL import Image
    with tempfile.TemporaryDirectory() as tmp:
        src, png = Path(tmp) / "pin.html", Path(tmp) / "pin.png"
        src.write_text(page, encoding="utf-8")
        run = subprocess.run([find_chrome(), "--headless=new", "--disable-gpu", "--enable-logging=stderr", "--hide-scrollbars", "--no-first-run",
                              f"--user-data-dir={tmp}/profile", "--force-device-scale-factor=2", f"--window-size={W},{H}",
                              f"--screenshot={png}", src.as_uri()], capture_output=True, text=True, timeout=90)
        broken = re.search(r"Uncaught[^\n]*", run.stderr)
        if broken:  # the art would be saved without its words
            sys.exit(f"The lettering failed: {broken.group(0)}")
        if not png.is_file():
            sys.exit(f"Chrome did not draw the pin:\n{run.stderr[-600:]}")
        out.parent.mkdir(parents=True, exist_ok=True)
        Image.open(png).convert("RGB").save(out, "JPEG", quality=93, subsampling=0, optimize=True)


def contact_sheet(files: list[Path], out: Path) -> None:
    from PIL import Image
    w, h, gap, cols = 400, 600, 20, 4
    rows = math.ceil(len(files) / cols)
    sheet = Image.new("RGB", (cols * (w + gap) + gap, rows * (h + gap) + gap), "#ffffff")
    for i, f in enumerate(files):
        sheet.paste(Image.open(f).resize((w, h), Image.LANCZOS), (gap + i % cols * (w + gap), gap + i // cols * (h + gap)))
    sheet.save(out, "JPEG", quality=88)


def pin_text(ref: str, text: str, translation: str, hook: str, link: str) -> str:
    quoted = text if "“" in text else f"“{text}”"
    title = f"{hook}: {ref}" if hook else f"{ref} Bible Verse"
    return (f"TITLE\n{title[:100]}\n\nDESCRIPTION\n{quoted} {ref} ({translation or 'paraphrase'}). "
            f"Read the daily Bible reading and reflection at Man of God, and join free.\n\n"
            f"ALT TEXT\nTypographic design of {ref}: {text}\n\nLINK\n{link}\n")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("passage", help='for example "Joshua 1:9" or "Genesis 3:14-15"')
    ap.add_argument("--text", help="the words to show; put *stars* round the ones to make huge")
    ap.add_argument("--big", default="", help='phrases to make huge, copied from the verse: "be strong|your God"')
    ap.add_argument("--print", action="store_true", dest="show", help="only print the verse and its source")
    ap.add_argument("--translation", help="label beside the reference when --text is used, for example ESV")
    ap.add_argument("--style", default="auto", help=f"auto, all, or: {', '.join(STYLES)} (commas for several)")
    ap.add_argument("--hook", default="", help='small line at the top, for example "Seven days in Genesis 3"')
    ap.add_argument("--link", default=f"https://{SITE}/", help="where the pin should lead (goes in pin.txt)")
    ap.add_argument("--brand", default=SITE, help="small line at the bottom ('' for none)")
    ap.add_argument("--seed", type=int, default=0, help="another number gives another arrangement and palette")
    ap.add_argument("--out", type=Path, default=OUT)
    a = ap.parse_args()

    ref = pretty_ref(a.passage)
    if a.text:
        raw, tr = a.text, a.translation or ""
    else:
        raw, tr = vault_verse(ref) or web_verse(ref)
        full = clean(raw)
        raw = shorten(full)
        if raw != full:
            print(f"note: {ref} is long, so the pin stops at: “…{raw[-60:]}”. Use fewer verses or --text to choose the words.")
    marked = clean(raw)
    if a.show:
        print(f"{ref} ({tr or 'your words'}): {marked}")
        return 0
    if a.big:
        marked = mark(marked.replace("*", ""), a.big)
    if "*" not in marked:
        marked = auto_emphasis(marked)
    plain = marked.replace("*", "")
    names = list(STYLES) if a.style == "all" else [pick_style(plain, ref)] if a.style == "auto" else a.style.split(",")
    bad = [n for n in names if n not in STYLES]
    if bad:
        sys.exit(f"Unknown style {', '.join(bad)}. Choose from: {', '.join(STYLES)}")

    segs, folder, files = segments(marked), a.out / slugify(ref.replace("–", "-")), []
    print(f"{ref} ({tr or 'your words'}): {marked}")

    def make(name: str) -> Path:
        out = folder / f"{name}{f'-{a.seed}' if a.seed else ''}.jpg"
        render(build_html(name, segs, ref, tr, a.brand, a.hook, zlib.crc32(ref.encode()) + a.seed), out)
        return out
    with ThreadPoolExecutor(3) as pool:
        for out in pool.map(make, names):
            files.append(out)
            print(f"saved {out} ({out.stat().st_size // 1024} KB)")
    if len(files) > 1:
        contact_sheet(files, folder / "all-styles.jpg")
        print(f"saved {folder / 'all-styles.jpg'}")
    (folder / "pin.txt").write_text(pin_text(ref, plain, tr, a.hook, a.link), encoding="utf-8")
    print(f"saved {folder / 'pin.txt'} (title, description, alt text, link)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
