#!/usr/bin/env python3
"""Daily share kit: one page with the reading's tall image and ready-to-paste text for a
WhatsApp Channel, WhatsApp Status and Facebook groups (links tagged per channel so
GoatCounter shows what each brings in).

  ./scripts/share-kit.sh                 # latest Daily note, opens the page
  ./scripts/share-kit.sh 2026-11-26      # a given day
  python3 scripts/share_kit.py 2026-11-26 --no-open

Writes .share/<date>/index.html (+ pin.jpg). Nothing is posted: you paste it yourself.
"""
from __future__ import annotations

import argparse
import base64
import html
import importlib.util
import json
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
VAULT = HERE.parent
OUT = VAULT / ".share"
SITE = "https://manofgod.online"
PATREON_JOIN = "https://www.patreon.com/c/ManOfGodSA/membership"

sys.path.insert(0, str(HERE))
import quote_blocks  # noqa: E402

_spec = importlib.util.spec_from_file_location("build_site", HERE / "build-site.py")
bs = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(bs)


def resolve(arg: str | None) -> Path:
    notes = sorted((VAULT / "Daily").glob("20??-??-??*.md"))
    if not arg:
        return notes[-1]
    p = Path(arg)
    if p.is_file():
        return p.resolve()
    hits = [n for n in notes if n.name.startswith(arg) or arg in n.stem]
    if len(hits) != 1:
        sys.exit(f"need exactly one Daily note for {arg!r}, found {len(hits)}")
    return hits[0]


def utm(url: str, source: str) -> str:
    return f"{url}?utm_source={source}&utm_medium=social&utm_campaign=daily-reading"


def reflection_excerpt(body: str, limit: int = 260) -> str:
    """The author's first reflection paragraph (not verse callouts, quotes or headings)."""
    lines = []
    for ln in body.split("## Harvested verse pages")[0].splitlines():
        s = ln.strip()
        if s.startswith((">", "#", "%%", "[[")) or re.fullmatch(r"(\[\[[^\]]+\]\]\s*)+", s or "x"):
            lines.append("")
            continue
        lines.append(ln)
    for kind, seg in quote_blocks.segments(lines):
        if kind != "text":
            continue
        for para in "\n".join(seg).split("\n\n"):
            text = " ".join(para.split())
            text = re.sub(r"\*\*|==|\*|_(?=\w)|(?<=\w)_", "", text)
            if len(text) > 60:
                return text if len(text) <= limit else text[:limit].rsplit(" ", 1)[0].rstrip(",;:") + "…"
    return ""


def build(note: Path) -> Path:
    fm, body = bs.split_frontmatter(note.read_text(encoding="utf-8"))
    m = re.match(r"(\d{4}-\d{2}-\d{2})", note.stem)
    date = m.group(1) if m else ""
    title = re.sub(r"^\d{4}-\d{2}-\d{2}\s*", "", note.stem).strip("() ")
    url = f"{SITE}/daily/{bs.slugify(note.stem)}/"
    question = bs.daily_question(body)
    quotes = [quote_blocks.quote_parts(seg) for k, seg in quote_blocks.segments(body.splitlines()) if k == "quote"]
    verse, ref = (quotes[0][0].strip("“”"), quotes[0][1]) if quotes else ("", "")
    excerpt = reflection_excerpt(body)
    tags = [t for t in fm.get("tags", [])][:3]

    out = OUT / date
    out.mkdir(parents=True, exist_ok=True)
    pic = bs.scripture_image_for(body)
    from datetime import datetime
    when = datetime.strptime(date, "%Y-%m-%d").strftime("%-d %b %Y") if date else ""
    pin_text = question or (f"“{verse}” — {ref}" if verse else "")
    pin = out / "pin.jpg"
    if not bs.make_pin_image(pin, title, when, pin_text, pic):
        sys.exit("could not draw the image (is Pillow installed?)")

    wa_channel = "\n".join(x for x in [
        f"*{title}*",
        "",
        f"_“{verse}”_ — {ref}" if verse else "",
        "" if verse else None,
        excerpt,
        "",
        f"*Today's question:* {question}" if question else None,
        "" if question else None,
        f"Read today's reading: {utm(url, 'whatsapp')}",
        f"Join free on Patreon for every reading and the discussion: {PATREON_JOIN}?utm_source=whatsapp&utm_medium=social&utm_campaign=daily-reading",
    ] if x is not None).replace("\n\n\n", "\n\n").strip()

    wa_status = f"{title}: {question or verse}\n{utm(url, 'whatsapp-status')}"

    fb_group = "\n\n".join(x for x in [
        question or (f"“{verse}” ({ref})" if verse else title),
        excerpt,
        (f"“{verse}” ({ref})" if verse and question else ""),
        f"I wrote more on this in today's reading, \"{title}\": {utm(url, 'facebook-group')}",
        "What do you think?" if not question else "",
        " ".join("#" + re.sub(r"[^a-z0-9]", "", t.lower()) for t in tags),
    ] if x)

    img_b64 = base64.b64encode(pin.read_bytes()).decode()
    blocks = [("WhatsApp Channel", "Paste into your channel, then attach the image.", wa_channel),
              ("WhatsApp Status", "Short: post the image as a Status and paste this as its caption.", wa_status),
              ("Facebook group", "Starts with the question so people answer it in the group. Attach the image.", fb_group)]
    cards = "".join(
        f'<section><h2>{html.escape(name)}</h2><p class="hint">{html.escape(hint)}</p>'
        f'<textarea id="t{i}" rows="{min(14, text.count(chr(10)) + 3)}">{html.escape(text)}</textarea>'
        f'<button data-copy="t{i}">Copy {html.escape(name)} text</button></section>'
        for i, (name, hint, text) in enumerate(blocks))
    page = f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>Share kit · {html.escape(title)}</title>
