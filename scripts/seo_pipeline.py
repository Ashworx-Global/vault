#!/usr/bin/env python3
"""Local SEO pipeline: point it at a vault note and it does the refinement work
that used to need an LLM, then opens a review page you can copy from.

What it does, with no API calls:

  1. Harvests verse pages from the note (the existing verse-pages harvester).
  2. Embeds every vault page (Bible/, Daily/, Blog/) with a small local model and
     keeps the vectors in Postgres/pgvector (VECTOR_DATABASE_URL) or, when that
     is unreachable, in a local cache (.cache/seo-vectors.json).
  3. Suggests tags for the note and each new verse page by voting over the tags
     of the most similar hand-tagged pages (so it reuses your own vocabulary),
     plus frequent names (people, places) from the passage.
  4. Picks a thematic alias for each verse page: the passage phrase closest in
     meaning to the whole passage, in Title Case ("Left Your First Love").
  5. Adds cross-links to neighbouring chapters and the most similar verse pages.
  6. Writes a self-contained review page: SEO title, meta description (same
     formula as scripts/build-site.py), Open Graph / JSON-LD snippets, tags,
     per-page suggestions and the rendered post body, each with a copy button.

Usage (run from the vault root):
  .venv/bin/python scripts/seo_pipeline.py "Daily/2026-11-22 (Counterfeit Gospels).md"
  .venv/bin/python scripts/seo_pipeline.py 2026-11-22 --dry-run      # change nothing
  .venv/bin/python scripts/seo_pipeline.py --eval 40                 # score against your own tags

Options: --dry-run, --no-harvest, --no-open, --copy, --out DIR,
         --backend auto|fastembed|tfidf, --store auto|pg|local, --reindex.

It never removes tags or aliases, never touches a verse page that already has
two or more theme tags, never commits, and never posts anywhere.
"""
from __future__ import annotations

import argparse
import hashlib
import html
import importlib.util
import json
import math
import os
import re
import subprocess
import sys
import tempfile
from collections import Counter, defaultdict
from pathlib import Path

VAULT = Path(__file__).resolve().parent.parent
SITE = "https://manofgod.online"
HARVESTER = VAULT / ".opencode/skills/verse-pages/harvest_verses.py"
CACHE = VAULT / ".cache/seo-vectors.json"
MODEL = os.environ.get("SEO_EMBED_MODEL", "BAAI/bge-small-en-v1.5")
MARKER = "## Harvested verse pages"


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


harvester = _load("harvest_verses", HARVESTER)
patreon = _load("patreon_post", VAULT / "scripts/patreon_post.py")
BOOK_SLUGS = {slug for _, slug in harvester.BOOKS.values()}
BOOK_NAMES = {name.lower() for name, _ in harvester.BOOKS.values()}

STOP = set("""a about above after again against all am an and any are as at be because been
before being below between both but by can could did do does doing down during each few for
from further had has have having he her here hers herself him himself his how i if in into is
it its itself let me more most my myself no nor not of off on once only or other ought our ours
ourselves out over own same she should so some such than that the their theirs them themselves
then there these they this those through to too under until up very was we were what when where
which while who whom why will with would you your yours yourself yourselves shall said says say
unto thee thou thy thine ye hath doth upon also even every one two may might must us yet
behold therefore came come went go gone saying told tell like made make now away things thing""".split())
# Capitalised words that are not useful as name tags.
NAME_STOP = {"son", "man", "news", "amen", "lest", "father", "spirit", "king", "yahweh", "god", "lord", "i", "o", "jesus", "christ", "israel", "then", "now", "but",
             "and", "for", "when", "he", "they", "the", "behold", "therefore", "so", "you", "we",
             "let", "if", "who", "what", "why", "how", "as", "in", "this", "it", "my", "is", "do"}
GENERIC_TAGS = {"verse", "good", "bible", "scripture", "word", "today", "reading"}


# --------------------------------------------------------------------------- notes

def split_frontmatter(text: str) -> tuple[str | None, str]:
    """Return (frontmatter text without the --- lines, body). Leading blank lines are ignored."""
    stripped = text.lstrip("\n")
    m = re.match(r"---\n(.*?)\n---\n?", stripped, re.S)
    if not m:
        return None, text
    return m.group(1), stripped[m.end():]


def fm_list(fm: str | None, key: str) -> list[str]:
    if not fm:
        return []
    out, cur = [], False
    for line in fm.splitlines():
        if re.match(rf"^{key}:\s*$", line):
            cur = True
            continue
        inline = re.match(rf"^{key}:\s*\[(.*)\]\s*$", line)
        if inline:
            return [v.strip().strip("\"'") for v in inline.group(1).split(",") if v.strip()]
        if cur:
            m = re.match(r"^\s*-\s*(.+?)\s*$", line)
            if m:
                out.append(m.group(1).strip("\"'"))
            elif line.strip():
                cur = False
    return out


