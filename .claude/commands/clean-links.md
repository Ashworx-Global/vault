---
description: Remove pasted footnote and cross-reference links like [i](https://...) from a note, keeping verse numbers as plain text
argument-hint: "[note path] [--check]"
---

Which note: the path in `$ARGUMENTS` if one is given. Otherwise use the note attached as context, or the active note. If none of those exist, use today's note in `Daily/` (a file starting with today's date, YYYY-MM-DD). If that is ambiguous too, ask.

Run `python3 scripts/clean_links.py "<note path>"` (add `--check` if `$ARGUMENTS` contains `--check`, to only count without editing).

The script removes markdown links whose text is a 1–3 letter marker (`[i](http…)`, `[ab](http…)`), `*` or `†`, and turns numeric ones like `[6](http…)` into plain `6`. Ordinary links with real words are left alone.

Afterwards, report how many links were removed, and grep the note for any remaining `](http` links with short or odd text that the script missed, and mention them.
