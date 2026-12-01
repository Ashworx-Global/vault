"""Split a Daily note's reflection lines into highlighted-verse quotes and the author's own text.

In the notes a highlighted verse is pasted from Logos as indented lines (tab or spaces,
often with verse numbers like "24       So then…") that end in a citation such as
"(Ga 3:24-26)". The author's reflection follows on the next, unindented line, with no
blank line between, so a plain paragraph renderer runs the two together. Used by the
site build, the Patreon post and the Substack article so all three agree.
"""
from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

VAULT = Path(__file__).resolve().parent.parent
CITE = re.compile(r"\((?:[1-3]\s?)?[A-Z][a-z]+\.?\s\d+:\d+[^)]*\)[.,;]?\s*$")   # "(Ga 3:24-26)" or "(Prov 8:1–3)."
VERSE_NUM = re.compile(r"^\d+\s{2,}")       # "24       So then" -> "So then"


def is_indented(raw: str) -> bool:
    s = raw.strip()
    return raw[:1] in (" ", "\t") and bool(s) and not s.startswith(("- ", "* ", "**", ">"))


def segments(lines: list[str]) -> list[tuple[str, list[str]]]:
    """[("quote", lines) | ("text", lines)] in order. A quote is a run of indented lines that
    ends in a citation, or one unindented line that ends in a citation and starts a block.
    Indented runs with no citation stay text. Blank lines stay in text segments."""
    out: list[tuple[str, list[str]]] = []
    pending: list[str] = []            # indented lines waiting for their citation

    def text(line: str) -> None:
        if out and out[-1][0] == "text":
            out[-1][1].append(line)
        else:
            out.append(("text", [line]))

    def settle() -> None:
        for p in pending:
            text(p)
        pending.clear()

    for raw in lines:
        s = raw.strip()
        if is_indented(raw):
            pending.append(raw)
            if CITE.search(s):
                out.append(("quote", pending[:]))
                pending.clear()
            continue
        settle()
        starts_block = not out or out[-1][0] == "quote" or not out[-1][1][-1].strip()
        if s and CITE.search(s) and len(s) < 400 and starts_block:
            out.append(("quote", [raw]))
        else:
            text(raw)
    settle()
    return out


@lru_cache(maxsize=1)
def bible_words() -> frozenset[str]:
    """Every word in the vault's Bible text (verse pages and [!bible] callouts in Daily notes)."""
    words: set[str] = set()
    for folder in ("Bible", "Daily"):
        for f in (VAULT / folder).glob("*.md"):
            for ln in f.read_text(encoding="utf-8", errors="ignore").splitlines():
                if ln.startswith((">", "**")):       # callout lines and "**12** verse" lines
                    words.update(w.lower() for w in re.findall(r"[A-Za-z’']+", ln))
    return frozenset(words)


def clean_letters(text: str) -> str:
    """Drop Logos cross-reference letters glued to a word ("ropen" -> "open", "hall the idols"
    -> "all the idols"): a lowercase word that never appears in the vault's Bible text,
    while the same word without its first letter does."""
    vocab = bible_words()
    if not vocab:
        return text

    def fix(m):
        w = m.group(0)
        return w[1:] if len(w) > 2 and w not in vocab and w[1:] in vocab else w
    return re.sub(r"\b[a-z][a-z’']+\b", fix, text)


def quote_parts(lines: list[str]) -> tuple[str, str]:
    """(verse text without verse numbers, Logos letters or citation, "Ga 3:24-26")."""
    text = " ".join(VERSE_NUM.sub("", ln.strip()) for ln in lines)
    text = clean_letters(" ".join(text.split()))
    m = CITE.search(text)
    if not m:
        return text, ""
    return text[:m.start()].strip(), m.group(0).strip(" ().,;")