def fm_add(fm: str, key: str, items: list[str], quote: bool = False, prepend: bool = False) -> str:
    """Add list items under `key:` (creating the key if missing), keeping everything else."""
    if not items:
        return fm
    fmt = (lambda v: f'  - "{v}"') if quote else (lambda v: f"  - {v}")
    lines = fm.splitlines()
    for i, line in enumerate(lines):
        if re.match(rf"^{key}:\s*$", line):
            j = i + 1
            while j < len(lines) and re.match(r"^\s*-\s", lines[j]):
                j += 1
            at = i + 1 if prepend else j
            return "\n".join(lines[:at] + [fmt(v) for v in items] + lines[at:])
    return "\n".join([f"{key}:"] + [fmt(v) for v in items] + lines) if key == "tags" else \
        "\n".join(lines + [f"{key}:"] + [fmt(v) for v in items])


def note_text(path: Path, body: str) -> str:
    """Text that carries the page's meaning: the author's words and the verse text."""
    body = body.split(MARKER)[0]
    body = re.sub(r"%%.*?%%", " ", body, flags=re.S)
    keep = []
    for line in body.splitlines():
        s = line.strip()
        if re.match(r">\s*\[!bible\]", s) or s in (">", "> ---", "---") or re.fullmatch(r">\s*\d+", s):
            continue
        if re.fullmatch(r"(\[\[[^\]]+\]\]\s*[·\s]*)+", s):  # backlink lines
            continue
        s = re.sub(r"^>\s*\[\[[^\]|]*\|\d+\]\]\.\s*", "", s)   # > [[Book C#^V|V]]. text
        s = re.sub(r"\*\*\d+\*\*\s*", "", s)                   # **9** text
        s = re.sub(r"\[\[[^\]|]*\|([^\]]*)\]\]", r"\1", s)
        s = re.sub(r"\[\[([^\]]*)\]\]", r"\1", s)
        s = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", s)
        s = re.sub(r"[#>*_`]+", " ", s)
        if s.strip():
            keep.append(s.strip())
    return "\n".join(keep)


def reflection_text(body: str) -> str:
    """Only the author's own lines of a daily note (no verse dumps)."""
    body = body.split(MARKER)[0]
    out, in_callout = [], False
    for line in body.splitlines():
        if re.match(r">\s*\[!bible\]", line):
            in_callout = True
            continue
        if in_callout:
            if line.startswith(">"):
                continue
            in_callout = False
            if "%%>" in line:
                continue
        out.append(line)
    return note_text(Path(), "\n".join(out))


class Doc:
    def __init__(self, path: Path):
        self.path = path
        self.rel = path.relative_to(VAULT).as_posix() if path.is_relative_to(VAULT) else str(path)
        self.kind = path.parent.name.lower()
        raw = path.read_text(encoding="utf-8")
        self.fm, self.body = split_frontmatter(raw)
        self.tags = [t.lower() for t in fm_list(self.fm, "tags")]
        self.aliases = fm_list(self.fm, "aliases")
        if self.kind == "daily":   # the author's voice: title (twice) + reflection, no verse dumps
            title = re.sub(r"^\d{4}-\d{2}-\d{2}\s*", "", path.stem).strip("() ")
            self.text = f"{title}. {title}.\n" + reflection_text(self.body)
        else:
            self.text = note_text(path, self.body)
        self.hash = hashlib.sha1((MODEL + self.text).encode()).hexdigest()[:16]
        self.vec = None

    @property
    def name(self) -> str:
        return self.path.stem

    @property
    def theme_tags(self) -> list[str]:
        return [t for t in self.tags if t not in BOOK_SLUGS and t not in GENERIC_TAGS]


def load_corpus() -> list[Doc]:
    docs = []
    for folder in ("Bible", "Daily", "Blog"):
        for p in sorted((VAULT / folder).glob("*.md")):
            if not p.name.startswith("_"):
                docs.append(Doc(p))
    return docs


# --------------------------------------------------------------------------- vectors

def tokenize(text: str) -> list[str]:
    return [w for w in re.findall(r"[a-z][a-z'’-]+", text.lower()) if w not in STOP and len(w) > 2]


class TfidfBackend:
    """Zero-dependency fallback: sparse TF-IDF vectors (works before anything is installed)."""
    name = "tfidf"
    floor = 0.12

    def fit(self, texts: list[str]):
        df = Counter()
        for t in texts:
            df.update(set(tokenize(t)))
        n = len(texts)
        self.idf = {w: math.log((1 + n) / (1 + c)) + 1 for w, c in df.items()}

    def embed(self, texts: list[str]) -> list[dict]:
        out = []
        for t in texts:
            tf = Counter(tokenize(t))
            v = {w: (1 + math.log(c)) * self.idf.get(w, 1.0) for w, c in tf.items()}
            norm = math.sqrt(sum(x * x for x in v.values())) or 1.0
            out.append({w: x / norm for w, x in v.items()})
        return out


class FastEmbedBackend:
    """Small ONNX sentence-embedding model on the CPU (no GPU, no torch)."""
    name = MODEL
    floor = 0.80

    def __init__(self):
        from fastembed import TextEmbedding  # noqa: import here so tfidf works without it
        self.model = TextEmbedding(MODEL, threads=os.cpu_count())

    def fit(self, texts):
        pass

    def embed(self, texts: list[str]) -> list[list[float]]:
        return [v.tolist() for v in self.model.embed(texts, batch_size=16)]


