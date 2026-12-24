#!/usr/bin/env python3
"""Turn a Daily note into the pieces of a manual Patreon post.

The Patreon API v2 is read-only, so posts are created in the browser. This
script prepares everything the browser step needs:

  * title        - the part of the note name in brackets, e.g. "Big Picture Hope".
                   When that is only a reference ("Genesis 2 v 3 to 7") it gets a
                   theme in front: "Formed From the Dust: Genesis 2:3–7". The theme is
                   frontmatter `theme:` (or `patreon_title:`), else the thematic alias of
                   the first harvested verse page, else the first tag. The site
                   (build-site.py) uses the same title for the daily page.
  * date         - the note's own date (used as the publish date)
  * tags         - the note's frontmatter tags (the same ones the site uses)
  * site_url     - the published vault page for the note
  * image        - the note's pixel header PNG (local path), if it has one, to upload
                   as the post image in case Patreon drops the pasted picture
  * body (html)  - the pixel header picture, the intro, then per reading: a linked
                   heading, the quoted verses and the commentary, with Obsidian syntax
                   removed; then a question for the comments (frontmatter `question:`,
                   unless the note has its own question section), the site link and a
                   "join free" line

Usage:
  patreon_post.py "Daily/2026-10-19 (Big Picture Hope).md" --out DIR [--copy]

Writes DIR/post.json and DIR/post.html. With --copy the HTML is also placed on
the macOS or Linux clipboard as rich text, ready to paste into the Patreon
editor. Linux requires wl-copy (Wayland) or xclip (X11) in a desktop session.
"""
import argparse
import html
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import quote_blocks  # noqa: E402

SITE = "https://manofgod.online"
SKIP_FROM = "## Harvested verse pages"
REPO = Path(__file__).resolve().parent.parent
# Same "join free" target as the site (build-site.py PATREON_JOIN), tagged so analytics can see
# which members came from the posts themselves.
JOIN_URL = ("https://www.patreon.com/c/ManOfGodSA/membership"
            "?utm_source=patreon&utm_medium=post&utm_campaign=reading-join")
# Tags on the "Read it on the site" link, so GoatCounter shows visits that came from Patreon posts.
SITE_UTM = "utm_source=patreon&utm_medium=post&utm_campaign=daily-reading"
PIXEL_EMBED_RE = re.compile(r"^[ \t]*!\[\[((?:Daily/)?Pixel-Headers/[^\]|]+)(?:\|([^\]]*))?\]\][ \t]*$", re.M)
BARE_REF_RE = re.compile(
    r"^((?:[1-3]\s)?[A-Z][a-z]+(?:\s(?:of\s)?[A-Z][a-z]+)*)\s+(\d+)\s*(?:v|:)\s*(\d+)"
    r"(?:\s*(?:to|-|–)\s*(\d+))?$")
REF_ALIAS_RE = re.compile(r"^(?:[1-3]\s?)?[A-Za-z ]+\s\d+:\d+")
SMALL_WORDS = {"a", "an", "and", "as", "at", "but", "by", "for", "from", "in", "into", "of",
               "on", "or", "the", "to", "with"}


def slugify(name: str) -> str:
    """Mirror scripts/build-site.py so the link matches the published page."""
    s = name.strip().lower().replace("–", "-").replace("—", "-")
    s = re.sub(r"[^a-z0-9]+", "-", s)
    return re.sub(r"-+", "-", s).strip("-")


def split_frontmatter(text: str):
    """Return (tags, body) from a note whose frontmatter starts on line 1."""
    tags, _fields, body = parse_frontmatter(text)
    return tags, body


def parse_frontmatter(text: str):
    """Return (tags, scalar fields such as question/patreon_title, body)."""
    m = re.match(r"---\n(.*?)\n---[ \t]*\n", text, re.S)
    if not m:
        return [], {}, text
    fm = m.group(1)
    tags = re.findall(r"^\s*-\s*(\S+)\s*$", fm, re.M)
    fields = {}
    for key, value in re.findall(r"^([A-Za-z_][\w-]*):[ \t]*(\S.*?)[ \t]*$", fm, re.M):
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        fields[key] = value
    return tags, fields, text[m.end():]


def title_case(text: str) -> str:
    """'Formed From The Dust' -> 'Formed From the Dust' (small words lower, except first)."""
    words = text.split()
    return " ".join(w if i == 0 or w.lower() not in SMALL_WORDS else w.lower()
                    for i, w in enumerate(words))


