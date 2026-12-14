#!/usr/bin/env python3
"""Turn a Daily note into the pieces of a manual Patreon post.

The Patreon API v2 is read-only, so posts are created in the browser. This
script prepares everything the browser step needs:

  * title        - the part of the note name in brackets, e.g. "Big Picture Hope"
  * date         - the note's own date (used as the publish date)
  * tags         - the note's frontmatter tags (the same ones the site uses)
  * site_url     - the published vault page for the note
  * body (html)  - intro, then per reading: a linked heading, the quoted
                   verses and the commentary, with Obsidian syntax removed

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


def slugify(name: str) -> str:
    """Mirror scripts/build-site.py so the link matches the published page."""
    s = name.strip().lower().replace("–", "-").replace("—", "-")
    s = re.sub(r"[^a-z0-9]+", "-", s)
    return re.sub(r"-+", "-", s).strip("-")


def split_frontmatter(text: str):
    """Return (tags, body) from a note whose frontmatter starts on line 1."""
    m = re.match(r"---\n(.*?)\n---\n", text, re.S)
    if not m:
        return [], text
    tags = re.findall(r"^\s*-\s*(\S+)\s*$", m.group(1), re.M)
    return tags, text[m.end():]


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


def build_body(body: str) -> str:
    """Intro + one section per [!bible] callout, minus the verse dump."""
    body = body.split(SKIP_FROM)[0]
    parts = [[]]            # parts[0] is the intro, then one list per reading
    headings = [None]
    in_callout = False
    for ln in body.splitlines():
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
            if "%%>" in ln:
                in_callout = False
            continue
        if re.fullmatch(r"\s*(\[\[[^\]]+\]\]\s*)+", ln):   # backlink line
            continue
        if re.fullmatch(r"\s*!\[\[[^\]]+\]\]\s*", ln):     # image embed (pixel header): add it in Patreon by hand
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
    title = re.sub(r"^\d{4}-\d{2}-\d{2}\s*", "", stem).strip("() ").strip()

    tags, body = split_frontmatter(note.read_text(encoding="utf-8"))
    site_url = f"{SITE}/daily/{slugify(stem)}/"
    post_html = build_body(body)
    post_html += f'\n<p>Read it on the site: <a href="{site_url}">{site_url}</a></p>'

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    preview_html = render_preview(title, post_html, tags)
    (out / "post.html").write_text(preview_html, encoding="utf-8")
    (out / "post.json").write_text(json.dumps(
        {"title": title, "date": date, "tags": tags, "site_url": site_url}, indent=2),
        encoding="utf-8")
    if args.copy:
        try:
            copy_html(post_html)
        except (RuntimeError, OSError, subprocess.CalledProcessError) as exc:
            ap.exit(1, f"Clipboard copy failed: {exc}\n")
    print(json.dumps({"title": title, "date": date, "tags": tags, "site_url": site_url}))


if __name__ == "__main__":
    main()