def cos(a, b) -> float:
    if isinstance(a, dict):
        if len(a) > len(b):
            a, b = b, a
        return sum(x * b.get(w, 0.0) for w, x in a.items())
    return sum(x * y for x, y in zip(a, b))  # fastembed vectors are unit length


class LocalStore:
    name = "local cache"

    def __init__(self):
        self.data = json.loads(CACHE.read_text()) if CACHE.exists() else {}

    def get(self, doc: Doc):
        e = self.data.get(doc.rel)
        return e["vec"] if e and e["hash"] == doc.hash else None

    def put(self, docs: list[Doc]):
        for d in docs:
            self.data[d.rel] = {"hash": d.hash, "kind": d.kind, "vec": [round(x, 5) for x in d.vec]}

    def close(self, keep: set[str]):
        self.data = {k: v for k, v in self.data.items() if k in keep}
        CACHE.parent.mkdir(exist_ok=True)
        CACHE.write_text(json.dumps(self.data))


class PgStore:
    """pgvector table in the database named by VECTOR_DATABASE_URL."""
    name = "pgvector"

    def __init__(self, dim: int):
        import psycopg
        self.conn = psycopg.connect(os.environ["VECTOR_DATABASE_URL"], connect_timeout=4, autocommit=True)
        with self.conn.cursor() as c:
            c.execute("CREATE EXTENSION IF NOT EXISTS vector")
            c.execute(f"""CREATE TABLE IF NOT EXISTS vault_seo_vectors (
                path text PRIMARY KEY, kind text, hash text, tags text[], embedding vector({dim}))""")
            c.execute("SELECT path, hash, embedding::text FROM vault_seo_vectors")
            self.rows = {p: (h, e) for p, h, e in c.fetchall()}

    def get(self, doc: Doc):
        row = self.rows.get(doc.rel)
        return json.loads(row[1]) if row and row[0] == doc.hash else None

    def put(self, docs: list[Doc]):
        with self.conn.cursor() as c:
            for d in docs:
                c.execute("""INSERT INTO vault_seo_vectors (path, kind, hash, tags, embedding)
                             VALUES (%s, %s, %s, %s, %s::vector)
                             ON CONFLICT (path) DO UPDATE SET kind=EXCLUDED.kind, hash=EXCLUDED.hash,
                             tags=EXCLUDED.tags, embedding=EXCLUDED.embedding""",
                          (d.rel, d.kind, d.hash, d.tags, json.dumps(d.vec)))

    def close(self, keep: set[str]):
        with self.conn.cursor() as c:
            c.execute("DELETE FROM vault_seo_vectors WHERE NOT (path = ANY(%s))", (list(keep),))
        self.conn.close()


def pick_backend(choice: str):
    if choice in ("auto", "fastembed"):
        try:
            return FastEmbedBackend()
        except ImportError:
            if choice == "fastembed":
                sys.exit("fastembed is not installed: python3 -m venv .venv && "
                         ".venv/bin/pip install -r scripts/requirements-seo.txt")
            print("note: fastembed not installed, using the TF-IDF fallback", file=sys.stderr)
    return TfidfBackend()


def pick_store(choice: str, dim: int):
    if choice in ("auto", "pg") and os.environ.get("VECTOR_DATABASE_URL"):
        try:
            return PgStore(dim)
        except Exception as exc:  # unreachable server, missing driver, no extension
            if choice == "pg":
                sys.exit(f"pgvector store unavailable: {exc}")
            print(f"note: pgvector unavailable ({type(exc).__name__}: {str(exc).strip()[:120]}); "
                  "using the local cache", file=sys.stderr)
    return LocalStore()


def index(docs: list[Doc], backend, store_choice: str, reindex: bool) -> str:
    """Give every doc a vector, embedding only new or changed pages."""
    backend.fit([d.text for d in docs])
    if isinstance(backend, TfidfBackend):
        for d, v in zip(docs, backend.embed([d.text for d in docs])):
            d.vec = v
        return "in memory (TF-IDF)"
    dim = len(backend.embed(["probe"])[0])
    store = pick_store(store_choice, dim)
    todo = []
    for d in docs:
        d.vec = None if reindex else store.get(d)
        if d.vec is None:
            todo.append(d)
    if todo:
        print(f"embedding {len(todo)} page(s) with {backend.name} ...", file=sys.stderr)
        for d, v in zip(todo, backend.embed([d.text for d in todo])):
            d.vec = v
        store.put(todo)
    store.close({d.rel for d in docs})
    return store.name


# --------------------------------------------------------------------------- suggestions

def neighbours(doc: Doc, docs: list[Doc], kinds=("bible", "daily", "blog"), k: int = 15,
               exclude: set[str] = frozenset()):
    scored = [(cos(doc.vec, d.vec), d) for d in docs
              if d.rel != doc.rel and d.kind in kinds and d.rel not in exclude]
    scored.sort(key=lambda x: -x[0])
    return scored[:k]


def tag_df(docs: list[Doc]) -> Counter:
    return Counter(t for d in docs for t in set(d.theme_tags))


