#!/usr/bin/env python3
"""Build a modern static site from the Obsidian vault — stdlib only, no npm.

Reads:
  Daily/*.md          daily reading notes (Obsidian markdown + verse inserts)
  Bible/*.md          harvested verse pages (one file per passage)
  Resources/*.md      recommended books / podcasts / YouTube channels (one file each,
                      files starting with _ are skipped; see Resources/_TEMPLATE.md)
  Blog/*.md           articles for /blog/ (files starting with _ are skipped; see Blog/_TEMPLATE.md)

Writes:
  site/dist/**        static HTML ready for GitHub Pages (Tailwind via CDN)

Linking parity with Obsidian:
  [[Zechariah 9 v 9]] / [[Zechariah 9 v 9|Behold...]] -> /bible/<slug>/
  [[2026-09-26 (Unexpected Opportunities)]]          -> /daily/<slug>/
  [[Zechariah 8#^1|1]] (block anchor)                -> span (no page) or book page
  [Zec 8:8](https://ref.ly/...)  (Logos)             -> external link, target=_blank
    (kept as-is so the Logos app / ref.ly can open the user's own copy)

Usage:
  python3 scripts/build-site.py [--base=] [--out=site/dist]
  (--base= is empty by default: the site lives at the domain root, e.g. https://manofgod.online/bible/)
"""

from __future__ import annotations

import hashlib
import html
import json
import os
import re
import shutil
import sys
from datetime import date, datetime, timezone
from email.utils import format_datetime
from pathlib import Path
from urllib.parse import quote, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent))
import quote_blocks  # noqa: E402  (shared with patreon_post.py and substack_article.py)
import patreon_post  # noqa: E402  (themed daily titles, the same as the Patreon post's)

REPO = Path(__file__).resolve().parent.parent
DAILY_DIR = REPO / "Daily"
BIBLE_DIR = REPO / "Bible"
ART_DIR = REPO / "Art"
RESOURCE_DIR = REPO / "Resources"
SCRIPTURE_IMG_DIR = RESOURCE_DIR / "Scripture-Images"
PIXEL_HEADER_DIR = DAILY_DIR / "Pixel-Headers"   # PixelLab headers made by scripts/pixel_header.py
PAGES_DIR = REPO / "Pages"
BLOG_DIR = REPO / "Blog"

# Resource `type:` values and the label shown on the filter buttons
RESOURCE_TYPES = {"book": "Books", "podcast": "Podcasts", "youtube": "YouTube", "other": "Other"}

SITE_NAME = "Man of God Daily Readings"
SITE_URL = "https://manofgod.online"
SITE_DESC = ("Free daily Bible reading notes, verse pages and resources for men who want to "
             "grow closer to God through His Word.")
SITE_SOCIAL = ["https://www.patreon.com/c/ManOfGodSA",
               "https://www.facebook.com/profile.php?id=61596013522180",
               "https://za.pinterest.com/manofgodsa/",
               "https://github.com/Ashworx-Global/vault"]
# Patreon is the reader list: free members get every post by email, so "join free" is the
# main call to action. Every outbound link carries UTM tags so analytics can tell what converts.
PATREON_URL = "https://www.patreon.com/c/ManOfGodSA"
FACEBOOK_URL = "https://www.facebook.com/profile.php?id=61596013522180"
PINTEREST_URL = "https://za.pinterest.com/manofgodsa/"
# Ashworx publishes the site; linking both ways passes visitors and search credit between them.
ASHWORX_URL = "https://www.ashworx.co.za/"
PATREON_JOIN = f"{PATREON_URL}/membership"
# GoatCounter (cookie-free analytics, no consent banner). Set the repository variable
# GOATCOUNTER_CODE (the "code" in https://<code>.goatcounter.com); empty = no analytics.
GOATCOUNTER_CODE = os.environ.get("GOATCOUNTER_CODE", "").strip()
# Pinterest site claim (Pinterest > Settings > Claimed accounts); checked on the homepage.
PINTEREST_VERIFY = "fda7a14f014e847297cb80316eb09c3b"
# Search consoles: repository variables GOOGLE_SITE_VERIFICATION / BING_SITE_VERIFICATION hold the
# "content" value from each site's HTML-tag verification method; empty = no tag.
GOOGLE_SITE_VERIFICATION = os.environ.get("GOOGLE_SITE_VERIFICATION", "").strip()
BING_SITE_VERIFICATION = os.environ.get("BING_SITE_VERIFICATION", "").strip()


def utm(url: str, medium: str, campaign: str, source: str = "manofgod.online") -> str:
    """Add UTM tags to an outbound link (keeps any existing query string)."""
    sep = "&" if "?" in url else "?"
    return f"{url}{sep}utm_source={source}&utm_medium={medium}&utm_campaign={campaign}"


def daily_question(body: str) -> str:
    """The text under a note's "## Daily question" heading (plain, one paragraph)."""
    m = re.search(r"^#{2,3}\s*Daily question\s*\n(.*?)(?=^#{1,6}\s|\Z)", body, re.M | re.S)
    if not m:
        return ""
    text = re.sub(r"%%.*?%%", "", m.group(1), flags=re.S)
    text = re.sub(r"\[\[[^\]|]*\|([^\]]*)\]\]", r"\1", text)
    text = re.sub(r"\[\[([^\]]*)\]\]", r"\1", text)
    return " ".join(text.split())


VERSE = "Not by might, nor by power, but by my Spirit, says the Lord of hosts. — Zechariah 4:6"
# Scriptures shown prominently above the home page intro: (text, reference)
HERO_VERSES = [
    ("Be watchful, stand firm in the faith, act like men, be strong. Let all that you do be done in love.", "1 Corinthians 16:13–14"),
    ("As for me and my house, we will serve the Lord.", "Joshua 24:15"),
]

# ---------------------------------------------------------------- theme (matches shop)
THEME_CSS = """
:root {
  --color-ink: #0b0f14;
  --color-panel: #121821;
  --color-gold: #c8a24a;
  --color-gold-dark: #a8832f;
  --font-display: "Georgia", "Times New Roman", serif;
}
body { background: var(--color-ink); color: #e7e5e4; font-family: Inter, system-ui, sans-serif; }
.font-display { font-family: var(--font-display); }
.btn { display: inline-block; border-radius: .375rem; background: var(--color-gold); padding: .625rem 1.25rem; text-align: center; font-weight: 600; color: var(--color-ink); transition: background .2s; }
.btn:hover { background: var(--color-gold-dark); }
.btn:disabled { opacity: .5; }
.btn-sm { display: inline-block; line-height: 1.25; border-radius: .375rem; border: 1px solid var(--color-gold); background: transparent; padding: .375rem .75rem; font-size: .875rem; color: var(--color-gold); transition: all .2s; }
.btn-sm:hover { background: var(--color-gold); color: var(--color-ink); }
.input { width: 100%; border-radius: .375rem; border: 1px solid #3f3f46; background: var(--color-panel); padding: .5rem .75rem; color: #fafafa; }
.input:focus { border-color: var(--color-gold); outline: none; }
.card { border-radius: .5rem; border: 1px solid #292524; background: var(--color-panel); padding: 1.25rem; min-width: 0; }
.card p, .prose-custom p { overflow-wrap: anywhere; word-break: break-word; }
a { color: var(--color-gold); text-underline-offset: 2px; }
a:hover { text-decoration: underline; }
.wikilink { color: var(--color-gold); font-weight: 500; text-underline-offset: 2px; }
.wikilink:hover { text-decoration: underline; }
.wikilink-unresolved { color: #78716c; border-bottom: 1px dotted #a8a29e; }
a.ext { color: var(--color-gold); font-weight: 500; }
a.ext:hover { text-decoration: underline; }
.tag { display: inline-block; background: #292524; border: 1px solid #44403c; color: #d6d3d1; border-radius: 9999px; padding: .15rem .7rem; font-size: .8rem; margin: .15rem .2rem; text-decoration: none; }
.tag:hover { background: var(--color-gold); color: var(--color-ink); border-color: var(--color-gold); }
.tablewrap { overflow-x: auto; margin: 1rem 0; }
table { width: 100%; border-collapse: collapse; font-size: .95rem; }
th, td { border: 1px solid #292524; padding: .5rem .75rem; text-align: left; }
th { background: #1c1917; }
pre { background: #0b0f14; color: #fafafa; border-radius: .5rem; padding: 1rem; overflow-x: auto; }
code { font-family: 'JetBrains Mono', ui-monospace, monospace; }
p code { background: #1c1917; color: var(--color-gold); padding: .1rem .35rem; border-radius: .25rem; font-size: .85em; }
.prose-custom { line-height: 1.75; }
.prose-custom p { margin-bottom: 1rem; color: #d6d3d1; }
.prose-custom h1, .prose-custom h2, .prose-custom h3 { font-family: var(--font-display); color: #fafafa; }
.daily-note h2 { font-size: 1.5rem; font-weight: 700; line-height: 1.3; margin: 2rem 0 1rem; }
.prose-custom blockquote { border-left: 4px solid var(--color-gold); background: rgba(200,162,74,.1); padding: .75rem 1.25rem; border-radius: 0 .75rem .75rem 0; margin: 1.25rem 0; font-style: italic; color: #d6d3d1; }
details.bible { border: 1px solid #292524; background: var(--color-panel); border-radius: .5rem; margin: 1rem 0; overflow: hidden; }
details.bible summary { display: flex; justify-content: space-between; align-items: center; gap: 1rem; padding: .8rem 1.1rem; font-weight: 600; color: var(--color-gold); cursor: pointer; list-style: none; }
details.bible summary::-webkit-details-marker { display: none; }
details.bible .bible-body { padding: 0 1.1rem 1.1rem; }
p.verse { display: flex; gap: .7rem; background: rgba(200,162,74,.1); border-left: 4px solid var(--color-gold); padding: .55rem .9rem; border-radius: 0 .6rem .6rem 0; margin: .5rem 0; }
.verse-num { font-weight: 700; color: var(--color-gold); min-width: 2ch; }
img { border-radius: .5rem; box-shadow: 0 1px 3px rgba(0,0,0,.3); margin: 1.5rem 0; max-width: 100%; }
[data-lightbox] { cursor: pointer; user-select: none; }
[data-lightbox]:hover { opacity: .9; }
#lightbox { display: none; position: fixed; top: 0; left: 0; right: 0; bottom: 0; background: rgba(0,0,0,.95); z-index: 50; align-items: center; justify-content: center; }
#lightbox-img { max-width: 90%; max-height: 90vh; border-radius: .5rem; user-select: none; pointer-events: none; }
.lightbox-nav { position: absolute; top: 50%; transform: translateY(-50%); background: rgba(200,162,74,.2); border: 1px solid var(--color-gold); color: var(--color-gold); padding: .5rem .75rem; cursor: pointer; border-radius: .25rem; font-size: 1.5rem; user-select: none; }
.lightbox-nav:hover { background: rgba(200,162,74,.4); }
#lightbox-prev { left: 1rem; }
#lightbox-next { right: 1rem; }
#lightbox-close { position: absolute; top: 1rem; right: 1rem; background: rgba(200,162,74,.2); border: 1px solid var(--color-gold); color: var(--color-gold); width: 2rem; height: 2rem; border-radius: .25rem; display: flex; align-items: center; justify-content: center; cursor: pointer; user-select: none; }
#lightbox-close:hover { background: rgba(200,162,74,.4); }
footer { border-top: 1px solid #292524; background: var(--color-panel); }
header img { margin: 0; box-shadow: none; }
@media (max-width: 640px) { header { position: static; } main { overflow-wrap: anywhere; } details.bible summary { flex-wrap: wrap; } p.verse { padding: .5rem .7rem; } h1 { overflow-wrap: anywhere; } }
header { background: rgba(18,24,33,.95); backdrop-filter: blur(8px); border-bottom: 1px solid #292524; position: sticky; top: 0; z-index: 40; }
.site-nav { display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: .5rem 1rem; max-width: 72rem; margin: auto; padding: .5rem 1rem; }
.site-nav img { width: 56px; height: 56px; }
.nav-links { display: flex; align-items: center; flex-wrap: wrap; gap: .25rem .75rem; font-size: .9rem; }
.nav-links > a, .nav-more summary { display: inline-flex; align-items: center; min-height: 44px; padding: .4rem .25rem; }
.nav-links > a.nav-join { min-height: 36px; padding: .4rem .9rem; margin-right: .25rem; color: var(--color-ink); }
.nav-more { position: relative; }
.nav-more summary { cursor: pointer; color: var(--color-gold); }
.nav-more summary::after { content: " ▾"; margin-left: .4rem; }
.nav-more div { position: absolute; right: 0; width: 180px; padding: .5rem; border: 1px solid #44403c; border-radius: .5rem; background: var(--color-panel); box-shadow: 0 8px 24px #0008; }
.nav-more a { display: block; padding: .7rem; }
a:focus-visible, summary:focus-visible, button:focus-visible { outline: 2px solid var(--color-gold); outline-offset: 4px; }
.daily-note { max-width: 72ch; font-size: 1.05rem; }
:lang(he) { font-family: "Noto Serif Hebrew", "SBL Hebrew", "Ezra SIL", serif; font-size: 1.2em; line-height: 1.6; font-style: normal; }
.home-hero { padding: clamp(1.5rem, 5vw, 3rem); border: 1px solid #292524; border-radius: 1rem; background: var(--color-panel); }
.home-hero h1 { max-width: 18ch; font-size: clamp(2.25rem, 5vw, 3.8rem); line-height: 1.1; }
@media (max-width: 640px) { header { position: static; } .nav-links { gap: .25rem .5rem; } .nav-join-long { display: none; } .nav-links > a.nav-join { padding: .35rem .7rem; } }
"""

BASE_TMPL = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>@@TITLE@@ | @@TITLE_BRAND@@</title>
<meta name="description" content="@@DESC@@">
@@HEAD@@
<link rel="icon" type="image/png" sizes="32x32" href="@@BASE@@/logos/favicon-32.png">
<link rel="icon" type="image/png" sizes="64x64" href="@@BASE@@/logos/favicon-64.png">
<link rel="apple-touch-icon" href="@@BASE@@/logos/icon-256.png">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=JetBrains+Mono:wght@400;500&family=Noto+Serif+Hebrew:wght@400;600&display=swap" rel="stylesheet">
<script src="https://cdn.tailwindcss.com"></script>
<style>@@THEME_CSS@@</style>
</head>
<body class="min-h-screen flex flex-col antialiased">
<a href="#main" class="sr-only focus:not-sr-only focus:absolute focus:top-4 focus:left-4 z-50 px-4 py-2 bg-gold text-ink rounded-lg">Skip to content</a>
<header>
<nav class="site-nav" aria-label="Main navigation">
<a href="@@BASE@@/" aria-label="Man of God home"><img src="@@BASE@@/logos/icon-256.png" alt="Man of God" loading="eager" width="56" height="56"></a>
<div class="nav-links">
<a class="btn nav-join" href="https://www.patreon.com/c/ManOfGodSA/membership?utm_source=manofgod.online&amp;utm_medium=site&amp;utm_campaign=nav-join" target="_blank" rel="noopener" data-goatcounter-click="patreon-join-nav" aria-label="Join free on Patreon">Join free<span class="nav-join-long">&nbsp;on Patreon</span></a>
<a href="@@BASE@@/daily/">Readings</a>
<a href="@@BASE@@/resources/">Resources</a>
<a href="@@BASE@@/about/">About</a>
<details class="nav-more"><summary>Explore</summary><div>
<a href="@@BASE@@/bible/">Bible passages</a>
<a href="@@BASE@@/books/">Books of the Bible</a>
<a href="@@BASE@@/tags/">Topics</a>
<a href="@@BASE@@/blog/">Blog</a>
<a href="@@BASE@@/art/">Art</a>
<a href="@@BASE@@/graph/">Connection graph</a>
<a href="@@BASE@@/shop/">Shop</a>
</div></details>
</div>
</nav>
</header>
<main id="main" class="flex-1 w-full max-w-6xl mx-auto px-4 py-8">@@BODY@@</main>
<footer>
<div class="max-w-6xl mx-auto px-4 py-8 grid gap-6 md:grid-cols-3 text-sm" style="color: #a8a29e;">
<div><h3 class="font-display text-gold mb-2">Man of God Daily Readings</h3><p>Bible readings and personal reflections to help men grow closer to God. Read the passages for yourself: Scripture is the authority, and these reflections are personal thoughts.</p><p class="mt-3"><a href="@@BASE@@/accept-jesus/">Explore faith in Jesus →</a></p></div>
<div><h3 class="font-display text-gold mb-2">Browse</h3><p><a class="hover:text-gold" href="@@BASE@@/about/">About</a> · <a class="hover:text-gold" href="@@BASE@@/daily/">Daily notes</a> · <a class="hover:text-gold" href="@@BASE@@/blog/">Blog</a> · <a class="hover:text-gold" href="@@BASE@@/bible/">Verse pages</a> · <a class="hover:text-gold" href="@@BASE@@/books/">Books</a> · <a class="hover:text-gold" href="@@BASE@@/tags/">Topics</a> · <a class="hover:text-gold" href="@@BASE@@/art/">Art</a> · <a class="hover:text-gold" href="@@BASE@@/resources/">Resources</a> · <a class="hover:text-gold" href="@@BASE@@/graph/">Graph</a></p></div>
<div><h3 class="font-display text-gold mb-2">Follow &amp; support</h3><p><a class="hover:text-gold" href="https://www.patreon.com/c/ManOfGodSA?utm_source=manofgod.online&amp;utm_medium=site&amp;utm_campaign=footer" target="_blank" rel="noopener">Patreon</a> · <a class="hover:text-gold" href="https://www.facebook.com/profile.php?id=61596013522180&amp;utm_source=manofgod.online&amp;utm_medium=site&amp;utm_campaign=footer" target="_blank" rel="noopener">Facebook</a> · <a class="hover:text-gold" href="https://za.pinterest.com/manofgodsa/?utm_source=manofgod.online&amp;utm_medium=site&amp;utm_campaign=footer" target="_blank" rel="noopener">Pinterest</a> · <a class="hover:text-gold" href="/feed.xml">RSS</a></p><p class="mt-2"><a class="hover:text-gold" href="https://github.com/Ashworx-Global/vault" target="_blank" rel="noopener">Source on GitHub</a> · <a class="hover:text-gold" href="@@BASE@@/llms.txt">AI guide (llms.txt)</a></p><p class="mt-2">A project of <a class="hover:text-gold" href="https://www.ashworx.co.za/?utm_source=manofgod.online&amp;utm_medium=site&amp;utm_campaign=footer" target="_blank" rel="noopener">Ashworx</a></p></div>
</div>
</footer>
<div id="lightbox">
  <button id="lightbox-close">✕</button>
  <button id="lightbox-prev" class="lightbox-nav">‹</button>
  <img id="lightbox-img" src="" alt="Enlarged view" style="user-select: none;" data-no-save />
  <button id="lightbox-next" class="lightbox-nav">›</button>
