#!/usr/bin/env python3
"""Turn three consecutive Daily readings into one Substack article.

The morning readings run on from each other (2 Kings 6 -> 8 -> 9, Mark 15 -> 16 ->
Galatians 1), so every three days the readings are regrouped by testament and
book, in canonical order, so each story reads straight through:

  Old Testament
    2 Kings 6–10        (Fri, Sat, Sun readings in order)
    Proverbs 6–7
  New Testament
    Mark 15–16
    Galatians 1–2
  Questions to sit with  (the three daily questions)
  Keep going             (Patreon discussion, the site, subscribe)

The words are the author's own (highlighted verse as a quote, then the reflection);
nothing is invented. Verse dumps from the callouts are left out.

Usage (vault root):
  python3 scripts/substack_article.py                 # next three un-used readings
  python3 scripts/substack_article.py --notes 2026-11-20 2026-11-21 2026-11-22
  python3 scripts/substack_article.py --mark-done     # record them as used (normally autopost does this)

Writes <out>/article.html (the body to paste), article.json and review.html, and
prints the JSON. Set SUBSTACK_URL (e.g. https://manofgod.substack.com) for the
subscribe link.
"""
from __future__ import annotations

import argparse
import html
import importlib.util
import json
import os
import re
import sys
import tempfile
from datetime import date
from pathlib import Path

VAULT = Path(__file__).resolve().parent.parent
SITE = "https://manofgod.online"
PATREON = "https://www.patreon.com/c/ManOfGodSA"
LEDGER = VAULT / ".substack-articles.json"
MARKER = "## Harvested verse pages"
ESV_NOTICE = ("Scripture quotations are from the ESV® Bible (The Holy Bible, English Standard Version®), "
              "© 2001 by Crossway, a publishing ministry of Good News Publishers. Used by permission. "
              "All rights reserved.")

BOOK_ORDER = """Genesis Exodus Leviticus Numbers Deuteronomy Joshua Judges Ruth 1_Samuel 2_Samuel 1_Kings
2_Kings 1_Chronicles 2_Chronicles Ezra Nehemiah Esther Job Psalms Proverbs Ecclesiastes Song_of_Solomon
Isaiah Jeremiah Lamentations Ezekiel Daniel Hosea Joel Amos Obadiah Jonah Micah Nahum Habakkuk Zephaniah
Haggai Zechariah Malachi Matthew Mark Luke John Acts Romans 1_Corinthians 2_Corinthians Galatians
Ephesians Philippians Colossians 1_Thessalonians 2_Thessalonians 1_Timothy 2_Timothy Titus Philemon
Hebrews James 1_Peter 2_Peter 1_John 2_John 3_John Jude Revelation""".split()
BOOK_INDEX = {b.replace("_", " ").lower(): i for i, b in enumerate(BOOK_ORDER)}
FIRST_NT = BOOK_INDEX["matthew"]

CITE = re.compile(r"\((?:[1-3]\s?)?[A-Z][a-z]+\.?\s\d+:\d+[^)]*\)\s*$")
REF = re.compile(r"^((?:[1-3]\s)?[A-Z][a-z]+(?:\s(?:of\s)?[A-Z][a-z]+)?)\s+(\d+):(\d+)(?:\s*[–-]\s*(?:(\d+):)?(\d+))?")


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


patreon = _load("patreon_post", VAULT / "scripts/patreon_post.py")
slugify = patreon.slugify
BIBLE_PAGES = {p.stem for p in (VAULT / "Bible").glob("*.md")}


def utm(url: str, campaign: str = "three-day-article") -> str:
    sep = "&" if "?" in url else "?"
    return f"{url}{sep}utm_source=substack&utm_medium=newsletter&utm_campaign={campaign}"


# --------------------------------------------------------------------------- inline markdown