<style>
:root{{--bg:#faf7f2;--ink:#1c1917;--muted:#57534e;--gold:#b8923f;--card:#fff;--line:#e7e2d9}}
@media (prefers-color-scheme:dark){{:root{{--bg:#171412;--ink:#f5f0e6;--muted:#a8a29e;--card:#221e1b;--line:#3a3430}}}}
body{{margin:0;background:var(--bg);color:var(--ink);font:16px/1.5 system-ui,sans-serif}}
main{{max-width:1080px;margin:0 auto;padding:24px 16px;display:grid;gap:24px;grid-template-columns:minmax(0,360px) minmax(0,1fr)}}
@media (max-width:760px){{main{{grid-template-columns:1fr}}}}
h1{{font:700 1.6rem/1.2 Georgia,serif;margin:0 0 4px}} h2{{font-size:1.05rem;margin:0}}
.hint{{color:var(--muted);margin:2px 0 8px;font-size:.9rem}}
img{{width:100%;border-radius:10px;border:1px solid var(--line)}}
section{{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:16px;margin-bottom:16px}}
textarea{{width:100%;box-sizing:border-box;font:15px/1.45 system-ui,sans-serif;padding:10px;border:1px solid var(--line);border-radius:8px;background:var(--bg);color:var(--ink);resize:vertical}}
button,a.btn{{display:inline-block;margin:8px 8px 0 0;padding:9px 14px;border-radius:999px;border:0;background:var(--gold);color:#1c1917;font-weight:600;cursor:pointer;text-decoration:none;font-size:.95rem}}
a.alt{{background:transparent;border:1px solid var(--gold);color:var(--ink)}}
.ok{{background:#3f8f5a!important;color:#fff!important}}
</style></head><body><main>
<div><h1>{html.escape(title)}</h1><p class="hint">{html.escape(when)} · <a href="{html.escape(url)}" target="_blank" rel="noopener">open the reading</a></p>
<img id="pin" src="data:image/jpeg;base64,{img_b64}" alt="Share image for {html.escape(title)}">
<button id="copyimg">Copy image</button><a class="btn alt" download="{html.escape(date)}-share.jpg" href="data:image/jpeg;base64,{img_b64}">Download image</a>
<p class="hint">Then open <a href="https://web.whatsapp.com/" target="_blank" rel="noopener">WhatsApp Web</a> or <a href="https://www.facebook.com/groups/feed/" target="_blank" rel="noopener">your Facebook groups</a>.</p></div>
<div>{cards}</div>
</main><script>
function done(b,label){{const t=b.textContent;b.textContent=label;b.classList.add('ok');setTimeout(()=>{{b.textContent=t;b.classList.remove('ok')}},1600)}}
document.querySelectorAll('[data-copy]').forEach(b=>b.addEventListener('click',async()=>{{
  const ta=document.getElementById(b.dataset.copy);
  try{{await navigator.clipboard.writeText(ta.value)}}catch(e){{ta.select();document.execCommand('copy')}}
  done(b,'Copied')}}));
document.getElementById('copyimg').addEventListener('click',async e=>{{
  const b=e.currentTarget,img=document.getElementById('pin'),c=document.createElement('canvas');
  c.width=img.naturalWidth;c.height=img.naturalHeight;c.getContext('2d').drawImage(img,0,0);
  try{{const blob=await new Promise(r=>c.toBlob(r,'image/png'));
    await navigator.clipboard.write([new ClipboardItem({{'image/png':blob}})]);done(b,'Image copied')}}
  catch(err){{done(b,'Use Download instead')}}}});
</script></body></html>"""
    (out / "index.html").write_text(page, encoding="utf-8")
    (out / "share.json").write_text(json.dumps({"title": title, "url": url, "whatsapp_channel": wa_channel,
                                                 "whatsapp_status": wa_status, "facebook_group": fb_group},
                                                ensure_ascii=False, indent=2), encoding="utf-8")
    return out / "index.html"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("note", nargs="?", help="Daily note date or path (default: the latest)")
    ap.add_argument("--no-open", action="store_true")
    args = ap.parse_args()
    page = build(resolve(args.note))
    print(page)
    if not args.no_open:
        subprocess.Popen(["xdg-open", str(page)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return 0


if __name__ == "__main__":
    sys.exit(main())
