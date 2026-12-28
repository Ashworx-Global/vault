---
description: Make a stunning word-art Pinterest pin (2000x3000) from a Bible passage, with title, description and alt text ready to paste
argument-hint: "<passage> [style | all] [hook \"small top line\"]"
---

Make a Pinterest pin for: `$ARGUMENTS`

1. **Read the verse.** Run `python3 scripts/verse_pin.py "<passage>" --print`. It uses the ESV or NIV text from the matching `Bible/` page, else the public-domain World English Bible. Never type Scripture from memory. If the user pasted their own wording, pass it with `--text "..." --translation ESV`.
2. **If the passage is long** (more than about 330 characters), choose the one or two verses that carry its heart, use that reference instead, and say so.
3. **Choose 2 to 4 phrases to make huge.** Read on their own, from top to bottom, they must say what the verse says. Keep "not", "no" and "don't" with their phrase. Copy them exactly from the printed verse: `--big "be strong|your God"`.
4. **Choose the style** by the verse's mood, unless the user named one: `sunrise` (hope, glory), `olive` (peace, growth), `night` (creation, awe), `arch` (warm, everyday), `poster` (bold, courage), `sea` (storms, trust), `window` (worship, the cross; short verses only). `all` makes every style and a contact sheet.
5. **Hook.** Use the user's small top line if they gave one. Otherwise add a short, honest one (3 to 6 words) that makes a man want to read more. Not clickbait.
6. **Make it:** `python3 scripts/verse_pin.py "<passage>" --big "..." --style <style> --hook "..."`. Add `--link <url>` when the user gives a post to send people to, and `--seed 2` for another arrangement.
7. **Look at the picture** with the Read tool. Check every word against the verse, and that nothing overlaps or is too small to read on a phone. Fix it with different phrases, style or seed.
8. **Finish.** Show the picture, then give the title, description, alt text and link from `pin.txt`. Don't post it from here: `/pin-post <passage> <post url>` publishes it with a clickable link.