def inline(text: str) -> str:
    """Obsidian/markdown inline -> HTML. Wikilinks to verse pages become site links."""
    text = re.sub(r"%%.*?%%", "", text)
    out, pos = [], 0
    pattern = re.compile(r"\[\[([^\]|#]+)(?:#[^\]|]*)?(?:\|([^\]]*))?\]\]|\[([^\]]+)\]\(([^)\s]+)\)")
    for m in pattern.finditer(text):
        out.append(_fmt(html.escape(text[pos:m.start()], quote=False)))
        if m.group(1) is not None:
            target, label = m.group(1).strip(), (m.group(2) or m.group(1)).strip()
            if target in BIBLE_PAGES:
                out.append(f'<a href="{utm(f"{SITE}/bible/{slugify(target)}/")}">{html.escape(label)}</a>')
            else:
                out.append(html.escape(label))
        else:
            out.append(f'<a href="{html.escape(m.group(4))}">{_fmt(html.escape(m.group(3), quote=False))}</a>')
        pos = m.end()
    out.append(_fmt(html.escape(text[pos:], quote=False)))
    return "".join(out).strip()


def _fmt(t: str) -> str:
    t = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", t)
    t = re.sub(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])", r"<em>\1</em>", t)
    t = re.sub(r"(?<![\w])_(?!\s)(.+?)(?<!\s)_(?![\w])", r"<em>\1</em>", t)
    return t.replace("<strong></strong>", "")


# --------------------------------------------------------------------------- parsing

class Reading:
    def __init__(self, heading: str, url: str, note: "Note"):
        self.heading = heading.strip()
        self.url = url
        self.note = note
        self.lines: list[str] = []
        self.passage_words: set[str] = set()   # words of the passage text in the note's callout
        m = REF.match(self.heading)
        self.book = m.group(1) if m else self.heading
        self.ch1 = int(m.group(2)) if m else 0
        self.v1 = int(m.group(3)) if m else 0
        self.ch2 = int(m.group(4) or m.group(2)) if m else 0
        self.book_idx = BOOK_INDEX.get(self.book.lower(), 999)

    @property
    def testament(self) -> str:
        return "New Testament" if self.book_idx >= FIRST_NT and self.book_idx != 999 else "Old Testament"

    def clean_footnotes(self, text: str) -> str:
        """Drop Logos cross-reference letters glued to words ("ropen" -> "open", "hit was" -> "it was"):
        a word not in the passage whose tail, minus its first letter, is."""
        if not self.passage_words:
            return text

        def fix(m):
            w = m.group(0)
            lo = w.lower()
            if lo not in self.passage_words and lo[1:] in self.passage_words and len(lo) > 2:
                return w[1:]
            return w
        return re.sub(r"\b[a-z][a-z’']+\b", fix, text)

    def blocks_html(self) -> str:
        """The author's highlighted verses as quotes and reflections as paragraphs/lists."""
        out, quote, para, items = [], [], [], []

        def flush_para():
            if para:
                out.append("<p>" + " ".join(inline(p) for p in para) + "</p>")
                para.clear()

        def flush_list():
            if items:
                out.append("<ul>" + "".join(f"<li>{inline(i)}</li>" for i in items) + "</ul>")
                items.clear()

        def flush_quote():
            if quote:
                text = self.clean_footnotes(" ".join(re.sub(r"^\d+\s{2,}", "", q.strip()) for q in quote))
                cite = CITE.search(text)
                body = text[:cite.start()].strip() if cite else text
                ref = cite.group(0).strip(" ()") if cite else ""
                out.append(f"<blockquote><p>{inline(body)}</p>"
                           + (f"<p>— {html.escape(ref)} (ESV)</p>" if ref else "") + "</blockquote>")
                quote.clear()

        pending: list[str] = []   # indented lines waiting to see if they end in a citation

        def settle_pending():
            if not pending:
                return
            if any(CITE.search(p) for p in pending):
                flush_para(); flush_list()
                quote.extend(pending)
                flush_quote()
            else:
                flush_list()
                para.extend(p.strip() for p in pending)
            pending.clear()

        for raw in self.lines + [""]:
            line = raw.rstrip()
            s = line.strip()
            if not s:
                settle_pending(); flush_para(); flush_list()
                continue
            if raw[:1] in (" ", "\t") and not s.startswith(("- ", "* ", "**")):
                pending.append(s)
                if CITE.search(s):
                    settle_pending()
                continue
            settle_pending()
            if CITE.search(s) and len(s) < 400 and not para:     # unindented highlighted verse
                quote.append(s)
                flush_quote()
            elif s.startswith(("- ", "* ")):
                flush_para()
                items.append(s[2:])
            elif re.match(r"#{3,6}\s", s):
                flush_para(); flush_list()
                out.append(f"<p><strong>{inline(s.lstrip('#').strip())}</strong></p>")
            else:
                flush_list()
                para.append(s)
        return "\n".join(out)