def name_candidates(text: str) -> Counter:
    """Proper nouns repeated in the passage (Jehu, Jezebel, Zerubbabel)."""
    names = Counter()
    for m in re.finditer(r"(?<![.!?“\"]\s)(?<!^)\b([A-Z][a-z]{2,})\b", text, re.M):
        w = m.group(1).lower()
        if w not in NAME_STOP and w not in STOP and w not in BOOK_NAMES and w not in GENERIC_TAGS:
            names[w] += 1
    return Counter({w: c for w, c in names.items() if c >= 2})


TAG_CACHE = VAULT / ".cache/seo-tags.json"
# Scoring weights (tuned with --eval against the vault's hand-made tags).
W = {"zs": 0.2, "literal": 0.2, "hint": 1.2, "df": 0.3, "k": 30}


def tag_vectors(docs: list[Doc], backend) -> dict:
    """One vector per tag in the vault vocabulary, from its words ("son-of-man" -> "son of man")."""
    vocab = sorted({t for d in docs for t in d.theme_tags})
    dense = not isinstance(backend, TfidfBackend)
    cache = json.loads(TAG_CACHE.read_text()) if dense and TAG_CACHE.exists() else {}
    cache = cache if cache.get("_model") == MODEL else {"_model": MODEL}
    todo = [t for t in vocab if t not in cache]
    if todo:
        for t, v in zip(todo, backend.embed([t.replace("-", " ") for t in todo])):
            cache[t] = v if not dense else [round(x, 5) for x in v]
        if dense:
            TAG_CACHE.parent.mkdir(exist_ok=True)
            TAG_CACHE.write_text(json.dumps(cache))
    return {t: cache[t] for t in vocab}


