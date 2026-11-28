"""Build each platform's post from one Daily note (reusing the site's own formulas)."""
from __future__ import annotations

import html
import importlib.util
import re
from dataclasses import dataclass
from pathlib import Path

from .core import VAULT


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


seo = _load("seo_pipeline", VAULT / "scripts/seo_pipeline.py")


def utm(url: str, source: str, campaign: str = "daily-reading") -> str:
    return f"{url}?utm_source={source}&utm_medium=social&utm_campaign={campaign}"


def question(body: str) -> str:
    m = re.search(r"^#{2,3}\s*Daily question\s*\n(.*?)(?=^#{1,6}\s|\Z)", body, re.M | re.S)
    return " ".join(re.sub(r"%%.*?%%", "", m.group(1), flags=re.S).split()) if m else ""


def clip(text: str, limit: int) -> str:
    text = " ".join(text.split())
    return text if len(text) <= limit else text[:limit].rsplit(" ", 1)[0].rstrip(" ,;:-–—") + "…"


@dataclass
class Post:
    key: str             # stable id for the ledger, e.g. "daily/2026-11-22"
    note: Path
    title: str
    date: str
    url: str
    tags: list[str]
    question: str
    excerpt: str
    patreon_html: str
    patreon_plain: str
    facebook_text: str
    x_text: str


def build(note: Path) -> Post:
    doc = seo.Doc(note)
    tags = doc.theme_tags
    info = seo.seo_for_daily(doc, tags)
    q = question(doc.body)
    hashtags = " ".join("#" + t.replace("-", "") for t in tags[:3])

    site_fb = utm(info["url"], "facebook")
    site_x = utm(info["url"], "x")
    site_patreon = utm(info["url"], "patreon")

    body = seo.patreon.build_body(doc.body)
    body += f'\n<p>Read it on the site: <a href="{html.escape(site_patreon)}">{html.escape(info["url"])}</a></p>'
    plain = html.unescape(" ".join(re.sub(r"<[^>]+>", " ", body).split()))

    fb = "\n\n".join(x for x in [
        info["title"],
        clip(info["excerpt"], 420),
        f"Today's question: {q}" if q else "",
        f"Read the full reading: {site_fb}",
        "Get every reading free by email: https://www.patreon.com/c/ManOfGodSA/membership",
        hashtags,
    ] if x)

    # X counts every link as 23 characters.
    tail = f"\n\n{site_x}"
    room = 280 - 23 - 2 - len(hashtags) - 2
    lead = info["title"] + (f"\n\n{q}" if q else "")
    if len(lead) > room:
        lead = clip(lead, room)
    x = f"{lead}{tail}" + (f"\n\n{hashtags}" if hashtags else "")

    return Post(key=f"daily/{info['date']}", note=note, title=info["title"], date=info["date"],
                url=info["url"], tags=tags, question=q, excerpt=info["excerpt"],
                patreon_html=body, patreon_plain=plain, facebook_text=fb, x_text=x)


def save_patreon_url(note: Path, url: str) -> None:
    """Write `patreon: <url>` into the note's frontmatter so the site links straight to the post."""
    text = note.read_text(encoding="utf-8")
    fm, body = seo.split_frontmatter(text)
    fm = fm or ""
    if re.search(r"^patreon:", fm, re.M):
        fm = re.sub(r"^patreon:.*$", f"patreon: {url}", fm, flags=re.M)
    else:
        fm = (fm + "\n" if fm else "") + f"patreon: {url}"
    note.write_text(f"---\n{fm}\n---\n{body}", encoding="utf-8")