class Note:
    def __init__(self, path: Path):
        self.path = path
        self.date = path.stem[:10]
        self.title = re.sub(r"^\d{4}-\d{2}-\d{2}\s*", "", path.stem).strip("() ").strip()
        self.url = f"{SITE}/daily/{slugify(path.stem)}/"
        raw = path.read_text(encoding="utf-8").lstrip("\n")
        fm, body = "", raw
        m = re.match(r"---\n(.*?)\n---\n?", raw, re.S)
        if m:
            fm, body = m.group(1), raw[m.end():]
        self.tags = re.findall(r"^\s*-\s*(\S+)\s*$", fm.split("aliases:")[0], re.M)
        pm = re.search(r"^patreon:\s*(\S+)", fm, re.M)
        self.patreon = pm.group(1) if pm else ""
        self.question = ""
        self.readings: list[Reading] = []
        self._parse(body.split(MARKER)[0])

    def _parse(self, body: str) -> None:
        lines = body.splitlines()
        cur: Reading | None = None
        in_q = False
        for i, line in enumerate(lines):
            h = re.match(r"^#{1,2}\s+(.+?)\s*$", line)
            if h:
                ahead = "\n".join(lines[i + 1:i + 4])
                cm = re.search(r">\s*\[!bible\][+-]?\s*\[[^\]]*\]\(([^)\s]+)\)", ahead)
                if cm:
                    cur = Reading(h.group(1), cm.group(1), self)
                    self.readings.append(cur)
                    in_q = False
                    continue
                if re.match(r"daily question", h.group(1), re.I):
                    cur, in_q = None, True
                    continue
            if in_q:
                if line.strip():
                    self.question = (self.question + " " + line.strip()).strip()
                continue
            if cur is None:
                continue
            s = line.strip()
            if s.startswith(">") and cur is not None:
                cur.passage_words.update(w.lower() for w in re.findall(r"[A-Za-z’']+", re.sub(r"\[\[[^\]]*\]\]", " ", s)))
            if s.startswith(">") or "%%" in s or re.fullmatch(r"(\[\[[^\]]+\]\]\s*[·\s]*)+", s):
                continue
            cur.lines.append(line)


# --------------------------------------------------------------------------- article

def long_date(d: str) -> str:
    y, m, dd = map(int, d.split("-"))
    return date(y, m, dd).strftime("%A %-d %B")


def span(rs: list[Reading]) -> str:
    """'2 Kings 6–10' from the readings of one book."""
    lo = min(r.ch1 for r in rs)
    hi = max(r.ch2 for r in rs)
    return f"{rs[0].book} {lo}" + (f"–{hi}" if hi != lo else "")


def group(notes: list[Note]) -> dict[str, list[tuple[str, list[Reading]]]]:
    """{testament: [(book, readings in date order)]} in canonical book order."""
    books: dict[str, list[Reading]] = {}
    for n in notes:
        for r in n.readings:
            books.setdefault(r.book, []).append(r)
    out: dict[str, list[tuple[str, list[Reading]]]] = {"Old Testament": [], "New Testament": []}
    for book in sorted(books, key=lambda b: books[b][0].book_idx):
        rs = sorted(books[book], key=lambda r: (r.note.date, r.ch1, r.v1))
        out[rs[0].testament].append((book, rs))
    return out