def pretty_ref(title: str):
    """'Genesis 2 v 3 to 7' -> 'Genesis 2:3–7'; None when the title is more than a reference."""
    m = BARE_REF_RE.match(title.strip())
    if not m:
        return None
    book, chapter, first, last = m.groups()
    return f"{book} {chapter}:{first}" + (f"–{last}" if last else "")


def harvested_theme(body: str, vault: Path = REPO):
    """Thematic alias of the first page on the note's harvested-verse-pages line."""
    _, _, tail = body.partition(SKIP_FROM)
    m = re.search(r"\[\[([^\]|#]+)", tail)
    if not m:
        return None
    page = vault / "Bible" / f"{m.group(1).strip()}.md"
    if not page.is_file():
        return None
    fm = re.match(r"---\n(.*?)\n---", page.read_text(encoding="utf-8"), re.S)
    block = re.search(r"^aliases:\s*\n((?:[ \t]+-.*\n?)+)", fm.group(1) + "\n", re.M) if fm else None
    if not block:
        return None
    for alias in re.findall(r"^[ \t]+-[ \t]*(.+?)[ \t]*$", block.group(1), re.M):
        alias = alias.strip("\"'")
        if alias and not REF_ALIAS_RE.match(alias):
            return alias
    return None


def post_title(name: str, fields: dict, tags: list, body: str, vault: Path = REPO) -> str:
    """Keep descriptive titles; give a bare reference a theme so it reads as a reason to click."""
    ref = pretty_ref(name)
    if not ref:
        full = fields.get("patreon_title") or ""
        # A descriptive name still gives way to a full patreon_title ("Shame: Genesis 3:7-11").
        return title_case(full) if re.search(r"\d+:\d+", full) else name
    theme = fields.get("theme") or fields.get("patreon_title") or harvested_theme(body, vault)
    if not theme and tags:
        theme = tags[0].replace("-", " ").title()
    if theme and re.search(r"\d+:\d+", theme):  # already a full title ("A Garden in Eden: Genesis 2:8–14")
        return title_case(theme)
    if theme:  # "The curse: Genesis 3 v 14 to 20" already names the passage: don't add it twice
        head, sep, tail = theme.rpartition(":")
        if sep and pretty_ref(tail) == ref:
            theme = head.strip()
    return f"{title_case(theme)}: {ref}" if theme else ref


def pixel_header(body: str, slug: str, vault: Path = REPO):
    """(img html for the post, local PNG path) for the note's pixel header embed, or (None, None)."""
    m = PIXEL_EMBED_RE.search(body)
    if not m:
        return None, None
    rel = m.group(1) if m.group(1).startswith("Daily/") else f"Daily/{m.group(1)}"
    local = vault / rel
    alt = (m.group(2) or "").strip() or "Pixel art for today's reading"
    url = f"{SITE}/daily/{slug}/pixel-header{local.suffix.lower() or '.png'}"
    return f'<p><img src="{html.escape(url)}" alt="{html.escape(alt)}"></p>', local


def has_question_section(body: str) -> bool:
    return bool(re.search(r"^#{1,6}\s+.*\bquestions?\b", body.split(SKIP_FROM)[0], re.M | re.I))


def closing(fields: dict, ref, body: str, site_url: str) -> str:
    """Question for the comments, site link and the 'join free' line."""
    out = []
    question = fields.get("question")
    if not question and not has_question_section(body):
        question = (f"What stood out to you in {ref}?" if ref else "What stood out to you in today's reading?") \
            + " Share it in the comments below."
    if question:
        out.append(f"<h1>Your turn</h1>\n<p>{inline(question)}</p>")
    tagged = html.escape(f"{site_url}?{SITE_UTM}")
    out.append(f'<p>Read it on the site: <a href="{tagged}">{site_url}</a></p>')
    out.append(f'<p><strong>Join free to get each day\'s reading by email:</strong> '
               f'<a href="{html.escape(JOIN_URL)}">patreon.com/c/ManOfGodSA</a></p>')
    return "\n".join(out)


