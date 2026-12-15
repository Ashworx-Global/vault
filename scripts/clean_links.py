#!/usr/bin/env python3
"""Remove pasted footnote / cross-reference links (e.g. Logos, BibleGateway) from a note.

  [i](https://...)   -> removed entirely   (1-3 letter footnote/cross-ref markers)
  [6](https://...)   -> 6                  (verse/chapter numbers keep their text)

Usage: clean_links.py NOTE.md [--check]
"""
import re
import sys

LINK = re.compile(r"\[([A-Za-z]{1,3}|\d{1,3}|\*|†)\]\((https?://[^)\s]*)\)")


def clean(text):
    count = 0

    def repl(m):
        nonlocal count
        count += 1
        label = m.group(1)
        return label if label.isdigit() else ""

    return LINK.sub(repl, text), count


def main():
    args = [a for a in sys.argv[1:] if a != "--check"]
    if len(args) != 1:
        sys.exit(__doc__)
    path = args[0]
    with open(path, encoding="utf-8") as f:
        text = f.read()
    new, n = clean(text)
    if "--check" in sys.argv:
        print(f"{n} link(s) would be removed from {path}")
        return
    if n:
        with open(path, "w", encoding="utf-8") as f:
            f.write(new)
    print(f"Removed {n} link(s) from {path}")


if __name__ == "__main__":
    main()