</div>
<script>
const q=document.getElementById('filter');
if(q){q.addEventListener('input',()=>{const s=q.value.toLowerCase().trim();let visible=0;document.querySelectorAll('[data-search]').forEach(el=>{const match=el.dataset.search.includes(s);el.style.display=match?'':'none';if(match)visible++;});const empty=document.getElementById('filter-empty');if(empty)empty.hidden=visible>0;});}
const more=document.querySelector('.nav-more');
document.addEventListener('keydown',e=>{if(e.key==='Escape'&&more?.open){more.open=false;more.querySelector('summary').focus();}});
document.addEventListener('click',e=>{if(more?.open&&!more.contains(e.target))more.open=false;});
// Lightbox for art gallery
document.addEventListener('DOMContentLoaded',()=>{
  const lightbox=document.getElementById('lightbox');
  const lightboxImg=document.getElementById('lightbox-img');
  const lightboxClose=document.getElementById('lightbox-close');
  const lightboxPrev=document.getElementById('lightbox-prev');
  const lightboxNext=document.getElementById('lightbox-next');
  if(!lightbox)return;
  let currentIdx=0,images=[];
  document.querySelectorAll('[data-lightbox]').forEach((el,idx)=>{
    el.addEventListener('click',(e)=>{e.preventDefault();currentIdx=idx;showImage();});
    images.push(el.dataset.lightbox);
  });
  function showImage(){
    lightboxImg.src=images[currentIdx];
    lightbox.style.display='flex';
  }
  function closeBox(){lightbox.style.display='none';}
  lightboxClose?.addEventListener('click',closeBox);
  lightboxPrev?.addEventListener('click',()=>{currentIdx=(currentIdx-1+images.length)%images.length;showImage();});
  lightboxNext?.addEventListener('click',()=>{currentIdx=(currentIdx+1)%images.length;showImage();});
  lightbox?.addEventListener('click',(e)=>{if(e.target===lightbox)closeBox();});
  document.addEventListener('keydown',(e)=>{if(lightbox.style.display==='flex'){
    if(e.key==='Escape')closeBox();
    if(e.key==='ArrowLeft')lightboxPrev?.click();
    if(e.key==='ArrowRight')lightboxNext?.click();
  }});
});
// Prevent right-click on gallery images
document.addEventListener('contextmenu',(e)=>{if(e.target.closest('[data-lightbox]')||e.target.closest('[data-no-save]'))e.preventDefault();});
// Prevent drag-save
document.addEventListener('dragstart',(e)=>{if(e.target.closest('[data-lightbox]')||e.target.closest('[data-no-save]'))e.preventDefault();});
</script>
</body>
</html>
"""

def split_frontmatter(text: str) -> tuple[dict, str]:
    if text.startswith("---"):
        parts = text.split("---", 2)
        if len(parts) >= 3:
            raw, body = parts[1], parts[2]
            fm: dict = {"tags": [], "aliases": []}
            cur = None
            for line in raw.splitlines():
                s = line.strip()
                if s.startswith("tags:"):
                    cur = "tags"
                    continue
                if s.startswith("aliases:"):
                    cur = "aliases"
                    continue
                if s.startswith("cssclasses:"):
                    cur = None
                    continue
                if s.startswith("- ") and cur in ("tags", "aliases"):
                    fm[cur].append(s[2:].strip().strip('"').strip("'"))
                    continue
                if s.startswith("patreon:"):
                    fm["patreon"] = s.split(":", 1)[1].strip().strip('"').strip("'")
                    cur = None
                    continue
                if ":" in s and not s.startswith("-"):
                    cur = None
            return fm, body.lstrip("\n")
    return {"tags": [], "aliases": []}, text


def parse_resource(path: Path) -> dict | None:
    """Parse one Resources/*.md file (frontmatter + markdown summary).

    Frontmatter keys: title, type (book|podcast|youtube|other), by, image (path relative
    to Resources/), links (list of `Label: https://...`), tags (list). Only http(s) links
    are kept, and the image must exist inside Resources/. Returns None if the file has no
    frontmatter.
    """
    text = path.read_text(encoding="utf-8", errors="replace")
    if not text.startswith("---"):
        print(f"  ⚠ {path.name}: no frontmatter, skipped")
        return None
    parts = text.split("---", 2)
    if len(parts) < 3:
        print(f"  ⚠ {path.name}: unterminated frontmatter, skipped")
        return None
    fm: dict = {"links": [], "tags": []}
    cur = None
    for line in parts[1].splitlines():
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        if s.startswith("- ") and cur in ("links", "tags"):
            fm[cur].append(s[2:].strip().strip('"').strip("'"))
        elif ":" in s:
            key, val = s.split(":", 1)
            key, val = key.strip().lower(), val.strip().strip('"').strip("'")
            cur = key if key in ("links", "tags") else None
            if cur is None:
                fm[key] = val
    links = []
    for raw in fm["links"]:
        label, sep, url = raw.partition(": ")
        if not sep:
            label, url = urlsplit(raw).netloc, raw
        if urlsplit(url.strip()).scheme in ("http", "https"):
            links.append((label.strip(), url.strip()))
        else:
            print(f"  ⚠ {path.name}: link '{raw}' is not an http(s) URL, skipped")
    image = None
    if fm.get("image"):
        cand = (RESOURCE_DIR / fm["image"]).resolve()
        if cand.is_file() and RESOURCE_DIR.resolve() in cand.parents:
            image = cand
        else:
            print(f"  ⚠ {path.name}: image '{fm['image']}' not found in Resources/, skipped")
    rtype = fm.get("type", "other").lower()
    rank = str(fm.get("rank", "")).strip()
    return {"slug": slugify(path.stem), "title": fm.get("title") or path.stem,
            "type": rtype if rtype in RESOURCE_TYPES else "other", "by": fm.get("by", ""),
            "image": image, "links": links, "tags": fm["tags"], "body": parts[2].lstrip("\n"),
            "rank": int(rank) if rank.isdigit() else None}


def parse_post(path: Path) -> dict | None:
    """Parse one Blog/*.md article.

    Frontmatter: title, date (YYYY-MM-DD, required), description (optional, shown on cards),
    tags (list or inline `[a, b]`). Returns None if the frontmatter is missing or the date is bad.
    """
    text = path.read_text(encoding="utf-8", errors="replace")
    parts = text.split("---", 2)
    if not text.startswith("---") or len(parts) < 3:
        print(f"  ⚠ {path.name}: no frontmatter, skipped")
        return None
    fm: dict = {"tags": []}
    cur = None
    for line in parts[1].splitlines():
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        if s.startswith("- ") and cur == "tags":
            fm["tags"].append(s[2:].strip().strip('"').strip("'"))
        elif ":" in s:
            key, val = s.split(":", 1)
            key, val = key.strip().lower(), val.strip().strip('"').strip("'")
            cur = None
            if key == "tags" and val.startswith("["):
                fm["tags"] = [t.strip().strip('"').strip("'") for t in val.strip("[]").split(",") if t.strip()]
            elif key == "tags":
                cur = "tags"
            else:
                fm[key] = val
    if not re.match(r"^\d{4}-\d{2}-\d{2}$", fm.get("date", "")):
        print(f"  ⚠ {path.name}: date must be YYYY-MM-DD, skipped")
        return None
    return {"slug": slugify(path.stem), "title": fm.get("title") or path.stem, "date": fm["date"],
            "desc": fm.get("description", ""), "tags": [t.lower() for t in fm["tags"]],
            "body": parts[2].lstrip("\n")}


def to_plain(md: str) -> str:
    """Obsidian markdown -> plain text for llms-full.txt: drops comments, callout headers, wikilink
    syntax and link URLs, keeps the words."""
    t = re.sub(r"%%.*?%%", "", md, flags=re.S)
    t = re.sub(r"^\s*>\s*\[!\w+\].*$", "", t, flags=re.M)
    t = re.sub(r"\[\[[^\]|]*\|([^\]]*)\]\]", r"\1", t)
    t = re.sub(r"\[\[([^\]|#]*)[^\]]*\]\]", r"\1", t)
    t = re.sub(r"^[ \t]*!\[[^\]]*\]\([^)]*\)[ \t]*$", "", t, flags=re.M)   # picture lines: nothing to read
    t = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", t)
    t = re.sub(r"^\s*>\s?", "", t, flags=re.M)
    t = re.sub(r"^#+\s*", "", t, flags=re.M)
    t = re.sub(r"[*`]", "", t)
    return re.sub(r"\n{3,}", "\n\n", t).strip()


def preview_text(body: str, limit: int = 180) -> str:
    """Readable card excerpt, excluding imported Bible callouts and vault metadata."""
    body = OBSIDIAN_COMMENT_RE.sub("", body)
    lines = []
    in_bible = False
    for line in body.splitlines():
        if re.match(r"^\s*>\s*\[!bible\]", line, re.I):
            in_bible = True
            continue
        if in_bible and line.lstrip().startswith(">"):
            continue
        if line.strip():
            in_bible = False
        if re.match(r"^\s*#|\s*!\[", line) or re.fullmatch(r"\s*(?:\[\[.*?\]\]\s*)+", line):
            continue
        lines.append(line)
    paragraphs = [p.strip() for p in to_plain("\n".join(lines)).split("\n\n") if p.strip()]
    text = " ".join((paragraphs[0] if paragraphs else "").split())
    clipped = clip_desc(text, limit)
    return clipped + ("…" if len(text) > limit else "")


# ---------------------------------------------------------------- slugs/urls

def slugify(name: str) -> str:
    s = name.strip().lower()
    s = s.replace("–", "-").replace("—", "-")
    s = re.sub(r"[^a-z0-9]+", "-", s)
    return re.sub(r"-+", "-", s).strip("-")


def page_url(kind: str, slug: str, base: str) -> str:
    return f"{base}/{kind}/{slug}/"


# ---------------------------------------------------------------- inline md

WIKILINK_RE = re.compile(r"\[\[([^\]]+)\]\]")
OBSIDIAN_COMMENT_RE = re.compile(r"%%.*?%%", re.DOTALL)
CODE_SPAN_RE = re.compile(r"`([^`]+)`")
IMAGE_RE = re.compile(r"!\[([^\]]*)\]\(([^)]+)\)")
LINK_RE = re.compile(r"\[([^\]]+)\]\(([^)]+)\)")
BOLD_RE = re.compile(r"\*\*(.+?)\*\*")
ITALIC_RE = re.compile(r"(?<!\*)\*(?!\*)(.+?)(?<!\*)\*(?!\*)|_(.+?)_")


def clip_desc(text: str, limit: int = 160) -> str:
    """Trim a meta description to `limit` characters at a word boundary (never mid-word)."""
    text = " ".join(text.split())
    if len(text) <= limit:
        return text
    return text[:limit].rsplit(" ", 1)[0].rstrip(" ,;:-–—")


def esc(t: str) -> str:
    return html.escape(t, quote=False)


# A small set of HTML that notes may use directly (e.g. Hebrew/Greek words with their
# direction and language). Everything else is still escaped and shown as text.
INLINE_HTML_TAGS = {"span", "em", "strong", "i", "b", "bdi", "bdo", "sup", "sub", "small", "mark", "br"}
ESCAPED_TAG_RE = re.compile(r"&lt;(/?)([a-zA-Z][a-zA-Z0-9]*)((?:\s[^<>&]*)?)\s*/?&gt;")
HTML_P_RE = re.compile(r"^<p((?:\s[^<>]*)?)>(.*)</p>$", re.I)
ATTR_RE = re.compile(r'([a-zA-Z-]+)\s*=\s*"([^"]*)"')
LANG_VALUE_RE = re.compile(r"[A-Za-z]{2,3}(?:-[A-Za-z0-9]{2,8})*")


def safe_attrs(raw: str, allow_align: bool = False) -> str:
    """Keep only dir, lang and (for blocks) text-align; drop every other attribute."""
    keep = []
    for name, value in ATTR_RE.findall(raw or ""):
        name, value = name.lower(), value.strip()
        if name == "dir" and value.lower() in ("rtl", "ltr", "auto"):
            keep.append(f'dir="{value.lower()}"')
        elif name == "lang" and LANG_VALUE_RE.fullmatch(value):
            keep.append(f'lang="{value}"')
        elif name == "style" and allow_align:
            m = re.search(r"text-align\s*:\s*(left|right|center|start|end)\b", value, re.I)
            if m:
                keep.append(f'style="text-align:{m.group(1).lower()}"')
    return "".join(" " + a for a in keep)


# Words in frontmatter tags that must keep a capital (or possessive) in prose, so
# descriptions read "King of the Jews, Son of God" rather than "King of the jews".
TAG_KEEP_CASE = {
    "god": "God", "gods": "God's", "jesus": "Jesus", "christ": "Christ", "lord": "Lord",
    "yahweh": "Yahweh", "spirit": "Spirit", "scripture": "Scripture", "jews": "Jews",
    "gentiles": "Gentiles", "sabbath": "Sabbath", "passover": "Passover",
    "gospel": "Gospel", "messiah": "Messiah",
}
# Joining words stay lowercase inside a phrase ("Chariots of Fire"), never first.
TAG_SMALL_WORDS = {
    "a", "an", "and", "as", "at", "but", "by", "for", "from", "in", "into", "nor",
    "of", "on", "or", "the", "to", "with", "vs", "is", "are",
}


def tag_label(tag: str) -> str:
    """Turn a frontmatter tag into a readable phrase for meta descriptions.

    Words that already carry capitals are left alone; otherwise proper nouns keep
    their capital and small joining words stay lowercase.
    """
    words = tag.replace("-", " ").split()
    out: list[str] = []
    for i, w in enumerate(words):
        key = w.lower().strip(".,;:")
        if any(c.isupper() for c in w):
            out.append(w)
        elif key in TAG_KEEP_CASE:
            out.append(TAG_KEEP_CASE[key])
        elif i > 0 and key in TAG_SMALL_WORDS:
            out.append(w.lower())
        else:
            out.append(w[:1].upper() + w[1:])
    return " ".join(out)


def _find_font(bold: bool = True) -> str | None:
    """Find a bold sans-serif TTF on this machine (works in CI on ubuntu-latest)."""
    candidates = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
        "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf",
    ]
    for c in candidates:
        if os.path.isfile(c):
            return c
    return None


def _abbrev_of(abbr: str, book: str) -> bool:
    """'Eph' ~ 'Ephesians', '2 Ki' ~ '2 Kings', 'Mk' ~ 'Mark': same number, same first letter, letters in order."""
    an, bn = re.match(r"(\d?)\s*(.*)", abbr.strip()).groups(), re.match(r"(\d?)\s*(.*)", book.strip()).groups()
    a, w = an[1].lower().rstrip("."), bn[1].lower()
    if an[0] != bn[0] or not a or not w or a[0] != w[0]:
        return False
    it = iter(w)
    return all(c in it for c in a)


def image_size(path: Path) -> tuple[int, int]:
    """(width, height) of an image; the 1200x630 share-card size if PIL can't read it."""
    try:
        from PIL import Image
        with Image.open(path) as im:
            return im.size
    except Exception:
        return (1200, 630)


def _img_key(name: str) -> str:
    """Compare image names without colons: on disk "1 John 5:4" uses a private-use colon
    (U+F022 from a Mac share) while git tracks it as "1 John 54"."""
    return re.sub(r"[\uf000-\uf0ff:]", "", name).lower()


def image_added_dates() -> dict[str, int]:
    """{file name: unix time it was (last) added to Resources/Scripture-Images in git}.
    Needs git history (the deploy checks out with fetch-depth 0); empty when unavailable."""
    import subprocess
    rel = SCRIPTURE_IMG_DIR.relative_to(REPO).as_posix()
    try:
        log = subprocess.run(["git", "-C", str(REPO), "-c", "core.quotepath=off", "log", "--diff-filter=A", "--format=%x00%ct",
                              "--name-only", "--", rel], capture_output=True, text=True, check=True).stdout
    except Exception:
        return {}
    dates: dict[str, int] = {}
    for chunk in log.split("\0")[1:]:
        lines = [ln for ln in chunk.splitlines() if ln.strip()]
        if not lines:
            continue
        when = int(lines[0])
        for name in lines[1:]:
            dates.setdefault(_img_key(Path(name).name), when)   # log is newest first: keep the latest add
    return dates


PIXEL_HEADER_RE = re.compile(r"^[ \t]*!\[\[(?:Daily/)?Pixel-Headers/([^\]|#]+?\.(?:png|jpe?g|webp))(?:\|([^\]]*))?\]\][ \t]*(?:\n|$)",
                             re.M | re.I)