def inline(line: str) -> str:
    """Obsidian/markdown inline syntax -> HTML."""
    line = re.sub(r"%%.*?%%", "", line)
    line = re.sub(r"\[\[(\d+)\]\]\(", r"[\1](", line)      # Logos footnote [[1]](url)
    line = re.sub(r"\[\[[^\]|]*\|([^\]]*)\]\]", r"\1", line)
    line = re.sub(r"\[\[([^\]]*)\]\]", r"\1", line)
    out, pos = [], 0
    for m in re.finditer(r"\[([^\]]+)\]\(([^)\s]+)\)", line):
        out.append(html.escape(line[pos:m.start()]))
        link = f'<a href="{html.escape(m.group(2))}">{html.escape(m.group(1))}</a>'
        out.append(f"<sup>{link}</sup>" if m.group(1).isdigit() else link)
        pos = m.end()
    out.append(html.escape(line[pos:]))
    text = "".join(out)
    text = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", text)
    text = re.sub(r"==(?=\S)(.+?)(?<=\S)==", r"<mark>\1</mark>", text)   # Obsidian ==highlight==
    text = re.sub(r"(?<![\w*])\*(?=\S)(.+?)(?<=\S)\*(?![\w*])", r"<em>\1</em>", text)   # *italic*
    return re.sub(r"(?<![\w*])_(.+?)_(?![\w*])", r"<em>\1</em>", text)


def paragraphs(lines):
    """Group consecutive non-blank lines into <p> blocks (line breaks kept).

    Markdown section headings become H1s for the Patreon post.
    """
    blocks = []
    for kind, seg in quote_blocks.segments(lines):
        if kind == "quote":                 # highlighted verse: its own italic paragraph
            text, ref = quote_blocks.quote_parts(seg)
            blocks.append(f"<p><em>{inline(text)}</em>" + (f" ({html.escape(ref)})" if ref else "") + "</p>")
        else:
            blocks.extend(_text_paragraphs(seg))
    return blocks


def _text_paragraphs(lines):
    blocks, cur = [], []
    for ln in lines + [""]:
        heading = re.fullmatch(r"#{1,6}\s+(.+)", ln.strip())
        if heading:
            if cur:
                blocks.append("<p>" + "<br>".join(inline(c) for c in cur) + "</p>")
                cur = []
            blocks.append(f"<h1>{inline(heading.group(1))}</h1>")
        elif ln.strip():
            cur.append(ln.strip())
        elif cur:
            blocks.append("<p>" + "<br>".join(inline(c) for c in cur) + "</p>")
            cur = []
    return blocks


TRANSLATION_HEADING_RE = re.compile(r"#{1,6}\s+[A-Z][A-Z0-9]{1,7}(?:-[A-Z0-9]+)*\s*")


def drop_translations(lines: list[str]) -> list[str]:
    """Remove "## NIV" / "## ESV" blocks: the heading and the indented verse text (or template
    placeholder) under it. The post links the reading instead of pasting the full verse text."""
    out, i = [], 0
    while i < len(lines):
        if TRANSLATION_HEADING_RE.fullmatch(lines[i].strip()):
            i += 1
            while i < len(lines) and (lines[i].startswith(("\t", "    "))
                                      or not re.sub(r"%%.*?%%", "", lines[i]).strip()):
                i += 1                     # indented verse lines, blank lines, placeholders
            continue
        out.append(lines[i])
        i += 1
    return out


def build_body(body: str) -> str:
    """Intro + one section per [!bible] callout, minus the verse dump."""
    body = body.split(SKIP_FROM)[0]
    parts = [[]]            # parts[0] is the intro, then one list per reading
    headings = [None]
    in_callout = False
    # Logos pastes end the callout's verse dump with "%%>". The newer template has a one-line
    # callout followed by "## NIV" / "## ESV" blocks, so without that marker the callout ends at
    # its first line that doesn't start with ">".
    end_marker = "%%>" in body
    lines = drop_translations(body.splitlines())
    for ln in lines:
        m = re.match(r">\s*\[!bible\][+-]?\s*\[([^\]]+)\]\(([^)\s]+)\)", ln)
        if m:
            title, url = m.groups()
            # The note often repeats the reading just before its callout.
            # Keep that label (including its Unicode range dash), but emit
            # only one linked heading rather than two adjacent headings.
            previous = parts[-1]
            last = len(previous) - 1
            while last >= 0 and not previous[last].strip():
                last -= 1
            if last >= 0:
                heading = re.fullmatch(r"#{1,6}\s+(.+)", previous[last].strip())
                reference = re.match(r"(?:[1-3]\s+)?[A-Za-z ]+\s+\d+:\d+", title)
                if heading and reference and heading.group(1).startswith(reference.group()):
                    title = heading.group(1)
                    del previous[last:]
            headings.append((title, url))
            parts.append([])
            in_callout = True
            continue
        if in_callout:
            if end_marker:
                if "%%>" in ln:
                    in_callout = False
                continue
            if ln.lstrip().startswith(">"):
                continue
            in_callout = False
        if re.fullmatch(r"\s*(\[\[[^\]]+\]\]\s*)+", ln):   # backlink line
            continue
        if re.fullmatch(r"\s*!\[\[(?:[^\[\]]|\[[^\[\]]*\])+\]\]\s*", ln):   # image embed, even "x [widescreen].png"
            continue
        if re.fullmatch(r"\s*(\[[^\]]+\]\([^)]+\)\s*\*?\s*)+", ln) and not headings[-1]:
            continue                                         # plain reading-links line
        parts[-1].append(ln)

    out = paragraphs(parts[0])
    for head, lines in zip(headings[1:], parts[1:]):
        title, url = head
        label = re.sub(r"\s+-\s+[\w-]+$", "", title)         # drop " - WEB-OFFLINE"
        out.append(f'<h1><a href="{html.escape(url)}">{html.escape(label)}</a></h1>')
        out.extend(paragraphs(lines))
    return "\n".join(out)