def build(notes: list[Note], substack_url: str = "") -> dict:
    notes = sorted(notes, key=lambda n: n.date)
    groups = group(notes)
    spans = [span(rs) for t in groups for _, rs in groups[t]]
    themes: list[str] = []
    for n in notes:
        for t in n.tags:
            if t not in themes:
                themes.append(t)
    theme_words = [t.replace("-", " ") for t in themes[:5]]

    first, last = notes[0], notes[-1]
    when = (f"{long_date(first.date)} to {long_date(last.date)}" if first.date != last.date
            else long_date(first.date))
    # Title: OT books as they are; NT books read in sequence merge ("Mark 15 – Galatians 2").
    labels = [span(rs) for _, rs in groups["Old Testament"]]
    nt = groups["New Testament"]
    if len(nt) > 1:
        a, b = nt[0][1], nt[-1][1]
        labels.append(f"{a[0].book} {min(r.ch1 for r in a)} – {b[0].book} {max(r.ch2 for r in b)}")
    elif nt:
        labels.append(span(nt[0][1]))
    title = "Three Days in the Word: " + (", ".join(labels[:-1]) + " and " + labels[-1] if len(labels) > 1 else labels[0])
    subtitle = " · ".join(n.title for n in notes)

    parts = [
        f"<p>From {when} the morning readings carried straight on from one day to the next: "
        f"{', '.join(spans[:-1])}{' and ' if len(spans) > 1 else ''}{spans[-1]}. Read one morning at a time, "
        "it is easy to lose the thread, so here they are together: the Old Testament first, then the New, "
        "each story in order, with what stood out to me along the way.</p>",
    ]
    if theme_words:
        parts.append(f"<p><em>Threads running through these three days: {html.escape(', '.join(theme_words))}.</em></p>")

    any_quote = False
    for testament, books in groups.items():
        if not books:
            continue
        parts.append(f"<h2>{testament}</h2>")
        for book, rs in books:
            parts.append(f"<h3>{html.escape(span(rs))}</h3>")
            for r in rs:
                parts.append(f'<h4><a href="{html.escape(r.url)}">{html.escape(r.heading)}</a></h4>')
                parts.append(f'<p><em>{long_date(r.note.date)} · <a href="{utm(r.note.url)}">'
                             f'{html.escape(r.note.title)}</a></em></p>')
                body = r.blocks_html()
                any_quote |= "<blockquote>" in body
                parts.append(body or "<p><em>(Read the passage on the site.)</em></p>")

    qs = [n for n in notes if n.question]
    if qs:
        parts.append("<h2>Questions to sit with</h2><ol>" + "".join(
            f'<li>{html.escape(n.question)} <em>(<a href="{utm(n.url)}">{html.escape(n.title)}</a>)</em></li>'
            for n in qs) + "</ol>")

    discuss = next((n.patreon for n in reversed(notes) if n.patreon), "") or f"{PATREON}/membership"
    cta = ["<h2>Keep going</h2>", "<ul>",
           f'<li><strong>Talk it through:</strong> join the conversation with other men reading along on '
           f'<a href="{utm(discuss)}">Patreon</a>. Free membership is fine.</li>',
           f'<li><strong>Read every morning:</strong> each day\'s reading, with the full passages and verse pages, '
           f'is on <a href="{utm(SITE + "/daily/")}">manofgod.online</a>.</li>']
    if substack_url:
        cta.append(f'<li><strong>Get these articles by email:</strong> '
                   f'<a href="{html.escape(substack_url.rstrip("/"))}/subscribe">subscribe here</a>, '
                   "a new one every three days.</li>")
    cta.append("</ul>")
    parts += cta
    if any_quote:
        parts.append(f"<p><small>{html.escape(ESV_NOTICE)}</small></p>")

    body = "\n".join(parts)
    plain = html.unescape(" ".join(re.sub(r"<[^>]+>", " ", body).split()))
    return {"title": title, "subtitle": subtitle, "notes": [str(n.path.relative_to(VAULT)) for n in notes],
            "dates": [n.date for n in notes], "html": body, "plain": plain, "tags": themes[:5]}


# --------------------------------------------------------------------------- choosing notes