# Any other ![[file.png]] / ![[file.png|alt]] embed line. The file name may itself hold brackets
# ("Genesis 223 [widescreen].png"), so one level of [...] is allowed inside.
IMAGE_EMBED_RE = re.compile(r"^[ \t]*!\[\[((?:[^\[\]|]|\[[^\[\]]*\])+?\.(?:png|jpe?g|webp|gif))(?:\|([^\]]*))?\]\][ \t]*$",
                            re.M | re.I)


def resolve_image_embeds(body: str, base: str) -> str:
    """Turn Resources/Scripture-Images embeds into markdown images (the Resources build copies every
    picture to /resources/scripture-images/<slug>.<ext>); drop embeds of files the site doesn't
    publish, so none shows as raw ![[...]] text."""
    def repl(m: re.Match) -> str:
        name = Path(m.group(1)).name
        img = SCRIPTURE_IMG_DIR / name
        if not img.is_file():
            return ""
        alt = (m.group(2) or "").strip()
        if not alt or alt.isdigit() or re.fullmatch(r"\d+x\d+", alt):
            alt = "Scripture image: " + re.sub(r"\s*\[[^\]]*\]\s*$", "", img.stem)
        return f"![{alt}]({base}/resources/scripture-images/{slugify(img.stem)}{img.suffix.lower()})"
    return IMAGE_EMBED_RE.sub(repl, body)


def split_pixel_header(body: str) -> tuple[dict | None, str]:
    """Take the note's pixel-art header embed (![[Daily/Pixel-Headers/x.png|alt]]) out of the body.

    Returns ({"path", "alt", "size"} or None, body without the embed line). The embed is always
    removed so it never shows as raw text; the header is returned only when the file exists.
    """
    m = PIXEL_HEADER_RE.search(body)
    if not m:
        return None, body
    rest = body[:m.start()] + body[m.end():]
    if not body[:m.start()].strip():   # header was the first line: drop the blank line after it too
        rest = rest.lstrip("\n")
    path = PIXEL_HEADER_DIR / m.group(1)
    if not path.is_file():
        print(f"  ⚠ pixel header missing: {path.relative_to(REPO)}")
        return None, rest
    alt = (m.group(2) or "").strip()
    if not alt or alt.isdigit() or re.fullmatch(r"\d+x\d+", alt):
        alt = ""
    size = None
    head = path.read_bytes()[:24]
    if head[:8] == b"\x89PNG\r\n\x1a\n":
        size = (int.from_bytes(head[16:20], "big"), int.from_bytes(head[20:24], "big"))
    return {"path": path, "alt": alt, "size": size}, rest


def scripture_image_for(body: str) -> Path | None:
    """The Resources/Scripture-Images picture for a Daily note, or None.

    Images are named "<Book> <chapter><verse> [widescreen].png" ("Ephesians 17" = Eph 1:7,
    "2 Kings 1718" = 2 Ki 17:18). An image counts when its verse falls inside one of the
    note's readings; one inside a highlighted quote ("(Eph 1:7-9)") wins, then reading order.
    """
    if not SCRIPTURE_IMG_DIR.exists():
        return None
    readings = []   # (book, (c1, v1), (c2, v2))
    for m in re.finditer(r">\s*\[!bible\][+-]?\s*\[((?:[1-3]\s)?[A-Za-z ]+?)\s+(\d+):(\d+)(?:[-–](?:(\d+):)?(\d+))?", body):
        book, c1, v1, c2, v2 = m.group(1).strip(), int(m.group(2)), int(m.group(3)), m.group(4), m.group(5)
        end = (int(c2) if c2 else c1, int(v2) if v2 else int(v1))
        readings.append((book, (c1, v1), end))
    if not readings:
        return None
    cites = []      # (abbr, chapter, v_from, v_to)
    for m in re.finditer(r"\(((?:[1-3]\s?)?[A-Z][a-z]+)\.?\s(\d+):(\d+)(?:[-–](\d+))?\)", body):
        cites.append((m.group(1), int(m.group(2)), int(m.group(3)), int(m.group(4) or m.group(3))))
    best = None
    for img in SCRIPTURE_IMG_DIR.iterdir():
        if img.suffix.lower() not in (".png", ".jpg", ".jpeg", ".webp") or img.name.startswith("."):
            continue
        m = re.match(r"((?:[1-3]\s)?[A-Za-z ]+?)\s+(\d{2,})\b", img.stem)
        if not m:
            continue
        name, digits = m.group(1).strip(), m.group(2)
        for order, (book, start, end) in enumerate(readings):
            if not (book.lower().startswith(name.lower()) or name.lower().startswith(book.lower())):
                continue
            for cut in range(1, len(digits)):
                cv = (int(digits[:cut]), int(digits[cut:]))
                if digits[cut] == "0" or cv[1] > 176 or not (start <= cv <= end):   # no chapter has more than 176 verses
                    continue
                quoted = any(_abbrev_of(a, book) and ch == cv[0] and lo <= cv[1] <= hi for a, ch, lo, hi in cites)
                key = (0 if quoted else 1, order, cv)
                if best is None or key < best[0]:
                    best = (key, img)
    return best[1] if best else None


def _find_serif(bold: bool = True) -> str | None:
    """A serif TTF for pin images (DejaVu Serif ships on ubuntu-latest); sans if none."""
    for c in (("/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf"),
              ("/usr/share/fonts/truetype/liberation/LiberationSerif-Bold.ttf" if bold else "/usr/share/fonts/truetype/liberation/LiberationSerif-Regular.ttf"),
              ("/usr/share/fonts/truetype/noto/NotoSerif-Bold.ttf" if bold else "/usr/share/fonts/truetype/noto/NotoSerif-Regular.ttf")):
        if os.path.isfile(c):
            return c
    return _find_font(bold)


# Old address -> new address, for pages whose note was renamed after its link was shared.
REDIRECTS = {
    "daily/2026-12-21-shame": "daily/2026-12-21-shame-genesis-3-v-7-to-11",
}


def write_redirects(out: Path, base: str, redirects: dict[str, str]) -> None:
    """Forwarding pages at old addresses (GitHub Pages has no server redirects).

    Google treats an instant meta refresh as a permanent redirect. The pages stay out of the
    sitemap and llms.txt, and never replace a page that was really built.
    """
    for old, new in redirects.items():
        if not (out / new / "index.html").is_file():
            raise SystemExit(f"redirect target is not built: {new}")
        page = out / old / "index.html"
        if page.exists():
            raise SystemExit(f"redirect would replace a real page: {old}")
        path, full = html.escape(f"{base}/{new}/"), html.escape(f"{SITE_URL}{base}/{new}/")
        page.parent.mkdir(parents=True, exist_ok=True)
        page.write_text(f'''<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>This page has moved</title>
<meta http-equiv="refresh" content="0; url={path}">
<link rel="canonical" href="{full}">
</head>
<body><p>This page has moved: <a href="{path}">continue to the reading</a>.</p></body>
</html>
''', encoding="utf-8")