def render_preview(title: str, post_html: str, tags: list[str]) -> str:
    """Declare UTF-8 so local-file previews preserve dashes and apostrophes."""
    content = f"<h1>{html.escape(title)}</h1>\n{post_html}"
    if tags:
        content += f"\n<p><strong>Tags:</strong> {html.escape(', '.join(tags))}</p>"
    return (
        '<!doctype html>\n<html lang="en">\n<head>\n'
        '<meta charset="utf-8">\n'
        f'<title>{html.escape(title)}</title>\n'
        '</head>\n<body>\n' + content + '\n</body>\n</html>\n'
    )


def copy_html(doc: str):
    """Put HTML on the desktop clipboard without reducing it to plain text."""
    if sys.platform == "darwin":
        script = f'set the clipboard to «data HTML{doc.encode().hex()}»'
        subprocess.run(["osascript", "-e", script], check=True)
        return
    if sys.platform.startswith("linux"):
        if os.environ.get("WAYLAND_DISPLAY") and shutil.which("wl-copy"):
            command = ["wl-copy", "--type", "text/html"]
        elif os.environ.get("DISPLAY") and shutil.which("xclip"):
            command = ["xclip", "-selection", "clipboard", "-t", "text/html", "-i"]
        else:
            raise RuntimeError(
                "Linux HTML clipboard unavailable: use wl-copy (wl-clipboard) "
                "on Wayland or xclip on X11 in a desktop session. "
                "Post files were saved; open post.html and copy the rendered "
                "body only, excluding its title and tags."
            )
        # Clipboard owners may stay alive after their launcher exits. Do not
        # leave them holding a captured stdout/stderr pipe open.
        subprocess.run(command, input=doc.encode("utf-8"), check=True,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return
    raise RuntimeError("HTML clipboard unsupported here; use patreon_post.ps1 on Windows.")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("note")
    ap.add_argument("--out", required=True, help="directory for post.json / post.html")
    ap.add_argument("--copy", action="store_true", help="copy the HTML to the clipboard")
    args = ap.parse_args()

    note = Path(args.note)
    stem = note.stem
    m = re.match(r"(\d{4}-\d{2}-\d{2})", stem)
    if not m:
        sys.exit(f"Can't read date/title from note name: {stem}")
    date = m.group(1)
    title = note_name = re.sub(r"^\d{4}-\d{2}-\d{2}\s*", "", stem).strip("() ").strip()

    tags, fields, body = parse_frontmatter(note.read_text(encoding="utf-8"))
    slug = slugify(stem)
    site_url = f"{SITE}/daily/{slug}/"
    title = post_title(title, fields, tags, body)
    img_html, img_path = pixel_header(body, slug)
    post_html = build_body(body)
    if img_html:
        post_html = img_html + "\n" + post_html
    post_html += "\n" + closing(fields, pretty_ref(note_name), body, site_url)

    info = {"title": title, "date": date, "tags": tags, "site_url": site_url,
            "image": str(img_path) if img_path else None}
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    preview_html = render_preview(title, post_html, tags)
    (out / "post.html").write_text(preview_html, encoding="utf-8")
    (out / "post.json").write_text(json.dumps(info, indent=2, ensure_ascii=False), encoding="utf-8")
    if args.copy:
        try:
            copy_html(post_html)
        except (RuntimeError, OSError, subprocess.CalledProcessError) as exc:
            ap.exit(1, f"Clipboard copy failed: {exc}\n")
    print(json.dumps(info, ensure_ascii=False))


if __name__ == "__main__":
    main()