def daily_notes() -> list[Path]:
    return sorted(p for p in (VAULT / "Daily").glob("*.md") if re.match(r"\d{4}-\d{2}-\d{2}", p.name))


def ledger() -> dict:
    return json.loads(LEDGER.read_text()) if LEDGER.exists() else {"articles": []}


def next_batch(size: int = 3) -> tuple[list[Path], str]:
    """The next `size` readings after the last article. First run: the latest `size`."""
    notes = daily_notes()
    done = ledger()["articles"]
    if not done:
        return notes[-size:], ""
    last = max(a["dates"][-1] for a in done)
    fresh = [p for p in notes if p.name[:10] > last]
    if len(fresh) < size:
        return [], f"only {len(fresh)} new reading(s) since {last}; next article after {size - len(fresh)} more"
    return fresh[:size], ""


def mark_done(article: dict, draft_url: str = "") -> None:
    data = ledger()
    data["articles"] = [a for a in data["articles"] if a["dates"] != article["dates"]]
    data["articles"].append({"dates": article["dates"], "title": article["title"], "draft": draft_url,
                             "at": date.today().isoformat()})
    LEDGER.write_text(json.dumps(data, indent=2))


def resolve(arg: str) -> Path:
    p = VAULT / arg if not Path(arg).is_absolute() else Path(arg)
    if p.exists():
        return p
    hits = sorted((VAULT / "Daily").glob(f"{arg}*.md"))
    if len(hits) != 1:
        sys.exit(f"{len(hits)} Daily notes match {arg!r}")
    return hits[0]


ARTICLES = VAULT / ".substack"          # one folder per article + index.html (git-ignored)


def substack_url() -> str:
    return os.environ.get("SUBSTACK_URL", "https://leeroyashworth.substack.com").rstrip("/")


PAGE_CSS = """
:root{--bg:#faf8f4;--fg:#1c1917;--mute:#78716c;--card:#fff;--line:#e7e5e4;--acc:#2f7d4f}
@media (prefers-color-scheme:dark){:root{--bg:#1c1917;--fg:#f5f5f4;--mute:#a8a29e;--card:#292524;--line:#44403c;--acc:#6ee7a0}}
body{background:var(--bg);color:var(--fg);font:17px/1.65 Georgia,serif;margin:0;padding:24px 16px}
main{max-width:720px;margin:auto} a{color:var(--acc)}
.bar{font:14px system-ui;display:flex;gap:8px;flex-wrap:wrap;align-items:center;margin:8px 0}
.steps{font:14px/1.5 system-ui;background:var(--card);border:1px solid var(--line);border-radius:8px;padding:10px 14px 10px 32px;margin:12px 0 20px}
button{font:600 14px system-ui;background:var(--acc);color:var(--bg);border:0;border-radius:6px;padding:6px 12px;cursor:pointer}
article{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:8px 28px}
blockquote{border-left:3px solid var(--acc);margin:1em 0;padding:.1em 1em;color:var(--mute)}
h1{font-size:1.9em;line-height:1.2;margin:.2em 0} .sub{color:var(--mute);font-style:italic}
li.item{margin:.6em 0} small{color:var(--mute);font-family:system-ui}
"""

COPY_JS = """<script>
function selectCopy(el){const r=document.createRange();r.selectNodeContents(el);const s=getSelection();
 s.removeAllRanges();s.addRange(r);const ok=document.execCommand("copy");s.removeAllRanges();return ok}
async function copyHtml(el){try{await navigator.clipboard.write([new ClipboardItem({"text/html":new Blob([el.innerHTML],{type:"text/html"}),
 "text/plain":new Blob([el.innerText],{type:"text/plain"})})]);return true}catch(_){return selectCopy(el)}}
async function copyText(el){try{await navigator.clipboard.writeText(el.innerText);return true}catch(_){return selectCopy(el)}}
function flash(b,ok){const o=b.textContent;b.textContent=ok?"Copied":"Copy failed";setTimeout(()=>b.textContent=o,1400)}
document.getElementById("cb").onclick=async e=>flash(e.target,await copyHtml(document.getElementById("b")));
document.querySelectorAll("[data-c]").forEach(b=>b.onclick=async()=>flash(b,await copyText(document.getElementById(b.dataset.c))));
</script>"""


