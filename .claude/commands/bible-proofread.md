---
description: Check and fix the English and grammar of a Bible study note, leaving Scripture quotations, Greek, Hebrew and other languages untouched, and flagging doubtful original-language claims
argument-hint: "[note path] [--check]"
---

Load the `bible-study-proofread` skill and follow it.

Which note: the path in `$ARGUMENTS` if one is given. Otherwise use the note attached as context, or the active note. If none of those exist, use today's note in `Daily/` (a file starting with today's date, YYYY-MM-DD). If that is ambiguous too, ask.

If `$ARGUMENTS` contains `--check`, only report suggested changes and make no edits. Otherwise apply the English fixes with the Edit tool, so they show as a diff, and then give the report the skill describes.