def suggest_tags(doc: Doc, docs: list[Doc], df: Counter, n: int, tagvecs: dict, hint_tags=(),
                 exclude=frozenset(), kinds=("bible",), df_power: float | None = None):
    """Rank vault tags for `doc`: what similar pages are tagged + how close the tag's meaning is
    to the page + whether the page literally says it + the source note's own threads."""
    vote = defaultdict(float)
    for sim, d in neighbours(doc, docs, kinds=kinds, k=W["k"], exclude=exclude):
        for t in d.theme_tags:
            vote[t] += max(sim, 0) ** 3
    top = max(vote.values(), default=1.0) or 1.0
    zs = {t: cos(doc.vec, v) for t, v in tagvecs.items()}
    ordered = sorted(zs.values())
    lo, hi = ordered[len(ordered) // 2] if ordered else 0, ordered[-1] if ordered else 1
    flat = " " + " ".join(re.findall(r"[a-z]+", doc.text.lower().replace("’", "").replace("'", ""))) + " "
    hints = set(hint_tags)
    scores = {}
    for t in set(vote) | set(zs) | hints:
        z = max(0.0, (zs.get(t, lo) - lo) / ((hi - lo) or 1))
        s = vote.get(t, 0) / top + W["zs"] * z ** 2
        phrase = t.replace("-", " ")
        if f" {phrase} " in flat or f" {phrase}s " in flat:
            s += W["literal"]                              # the page actually says it
        if t in hints:
            s += W["hint"] * z ** 2                        # the note's thread, if it fits this passage
        scores[t] = s / math.log(3 + df.get(t, 0)) ** (W["df"] if df_power is None else df_power)   # prefer specific over common
    ranked = [t for t, _ in sorted(scores.items(), key=lambda x: -x[1]) if t not in doc.tags]
    names = [w for w, _ in name_candidates(doc.text).most_common(2) if w not in doc.tags and w not in ranked[:n]]
    picked = ranked[: max(n - min(len(names), 1), 1)] + names[:1]
    return picked[:n]


def key_phrases(doc: Doc, backend, k: int, tagvecs: dict, skip: set[str]) -> list[str]:
    """New, specific tags from the author's own words (KeyBERT-style): short phrases whose
    meaning is closest to the whole note, kept diverse. A phrase that means the same as an
    existing vault tag becomes that tag, so topic pages stay consistent."""
    counts = Counter()
    for clause in re.split(r"[.,;:!?“”\"()’‘—–\n]+", doc.text):
        words = [w.lower() for w in re.findall(r"[A-Za-z][a-z]+", clause)]
        for size in (1, 2, 3):
            for i in range(len(words) - size + 1):
                g = words[i:i + size]
                if g[0] in STOP or g[-1] in STOP or g[0] in NAME_STOP or g[-1] in NAME_STOP:
                    continue
                if any(w in STOP and w not in ("of", "by", "with") for w in g[1:-1]):
                    continue
                if min(len(w) for w in (g[0], g[-1])) < 4:
                    continue
                counts[" ".join(g)] += 1
    cands = [c for c, _ in counts.most_common(500)]
    if not cands:
        return []
    vecs = backend.embed(cands)
    scored = sorted(((cos(doc.vec, v) + 0.02 * min(counts[c], 3) - 0.04 * (" " not in c), c, v)
                     for c, v in zip(cands, vecs)), key=lambda x: -x[0])
    out, used, chosen = [], set(), []
    for _, c, v in scored:
        if set(c.split()) & used or any(cos(v, w) > 0.85 for w in chosen):
            continue
        near = max(((cos(v, tv), t) for t, tv in tagvecs.items()), default=(0, ""))
        tag = near[1] if near[0] >= 0.9 else c.replace(" ", "-")
        if tag in skip or tag in out or tag in GENERIC_TAGS:
            continue
        out.append(tag)
        used |= set(c.split())
        chosen.append(v)
        if len(out) >= k:
            break
    return out


def title_case(phrase: str) -> str:
    small = {"a", "an", "and", "as", "at", "but", "by", "for", "in", "of", "on", "or", "the", "to", "with"}
    words = phrase.split()
    return " ".join(w if any(c.isupper() for c in w[1:]) else
                    (w.lower() if 0 < i < len(words) - 1 and w.lower() in small else w[:1].upper() + w[1:])
                    for i, w in enumerate(words))


def phrase_candidates(text: str) -> list[str]:
    out = set()
    for clause in re.split(r"[.,;:!?“”\"()’‘—–\n]+|\s-\s", text):
        words = re.findall(r"[A-Za-z][A-Za-z'’-]*", clause)
        for size in range(2, 6):
            for i in range(len(words) - size + 1):
                gram = words[i:i + size]
                lo = [w.lower() for w in gram]
                if lo[0] in STOP - {"the", "a", "he", "who"} or lo[-1] in STOP or lo[-1] in NAME_STOP:
                    continue
                if sum(w not in STOP for w in lo) < 1 + (size > 3):
                    continue
                out.add(" ".join(gram))
    return sorted(out)


def suggest_alias(doc: Doc, backend, tags: list[str]) -> str:
    cands = phrase_candidates(doc.text)[:400]
    if not cands:
        return ""
    vecs = backend.embed(cands)
    tagwords = {p for t in tags for p in t.split("-")}
    best, best_s = "", -1.0
    for c, v in zip(cands, vecs):
        lo = [w.lower() for w in c.split()]
        s = cos(doc.vec, v) + 0.03 * sum(w in tagwords for w in lo) - 0.015 * max(len(lo) - 4, 0)
        if s > best_s:
            best, best_s = c, s
    return title_case(best)


def related_links(doc: Doc, docs: list[Doc], backend, already: set[str]) -> list[str]:
    book, chap, _ = parse_name(doc.name)
    links = []
    if book:
        for delta in (-1, 1):
            for d in docs:
                b, c, _ = parse_name(d.name)
                if d.kind == "bible" and b == book and c == chap + delta and d.name not in already:
                    links.append(d.name)
                    break
    for sim, d in neighbours(doc, docs, kinds=("bible",), k=6):
        if sim >= backend.floor and d.name not in already and d.name not in links and parse_name(d.name)[0] != book:
            links.append(d.name)
        if len(links) >= 2 + (not book):
            break
    return links


def parse_name(name: str):
    m = re.match(r"^(.*?) (\d+) v (.+)$", name)
    return (m.group(1), int(m.group(2)), m.group(3)) if m else (None, 0, "")


# --------------------------------------------------------------------------- applying

def apply_verse(doc: Doc, tags: list[str], alias: str, links: list[str]) -> None:
    fm = doc.fm or ""
    fm = fm_add(fm, "tags", tags)
    if alias and alias not in doc.aliases:
        fm = fm_add(fm, "aliases", [alias], quote=True)
    body = doc.body
    if links:
        lines = body.split("\n")
        for i, line in enumerate(lines):
            if line.strip():
                if line.strip().startswith("[["):
                    lines[i] = line.rstrip() + "".join(f" · [[{l}]]" for l in links)
                else:
                    lines.insert(i, " · ".join(f"[[{l}]]" for l in links))
                break
        body = "\n".join(lines)
    doc.path.write_text(f"---\n{fm}\n---\n{body}", encoding="utf-8")


def apply_note(doc: Doc, tags: list[str]) -> None:
    fm = fm_add(doc.fm or "tags:", "tags", tags, prepend=True)
    doc.path.write_text(f"---\n{fm}\n---\n{doc.body.lstrip(chr(10)) if doc.fm is None else doc.body}",
                        encoding="utf-8")


# --------------------------------------------------------------------------- SEO + review page

def seo_for_daily(doc: Doc, tags: list[str]) -> dict:
    """Mirror build-site.py's title and description so the review shows what the site will print."""
    stem = doc.name
    date = stem[:10]
    title = re.sub(r"^\d{4}-\d{2}-\d{2}\s*", "", stem).strip("() ").strip()
    topics = [t.replace("-", " ") for t in tags[:4]]
    topics = [t[:1].upper() + t[1:] for t in topics if t.lower() != title.lower()]
    title_tag = f"{title}: {topics[0]}" if topics and len(title) + len(topics[0]) + 2 <= 33 else title
    desc = (f"Daily Bible reading for {date}: {title}. Reflections on {', '.join(topics[:3])} and links to cited verse pages."
            if topics else f"Daily Bible reading for {date}: {title}. Scripture reflections, encouragement, and links to cited verse pages.")
    if len(desc) > 160 and desc.endswith(" and links to cited verse pages."):
        desc = desc.removesuffix(" and links to cited verse pages.") + "."
    url = f"{SITE}/daily/{patreon.slugify(stem)}/"
    # The author's words only: skip reading headings ("2 Kings 9:30–10:36") and quoted verses "(Ga 1:10)".
    own = [ln for ln in reflection_text(doc.body).splitlines()
           if not re.search(r"\d+:\d+[–\-\d]*\)?\s*$", ln.strip())]
    excerpt = " ".join(" ".join(own).split())
    return {"title": title, "date": date, "title_tag": f"{title_tag} | Man of God Daily Readings",
            "description": desc, "url": url, "excerpt": excerpt}


def review_html(seo: dict, tags: list[str], verse_rows: list[dict], post_body: str,
                related: list[tuple[float, Doc]], meta: dict) -> str:
    e = html.escape
    keywords = ", ".join(tags)
    head = "\n".join([
        f'<title>{e(seo["title_tag"])}</title>',
        f'<meta name="description" content="{e(seo["description"])}">',
        f'<meta name="keywords" content="{e(keywords)}">',
        f'<link rel="canonical" href="{e(seo["url"])}">',
        '<meta property="og:type" content="article">',
        f'<meta property="og:title" content="{e(seo["title"])}">',
        f'<meta property="og:description" content="{e(seo["description"])}">',
        f'<meta property="og:url" content="{e(seo["url"])}">',
        '<meta name="twitter:card" content="summary_large_image">',
        f'<meta name="twitter:title" content="{e(seo["title"])}">',
        f'<meta name="twitter:description" content="{e(seo["description"])}">',
    ])
    jsonld = json.dumps({"@context": "https://schema.org", "@type": "Article", "headline": seo["title"],
                         "description": seo["description"], "url": seo["url"], "mainEntityOfPage": seo["url"],
                         "datePublished": seo["date"], "inLanguage": "en", "keywords": tags,
                         "author": {"@type": "Organization", "name": "Man of God"}}, indent=2, ensure_ascii=False)
    hashtags = " ".join("#" + t.replace("-", "") for t in tags)
    social = f'{seo["title"]}\n\n{seo["excerpt"][:220].rsplit(" ", 1)[0]}…\n\n{seo["url"]}\n\n{hashtags}'

    def field(label, value, pre=False, note=""):
        i = abs(hash(label)) % 10**8
        tag = "pre" if pre else "div"
        return (f'<div class="field"><div class="row"><b>{e(label)}</b>{note}'
                f'<button data-copy="f{i}">Copy</button></div><{tag} id="f{i}" class="val">{e(value)}</{tag}></div>')

    rows = "".join(
        f'<tr><td>{e(r["name"])}</td><td>{e(r["status"])}</td><td>{e(", ".join(r["tags"]))}</td>'
        f'<td>{e(", ".join(r["new_tags"])) or "–"}</td><td>{e(r["alias"]) or "–"}</td>'
        f'<td>{e(" · ".join(r["links"])) or "–"}</td></tr>' for r in verse_rows)
    rel = "".join(f'<li><a href="{SITE}/daily/{patreon.slugify(d.name)}/">{e(d.name)}</a> '
                  f'<small>{s:.2f}</small></li>' for s, d in related)
    dlen = len(seo["description"])
    dnote = f' <small class="{"ok" if 120 <= dlen <= 160 else "warn"}">{dlen} chars</small>'
    tlen = len(seo["title_tag"])
    tnote = f' <small class="{"ok" if tlen <= 60 else "warn"}">{tlen} chars</small>'
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Review: {e(seo["title"])}</title>
<style>
:root{{--bg:#faf8f4;--fg:#1c1917;--mute:#78716c;--card:#fff;--line:#e7e5e4;--acc:#2f7d4f;--warn:#b45309}}
@media (prefers-color-scheme:dark){{:root{{--bg:#1c1917;--fg:#f5f5f4;--mute:#a8a29e;--card:#292524;--line:#44403c;--acc:#6ee7a0;--warn:#fbbf24}}}}
body{{background:var(--bg);color:var(--fg);font:16px/1.55 system-ui,sans-serif;margin:0;padding:24px 16px}}
main{{max-width:960px;margin:auto}} h1{{margin:.2em 0}} h2{{margin-top:2em;border-bottom:1px solid var(--line);padding-bottom:.3em}}
.meta{{color:var(--mute);font-size:.9em}} .field{{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:10px 12px;margin:10px 0}}
.row{{display:flex;gap:8px;align-items:center}} .row button{{margin-left:auto}}
.val{{margin-top:6px;white-space:pre-wrap;word-break:break-word;font-size:.95em}} pre.val{{font-size:.8em;overflow:auto}}
button{{background:var(--acc);color:var(--bg);border:0;border-radius:6px;padding:5px 12px;cursor:pointer;font-weight:600}}
.ok{{color:var(--acc)}} .warn{{color:var(--warn)}} table{{border-collapse:collapse;width:100%;font-size:.88em}}
td,th{{border-bottom:1px solid var(--line);padding:6px;text-align:left;vertical-align:top}} .wrap{{overflow-x:auto}}
article{{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:8px 20px}} article h1{{font-size:1.3em}}
a{{color:var(--acc)}} small{{color:var(--mute)}}
</style></head><body><main>
<p class="meta">Local SEO review · {e(meta["backend"])} · vectors: {e(meta["store"])} · {e(meta["mode"])}</p>
<h1>{e(seo["title"])}</h1><p class="meta">{e(seo["date"])} · <a href="{e(seo["url"])}">{e(seo["url"])}</a></p>

<h2>Post</h2>
<div class="row"><span class="meta">The body is editable: add comments here, then copy it as rich text.</span>
<button id="copybody">Copy post body</button></div>
<article id="body" contenteditable="true">{post_body}</article>
{field("Post title", seo["title"])}
{field("Tags (comma list)", keywords)}
{field("Site link", seo["url"])}
{field("Publish date", seo["date"])}
{field("Social post (plain text)", social, pre=True)}

<h2>Search and AI discovery</h2>
<p class="meta">Title and description use the same formula as scripts/build-site.py, so this is what the site will print.</p>
{field("Title tag", seo["title_tag"], note=tnote)}
{field("Meta description", seo["description"], note=dnote)}
{field("Head tags (meta, Open Graph, Twitter)", head, pre=True)}
{field("JSON-LD", f'<script type="application/ld+json">{jsonld}</script>', pre=True)}

<h2>Verse pages</h2>
<div class="wrap"><table><tr><th>Page</th><th>Status</th><th>Tags</th><th>Added tags</th><th>Alias</th><th>Added links</th></tr>{rows}</table></div>

<h2>Related readings</h2><ul>{rel}</ul>
</main><script>
async function copyHtml(el){{const h=el.innerHTML,t=el.innerText;
 try{{await navigator.clipboard.write([new ClipboardItem({{"text/html":new Blob([h],{{type:"text/html"}}),"text/plain":new Blob([t],{{type:"text/plain"}})}})]);return true}}
 catch(_){{const r=document.createRange();r.selectNodeContents(el);const s=getSelection();s.removeAllRanges();s.addRange(r);const ok=document.execCommand("copy");s.removeAllRanges();return ok}}}}
function flash(b,ok){{const o=b.textContent;b.textContent=ok?"Copied":"Copy failed";setTimeout(()=>b.textContent=o,1200)}}
document.getElementById("copybody").onclick=async e=>flash(e.target,await copyHtml(document.getElementById("body")));
document.querySelectorAll("[data-copy]").forEach(b=>b.onclick=async()=>{{const t=document.getElementById(b.dataset.copy).innerText;
 try{{await navigator.clipboard.writeText(t);flash(b,true)}}catch(_){{flash(b,false)}}}});
</script></body></html>"""


# --------------------------------------------------------------------------- main

def resolve_note(arg: str) -> Path:
    p = Path(arg)
    if not p.is_absolute():
        p = VAULT / p
    if p.exists():
        return p
    hits = sorted((VAULT / "Daily").glob(f"*{arg}*.md"))
    if len(hits) != 1:
        sys.exit(f"{'No' if not hits else 'Several'} Daily notes match {arg!r}" +
                 "".join(f"\n  {h.name}" for h in hits))
    return hits[0]


def harvested_pages(note_body: str) -> list[str]:
    section = note_body.split(MARKER, 1)
    return re.findall(r"\[\[([^\]|]+)\]\]", section[1]) if len(section) > 1 else []


def source_note(d: Doc) -> str:
    m = re.search(r"\[\[(\d{4}-\d{2}-\d{2}[^\]|]*)", d.body)
    return m.group(1) if m else ""


def evaluate(n: int, backend_choice: str, store_choice: str, use_hints: bool = True) -> None:
    """Hide the theme tags of the n most recently changed verse pages and see how many come back."""
    docs = load_corpus()
    backend = pick_backend(backend_choice)
    store = index(docs, backend, store_choice, False)
    tagged = [d for d in docs if d.kind == "bible" and len(d.theme_tags) >= 2]
    tagged.sort(key=lambda d: d.path.stat().st_mtime, reverse=True)
    df = tag_df(docs)
    tagvecs = tag_vectors(docs, backend)
    hits = total = found = 0
    for d in tagged[:n]:
        truth = set(d.theme_tags)
        saved = d.tags
        d.tags = [t for t in d.tags if t not in truth]
        src = source_note(d)
        siblings = {o.rel for o in tagged if src and source_note(o) == src}
        note = next((o for o in docs if o.kind == "daily" and o.name == src), None)
        hints = note.theme_tags if note and use_hints else ()
        guess = suggest_tags(d, docs, df, len(truth), tagvecs, hint_tags=hints, exclude=siblings)
        d.tags = saved
        hits += len(truth & set(guess))
        total += len(guess)
        found += len(truth)
        print(f"{d.name:32} truth={sorted(truth)}\n{'':32} guess={guess}")
    print(f"\n{backend.name} via {store}: precision {hits / max(total, 1):.0%}, recall {hits / max(found, 1):.0%} "
          f"over {min(n, len(tagged))} pages (exact tag matches only; near-synonyms count as misses)")


def main() -> int:
    ap = argparse.ArgumentParser(description="Local (no-LLM) SEO pipeline for one vault note.")
    ap.add_argument("note", nargs="?", help="Daily note path or date, e.g. 2026-11-22")
    ap.add_argument("--dry-run", action="store_true", help="change no vault files")
    ap.add_argument("--no-harvest", action="store_true", help="skip the verse-page harvester")
    ap.add_argument("--no-open", action="store_true", help="do not open the review page")
    ap.add_argument("--copy", action="store_true", help="also put the post body on the clipboard")
    ap.add_argument("--out", help="output folder (default: a temp folder)")
    ap.add_argument("--backend", default="auto", choices=["auto", "fastembed", "tfidf"])
    ap.add_argument("--store", default="auto", choices=["auto", "pg", "local"])
    ap.add_argument("--reindex", action="store_true", help="re-embed every page")
    ap.add_argument("--no-hints", action="store_true", help="--eval without the source note's tags")
    ap.add_argument("--eval", type=int, metavar="N", help="score tag suggestions on N hand-tagged pages")
    args = ap.parse_args()

    if args.eval:
        evaluate(args.eval, args.backend, args.store, not args.no_hints)
        return 0
    if not args.note:
        ap.error("give a note path or date")

    note_path = resolve_note(args.note)
    if not args.no_harvest:
        # Note first: the harvester reads its first non-flag argument as the note.
        cmd = [sys.executable, str(HARVESTER), str(note_path), "--vault", str(VAULT)] + (["--dry-run"] if args.dry_run else [])
        res = subprocess.run(cmd, cwd=VAULT, capture_output=True, text=True)
        print(res.stdout.rstrip(), file=sys.stderr)
        if res.returncode:
            print(res.stderr, file=sys.stderr)
            return res.returncode

    docs = load_corpus()
    by_rel = {d.rel: d for d in docs}
    note = by_rel.get(note_path.relative_to(VAULT).as_posix()) or Doc(note_path)
    backend = pick_backend(args.backend)
    store = index(docs, backend, args.store, args.reindex)
    df = tag_df(docs)
    tagvecs = tag_vectors(docs, backend)
    by_name = {d.name: d for d in docs if d.kind == "bible"}

    # The note first (from its title and reflection), then its tags guide the verse pages.
    added_note_tags = []
    if len(note.theme_tags) < 3:
        want = 5 - len(note.theme_tags)
        vocab = suggest_tags(note, docs, df, want, tagvecs, kinds=("daily", "blog"), df_power=1.0)
        fresh = key_phrases(note, backend, 2, tagvecs, skip=set(note.tags))
        added_note_tags = list(dict.fromkeys(fresh + vocab))[:want]   # specific first: they lead the description
        if not args.dry_run:
            apply_note(note, added_note_tags)
    tags = added_note_tags + note.theme_tags

    verse_rows = []
    note_tags_hint = tags
    for name in harvested_pages(note.body):
        d = by_name.get(name)
        if not d:
            verse_rows.append({"name": name, "status": "not created yet", "tags": [], "new_tags": [],
                               "alias": "", "links": []})
            continue
        row = {"name": name, "tags": d.tags, "new_tags": [], "alias": "", "links": []}
        if len(d.theme_tags) >= 2:
            row["status"] = "already refined"
        else:
            row["status"] = "refined" if not args.dry_run else "suggested"
            row["new_tags"] = suggest_tags(d, docs, df, 4 - len(d.theme_tags), tagvecs, hint_tags=note_tags_hint)
            has_theme_alias = any(not re.search(r"\d+:\d+", a) for a in d.aliases)
            row["alias"] = "" if has_theme_alias else suggest_alias(d, backend, d.theme_tags + row["new_tags"])
            already = set(re.findall(r"\[\[([^\]|#]+)", d.body))
            row["links"] = related_links(d, docs, backend, already | {name})
            if not args.dry_run:
                apply_verse(d, row["new_tags"], row["alias"], row["links"])
        verse_rows.append(row)


    seo = seo_for_daily(note, tags)
    post_body = patreon.build_body(note.body)
    post_body += f'\n<p>Read it on the site: <a href="{seo["url"]}">{seo["url"]}</a></p>'
    related = neighbours(note, docs, kinds=("daily",), k=5)
    out = Path(args.out) if args.out else Path(tempfile.gettempdir()) / f"seo-{seo['date']}"
    out.mkdir(parents=True, exist_ok=True)
    meta = {"backend": backend.name, "store": store, "mode": "dry run (no files changed)" if args.dry_run else "applied"}
    (out / "review.html").write_text(review_html(seo, tags, verse_rows, post_body, related, meta), encoding="utf-8")
    plan = {**seo, "tags": tags, "added_note_tags": added_note_tags, "verse_pages": verse_rows, **meta}
    (out / "plan.json").write_text(json.dumps(plan, indent=2, ensure_ascii=False), encoding="utf-8")

    print(json.dumps({k: plan[k] for k in ("title", "date", "tags", "url", "description")}, ensure_ascii=False))
    for r in verse_rows:
        print(f"  {r['status']:16} {r['name']}  +tags {r['new_tags']}  alias {r['alias']!r}  +links {r['links']}",
              file=sys.stderr)
    print(f"review page: {out / 'review.html'}", file=sys.stderr)
    if args.copy:
        try:
            patreon.copy_html(post_body)
        except Exception as exc:
            print(f"clipboard copy failed: {exc}", file=sys.stderr)
    if not args.no_open:
        subprocess.Popen(["xdg-open", str(out / "review.html")], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return 0


if __name__ == "__main__":
    sys.exit(main())