def make_pin_image(out_path: Path, title: str, when: str, text: str, picture: Path | None) -> bool:
    """A tall 1000x1500 Pinterest pin: the reading's scripture picture (or the logo) on top,
    then the date, title and daily question / highlighted verse, then a manofgod.online bar."""
    try:
        from PIL import Image, ImageDraw, ImageFont, ImageOps
    except ImportError:
        return False
    W, H, TOP = 1000, 1500, 640
    gold, cream, ink = (200, 162, 74), (245, 240, 230), (28, 25, 23)
    try:
        pin = Image.new("RGB", (W, H), ink)
        if picture and picture.is_file():
            with Image.open(picture) as im:
                pin.paste(ImageOps.fit(im.convert("RGB"), (W, TOP), Image.LANCZOS), (0, 0))
        else:
            icon = REPO / "logo" / "exports" / "icon-512.png"
            if icon.is_file():
                with Image.open(icon) as im:
                    im = im.convert("RGBA").resize((380, 380), Image.LANCZOS)
                    pin.paste(im, ((W - 380) // 2, (TOP - 380) // 2), im)
        draw = ImageDraw.Draw(pin)
        draw.rectangle([0, TOP, W, TOP + 8], fill=gold)
        bold, regular = _find_serif(True), _find_serif(False)
        sans = _find_font(True)
        if not bold:
            return False

        def wrap(s: str, font, width: int, max_lines: int) -> list[str]:
            lines, cur = [], ""
            for w in s.split():
                test = f"{cur} {w}".strip()
                if draw.textlength(test, font=font) <= width:
                    cur = test
                else:
                    lines.append(cur)
                    cur = w
            if cur:
                lines.append(cur)
            if len(lines) > max_lines:
                lines = lines[:max_lines]
                lines[-1] = lines[-1].rstrip(" ,.;:") + "…"
            return [ln for ln in lines if ln]

        y = TOP + 60
        label_font = ImageFont.truetype(sans or bold, 30)
        draw.text((70, y), f"DAILY READING · {when}".upper(), font=label_font, fill=gold)
        y += 70
        title_font = ImageFont.truetype(bold, 74)
        for ln in wrap(title, title_font, W - 140, 3):
            draw.text((70, y), ln, font=title_font, fill=cream)
            y += 90
        if text:
            y += 30
            body_font = ImageFont.truetype(regular or bold, 40)
            room = max(2, (H - 150 - y) // 56)
            for ln in wrap(text, body_font, W - 140, room):
                draw.text((70, y), ln, font=body_font, fill=(214, 211, 209))
                y += 56
        draw.rectangle([0, H - 130, W, H], fill=gold)
        foot_font = ImageFont.truetype(sans or bold, 40)
        foot = "Read the full reading at manofgod.online"
        draw.text(((W - draw.textlength(foot, font=foot_font)) // 2, H - 88), foot, font=foot_font, fill=ink)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        pin.save(out_path, "JPEG", quality=86, optimize=True, progressive=True)
        return True
    except Exception:
        return False


def make_og_image(out_path: Path, title: str, subtitle: str = "") -> bool:
    """Generate a 1200x630 branded share image with title + subtitle over social-og.png.
    Returns True on success. Falls back to the generic image if PIL is missing or fails."""
    try:
        from PIL import Image, ImageDraw, ImageFont
    except ImportError:
        return False
    bg_path = REPO / "logo" / "exports" / "social-og.png"
    if not bg_path.is_file():
        return False
    try:
        img = Image.open(bg_path).convert("RGBA")
        img = img.resize((1200, 630))
        draw = ImageDraw.Draw(img)
        font_bold = _find_font(True)
        font_regular = _find_font(False)
        if not font_bold:
            return False
        # Title: large, centered, with word wrap
        title_font = ImageFont.truetype(font_bold, 56)
        subtitle_font = ImageFont.truetype(font_regular or font_bold, 32) if (font_regular or font_bold) else title_font
        # Wrap title to fit ~1100px width
        def wrap(text, font, max_width=1100):
            words = text.split()
            lines, current = [], ""
            for w in words:
                test = (current + " " + w).strip()
                if draw.textlength(test, font=font) <= max_width:
                    current = test
                else:
                    if current:
                        lines.append(current)
                    current = w
            if current:
                lines.append(current)
            return lines
        title_lines = wrap(title, title_font)
        # Limit to 3 lines
        if len(title_lines) > 3:
            title_lines = title_lines[:3]
            title_lines[-1] = title_lines[-1].rstrip() + "…"
        # Calculate vertical position: center the block
        line_h = 70
        block_h = len(title_lines) * line_h
        if subtitle:
            block_h += 50
        y = (630 - block_h) // 2
        # Draw title lines (centered, white with slight shadow)
        for line in title_lines:
            tw = draw.textlength(line, font=title_font)
            x = (1200 - tw) // 2
            # shadow
            draw.text((x + 2, y + 2), line, font=title_font, fill=(0, 0, 0, 120))
            draw.text((x, y), line, font=title_font, fill=(255, 255, 255, 255))
            y += line_h
        # Draw subtitle (verse reference) in gold
        if subtitle:
            y += 10
            sw = draw.textlength(subtitle, font=subtitle_font)
            sx = (1200 - sw) // 2
            draw.text((sx + 1, y + 1), subtitle, font=subtitle_font, fill=(0, 0, 0, 100))
            draw.text((sx, y), subtitle, font=subtitle_font, fill=(200, 162, 74, 255))
        out_path.parent.mkdir(parents=True, exist_ok=True)
        img.convert("RGB").save(out_path, "PNG", optimize=True)
        return True
    except Exception:
        return False


def xml_esc(t: str) -> str:
    return (t.replace("&", "&amp;")
            .replace("<", "&lt;")
            .replace(">", "&gt;")
            .replace('"', "&quot;")
            .replace("'", "&apos;"))


def render_inline(text: str, linkmap: dict, base: str, books: set[str]) -> str:
    text = OBSIDIAN_COMMENT_RE.sub("", text)
    # code spans -> placeholders so inner markup is untouched
    codes: list[str] = []

    def _code(m: re.Match) -> str:
        codes.append(f"<code>{esc(m.group(1))}</code>")
        return f"\ue000{len(codes) - 1}\ue001"

    text = CODE_SPAN_RE.sub(_code, esc(text))

    # allowed inline HTML tags (escaped above) -> placeholders, rebuilt with safe attributes only
    def _tag(m: re.Match) -> str:
        closing, name = m.group(1), m.group(2).lower()
        if name not in INLINE_HTML_TAGS:
            return m.group(0)
        if name == "br":
            tag = "<br>"
        elif closing:
            tag = f"</{name}>"
        else:
            tag = f"<{name}{safe_attrs(m.group(3))}>"
        codes.append(tag)
        return f"{len(codes) - 1}"

    text = ESCAPED_TAG_RE.sub(_tag, text)

    # images
    text = IMAGE_RE.sub(
        lambda m: f'<img src="{esc(m.group(2))}" alt="{m.group(1)}" loading="lazy" class="rounded-lg shadow-sm my-6 max-w-full">',
        text,
    )

    # wikilinks [[target|alias]] / [[target#anchor|alias]]
    def _wiki(m: re.Match) -> str:
        raw = m.group(1).strip()
        alias = raw
        if "|" in raw:
            raw, alias = raw.split("|", 1)
            raw, alias = raw.strip(), alias.strip()
        anchor = ""
        if "#" in raw:
            raw, anchor = raw.split("#", 1)
            raw = raw.strip()
        key = raw.lower()
        url = linkmap.get(key) or linkmap.get(slugify(raw))
        if url is None and raw.lower() in books:
            url = f"{base}/books/{slugify(raw)}/"
        if url:
            href = url + (f"#{quote(anchor)}" if anchor else "")
            return f'<a class="wikilink" href="{href}">{alias}</a>'
        return f'<span class="wikilink-unresolved" title="No page for {raw} in this vault">{alias}</span>'

    text = WIKILINK_RE.sub(_wiki, text)

    # markdown links — Logos/ref.ly stay external so the reader's own copy opens
    def _link(m: re.Match) -> str:
        label, href = m.group(1), m.group(2).strip()
        h = esc(href)
        if "ref.ly" in href or href.startswith("https://www.biblegateway.com"):
            return f'<a class="ext" href="{h}" target="_blank" rel="noopener noreferrer">{label}<span aria-hidden="true"> ↗</span></a>'
        if href.startswith("http"):
            return f'<a class="ext" href="{h}" target="_blank" rel="noopener noreferrer">{label}</a>'
        return f'<a class="wikilink" href="{h}">{label}</a>'

    text = LINK_RE.sub(_link, text)
    text = BOLD_RE.sub(lambda m: f"<strong>{m.group(1)}</strong>", text)
    text = re.sub(r"==(?=\S)(.+?)(?<=\S)==", r"<mark>\1</mark>", text)   # Obsidian ==highlight==

    def _it(m: re.Match) -> str:
        inner = m.group(1) if m.group(1) is not None else m.group(2)
        return f"<em>{inner}</em>"

    # Apply italics only outside HTML tags so underscores in attributes such as
    # image file names (e.g. health_monitor_...png) are not turned into <em>.
    _parts = re.split(r"(<[^>]+>)", text)
    text = "".join(
        part if (part.startswith("<") and part.endswith(">")) else ITALIC_RE.sub(_it, part)
        for part in _parts
    )
    for i, c in enumerate(codes):
        text = text.replace(f"\ue000{i}\ue001", c)
    return text


# ---------------------------------------------------------------- blocks

def render_blocks(body: str, linkmap: dict, base: str, books: set[str], daily_headings: bool = False) -> str:
    lines = body.splitlines()
    out: list[str] = []
    i = 0
    in_fence = False
    fence_buf: list[str] = []

    def para(buf: list[str]) -> None:
        if not buf:
            return
        text = OBSIDIAN_COMMENT_RE.sub("", " ".join(s.strip() for s in buf)).strip()
        if not text:   # nothing left once %% comments (e.g. template guidance) are removed
            return
        m = re.match(r"\*\*(\d+[a-z]?)\*\*\s?(.*)$", text)
        if m:
            out.append(
                f'<p class="verse"><span class="verse-num">{m.group(1)}</span>'
                f'<span>{render_inline(m.group(2), linkmap, base, books)}</span></p>'
            )
        else:
            out.append(f"<p>{render_inline(text, linkmap, base, books)}</p>")

    while i < len(lines):
        line = lines[i]
        s = line.strip()

        if s.startswith("```"):
            if not in_fence:
                in_fence = True
                fence_buf = []
            else:
                in_fence = False
                out.append(f"<pre><code>{esc(chr(10).join(fence_buf))}</code></pre>")
            i += 1
            continue
        if in_fence:
            fence_buf.append(line)
            i += 1
            continue
        if not s:
            i += 1
            continue
        if re.match(r"^#{1,6}\s", s):
            source_level = len(s) - len(s.lstrip("#"))
            # Daily pages have a separate title H1; make their section headings prominent.
            level = (2 if source_level in (1, 2, 4) else source_level) if daily_headings else source_level
            out.append(f"<h{level}>{render_inline(s[source_level:].strip(), linkmap, base, books)}</h{level}>")
            i += 1
            continue
        if re.match(r"^(\*\*\*|---|___)\s*$", s):
            out.append("<hr>")
            i += 1
            continue
        # tables
        if "|" in s and i + 1 < len(lines) and re.match(r"^\|?[\s:|\-]+\|?\s*$", lines[i + 1].strip()):
            headers = [c.strip() for c in s.strip("|").split("|")]
            i += 2
            rows = []
            while i < len(lines) and "|" in lines[i]:
                rows.append([c.strip() for c in lines[i].strip().strip("|").split("|")])
                i += 1
            th = "".join(f"<th>{render_inline(c, linkmap, base, books)}</th>" for c in headers)
            tr = "".join(
                "<tr>" + "".join(f"<td>{render_inline(c, linkmap, base, books)}</td>" for c in r) + "</tr>"
                for r in rows
            )
            out.append(f'<div class="tablewrap"><table><thead><tr>{th}</tr></thead><tbody>{tr}</tbody></table></div>')
            continue
        # lists
        if re.match(r"^([-*+]\s|\d+[.)]\s)", s):
            items: list[str] = []
            while i < len(lines) and re.match(r"^([-*+]\s|\d+[.)]\s|\s{2,}\S)", lines[i].strip() and lines[i]):
                m = re.match(r"^(?:[-*+]|\d+[.)])\s+(.*)$", lines[i].strip())
                items.append(render_inline(m.group(1) if m else lines[i].strip(), linkmap, base, books))
                i += 1
            out.append("<ul>" + "".join(f"<li>{c}</li>" for c in items) + "</ul>")
            continue
        # blockquotes / bible callouts
        if s.startswith(">"):
            buf: list[str] = []
            while i < len(lines) and lines[i].strip().startswith(">"):
                buf.append(re.sub(r"^>\s?", "", lines[i]))
                i += 1
            first = buf[0].strip() if buf else ""
            m = re.match(r"\[!bible\]-\s*\[([^\]]+)\]\(([^)]+)\)", first)
            if m:
                title, url = m.group(1), m.group(2)
                inner = "\n".join(buf[1:])
                inner_html = render_blocks(inner, linkmap, base, books, daily_headings)
                out.append(
                    "<details class=\"bible\">"
                    f"<summary><span>{esc(title)}</span>"
                    f'<a href="{esc(url)}" target="_blank" rel="noopener noreferrer">BibleGateway ↗</a>'
                    "</summary>"
                    f'<div class="bible-body">{inner_html}</div>'
                    "</details>"
                )
            else:
                inner = "\n".join(buf)
                out.append(f"<blockquote>{render_blocks(inner, linkmap, base, books, daily_headings)}</blockquote>")
            continue
        # a paragraph written as HTML, e.g. <p style="text-align: right">…</p>
        m = HTML_P_RE.match(s)
        if m:
            out.append(f"<p{safe_attrs(m.group(1), allow_align=True)}>{render_inline(m.group(2), linkmap, base, books)}</p>")
            i += 1
            continue
        # plain paragraph (collect wrapped lines); highlighted verses become their own quote
        buf = [line]
        i += 1
        while i < len(lines) and lines[i].strip() and not lines[i].strip().startswith(("#", ">", "-", "*", "```", "|")) and not re.match(r"^\d+[.)]\s", lines[i].strip()) and not HTML_P_RE.match(lines[i].strip()):
            buf.append(lines[i])
            i += 1
        for kind, seg in quote_blocks.segments(buf):
            if kind == "quote":
                text, ref = quote_blocks.quote_parts(seg)
                out.append(f'<blockquote class="scripture"><p><em>{render_inline(text, linkmap, base, books)}</em></p>'
                           + (f'<p class="cite">— {esc(ref)}</p>' if ref else "") + "</blockquote>")
            else:
                para(seg)
    return "\n".join(out)


# ---------------------------------------------------------------- pages

CSS_EXTRA = """
body{font-family:Inter,system-ui,sans-serif}
.font-serif{font-family:Merriweather,Georgia,serif}
.prose-custom p{line-height:1.75;margin-bottom:1rem;color:#44403c}
.prose-custom a{color:#15803d;text-underline-offset:2px}
.prose-custom a:hover{text-decoration:underline}
.prose-custom mark{background:#fef08a;color:inherit;padding:0 .15em;border-radius:.2em}.prose-custom blockquote.scripture p{margin-bottom:.25rem}
.prose-custom blockquote .cite{font-style:normal;font-size:.875rem;color:#57534e;margin:0}
.prose-custom blockquote{border-left:4px solid #4ade80;background:#f0fdf4;padding:.75rem 1.25rem;border-radius:0 .75rem .75rem 0;margin:1.25rem 0;font-style:italic;color:#3f3f46}
details.bible{border:1px solid #bfdbfe;background:#eff6ff;border-radius:.75rem;margin:1rem 0;overflow:hidden}
details.bible summary{display:flex;justify-content:space-between;align-items:center;gap:1rem;padding:.8rem 1.1rem;font-weight:600;color:#1d4ed8;cursor:pointer;list-style:none}
details.bible summary::-webkit-details-marker{display:none}
details.bible .bible-body{padding:0 1.1rem 1.1rem}
p.verse{display:flex;gap:.7rem;background:#fffbeb;border-left:4px solid #fbbf24;padding:.55rem .9rem;border-radius:0 .6rem .6rem 0;margin:.5rem 0}
.verse-num{font-weight:700;color:#92400e;min-width:2ch}
.wikilink{color:#15803d;font-weight:500;text-underline-offset:2px}
.wikilink:hover{text-decoration:underline}
.wikilink-unresolved{color:#78716c;border-bottom:1px dotted #a8a29e}
a.ext{color:#1d4ed8;font-weight:500}
a.ext:hover{text-decoration:underline}
.tag{display:inline-block;background:#f5f5f4;border:1px solid #e7e5e4;color:#57534e;border-radius:9999px;padding:.15rem .7rem;font-size:.8rem;margin:.15rem .2rem}
.tag:hover{background:#dcfce7;color:#15803d;border-color:#bbf7d0}
.card{background:#fff;border:1px solid #e7e5e4;border-radius:1rem;padding:1.25rem;transition:box-shadow .2s,transform .2s}
.card:hover{box-shadow:0 10px 25px -12px rgba(0,0,0,.25);transform:translateY(-2px)}
.card{min-width:0}
.card p,.prose-custom p{overflow-wrap:anywhere;word-break:break-word}
.tablewrap{overflow-x:auto;margin:1rem 0}
table{width:100%;border-collapse:collapse;font-size:.95rem}
th,td{border:1px solid #e7e5e4;padding:.5rem .75rem;text-align:left}
th{background:#f5f5f4}
pre{background:#1c1917;color:#f5f5f4;border-radius:.75rem;padding:1rem;overflow-x:auto}
code{font-family:'JetBrains Mono',ui-monospace,monospace}
p code{background:#dcfce7;color:#14532d;padding:.1rem .35rem;border-radius:.35rem;font-size:.85em}
"""


def parse_book_ref(stem: str) -> tuple[str, str, str]:
    # "<Book> <C> v <R>": "Zechariah 9 v 1–17" -> (Zechariah, 9, 1–17)
    m = re.match(r"^(.*)\s+(\d+)\s+v\s+(.+)$", stem)
    if not m:
        return stem, "", ""
    return m.group(1).strip(), m.group(2).strip(), m.group(3).strip()


# ---------------------------------------------------------------- graph

GRAPH_COLORS = {"daily": "#16a34a", "verse": "#f59e0b", "book": "#2563eb", "tag": "#78716c", "concept": "#c4b5a5"}
GRAPH_DEFAULT_ON = ("verse", "tag")  # node types shown on first load; the rest start unticked
GRAPH_DEFAULT_QUERY = "grace"  # prefilled search: highlights matches and their neighbours
GRAPH_LABELS = {"daily": "Daily notes", "verse": "Verse pages", "book": "Books", "tag": "Topics", "concept": "Unlinked concepts"}


def build_graph(pages: list[dict], linkmap: dict, books: set[str], tag_index: dict, base: str) -> dict:
    """Nodes + edges from wikilinks and tags, the same relationships Obsidian's graph shows.

    Wikilinks to a real page link page-to-page; to a Bible book (or "Book 8" chapter
    refs) link to the book node; anything else becomes a "concept" node (Obsidian's
    unresolved-link ghost), because names like [[Zerubbabel]] are the real connective tissue.
    """
    nodes: dict[str, dict] = {}
    edges: set[tuple[str, str]] = set()
    url_to_id = {p["url"]: f'{p["kind"]}:{p["slug"]}' for p in pages}

    def add(nid: str, label: str, kind: str, url: str = "") -> str:
        nodes.setdefault(nid, {"id": nid, "label": label, "type": kind, "url": url})
        return nid

    for p in pages:
        kind = "daily" if p["kind"] == "daily" else "verse"
        add(url_to_id[p["url"]], p["title"], kind, p["url"])
    for t in tag_index:
        add(f"tag:{slugify(t)}", f"#{t}", "tag", f"{base}/tags/{quote(slugify(t))}/")

    def target(raw: str) -> str | None:
        key = raw.strip().lower()
        url = linkmap.get(key) or linkmap.get(slugify(raw))
        if url:
            return url_to_id.get(url)
        m = re.match(r"^(.*?)(?:\s+\d+)?$", raw.strip())
        book = (m.group(1) if m else raw).strip()
        if book.lower() in books:
            return add(f"book:{slugify(book)}", book, "book", f"{base}/books/{slugify(book)}/")
        return add(f"concept:{slugify(raw)}", raw.strip(), "concept") if slugify(raw) else None

    for p in pages:
        src = url_to_id[p["url"]]
        for m in WIKILINK_RE.finditer(OBSIDIAN_COMMENT_RE.sub("", p["body"])):
            raw = m.group(1).split("|", 1)[0].split("#", 1)[0]
            dst = target(raw)
            if dst and dst != src:
                edges.add(tuple(sorted((src, dst))))
        for t in p["fm"].get("tags", []):
            edges.add(tuple(sorted((src, f"tag:{slugify(t)}"))))
        if p["kind"] == "bible" and p["book"]:  # every verse page belongs to its book
            edges.add(tuple(sorted((src, target(p["book"])))))

    degree: dict[str, int] = {}
    for a, b in edges:
        degree[a] = degree.get(a, 0) + 1
        degree[b] = degree.get(b, 0) + 1
    live = [n for n in nodes.values() if degree.get(n["id"])]  # drop orphans
    for n in live:
        n["deg"] = degree[n["id"]]
    return {"nodes": live, "links": [list(e) for e in sorted(edges)]}


GRAPH_JS = r"""
(function(){
const data=JSON.parse(document.getElementById('graph-data').textContent);
const COLORS=@@COLORS@@, LABELS=@@LABELS@@;
const cv=document.getElementById('graph'), ctx=cv.getContext('2d');
const tip=document.getElementById('graph-tip');
const nodes=data.nodes.map((n,i)=>({...n,i,x:Math.cos(i)*200+Math.random()*50,y:Math.sin(i)*200+Math.random()*50,vx:0,vy:0,r:4+Math.sqrt(n.deg)*2.2}));
const byId=new Map(nodes.map(n=>[n.id,n]));
const links=data.links.map(([a,b])=>({s:byId.get(a),t:byId.get(b)})).filter(l=>l.s&&l.t);
const adj=new Map(nodes.map(n=>[n,new Set()]));
links.forEach(l=>{adj.get(l.s).add(l.t);adj.get(l.t).add(l.s);});
const visibleTypes=new Set([...document.querySelectorAll('[data-gtype]')].filter(c=>c.checked).map(c=>c.dataset.gtype));
let query=document.getElementById('graph-search').value.trim().toLowerCase(),hover=null,drag=null,alpha=1,W=0,H=0,dpr=1,view={x:0,y:0,k:1},panning=null;
const reduce=matchMedia('(prefers-reduced-motion: reduce)').matches;

function resize(){const r=cv.getBoundingClientRect();dpr=devicePixelRatio||1;W=r.width;H=r.height;cv.width=W*dpr;cv.height=H*dpr;if(!view.set){view.x=W/2;view.y=H/2;view.set=true;}draw();}
function vis(n){return visibleTypes.has(n.type)&&(!query||n.label.toLowerCase().includes(query));}
function matchSet(){if(!query)return null;const m=new Set();nodes.filter(vis).forEach(n=>{m.add(n);adj.get(n).forEach(x=>m.add(x));});return m;}

function tick(){
  const vn=nodes.filter(n=>visibleTypes.has(n.type));
  for(let a=0;a<vn.length;a++){const p=vn[a];
    p.vx-=p.x*0.004;p.vy-=p.y*0.004; // gentle pull to centre
    for(let b=a+1;b<vn.length;b++){const q=vn[b];let dx=p.x-q.x,dy=p.y-q.y,d2=dx*dx+dy*dy+0.01;
      if(d2>90000)continue;const f=900/d2,d=Math.sqrt(d2);dx=dx/d*f;dy=dy/d*f;p.vx+=dx;p.vy+=dy;q.vx-=dx;q.vy-=dy;}}
  links.forEach(l=>{if(!visibleTypes.has(l.s.type)||!visibleTypes.has(l.t.type))return;
    const dx=l.t.x-l.s.x,dy=l.t.y-l.s.y,d=Math.sqrt(dx*dx+dy*dy)||1,f=(d-60)*0.02*alpha+ (d-60)*0.01;
    const fx=dx/d*f,fy=dy/d*f;l.s.vx+=fx;l.s.vy+=fy;l.t.vx-=fx;l.t.vy-=fy;});
  vn.forEach(n=>{if(n===drag)return;n.vx*=0.82;n.vy*=0.82;n.x+=n.vx*alpha;n.y+=n.vy*alpha;});
  alpha=Math.max(alpha*0.992,0.02);
}

function draw(){
  ctx.setTransform(dpr,0,0,dpr,0,0);ctx.clearRect(0,0,W,H);
  ctx.translate(view.x,view.y);ctx.scale(view.k,view.k);
  const focus=hover||null,ms=matchSet();
  const lit=n=>!focus?(!ms||ms.has(n)):(n===focus||adj.get(focus).has(n));
  ctx.lineWidth=1/view.k;
  links.forEach(l=>{if(!visibleTypes.has(l.s.type)||!visibleTypes.has(l.t.type))return;
    const on=focus?(l.s===focus||l.t===focus):(!ms||(ms.has(l.s)&&ms.has(l.t)));
    ctx.strokeStyle=on?(focus?'rgba(21,128,61,.75)':'rgba(120,113,108,.35)'):'rgba(120,113,108,.07)';
    ctx.beginPath();ctx.moveTo(l.s.x,l.s.y);ctx.lineTo(l.t.x,l.t.y);ctx.stroke();});
  nodes.forEach(n=>{if(!visibleTypes.has(n.type))return;
    ctx.globalAlpha=lit(n)?1:0.15;ctx.fillStyle=COLORS[n.type];
    ctx.beginPath();ctx.arc(n.x,n.y,n.r,0,6.2832);ctx.fill();
    if(n===focus){ctx.lineWidth=2/view.k;ctx.strokeStyle='#1c1917';ctx.stroke();}});
  ctx.globalAlpha=1;ctx.font=`${11/Math.max(view.k,0.6)}px Inter,system-ui,sans-serif`;ctx.textAlign='center';ctx.fillStyle='#44403c';
  nodes.forEach(n=>{if(!visibleTypes.has(n.type)||!lit(n))return;
    const show=n===focus||(focus&&adj.get(focus).has(n))||(ms&&ms.has(n))||(!focus&&!ms&&(n.deg>=8||view.k>1.8));
    if(show)ctx.fillText(n.label.length>34?n.label.slice(0,33)+'…':n.label,n.x,n.y+n.r+12/Math.max(view.k,0.6));});
}

let raf=0;function loop(){if(!reduce&&alpha>0.021)tick();draw();raf=requestAnimationFrame(loop);}
if(reduce){for(let i=0;i<400;i++)tick();alpha=0.02;}

function toWorld(e){const r=cv.getBoundingClientRect();return{x:(e.clientX-r.left-view.x)/view.k,y:(e.clientY-r.top-view.y)/view.k};}
function pick(e){const p=toWorld(e);let best=null,bd=1e9;nodes.forEach(n=>{if(!visibleTypes.has(n.type))return;const d=Math.hypot(n.x-p.x,n.y-p.y);if(d<n.r+4/view.k&&d<bd){best=n;bd=d;}});return best;}
let moved=false;
cv.addEventListener('pointerdown',e=>{cv.setPointerCapture(e.pointerId);moved=false;const n=pick(e);if(n){drag=n;alpha=Math.max(alpha,0.4);}else panning={x:e.clientX-view.x,y:e.clientY-view.y};});
cv.addEventListener('pointermove',e=>{
  if(drag){moved=true;const p=toWorld(e);drag.x=p.x;drag.y=p.y;drag.vx=drag.vy=0;alpha=Math.max(alpha,0.3);}
  else if(panning){moved=true;view.x=e.clientX-panning.x;view.y=e.clientY-panning.y;}
  else{hover=pick(e);cv.style.cursor=hover?(hover.url?'pointer':'default'):'grab';
    if(hover){tip.hidden=false;tip.textContent=`${hover.label} · ${LABELS[hover.type]} · ${hover.deg} link${hover.deg===1?'':'s'}`;}else tip.hidden=true;}
  if(reduce)draw();});
cv.addEventListener('pointerup',e=>{if(drag&&!moved&&drag.url)location.href=drag.url;drag=null;panning=null;});
cv.addEventListener('pointerleave',()=>{hover=null;tip.hidden=true;});
cv.addEventListener('wheel',e=>{e.preventDefault();const r=cv.getBoundingClientRect(),mx=e.clientX-r.left,my=e.clientY-r.top;
  const k=Math.min(4,Math.max(0.2,view.k*Math.exp(-e.deltaY*0.0015)));view.x=mx-(mx-view.x)*(k/view.k);view.y=my-(my-view.y)*(k/view.k);view.k=k;if(reduce)draw();},{passive:false});

document.querySelectorAll('[data-gtype]').forEach(cb=>cb.addEventListener('change',()=>{
  cb.checked?visibleTypes.add(cb.dataset.gtype):visibleTypes.delete(cb.dataset.gtype);alpha=Math.max(alpha,0.5);if(reduce)draw();}));
document.getElementById('graph-search').addEventListener('input',e=>{query=e.target.value.trim().toLowerCase();if(reduce)draw();});
document.getElementById('graph-reset').addEventListener('click',()=>{view={x:W/2,y:H/2,k:1,set:true};alpha=1;if(reduce)draw();});
addEventListener('resize',resize);resize();loop();
})();
"""


def render_graph_page(pages: list[dict], linkmap: dict, books: set[str], tag_index: dict, base: str) -> str:
    """Body HTML for /graph/: filters, a canvas, and the graph data embedded as JSON."""
    g = build_graph(pages, linkmap, books, tag_index, base)
    counts: dict[str, int] = {}
    for n in g["nodes"]:
        counts[n["type"]] = counts.get(n["type"], 0) + 1
    legend = "".join(
        f'<label class="inline-flex items-center gap-2 text-sm cursor-pointer"><input type="checkbox"{" checked" if k in GRAPH_DEFAULT_ON else ""} data-gtype="{k}">'
        f'<span class="inline-block w-3 h-3 rounded-full" style="background:{GRAPH_COLORS[k]}"></span>{GRAPH_LABELS[k]} ({counts.get(k, 0)})</label>'
        for k in GRAPH_COLORS if counts.get(k))
    data = json.dumps(g, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    js = GRAPH_JS.replace("@@COLORS@@", json.dumps(GRAPH_COLORS)).replace("@@LABELS@@", json.dumps(GRAPH_LABELS))
    return (
        '<h1 class="font-serif text-3xl font-black mb-2">Graph</h1>'
        f'<p class="text-stone-600 mb-4">{len(g["nodes"])} nodes, {len(g["links"])} connections. Hover to see what a note touches, drag nodes to rearrange, scroll to zoom, click to open.</p>'
        '<div class="flex flex-wrap items-center gap-x-5 gap-y-2 mb-4">'
        f'<input id="graph-search" type="search" placeholder="Find a node…" value="{GRAPH_DEFAULT_QUERY}" aria-label="Find a node" class="border border-stone-300 rounded-lg px-4 py-2 w-full md:w-64">'
        f'{legend}<button id="graph-reset" type="button" class="tag">Reset view</button></div>'
        '<div class="relative card !p-0 overflow-hidden"><canvas id="graph" class="w-full block touch-none cursor-grab" style="height:70vh;min-height:420px" '
        'role="img" aria-label="Interactive graph of connections between notes, verses, books and topics"></canvas>'
        '<div id="graph-tip" hidden class="absolute left-3 bottom-3 bg-white/95 border border-stone-200 rounded-lg px-3 py-1.5 text-sm shadow pointer-events-none"></div></div>'
        f'<noscript><p class="mt-4 text-stone-600">The graph needs JavaScript. Browse <a class="text-green-700" href="{base}/tags/">Topics</a> instead.</p></noscript>'
        f'<script id="graph-data" type="application/json">{data}</script><script>{js}</script>'
    )


def main() -> int:
    base = ""
    out = REPO / "site" / "dist"
    for a in sys.argv[1:]:
        if a.startswith("--base="):
            base = a.split("=", 1)[1].rstrip("/")
        elif a.startswith("--out="):
            p = a.split("=", 1)[1]
            out = Path(p) if os.path.isabs(p) else REPO / p
        elif a in ("-h", "--help"):
            print(__doc__)
            return 0
    if out.exists():
        shutil.rmtree(out)
    (out / "daily").mkdir(parents=True)
    (out / "bible").mkdir(parents=True)
    (out / "books").mkdir(parents=True)
    (out / "tags").mkdir(parents=True)
    (out / "art").mkdir(parents=True)

    daily_files = sorted(DAILY_DIR.glob("*.md")) if DAILY_DIR.exists() else []
    bible_files = sorted(BIBLE_DIR.glob("*.md")) if BIBLE_DIR.exists() else []

    pages: list[dict] = []
    linkmap: dict[str, str] = {}
    books: set[str] = set()

    for f in bible_files:
        stem = f.stem
        slug = slugify(stem)
        book, ch, vr = parse_book_ref(stem)
        if book:
            books.add(book.lower())
        url = page_url("bible", slug, base)
        linkmap[stem.lower()] = url
        linkmap[slug] = url
        fm, body = split_frontmatter(f.read_text(encoding="utf-8", errors="replace"))
        pages.append({"kind": "bible", "file": f, "stem": stem, "slug": slug, "url": url,
                      "title": stem, "fm": fm, "body": body, "book": book, "chapter": ch, "verse": vr})

    for f in daily_files:
        stem = f.stem
        slug = slugify(stem)
        url = page_url("daily", slug, base)
        linkmap[stem.lower()] = url
        linkmap[slug] = url
        raw = f.read_text(encoding="utf-8", errors="replace")
        fm, body = split_frontmatter(raw)
        pixel_header, body = split_pixel_header(body)
        body = resolve_image_embeds(body, base)
        m = re.match(r"(\d{4}-\d{2}-\d{2})", stem)
        # A bare reference ("Genesis 2 v 3 to 7") becomes "Formed from the Dust: Genesis 2:3–7", so the
        # search result and heading say what the reading is about (theme: frontmatter, else the first
        # harvested verse page's thematic alias, else the first tag). The URL still comes from the file name.
        name = re.sub(r"^\d{4}-\d{2}-\d{2}\s*", "", stem).strip("() ")
        title = patreon_post.post_title(name, patreon_post.parse_frontmatter(raw)[1], fm.get("tags", []),
                                        body, REPO)
        pages.append({"kind": "daily", "file": f, "stem": stem, "slug": slug, "url": url,
                      "title": title,
                      "fm": fm, "body": body, "pixel_header": pixel_header, "date": m.group(1) if m else "",
                      "book": "", "chapter": "", "verse": ""})

    for p in pages:  # aliases resolve too
        for a in p["fm"].get("aliases", []):
            linkmap.setdefault(a.strip().lower(), p["url"])

    posts: list[dict] = []
    if BLOG_DIR.exists():
        for f in sorted(BLOG_DIR.glob("*.md")):
            if f.name.startswith("_"):
                continue
            post = parse_post(f)
            if post:
                post["url"] = page_url("blog", post["slug"], base)
                post["kind"] = "blog"
                linkmap[f.stem.lower()] = post["url"]
                linkmap[post["slug"]] = post["url"]
                posts.append(post)
    posts.sort(key=lambda p: p["date"], reverse=True)

    def render_page(title: str, desc: str, body_html: str, rel: str | None = None, article: dict | None = None,
                    extra: list[dict] | None = None, og_image: str | None = None) -> str:
        desc = clip_desc(desc)
        short = esc(desc)
        img = og_image or f"{SITE_URL}{base}/logos/social-og.png"
        og_file = out / img.removeprefix(f"{SITE_URL}{base}/").split("?")[0] if og_image else None
        og_wh = image_size(og_file) if og_file and og_file.is_file() else (1200, 630)
        head = [f'<meta property="og:site_name" content="{esc(SITE_NAME)}">',
                f'<meta property="og:type" content="{"article" if article else "website"}">',
                f'<meta property="og:title" content="{esc(title)}">',
                f'<meta property="og:description" content="{short}">',
                f'<meta property="og:image" content="{img}">',
                f'<meta property="og:image:width" content="{og_wh[0]}">',
                f'<meta property="og:image:height" content="{og_wh[1]}">',
                '<meta name="twitter:card" content="summary_large_image">',
                f'<meta name="twitter:title" content="{esc(title)}">',
                f'<meta name="twitter:description" content="{short}">',
                f'<meta name="twitter:image" content="{img}">']
        if rel is None:
            head.append('<meta name="robots" content="noindex">')
        else:
            url = f"{SITE_URL}{base}/{rel}/" if rel else f"{SITE_URL}{base}/"
            head += [f'<link rel="canonical" href="{url}">',
                     f'<meta property="og:url" content="{url}">',
                     '<meta name="robots" content="index, follow, max-image-preview:large">',
                     f'<link rel="alternate" type="application/rss+xml" title="{esc(SITE_NAME)}" href="{SITE_URL}{base}/feed.xml">']
            graph = [{"@type": "WebSite", "@id": f"{SITE_URL}/#website", "url": f"{SITE_URL}/", "name": SITE_NAME,
                      "description": SITE_DESC, "inLanguage": "en", "publisher": {"@id": f"{SITE_URL}/#organization"}},
                     {"@type": "Organization", "@id": f"{SITE_URL}/#organization", "name": SITE_NAME, "url": f"{SITE_URL}/",
                      "logo": f"{SITE_URL}{base}/logos/icon-256.png", "sameAs": SITE_SOCIAL,
                      "parentOrganization": {"@type": "Organization", "name": "Ashworx", "url": ASHWORX_URL}}]
            graph += extra or []
            if article:
                graph.append({"@type": "Article", "headline": title, "description": desc[:160], "url": url,
                              "mainEntityOfPage": url, "inLanguage": "en", "keywords": article.get("tags", []),
                              "author": {"@id": f"{SITE_URL}/#organization"}, "publisher": {"@id": f"{SITE_URL}/#organization"},
                              **({"datePublished": article["date"], "dateModified": article["date"]} if article.get("date") else {})})
            ld = json.dumps({"@context": "https://schema.org", "@graph": graph}, ensure_ascii=False).replace("<", "\\u003c")
            head.append(f'<script type="application/ld+json">{ld}</script>')
            head.append(f'<link rel="describedby" href="{SITE_URL}{base}/llms.txt">')
            if rel and (out / rel / "index.md").exists():
                head.append(f'<link rel="alternate" type="text/markdown" href="{url}index.md">')
        if PINTEREST_VERIFY:
            head.append(f'<meta name="p:domain_verify" content="{PINTEREST_VERIFY}"/>')
        if GOOGLE_SITE_VERIFICATION:
            head.append(f'<meta name="google-site-verification" content="{esc(GOOGLE_SITE_VERIFICATION)}">')
        if BING_SITE_VERIFICATION:
            head.append(f'<meta name="msvalidate.01" content="{esc(BING_SITE_VERIFICATION)}">')
        if GOATCOUNTER_CODE:
            head.append(f'<script data-goatcounter="https://{GOATCOUNTER_CODE}.goatcounter.com/count" '
                        'async src="https://gc.zgo.at/count.js"></script>')
        title_brand = SITE_NAME if len(f"{title} | {SITE_NAME}") <= 60 else "Man of God"
        return (BASE_TMPL.replace("@@TITLE@@", esc(title)).replace("@@TITLE_BRAND@@", title_brand)
                .replace("@@DESC@@", short).replace("@@HEAD@@", "\n".join(head))
                .replace("@@BASE@@", base).replace("@@THEME_CSS@@", THEME_CSS).replace("@@BODY@@", body_html))

    def tag_pills(tags: list[str]) -> str:
        return "".join(f'<a class="tag" href="{base}/tags/{quote(slugify(t))}/">#{esc(t)}</a>' for t in tags)

    def write(rel: str, title: str, desc: str, body_html: str, article: dict | None = None, extra: list[dict] | None = None,
              og_image: str | None = None) -> str:
        d = out / rel
        d.mkdir(parents=True, exist_ok=True)
        (d / "index.html").write_text(render_page(title, desc, body_html, rel, article, extra, og_image), encoding="utf-8")
        return f"{base}/{rel}/".replace("//", "/")

    def write_md(rel: str, title: str, desc: str, date_s: str, tags: list[str], body_md: str) -> None:
        # Clean markdown copy at the same address + index.md (llms.txt v2 convention)
        d = out / rel
        d.mkdir(parents=True, exist_ok=True)
        lines = [f"# {title}", "", f"URL: {SITE_URL}{base}/{rel}/"]
        if date_s:
            lines.append(f"Date: {date_s}")
        if tags:
            lines.append(f"Tags: {', '.join(tags)}")
        if desc:
            lines.append(f"Summary: {desc}")
        lines += ["", to_plain(body_md)]
        (d / "index.md").write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")

    daily = sorted([p for p in pages if p["kind"] == "daily"], key=lambda p: p.get("date", ""), reverse=True)
    bible = sorted([p for p in pages if p["kind"] == "bible"],
                   key=lambda p: (p["book"].lower(), int(p["chapter"]) if p["chapter"].isdigit() else 999, p["verse"]))

    by_book: dict[str, list[dict]] = {}
    for p in bible:
        by_book.setdefault(p["book"] or "Other", []).append(p)
    tag_index: dict[str, list[dict]] = {}
    for p in pages:
        for t in p["fm"].get("tags", []):
            tag_index.setdefault(t, []).append(p)
    for p in posts:
        for t in p.get("tags", []):
            tag_index.setdefault(t, []).append(p)

    def blurb_text(body: str, n: int) -> str:
        return esc(preview_text(body, n))

    def card_daily(p: dict) -> str:
        search = esc((p["title"] + " " + p.get("date", "") + " " + " ".join(p["fm"].get("tags", []))).lower())
        pills = tag_pills(p["fm"].get("tags", [])[:3])
        blurb = blurb_text(p["body"], 180)
        return (f'<article class="card" data-search="{search}"><p class="text-sm font-medium" style="color: var(--color-gold);">{esc(p.get("date",""))}</p>'
                f'<h3 class="font-display text-xl font-bold mt-1"><a class="hover:text-gold transition" href="{p["url"]}">{esc(p["title"])}</a></h3>'
                f'<p class="text-sm mt-2" style="color: #a8a29e;">{blurb}</p><div class="mt-3">{pills}</div></article>')

    def card_verse(p: dict) -> str:
        search = esc((p["title"] + " " + " ".join(p["fm"].get("tags", []))).lower())
        pills = tag_pills(p["fm"].get("tags", [])[:4])
        blurb = blurb_text(p["body"], 140)
        return (f'<article class="card" data-search="{search}"><h3 class="font-semibold"><a class="hover:text-gold transition" href="{p["url"]}">{esc(p["title"])}</a></h3>'
                f'<p class="text-sm mt-2" style="color: #a8a29e;">{blurb}</p><div class="mt-3">{pills}</div></article>')

    def card_post(p: dict) -> str:
        search = esc((p["title"] + " " + p["date"] + " " + " ".join(p["tags"]) + " " + p["desc"]).lower())
        blurb = esc(p["desc"]) if p["desc"] else blurb_text(p["body"], 180)
        return (f'<article class="card" data-search="{search}"><p class="text-sm font-medium" style="color: var(--color-gold);">{esc(p["date"])}</p>'
                f'<h3 class="font-display text-xl font-bold mt-1"><a class="hover:text-gold transition" href="{p["url"]}">{esc(p["title"])}</a></h3>'
                f'<p class="text-sm mt-2" style="color: #a8a29e;">{blurb}</p><div class="mt-3">{tag_pills(p["tags"][:6])}</div></article>')

    # ---- home
    latest_url = daily[0]["url"] if daily else f"{base}/daily/"
    latest_label = "Read the latest reading" if daily else "Browse readings"
    hero = (f'<section class="home-hero">'
            f'<p class="mb-4 text-sm uppercase tracking-widest" style="color: var(--color-gold);">Man of God · Faith · Strength · Brotherhood</p>'
            f'<h1 class="font-display">Grow stronger in faith, one day at a time.</h1>'
            f'<p class="mt-5 max-w-2xl text-lg" style="color: #d6d3d1;">Bible readings, personal reflections, and practical encouragement for Christian men.</p>'
            f'<div class="mt-6 flex flex-wrap items-center gap-4"><a class="btn" href="{latest_url}">{latest_label}</a>'
            f'<a class="btn" href="{esc(utm(PATREON_JOIN, "site", "home-hero"))}" target="_blank" rel="noopener" data-goatcounter-click="patreon-join-home">Get every reading free by email</a>'
            f'<a href="{base}/daily/">Browse all readings →</a></div>'
            f'<p class="mt-5 text-sm" style="color: #a8a29e;">New here? Begin with a reading, open the Bible passages, and take time to reflect and pray. Join free on Patreon and each new reading arrives in your inbox.</p>'
            f'</section>'
            f'<div class="flex items-center justify-between gap-4 mt-8 mb-4"><h2 class="font-display text-2xl font-bold">Latest readings</h2><a href="{base}/daily/">View all →</a></div>'
            f'<div class="grid gap-4 md:grid-cols-3">{"".join(card_daily(p) for p in daily[:3])}</div>'
            f'<section class="grid gap-4 md:grid-cols-3 mt-8" aria-label="Find your next step">'
            f'<div class="card"><h2 class="font-display text-xl font-bold"><a href="{base}/accept-jesus/">Explore faith in Jesus</a></h2><p class="mt-2 text-sm">A place to begin if you want to know more about following Jesus.</p></div>'
            f'<div class="card"><h2 class="font-display text-xl font-bold"><a href="{base}/bible/">Explore Scripture</a></h2><p class="mt-2 text-sm">Find Bible passages and follow the links into related readings.</p></div>'
            f'<div class="card"><h2 class="font-display text-xl font-bold"><a href="{base}/resources/">Find helpful resources</a></h2><p class="mt-2 text-sm">Browse books, podcasts and resources for growing in faith.</p></div></section>'
            f'<blockquote class="mt-8 p-5" style="border-left: 3px solid var(--color-gold);"><p class="font-display text-lg">“{esc(VERSE)}”</p></blockquote>')

    def reading_cta(p: dict) -> str:
        """Question box + one-click Patreon actions under every daily reading."""
        q = daily_question(p["body"])
        post = p["fm"].get("patreon", "")
        join = esc(utm(PATREON_JOIN, "site", "reading-join"))
        answer = (f'<a class="btn" href="{esc(utm(post, "site", "reading-answer"))}" target="_blank" rel="noopener" '
                  f'data-goatcounter-click="patreon-answer">Answer on Patreon</a>' if post.startswith("https://www.patreon.com/") else "")
        return ('<section class="card mt-6" style="border-left: 4px solid var(--color-gold);">'
                + (f'<p class="text-sm uppercase tracking-widest mb-2" style="color: var(--color-gold);">Today\'s question</p>'
                   f'<h2 class="font-display text-xl mb-3">{esc(q)}</h2>' if q else
                   '<h2 class="font-display text-xl mb-3">What stood out to you in this reading?</h2>')
                + '<p class="mb-4">Share your answer with other men reading along. Members get every new reading by email, free.</p>'
                + f'<div class="flex flex-wrap items-center gap-3">{answer}'
                + f'<a class="btn" href="{join}" target="_blank" rel="noopener" data-goatcounter-click="patreon-join-reading">Join free on Patreon</a></div>'
                + '<p class="mt-3 text-sm" style="color:#a8a29e;">Free membership: no payment needed. Choose the free option when you join.</p>'
                + f'<p class="mt-2 text-sm" style="color:#a8a29e;">Follow Man of God on '
                  f'<a class="text-gold hover:underline" href="{esc(utm(FACEBOOK_URL, "site", "reading-follow"))}" target="_blank" rel="noopener" data-goatcounter-click="facebook-reading">Facebook</a> and '
                  f'<a class="text-gold hover:underline" href="{esc(utm(PINTEREST_URL, "site", "reading-follow"))}" target="_blank" rel="noopener" data-goatcounter-click="pinterest-reading">Pinterest</a>.</p></section>')

    # ---- daily index + pages
    write("daily", "Daily notes", "Chronological daily Bible reading notes.",
          f'<h1 class="font-display text-3xl font-black mb-2">Daily readings</h1><p class="mb-6" style="color: #a8a29e;">Choose a reading for Scripture, personal reflection and prayer. Newest first.</p>'
          f'<label for="filter" class="block mb-2">Find a reading</label><input id="filter" type="search" placeholder="Search by title, date or topic…" class="input mb-6">'
          f'<p id="filter-empty" role="status" hidden>No readings match. Try another word or clear your search.</p>'
          f'<div class="grid gap-4 md:grid-cols-2">{"".join(card_daily(p) for p in daily)}</div>')
    for i, p in enumerate(daily):
        prev_url = f"{base}/daily/{daily[i-1]['slug']}/" if i > 0 else f"{base}/daily/"
        next_url = f"{base}/daily/{daily[i+1]['slug']}/" if i + 1 < len(daily) else f"{base}/daily/"
        html_body = render_blocks(p["body"], linkmap, base, {b for b in books}, daily_headings=True)
        harvested = sorted({m.group(1).strip() for m in WIKILINK_RE.finditer(p["body"]) if " v " in m.group(1)})
        links = []
        for ref in harvested:
            u = linkmap.get(ref.lower()) or linkmap.get(slugify(ref))
            if u:
                links.append(f'<a class="tag" href="{u}">{esc(ref)}</a>')
        # Header picture (scripts/pixel_header.py), centred above the date and title.
        header_html = ""
        ph = p.get("pixel_header")
        if ph:
            ph_rel = f"daily/{p['slug']}/pixel-header{ph['path'].suffix.lower()}"
            (out / ph_rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(ph["path"], out / ph_rel)
            alt = ph["alt"] or f"Illustration for {p['title']}"
            wh = (f' width="{ph["size"][0]}" height="{ph["size"][1]}"' if ph["size"] else "")
            # Small pictures are pixel art (PixelLab, 400x224): scale them up with hard pixels.
            # Painted headers (Gemini, 1280x720) are scaled smoothly.
            pixel_art = bool(ph["size"]) and ph["size"][0] <= 800
            rendering = " image-rendering: pixelated;" if pixel_art else ""
            header_html = (f'<figure class="pixel-header" style="margin: 0 auto 1.5rem; text-align: center;">'
                           f'<img src="{base}/{ph_rel}" alt="{esc(alt)}"{wh} loading="eager" '
                           f'style="display: block; margin: 0 auto; width: 100%; max-width: 800px; height: auto;{rendering} '
                           f'border-radius: 6px;"></figure>')
        body_html = (header_html
                     + f'<p class="text-sm font-medium" style="color: var(--color-gold);">{esc(p.get("date",""))}</p>'
                     f'<h1 class="font-display text-3xl md:text-4xl font-black mb-3">{esc(p["title"])}</h1>'
                     f'<div class="mb-6">{tag_pills(p["fm"].get("tags", []))}</div>'
                     f'<div class="prose-custom daily-note">{html_body}</div>'
                     + (f'<h2 class="font-display text-2xl font-bold mt-10 mb-3">Harvested verse pages</h2><div>{"".join(links)}</div>' if links and "Harvested verse pages" not in html_body else "")
                     + f'<p class="mt-10 text-sm"><a class="text-gold hover:underline" href="{base}/daily/">← All daily notes</a></p>'
                      + f'<div class="mt-10 flex flex-wrap items-center justify-between gap-3">'
                      + (f'<a href="{prev_url}">← Newer reading</a>' if i > 0 else '')
                      + (f'<a href="{next_url}">Older reading →</a>' if i + 1 < len(daily) else '')
                      + '</div>' + reading_cta(p))
        tags = p["fm"].get("tags", [])
        topics = [t.replace("-", " ") for t in tags[:4]]
        # Don't repeat a word already in the title as a topic ("Exclusivity: Exclusivity",
        # "Shame: Genesis 3:7-11: Shame").
        title_words = set(re.findall(r"[a-z]+", p["title"].lower()))
        topics = [t for t in topics if t.lower() != p["title"].lower()
                  and not set(re.findall(r"[a-z]+", t.lower())) <= title_words]
        topics = [t[:1].upper() + t[1:] for t in topics]
        # Keep proper nouns capitalised inside a topic ("Heirs in Christ", not "Heirs in christ").
        topics = [" ".join(TAG_KEEP_CASE.get(w.lower(), w) if i else w for i, w in enumerate(t.split()))
                  for t in topics]
        # Title: the note's own title plus its first topic when it fits the ~60 character search-result limit.
        # The H1 and the source file are unchanged; the template uses a shorter site suffix for long titles.
        title_tag = p["title"]
        if topics and ":" not in p["title"] and len(p["title"]) + len(topics[0]) + 2 <= 33:
            title_tag = f"{p['title']}: {topics[0]}"
        listed = topics[:3]
        listed = ", ".join(listed[:-1]) + " and " + listed[-1] if len(listed) > 1 else "".join(listed)
        desc = (f"Daily Bible reading for {p.get('date', '')}: {p['title']}. Reflections on {listed}, with links to the verse pages." if topics
                else f"Daily Bible reading for {p.get('date', '')}: {p['title']}. Scripture reflections, encouragement, and links to cited verse pages.")
        if len(desc) > 160 and desc.endswith(", with links to the verse pages."):
            desc = desc.removesuffix(", with links to the verse pages.") + "."
        # Generate a unique 1200x630 share image for this reading (title + verse ref over branded bg)
        og_image_url = f"{SITE_URL}{base}/logos/social-og.png"  # fallback
        m_ref = re.search(r">\s*\[!bible\][+-]?\s*\[([^\]]+?)\s+-\s+[^\]]+\]", p["body"])
        verse_ref = m_ref.group(1).strip() if m_ref else ""
        og_rel = f"og/daily/{p['slug']}.png"
        og_path = out / og_rel
        if make_og_image(og_path, p["title"], verse_ref):
            og_image_url = f"{SITE_URL}{base}/{og_rel}"
        # Prefer the reading's own scripture picture (the one posted to Patreon) for shares and the feed.
        pic = scripture_image_for(p["body"])
        p["share_image"] = None
        if pic:
            pic_rel = f"resources/scripture-images/{slugify(pic.stem)}{pic.suffix.lower()}"
            (out / pic_rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(pic, out / pic_rel)
            p["share_image"] = pic_rel
            og_image_url = f"{SITE_URL}{base}/{pic_rel}"
        # Tall Pinterest pin (pinterest.xml): picture, title, then the daily question or highlighted verse.
        pin_text = daily_question(p["body"])
        if not pin_text:
            quotes = [quote_blocks.quote_parts(seg) for kind, seg in quote_blocks.segments(p["body"].splitlines()) if kind == "quote"]
            if quotes:
                pin_text = f"“{quotes[0][0].strip('“”')}” — {quotes[0][1]}" if quotes[0][1] else quotes[0][0]
        pin_rel = f"og/pin/{p['slug']}.jpg"
        when = datetime.strptime(p["date"], "%Y-%m-%d").strftime("%-d %b %Y") if re.fullmatch(r"\d{4}-\d{2}-\d{2}", p.get("date", "")) else ""
        p["pin_image"] = pin_rel if make_pin_image(out / pin_rel, p["title"], when, pin_text, pic) else None
        write_md(f"daily/{p['slug']}", p["title"], desc, p.get("date", ""), tags, p["body"])
        write(f"daily/{p['slug']}", title_tag, desc, body_html, article={"date": p.get("date", ""), "tags": tags},
              og_image=og_image_url)

    # ---- bible index + pages
    books_sorted = sorted(by_book)
    opts = "".join(f'<button data-book="{esc(slugify(b))}" class="tag">{esc(b)} ({len(by_book[b])})</button>' for b in books_sorted)
    write("bible", "Verse pages", "Every harvested verse page, grouped by book.",
          f'<h1 class="font-display text-3xl font-black mb-2">Verse pages</h1><p class="mb-4" style="color: #a8a29e;">{len(bible)} pages across {len(books_sorted)} books.</p>'
          f'<div class="card mb-4" style="border-left: 4px solid var(--color-gold);"><h2 class="font-display text-xl font-bold mb-1">Read the whole Bible free with Logos</h2>'
          f'<p class="text-sm mb-3" style="color: #a8a29e;">Logos Bible Software is free to sign up for. There are optional subscriptions if you want to go deeper, but you can read the whole Bible for free, anywhere, using the software or the online app.</p>'
          f'<a class="btn" href="https://www.logos.com/free-edition" target="_blank" rel="noopener noreferrer">Sign up for free</a></div>'
          f'<div class="card mb-6"><p class="text-sm mb-3" style="color: #a8a29e;">Prefer to read online? The ESV is free to read here:</p>'
          f'<a class="btn-sm" href="https://www.esv.org/" target="_blank" rel="noopener noreferrer">ESV.org</a> '
          f'<a class="btn-sm" href="https://www.biblegateway.com/versions/English-Standard-Version-ESV-Bible/" target="_blank" rel="noopener noreferrer">BibleGateway (ESV)</a></div>'
          f'<input id="filter" placeholder="Filter passages…" class="input mb-4">'
          f'<div class="flex flex-wrap gap-2 mb-6"><button data-book="all" class="tag">All</button>{opts}</div>'
          f'<div class="grid gap-4 md:grid-cols-2 lg:grid-cols-3">' + "".join(
              f'<div data-search="{esc((p["title"] + " " + " ".join(p["fm"].get("tags", []))).lower())}" data-book="{esc(slugify(p["book"]))}">{card_verse(p)}</div>'
              for p in bible) + '</div>'
          + '<script>document.querySelectorAll("[data-book]").forEach(b=>b.addEventListener("click",()=>{const f=b.dataset.book;document.querySelectorAll("#main [data-book].card, #main div[data-book]").forEach(()=>{});document.querySelectorAll(".grid [data-book]").forEach(c=>{c.style.display=(f==="all"||c.dataset.book===f)?"":"none";});}));</script>')
    for p in bible:
        html_body = render_blocks(p["body"], linkmap, base, books)
        related = [q for q in by_book.get(p["book"], []) if q["slug"] != p["slug"] and q["chapter"] == p["chapter"]][:8]
        aliases = "".join(f"<li>{esc(a)}</li>" for a in p["fm"].get("aliases", []))
        body_html = (f'<p class="text-sm"><a class="text-gold hover:underline" href="{base}/bible/">Verse pages</a> / <a class="text-gold hover:underline" href="{base}/books/{slugify(p["book"])}/">{esc(p["book"])}</a></p>'
                     f'<h1 class="font-display text-3xl md:text-4xl font-black mt-1 mb-3">{esc(p["title"])}</h1>'
                     f'<div class="mb-6">{tag_pills(p["fm"].get("tags", []))}</div>'
                     f'<div class="prose-custom">{html_body}</div>'
                     + (f'<div class="mt-6 p-4 card" style="border-left: 4px solid var(--color-gold);"><h3 class="font-semibold text-gold">Also known as</h3><ul class="list-disc ml-5" style="color: #a8a29e;">{aliases}</ul></div>' if aliases else "")
                     + ("".join(f'<h2 class="font-display text-2xl font-bold mt-10 mb-3">More in {esc(p["book"])} {esc(p["chapter"])}</h2><div class="grid gap-3 md:grid-cols-2 lg:grid-cols-3">' + "".join(card_verse(q) for q in related) + "</div>" if related else "")))
        tags = p["fm"].get("tags", [])
        # Skip the book-name tag (e.g. "1kings") so the description names real themes, not the book.
        book_tag = (p.get("book") or "").lower().replace(" ", "").replace("-", "")
        themed = [t for t in tags if t.lower().replace("-", "") != book_tag]
        desc_source = themed[:3]
        desc_tags = [tag_label(t) for t in desc_source]
        if desc_tags:
            desc = (f"{p['title']}: a Bible verse page with reflections on {', '.join(desc_tags)}. "
                    f"Read the passage and the daily notes that cite it.")
            if len(desc) > 160:
                desc = (f"{p['title']}: reflections on {', '.join(desc_tags)}. "
                        f"Read the passage and the daily notes that cite it.")
        else:
            # No theme tags yet: never surface the raw book tag ("reflections on 1kings")
            # as a topic. Describe the page honestly instead.
            desc = (f"{p['title']}: read the passage, with short reflections and links to every "
                    f"daily Bible reading note on Man of God that cites it.")
        # Keep <title> (page title + " | Man of God Daily Readings") near the ~60 character search-result limit:
        # drop the " Bible Study" suffix for long passage names.
        bible_title = f"{p['title']} Bible Study"
        if len(bible_title) + len(" | Man of God Daily Readings") > 60:
            bible_title = p['title']
        write(f"bible/{p['slug']}", bible_title, desc, body_html, article={"tags": tags})

    # ---- books
    write("books", "Books", "Verse pages grouped by Bible book.",
          '<h1 class="font-display text-3xl font-black mb-2">Books</h1><p class="mb-6" style="color: #a8a29e;">Verse pages grouped by Bible book.</p><div class="grid gap-4 md:grid-cols-2 lg:grid-cols-3">'
          + "".join(f'<a class="card" href="{base}/books/{slugify(b)}/"><h3 class="font-bold">{esc(b.title()) if b.islower() else esc(b)}</h3><p class="text-sm" style="color: #a8a29e;">{len(by_book[b])} passages</p></a>' for b in books_sorted) + "</div>")
    for b in books_sorted:
        groups: dict[str, list[dict]] = {}
        for p in by_book[b]:
            groups.setdefault(p["chapter"] or "—", []).append(p)
        secs = ""
        for ch in sorted(groups, key=lambda c: int(c) if c.isdigit() else 999):
            items = "".join(f'<a class="card block" href="{q["url"]}"><strong>{esc(q["title"])}</strong><br><span class="text-sm" style="color: #a8a29e;">{" ".join(q["fm"].get("tags", [])[:4])}</span></a>' for q in groups[ch])
            secs += f'<section class="card mb-6"><h2 class="font-bold text-lg mb-3">{esc(b)} {esc(ch)}</h2><div class="grid gap-3 md:grid-cols-2">{items}</div></section>'
        write(f"books/{slugify(b)}", f"Bible verses in {b.title() if b.islower() else b}",
              f"Verse pages in {b} from Man of God's daily Bible reading notes, grouped by chapter, each with reflections and topic tags.", f'<p class="text-sm"><a class="text-gold hover:underline" href="{base}/books/">Books</a> / {esc(b)}</p><h1 class="font-display text-3xl font-black mt-1 mb-4">{esc(b)}</h1>{secs}')

    # ---- tags
    write("tags", "Topics", "Browse by theme.",
          '<h1 class="font-display text-3xl font-black mb-2">Topics</h1><p class="mb-6" style="color: #a8a29e;">Themes from passages and reflections.</p><div class="flex flex-wrap gap-2">'
          + "".join(f'<a class="tag" href="{base}/tags/{slugify(t)}/">#{esc(t)} ({len(tag_index[t])})</a>' for t in sorted(tag_index)) + "</div>")
    for t, plist in tag_index.items():
        cards = "".join(card_daily(p) if p.get("kind") == "daily" else card_post(p) if p.get("kind") == "blog" else card_verse(p) for p in plist)
        write(f"tags/{slugify(t)}", f"Bible readings on {t}",
              f"Daily Bible notes and verse pages tagged {t} on Man of God. Browse the reflections and passages on this theme, with links to each one.",
              f'<p class="text-sm"><a class="text-gold hover:underline" href="{base}/tags/">Topics</a> / #{esc(t)}</p><h1 class="font-display text-3xl font-black mt-1 mb-4">#{esc(t)}</h1><div class="grid gap-4 md:grid-cols-2">{cards}</div>')

    # ---- shop (placeholder until the store opens)
    write("shop", "Shop", "The Man of God shop is coming soon.",
          '<div class="text-center py-16"><h1 class="font-display text-5xl font-black" style="color: var(--color-gold);">Coming Soon</h1>'
          '<p class="mt-4" style="color: #a8a29e;">The Man of God shop is on its way. Check back soon.</p>'
          f'<p class="mt-6"><a class="text-gold font-semibold hover:underline" href="{base}/">← Home</a></p></div>')

    # ---- graph (Obsidian-style relationship view)
    write("graph", "Graph", "Interactive map of how daily notes, verses, books and topics connect.",
          render_graph_page(pages, linkmap, books, tag_index, base))

    # ---- art gallery
    art_projects = []
    if ART_DIR.exists():
        for folder in sorted(ART_DIR.iterdir()):
            if folder.is_dir() and folder.name != "__pycache__":
                slug = slugify(folder.name)
                readme = folder / "README.md"
                export_dir = folder / "exports"
                
                # Load metadata from README
                notes = ""
                if readme.exists():
                    content = readme.read_text(encoding="utf-8", errors="replace")
                    lines = content.split("\n")
                    if lines and lines[0].startswith("#"):
                        notes = "\n".join(lines[1:]).strip()
                    else:
                        notes = content.strip()
                
                # Find exported images
                images = []
                if export_dir.exists():
                    for img in sorted(export_dir.glob("*.png")) + sorted(export_dir.glob("*.jpg")) + sorted(export_dir.glob("*.jpeg")):
                        if not img.stem.endswith("_watermarked"):
                            images.append(img.name)
                
                if images:
                    # Content-hash query string so a changed export busts the browser/CDN cache
                    urls = {
                        img: f"{base}/art/{slug}/{img}?v={hashlib.md5((export_dir / img).read_bytes()).hexdigest()[:8]}"
                        for img in images
                    }
                    project = {"slug": slug, "title": folder.name, "images": images, "urls": urls, "notes": notes}
                    art_projects.append(project)
                    
                    # Copy images to dist
                    proj_out = out / "art" / slug
                    proj_out.mkdir(parents=True, exist_ok=True)
                    for img in images:
                        src = export_dir / img
                        dst = proj_out / img
                        shutil.copy2(src, dst)
                    
                    # Generate project page
                    gallery_html = '<div class="grid gap-8 md:grid-cols-2 lg:grid-cols-3">'
                    for idx, img in enumerate(images):
                        gallery_html += f'<a href="#" data-lightbox="{urls[img]}" class="card !p-0 overflow-hidden group"><img src="{urls[img]}" alt="Image {idx+1}" class="w-full h-48 object-cover group-hover:opacity-90 transition" style="user-select: none;" data-no-save /></a>'
                    gallery_html += '</div>'
                    
                    # Convert markdown notes to HTML
                    notes_html = ""
                    if notes:
                        notes_rendered = render_blocks(notes, linkmap, base, books)
                        notes_html = f'<div class="prose-custom mb-8">{notes_rendered}</div>'
                    
                    write(f"art/{slug}", folder.name, f"Art project: {folder.name}",
                          f'<p class="text-sm"><a class="text-gold hover:underline" href="{base}/art/">Art</a> / {esc(folder.name)}</p><h1 class="font-display text-3xl font-black mt-1 mb-6">{esc(folder.name)}</h1>{notes_html}{gallery_html}')
    
    # Art gallery index
    if art_projects:
        cards_html = '<div class="grid gap-6 md:grid-cols-2 lg:grid-cols-3">'
        for proj in art_projects:
            first_img = proj["images"][0]
            cards_html += f'<a href="{base}/art/{proj["slug"]}/" class="card !p-0 overflow-hidden group"><div class="relative w-full h-48 bg-panel rounded mb-3 overflow-hidden"><img src="{proj["urls"][first_img]}" alt="{proj["title"]}" class="w-full h-full object-cover group-hover:scale-105 transition" style="user-select: none;" data-no-save /></div><div class="p-4"><h3 class="font-bold text-lg">{esc(proj["title"])}</h3><p class="text-sm" style="color: #a8a29e;">{len(proj["images"])} image{"s" if len(proj["images"]) != 1 else ""}</p></div></a>'
        cards_html += '</div>'
        gallery_index = f'<h1 class="font-display text-3xl font-black mb-2">Art & Investigations</h1><p class="mb-6" style="color: #a8a29e;">Creative explorations, design studies, and artistic investigations. Images are watermarked to prevent AI training use.</p>{cards_html}'
    else:
        gallery_index = '<h1 class="font-display text-3xl font-black mb-2">Art & Investigations</h1><p style="color: #a8a29e;">No art projects yet. Add folders to the Art/ directory to get started.</p>'
    
    write("art", "Art & Investigations", "Art projects, explorations, and investigations",
          gallery_index)

    # ---- resources (books, podcasts, YouTube channels)
    def qa(t: str) -> str:
        return html.escape(t, quote=True)

    resources = []
    if RESOURCE_DIR.exists():
        for f in sorted(RESOURCE_DIR.glob("*.md")):
            if f.name.startswith("_") or f.name.lower() == "readme.md":
                continue
            r = parse_resource(f)
            if r:
                resources.append(r)
    resources.sort(key=lambda r: (list(RESOURCE_TYPES).index(r["type"]), r["title"].lower()))

    img_out = out / "resources" / "images"
    for r in resources:
        r["img_url"] = ""
        if r["image"]:
            img_out.mkdir(parents=True, exist_ok=True)
            shutil.copy2(r["image"], img_out / r["image"].name)
            # content hash busts the browser/CDN cache when the image is replaced
            r["img_url"] = f"{base}/resources/images/{quote(r['image'].name)}?v={hashlib.md5(r['image'].read_bytes()).hexdigest()[:8]}"

    def res_image(r: dict, cls: str) -> str:
        if r["img_url"]:
            return f'<img src="{r["img_url"]}" alt="{qa(r["title"])}" class="{cls}" style="margin: 0; box-shadow: none;" loading="lazy">'
        return f'<div class="{cls} h-48 flex items-center justify-center text-sm" style="color: #78716c;">{esc(RESOURCE_TYPES[r["type"]])}</div>'

    def res_links(r: dict) -> str:
        return "".join(f'<a class="btn-sm" href="{qa(u)}" target="_blank" rel="noopener noreferrer">{esc(label)}</a> ' for label, u in r["links"])

    def res_card(r: dict) -> str:
        search = qa((r["title"] + " " + r["by"] + " " + RESOURCE_TYPES[r["type"]] + " " + " ".join(r["tags"]) + " " + r["body"][:400]).lower())
        by = f'<p class="text-sm" style="color: #a8a29e;">{esc(r["by"])}</p>' if r["by"] else ""
        return (f'<article class="card flex flex-col" data-rtype="{r["type"]}" data-search="{search}">'
                f'<a href="{base}/resources/{r["slug"]}/">{res_image(r, "w-full h-48 object-contain rounded mb-3 bg-ink")}</a>'
                f'<p class="text-xs uppercase tracking-wide" style="color: var(--color-gold);">{esc(RESOURCE_TYPES[r["type"]])}</p>'
                f'<h3 class="font-display text-xl font-bold"><a class="hover:text-gold transition" href="{base}/resources/{r["slug"]}/">{esc(r["title"])}</a></h3>{by}'
                f'<p class="text-sm mt-2 flex-1" style="color: #a8a29e;">{blurb_text(r["body"], 160)}</p>'
                f'<div class="mt-3 flex flex-wrap gap-2">{res_links(r)}</div></article>')

    if resources:
        used = [t for t in RESOURCE_TYPES if any(r["type"] == t for r in resources)]
        buttons = '<button data-rfilter="all" class="tag">All</button>' + "".join(
            f'<button data-rfilter="{t}" class="tag">{esc(RESOURCE_TYPES[t])} ({sum(r["type"] == t for r in resources)})</button>' for t in used)
        res_body = ('<input id="res-filter" placeholder="Search resources…" class="input mb-4">'
                    f'<div class="flex flex-wrap gap-2 mb-6">{buttons}</div>'
                    '<div class="grid gap-6 md:grid-cols-2 lg:grid-cols-3">' + "".join(res_card(r) for r in resources) + '</div>'
                    '<script>(function(){var q=document.getElementById("res-filter"),t="all";'
                    'function a(){var s=q.value.toLowerCase();document.querySelectorAll("[data-rtype]").forEach(function(c){'
                    'c.style.display=((t==="all"||c.dataset.rtype===t)&&c.dataset.search.indexOf(s)>-1)?"":"none"})}'
                    'q.addEventListener("input",a);document.querySelectorAll("[data-rfilter]").forEach(function(b){'
                    'b.addEventListener("click",function(){t=b.dataset.rfilter;a()})})})();</script>')
    else:
        res_body = '<p style="color: #a8a29e;">No recommendations yet. Add a markdown file to the Resources/ folder to get started.</p>'
    # Scripture images: Resources/Scripture-Images/*.png|jpg, shown as a lightbox gallery
    scripture_imgs = []
    if SCRIPTURE_IMG_DIR.exists():
        added = image_added_dates()
        imgs = [p for p in SCRIPTURE_IMG_DIR.iterdir() if not p.name.startswith(".") and p.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp")]
        # Newest first: by the date each image was first committed (not yet committed = newest), then A-Z.
        for img in sorted(imgs, key=lambda p: (-added.get(_img_key(p.name), 2**62), p.name.lower())):
            fname = slugify(img.stem) + img.suffix.lower()
            si_out = out / "resources" / "scripture-images"
            si_out.mkdir(parents=True, exist_ok=True)
            shutil.copy2(img, si_out / fname)
            url = f"{base}/resources/scripture-images/{fname}?v={hashlib.md5(img.read_bytes()).hexdigest()[:8]}"
            scripture_imgs.append((re.sub(r"[\uf000-\uf0ff]", ":", img.stem), url))
    scripture_link = ""
    if scripture_imgs:
        grid = "".join(
            f'<figure><a href="#" data-lightbox="{url}" class="card !p-0 overflow-hidden block"><img src="{url}" alt="{qa(title)}" class="w-full h-48 object-cover hover:opacity-90 transition" loading="lazy"></a>'
            f'<figcaption class="text-sm mt-2" style="color: #a8a29e;">{esc(title)}</figcaption></figure>'
            for title, url in scripture_imgs)
        write("resources/scripture-images", "Scripture Images", "Scripture images to view and share.",
              f'<p class="text-sm"><a class="text-gold hover:underline" href="{base}/resources/">Resources</a> / Scripture Images</p>'
              f'<h1 class="font-display text-3xl font-black mt-1 mb-6">Scripture Images</h1>'
              f'<div class="grid gap-6 md:grid-cols-2 lg:grid-cols-3">{grid}</div>')
        scripture_link = (f'<p class="mb-6"><a class="btn-sm" href="{base}/resources/scripture-images/">'
                          f'Scripture Images ({len(scripture_imgs)})</a></p>')
    write("resources", "Resources", "Books, podcasts, YouTube channels and scripture images worth your time.",
          '<h1 class="font-display text-3xl font-black mb-2">Resources</h1>'
          '<p class="mb-6" style="color: #a8a29e;">Books, podcasts and YouTube channels worth your time. Links go to external sites.</p>'
          + scripture_link + res_body)

    for r in resources:
        by = f'<p style="color: #a8a29e;">{esc(r["by"])}</p>' if r["by"] else ""
        write_md(f"resources/{r['slug']}", r["title"], f"{r['title']} — {r['by']}" if r["by"] else r["title"], "", r["tags"], r["body"])
        write(f"resources/{r['slug']}", r["title"], f"{r['title']} — {r['by']}" if r["by"] else r["title"],
              f'<p class="text-sm"><a class="text-gold hover:underline" href="{base}/resources/">Resources</a> / {esc(RESOURCE_TYPES[r["type"]])}</p>'
              f'<div class="grid gap-8 md:grid-cols-3 mt-3"><div>{res_image(r, "w-full rounded bg-panel")}</div>'
              f'<div class="md:col-span-2"><h1 class="font-display text-3xl md:text-4xl font-black mb-1">{esc(r["title"])}</h1>{by}'
              f'<div class="my-4 flex flex-wrap gap-2">{res_links(r)}</div>'
              f'<div class="prose-custom">{render_blocks(r["body"], linkmap, base, books)}</div>'
              f'<div class="mt-4">{"".join(f"<span class=tag>#{esc(t)}</span>" for t in r["tags"])}</div></div></div>',
              article={"tags": r["tags"]},
              og_image=f"{SITE_URL}{base}/resources/images/{quote(r['image'].name)}" if r["image"] else None)

    # ---- blog: Blog/*.md -> /blog/ (newest first) and /blog/<slug>/
    def card_post(p: dict) -> str:
        search = esc((p["title"] + " " + p["date"] + " " + " ".join(p["tags"]) + " " + p["desc"]).lower())
        blurb = esc(p["desc"]) if p["desc"] else blurb_text(p["body"], 180)
        return (f'<article class="card" data-search="{search}"><p class="text-sm font-medium" style="color: var(--color-gold);">{esc(p["date"])}</p>'
                f'<h3 class="font-display text-xl font-bold mt-1"><a class="hover:text-gold transition" href="{p["url"]}">{esc(p["title"])}</a></h3>'
                f'<p class="text-sm mt-2" style="color: #a8a29e;">{blurb}</p><div class="mt-3">{tag_pills(p["tags"][:6])}</div></article>')

    blog_cards = ("".join(card_post(p) for p in posts) if posts
                  else '<p style="color: #a8a29e;">No articles yet. Add a markdown file to the Blog/ folder to get started.</p>')
    write("blog", "Blog", "Articles and reflections on faith, strength and brotherhood.",
          '<h1 class="font-display text-3xl font-black mb-2">Blog</h1><p class="mb-6" style="color: #a8a29e;">Articles and reflections, newest first.</p>'
          f'<input id="filter" placeholder="Filter articles…" class="input mb-6">'
          f'<div class="grid gap-4 md:grid-cols-2">{blog_cards}</div>'
          '<script>(function(){var q=document.getElementById("filter");'
          'q.addEventListener("input",function(){var s=q.value.toLowerCase();document.querySelectorAll("#main article[data-search]").forEach(function(c){'
          'c.style.display=c.dataset.search.indexOf(s)>-1?"":"none"})})})();</script>')
    for i, p in enumerate(posts):
        prev_url = f"{base}/blog/{posts[i-1]['slug']}/" if i > 0 else f"{base}/blog/"
        next_url = f"{base}/blog/{posts[i+1]['slug']}/" if i + 1 < len(posts) else f"{base}/blog/"
        body_html = (f'<p class="text-sm"><a class="text-gold hover:underline" href="{base}/blog/">Blog</a> / {esc(p["date"])}</p>'
                     f'<h1 class="font-display text-3xl md:text-4xl font-black mt-1 mb-3">{esc(p["title"])}</h1>'
                     f'<div class="mb-6">{tag_pills(p["tags"])}</div>'
                     f'<div class="prose-custom">{render_blocks(p["body"], linkmap, base, books)}</div>'
                     f'<p class="mt-10 text-sm"><a class="text-gold hover:underline" href="{base}/blog/">← All articles</a></p>'
                      + f'<div class="mt-10 flex flex-wrap items-center justify-between gap-3"><a class="text-gold hover:underline" href="{prev_url}">← Previous post</a><a class="text-gold hover:underline" href="{next_url}">Next post →</a></div>'
                      + '<div class="mt-6 p-4 rounded border border-gold/30"><p class="font-display text-gold mb-1">Enjoying this?</p><p class="text-sm" style="color:#a8a29e;">Support the work on <a class="text-gold hover:underline" href="https://www.patreon.com/c/ManOfGodSA?utm_source=manofgod.online&amp;utm_medium=site&amp;utm_campaign=blog-cta" target="_blank" rel="noopener">Patreon</a>, or follow along on <a class="text-gold hover:underline" href="https://www.facebook.com/profile.php?id=61596013522180&amp;utm_source=manofgod.online&amp;utm_medium=site&amp;utm_campaign=blog-cta" target="_blank" rel="noopener">Facebook</a>.</p></div>')
        write_md(f"blog/{p['slug']}", p["title"], p["desc"], p["date"], p["tags"], p["body"])
        write(f"blog/{p['slug']}", p["title"], p["desc"] or p["title"], body_html, article={"date": p["date"], "tags": p["tags"]})

    # ---- landing page sections that need blog posts and ranked resources
    recent_posts = posts[:4]
    blog_home = ('<div class="flex items-center justify-between mt-10 mb-4"><h2 class="font-display text-2xl font-bold">Recent blog posts</h2>'
                 f'<a class="text-gold font-medium hover:underline" href="{base}/blog/">View all →</a></div>'
                 + (f'<div class="grid gap-4 md:grid-cols-2 lg:grid-cols-4">{"".join(card_post(p) for p in recent_posts)}</div>' if posts
                    else '<p style="color: #a8a29e;">No articles yet. New posts will appear here.</p>'))
    top_resources = sorted((r for r in resources if r["rank"] is not None), key=lambda r: (r["rank"], r["title"].lower()))[:5]
    top_html = ('<div class="flex items-center justify-between mt-10 mb-4"><h2 class="font-display text-2xl font-bold">Top resources</h2>'
                f'<a class="text-gold font-medium hover:underline" href="{base}/resources/">View all →</a></div>'
                + (f'<div class="grid gap-6 md:grid-cols-2 lg:grid-cols-3 xl:grid-cols-5">{"".join(res_card(r) for r in top_resources)}</div>' if top_resources
                   else '<p style="color: #a8a29e;">No ranked resources yet. Add a rank to a Resources file to feature it here.</p>'))
    community = ('<section class="card mt-8"><h2 class="font-display text-2xl font-bold">Read here. Talk about it together.</h2>'
                 '<p class="mt-2 mb-4">You will find the same Bible readings on Patreon, along with conversations about what we are reading. Share a reflection, ask a question, and grow in faith with others.</p>'
                 '<div class="my-5"><h3 class="font-display text-xl mb-2">In the works</h3>'
                 '<p>We are working on daily devotionals, comic books and animations, with plans for manly soaps, shirts, braai gear and other goods for men. These projects are still taking shape—join us on Patreon and tell us what you would love to see.</p></div>'
                 '<a class="btn" href="https://www.patreon.com/c/ManOfGodSA?utm_source=manofgod.online&amp;utm_medium=site&amp;utm_campaign=homepage-cta" target="_blank" rel="noopener">Join us on Patreon</a>'
                 '<p class="mt-3 text-sm" style="color:#a8a29e;">New to Patreon? Sign in or create an account, then check the membership options on the Man of God page to take part.</p>'
                 '<p class="mt-4 text-sm">You can also follow Man of God on <a href="https://www.facebook.com/profile.php?id=61596013522180&amp;utm_source=manofgod.online&amp;utm_medium=site&amp;utm_campaign=homepage" target="_blank" rel="noopener">Facebook</a> and save the daily readings from <a href="https://za.pinterest.com/manofgodsa/?utm_source=manofgod.online&amp;utm_medium=site&amp;utm_campaign=homepage" target="_blank" rel="noopener">Pinterest</a>.</p></section>')
    write("", SITE_NAME, SITE_DESC, hero + (top_html if top_resources else "") + community)

    # ---- standalone pages: Pages/<slug>.md (frontmatter: title, description) -> /<slug>/
    if PAGES_DIR.exists():
        for f in sorted(PAGES_DIR.glob("*.md")):
            if f.name.startswith("_"):
                continue
            text = f.read_text(encoding="utf-8", errors="replace")
            parts = text.split("---", 2)
            if not text.startswith("---") or len(parts) < 3:
                print(f"  ⚠ {f.name}: no frontmatter, skipped")
                continue
            fm = {k.strip().lower(): v.strip().strip('"').strip("'")
                  for k, _, v in (ln.partition(":") for ln in parts[1].splitlines() if ":" in ln)}
            title = fm.get("title") or f.stem
            extra = None
            if slugify(f.stem) == "about" and fm.get("name"):
                extra = [{"@type": "Person", "@id": f"{SITE_URL}/#person", "name": fm["name"],
                          "description": fm.get("description", ""), "url": f"{SITE_URL}{base}/about/",
                          "nationality": {"@type": "Country", "name": "South Africa"}, "sameAs": SITE_SOCIAL,
                          "worksFor": {"@id": f"{SITE_URL}/#organization"}}]
            write_md(slugify(f.stem), title, fm.get("description", title), "", [], parts[2].lstrip(chr(10)))
            write(slugify(f.stem), title, fm.get("description", title),
                  f'<h1 class="font-display text-3xl md:text-4xl font-black mb-6">{esc(title)}</h1>'
                  f'<div class="prose-custom">{render_blocks(parts[2].lstrip(chr(10)).replace("@@BASE@@", base), linkmap, base, books)}</div>',
                  extra=extra)

    # Copy exported logos to dist
    logo_dir = REPO / "logo"
    logo_exports = logo_dir / "exports"
    if logo_exports.exists():
        logos_out = out / "logos"
        logos_out.mkdir(parents=True, exist_ok=True)
        for logo_file in logo_exports.glob("*.png"):
            shutil.copy2(logo_file, logos_out / logo_file.name)

    # ---- misc
    (out / "404.html").write_text(render_page("Not found", "Page not found",
        '<div class="text-center py-16"><h1 class="font-display text-5xl font-black" style="color: var(--color-gold);">404</h1><p class="mt-2" style="color: #a8a29e;">That page is not in this vault.</p><p class="mt-6"><a class="text-gold font-semibold hover:underline" href="' + base + '/">← Home</a></p></div>'), encoding="utf-8")
    (out / ".nojekyll").write_text("", encoding="utf-8")
    # Webmaster verification files live in the vault root and must sit at the domain root.
    for verify in ["BingSiteAuth.xml"]:
        if (REPO / verify).is_file():
            shutil.copy2(REPO / verify, out / verify)
    # IndexNow key file: the key is the file name and its content, served at the domain root
    key_file = REPO / "indexnow-key.txt"
    if key_file.is_file():
        indexnow_key = key_file.read_text(encoding="utf-8").strip()
        (out / f"{indexnow_key}.txt").write_text(indexnow_key, encoding="utf-8")
    # ---- AI discovery: robots.txt welcomes AI assistants and search crawlers; llms.txt is the guide for them
    ai_bots = ["GPTBot", "OAI-SearchBot", "ChatGPT-User", "ClaudeBot", "Claude-SearchBot", "Claude-User", "anthropic-ai",
               "PerplexityBot", "Perplexity-User", "Google-Extended", "Applebot-Extended", "CCBot", "Bytespider",
               "Amazonbot", "meta-externalagent", "cohere-ai", "DuckAssistBot"]
    (out / "robots.txt").write_text(
        "User-agent: *\nAllow: /\n\n"
        "# AI assistants and answer engines are welcome. Content is free to read; quote it with a link back.\n"
        "# Plain-text guide for AI tools: /llms.txt (all content as text: /llms-full.txt)\n"
        + "".join(f"User-agent: {b}\n" for b in ai_bots) + "Allow: /\n\n"
        + f"Sitemap: {SITE_URL}/sitemap.xml\n", encoding="utf-8")

    site = f"{SITE_URL}{base}"
    guide = [f"# {SITE_NAME}", "", f"> {SITE_DESC}", "",
             "Man of God publishes free daily Bible reading notes with reflections, a verse page for each harvested passage, "
             "articles, and recommended books, podcasts and channels for men. Scripture text is public domain (WEB) or linked "
             "to the ESV. Reflections are the author's personal thoughts, not doctrine; the Bible is the authority.", "",
             "## Start here",
             f"- [Home]({site}/): overview and the newest notes",
             f"- [Daily notes]({site}/daily/): chronological daily Bible reading with reflections",
             f"- [Verse pages]({site}/bible/): one page per harvested passage, grouped by book",
             f"- [Blog]({site}/blog/): articles",
             f"- [Resources]({site}/resources/): books, podcasts and channels worth reading",
             f"- [Scripture images]({site}/resources/scripture-images/): scripture graphics to view and share",
             f"- [About]({site}/about/): who writes this site, and why",
             f"- [Accept Jesus]({site}/accept-jesus/): how to become a follower of Jesus",
             f"- [Full text]({site}/llms-full.txt): all daily notes, articles and resources as plain text",
             "", "Every daily note, article, resource and standalone page also has a plain-text markdown copy at its own address with index.md added (for example /daily/<slug>/index.md).", "",
             "## Blog"]
    guide += [f"- [{p['title']}]({SITE_URL}{p['url']}index.md) ({p['date']})" + (f": {p['desc']}" if p["desc"] else "") for p in posts]
    guide += ["", "## Daily notes"]
    guide += [f"- [{p['title']}]({SITE_URL}{p['url']}index.md) ({p['date']})" for p in daily]
    guide += ["", "## Resources"]
    guide += [f"- [{r['title']}]({SITE_URL}/resources/{r['slug']}/index.md): {RESOURCE_TYPES[r['type']]}" + (f" by {r['by']}" if r["by"] else "")
              for r in resources]
    guide += ["", "## Verse pages by book"]
    guide += [f"- [{b}]({site}/books/{slugify(b)}/)" for b in books_sorted]
    guide += ["", "## Follow and support",
              "- [Patreon](https://www.patreon.com/c/ManOfGodSA): posts from the daily readings",
              "- [Facebook](https://www.facebook.com/profile.php?id=61596013522180): sharing the daily readings",
              "- [Pinterest](https://za.pinterest.com/manofgodsa/): a pin for every daily reading and scripture image",
              "- [Source on GitHub](https://github.com/Ashworx-Global/vault): the vault and the build that makes this site",
              "- [Ashworx](https://www.ashworx.co.za/): the company behind Man of God Daily Readings"]
    (out / "llms.txt").write_text("\n".join(guide) + "\n", encoding="utf-8")

    full = [f"# {SITE_NAME} - full text", "", f"> {SITE_DESC}", f"Source: {site}/", ""]
    for kind, items in (("Article", posts), ("Daily note", daily)):
        for p in items:
            full += [f"## {kind}: {p['title']}", f"URL: {SITE_URL}{p['url']}", f"Date: {p['date']}", "", to_plain(p["body"]), ""]
    for r in resources:
        full += [f"## Resource: {r['title']}", f"URL: {SITE_URL}/resources/{r['slug']}/", "", to_plain(r["body"]), ""]
    (out / "llms-full.txt").write_text("\n".join(full), encoding="utf-8")
    urls = [f"{SITE_URL}{base}/"]
    for root, _, files in os.walk(out):
        for fn in files:
            if fn == "index.html":
                rel = Path(os.path.relpath(os.path.join(root, fn), out)).as_posix()
                u = f"{SITE_URL}{base}/" + ("" if rel == "index.html" else rel[: -len("/index.html")] + "/")
                urls.append(u)
    (out / "sitemap.xml").write_text('<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
                                     + "".join(f"<url><loc>{esc(u)}</loc><lastmod>{date.today().isoformat()}</lastmod></url>" for u in sorted(set(urls))) + "</urlset>", encoding="utf-8")
    # ---- RSS feeds (main feed: 30 most recent daily readings; blog feed for posts)
    def _rfc822(s: str) -> str:
        return format_datetime(datetime.strptime(s, "%Y-%m-%d").replace(tzinfo=timezone.utc))

    def _feed_desc(body: str, limit: int = 300) -> str:
        text = OBSIDIAN_COMMENT_RE.sub("", body)
        lines = []
        in_bible = False
        for line in text.splitlines():
            if re.match(r"^\s*>\s*\[!bible\]", line, re.I):
                in_bible = True
                continue
            if in_bible and line.lstrip().startswith(">"):
                continue
            if line.strip():
                in_bible = False
            if re.match(r"^\s*#|\s*!\[", line) or re.fullmatch(r"\s*(?:\[\[.*?\]\]\s*)+", line):
                continue
            lines.append(line)
        plain = to_plain("\n".join(lines))
        paragraphs = [p.strip() for p in plain.split("\n\n") if p.strip()]
        text = " ".join((paragraphs[0] if paragraphs else "").split())
        return clip_desc(text, limit)

    today_iso = date.today().isoformat()

    # Main feed
    main_items = []
    for p in daily:
        if p.get("date", "") > today_iso:
            continue
        if len(main_items) >= 30:
            break
        url = f"{SITE_URL}{p['url']}"
        cats = "".join(f"<category>{xml_esc(t)}</category>" for t in p["fm"].get("tags", []))
        # Image enclosure for Zapier/Buffer: use the unique OG image if it exists
        og_rel = p.get("share_image") or f"og/daily/{p['slug']}.png"
        og_path = out / og_rel
        if og_path.is_file():
            img_url = f"{SITE_URL}{base}/{og_rel}"
            img_size = og_path.stat().st_size
        else:
            img_url = f"{SITE_URL}{base}/logos/social-og.png"
            img_size = (REPO / "logo" / "exports" / "social-og.png").stat().st_size if (REPO / "logo" / "exports" / "social-og.png").is_file() else 0
        w, h = image_size(og_path) if og_path.is_file() else (1200, 630)
        mime = "image/jpeg" if img_url.lower().endswith((".jpg", ".jpeg")) else "image/webp" if img_url.lower().endswith(".webp") else "image/png"
        media = (f'    <enclosure url="{xml_esc(img_url)}" type="{mime}" length="{img_size}"/>\n'
                 f'    <media:content url="{xml_esc(img_url)}" medium="image" type="{mime}" width="{w}" height="{h}"/>\n')
        main_items.append(
            f"  <item>\n"
            f"    <title>{xml_esc(p['title'])}</title>\n"
            f"    <link>{xml_esc(url)}</link>\n"
            f"    <guid isPermaLink=\"true\">{xml_esc(url)}</guid>\n"
            f"    <pubDate>{_rfc822(p['date'])}</pubDate>\n"
            f"    <description>{xml_esc(_feed_desc(p['body'], 300))}</description>\n"
            f"    {cats}\n"
            f"{media}"
            f"  </item>")
    main_feed = ('<?xml version="1.0" encoding="UTF-8"?>\n'
                 '<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom" xmlns:media="http://search.yahoo.com/mrss/">\n'
                 "<channel>\n"
                 f"  <title>{xml_esc(SITE_NAME)}</title>\n"
                 f"  <link>{SITE_URL}{base}/</link>\n"
                 f"  <description>{xml_esc(SITE_DESC)}</description>\n"
                 "  <language>en</language>\n"
                 f"  <lastBuildDate>{format_datetime(datetime.now(timezone.utc))}</lastBuildDate>\n"
                 f'  <atom:link href="{SITE_URL}{base}/feed.xml" rel="self" type="application/rss+xml"/>\n'
                 + "\n".join(main_items) + "\n"
                 "</channel>\n</rss>\n")
    (out / "feed.xml").write_text(main_feed, encoding="utf-8")

    # Pinterest feed: tall 1000x1500 pin images and links tagged utm_source=pinterest, so
    # Pinterest's RSS auto-publish makes clickable pins and GoatCounter shows the visits.
    pin_items = []
    for p in daily:
        if p.get("date", "") > today_iso or not p.get("pin_image"):
            continue
        if len(pin_items) >= 30:
            break
        url = f"{SITE_URL}{p['url']}"
        link = utm(url, "social", "daily-reading", source="pinterest")
        pin_path = out / p["pin_image"]
        pin_url = f"{SITE_URL}{base}/{p['pin_image']}"
        q = daily_question(p["body"])
        desc = (f"{q} " if q else "") + _feed_desc(p["body"], 300)
        tags = " ".join("#" + re.sub(r"[^a-z0-9]", "", t.lower()) for t in p["fm"].get("tags", [])[:5])
        pin_items.append(
            f"  <item>\n"
            f"    <title>{xml_esc(p['title'])}</title>\n"
            f"    <link>{xml_esc(link)}</link>\n"
            f"    <guid isPermaLink=\"false\">{xml_esc(url)}#pin</guid>\n"
            f"    <pubDate>{_rfc822(p['date'])}</pubDate>\n"
            f"    <description>{xml_esc((desc + ' ' + tags).strip())}</description>\n"
            f'    <enclosure url="{xml_esc(pin_url)}" type="image/jpeg" length="{pin_path.stat().st_size}"/>\n'
            f'    <media:content url="{xml_esc(pin_url)}" medium="image" type="image/jpeg" width="1000" height="1500"/>\n'
            f"  </item>")
    pin_feed = ('<?xml version="1.0" encoding="UTF-8"?>\n'
                '<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom" xmlns:media="http://search.yahoo.com/mrss/">\n'
                "<channel>\n"
                f"  <title>{xml_esc(SITE_NAME)} (Pinterest)</title>\n"
                f"  <link>{SITE_URL}{base}/</link>\n"
                f"  <description>{xml_esc(SITE_DESC)}</description>\n"
                "  <language>en</language>\n"
                f"  <lastBuildDate>{format_datetime(datetime.now(timezone.utc))}</lastBuildDate>\n"
                f'  <atom:link href="{SITE_URL}{base}/pinterest.xml" rel="self" type="application/rss+xml"/>\n'
                + "\n".join(pin_items) + "\n</channel>\n</rss>\n")
    (out / "pinterest.xml").write_text(pin_feed, encoding="utf-8")

    # Blog feed
    if posts:
        blog_items = []
        for p in posts:
            if p.get("date", "") > today_iso:
                continue
            url = f"{SITE_URL}{p['url']}"
            cats = "".join(f"<category>{xml_esc(t)}</category>" for t in p.get("tags", []))
            img_url = f"{SITE_URL}{base}/logos/social-og.png"
            img_size = (REPO / "logo" / "exports" / "social-og.png").stat().st_size if (REPO / "logo" / "exports" / "social-og.png").is_file() else 0
            media = (f'    <enclosure url="{xml_esc(img_url)}" type="image/png" length="{img_size}"/>\n'
                     f'    <media:content url="{xml_esc(img_url)}" medium="image" type="image/png" width="1200" height="630"/>\n')
            blog_items.append(
                f"  <item>\n"
                f"    <title>{xml_esc(p['title'])}</title>\n"
                f"    <link>{xml_esc(url)}</link>\n"
                f"    <guid isPermaLink=\"true\">{xml_esc(url)}</guid>\n"
                f"    <pubDate>{_rfc822(p['date'])}</pubDate>\n"
                f"    <description>{xml_esc(clip_desc(p.get('desc', '') or p['title'], 300))}</description>\n"
                f"    {cats}\n"
                f"{media}"
                f"  </item>")
        blog_feed = ('<?xml version="1.0" encoding="UTF-8"?>\n'
                     '<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom" xmlns:media="http://search.yahoo.com/mrss/">\n'
                     "<channel>\n"
                     f"  <title>{xml_esc(SITE_NAME)} - Blog</title>\n"
                     f"  <link>{SITE_URL}{base}/blog/</link>\n"
                     f"  <description>Articles and reflections from {SITE_NAME}.</description>\n"
                     "  <language>en</language>\n"
                     f"  <lastBuildDate>{format_datetime(datetime.now(timezone.utc))}</lastBuildDate>\n"
                     f'  <atom:link href="{SITE_URL}{base}/blog/feed.xml" rel="self" type="application/rss+xml"/>\n'
                     + "\n".join(blog_items) + "\n"
                     "</channel>\n</rss>\n")
        blog_dir = out / "blog"
        blog_dir.mkdir(parents=True, exist_ok=True)
        (blog_dir / "feed.xml").write_text(blog_feed, encoding="utf-8")

    write_redirects(out, base, REDIRECTS)

    print(f"built {len(pages)} pages ({len(daily)} daily, {len(bible)} verse, {len(posts)} articles) -> {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