def review_page(a: dict) -> str:
    """The article ready to copy into Substack: title, subtitle and formatted body, each one click."""
    e = html.escape
    editor = f"{substack_url()}/publish/post?type=newsletter"
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{e(a["title"])}</title><style>{PAGE_CSS}</style></head>
<body><main>
<p class="bar"><a href="../index.html">← All articles</a> · <small>readings {e(", ".join(a["dates"]))}</small></p>
<ol class="steps">
<li><a href="{e(editor)}" target="_blank" rel="noopener">Open a new Substack post</a> (signed in to your normal browser).</li>
<li><button data-c="t">Copy title</button> and paste it into the post's title.</li>
<li><button data-c="s">Copy subtitle</button> and paste it into the subtitle.</li>
<li><button id="cb">Copy article body</button>, click into the post body and paste (Ctrl+V). Headings, quotes and links come with it.</li>
</ol>
<p><small>You can edit the article below before copying (add an opening line, fix a word).</small></p>
<h1 id="t">{e(a["title"])}</h1><p class="sub" id="s">{e(a["subtitle"])}</p>
<article id="b" contenteditable="true">{a["html"]}</article></main>{COPY_JS}</body></html>"""


def write_index() -> Path:
    """List every article made so far, newest first."""
    rows = []
    for d in sorted((p for p in ARTICLES.glob("*/article.json")), reverse=True):
        a = json.loads(d.read_text(encoding="utf-8"))
        rows.append(f'<li class="item"><a href="{d.parent.name}/review.html">{html.escape(a["title"])}</a><br>'
                    f'<small>{html.escape(a["subtitle"])} · {html.escape(", ".join(a["dates"]))}</small></li>')
    page = (f'<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" '
            f'content="width=device-width,initial-scale=1"><title>Substack articles</title><style>{PAGE_CSS}</style></head>'
            f'<body><main><h1>Substack articles</h1><p><small>One article per three readings. Open one to copy it into '
            f'<a href="{substack_url()}/publish/home">Substack</a>.</small></p><ul>{"".join(rows)}</ul></main></body></html>')
    ARTICLES.mkdir(exist_ok=True)
    (ARTICLES / "index.html").write_text(page, encoding="utf-8")
    return ARTICLES / "index.html"


def main() -> int:
    ap = argparse.ArgumentParser(description="Three Daily readings -> one Substack article.")
    ap.add_argument("--notes", nargs="+", help="note dates or paths (default: the next three un-used)")
    ap.add_argument("--out", help="output folder (default: .substack/<dates>/)")
    ap.add_argument("--mark-done", action="store_true", help="record these readings as used")
    ap.add_argument("--open", action="store_true", help="open the review page")
    args = ap.parse_args()

    if args.notes:
        paths = [resolve(n) for n in args.notes]
    else:
        paths, why = next_batch()
        if not paths:
            print(why)
            return 0
    article = build([Note(p) for p in paths], substack_url())
    out = Path(args.out) if args.out else ARTICLES / f"{article['dates'][0]}_to_{article['dates'][-1]}"
    out.mkdir(parents=True, exist_ok=True)
    (out / "article.html").write_text(article["html"], encoding="utf-8")
    (out / "article.json").write_text(json.dumps(article, indent=2, ensure_ascii=False), encoding="utf-8")
    (out / "review.html").write_text(review_page(article), encoding="utf-8")
    index = write_index()
    if args.mark_done or not args.notes:      # the automatic next batch counts as used once made
        mark_done(article)
    print(json.dumps({k: article[k] for k in ("title", "subtitle", "dates", "tags")}, ensure_ascii=False))
    print(f"article page: {out / 'review.html'}\nall articles: {index}", file=sys.stderr)
    if args.open:
        import subprocess
        subprocess.Popen(["xdg-open", str(out / "review.html")])
    return 0


if __name__ == "__main__":
    sys.exit(main())
