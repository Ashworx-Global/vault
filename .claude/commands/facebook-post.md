---
description: Post a scripture picture to the Man of God Facebook page, with the verse as text, a link to a Patreon post and a join-free line
argument-hint: "<passage or picture, e.g. genesis-4-9/night> <post url> [verse text]"
---

Post a scripture picture to Facebook: `$ARGUMENTS`

The post URL is the Patreon post people should read. If it is missing, ask for it. Pass it to the script exactly as given; the script adds tracking tags (`utm_...`) that name the site and the picture.

1. **Find or make the picture.** Look in `Resources/Pinterest-Pins/`. If the passage has none, make one by following `.claude/commands/pin.md` (use the user's verse text if they gave it). If they named no style, pick the strongest and say which. If the words and the reference don't match (for example Genesis 4:9 words labelled Genesis 3), use the correct reference and tell the user.
2. **Commit and push the picture.** Commit only that passage's folder: `git add` it, then `git commit -S -m "pins: <passage>" -- Resources/Pinterest-Pins/<folder>`, then `git push origin main`. The user has approved this for these pictures. If `git log origin/main..main` shows any other unpushed commit, name it and ask first.
3. **Prepare the post:** `python3 scripts/pin_post.py <folder>/<style> --link "<post url>" --facebook`. It prints `source` (the public picture), `message` (the verse, its reference, the post link and a join-free line) and `alt_text`. On `ALREADY POSTED`, stop and tell the user.
4. **Ask once before publishing.** Show the picture and the exact message, and name the page: Man Of God South Africa. Wait for a clear yes in chat.
5. **Publish once.** Zapier's Facebook Pages action `facebook_pages_create_page_photo`: page `1401163196413395` (never another page), `source` and `message` exactly as printed. Never use "Create Page Post": it shows only a link.
6. **Check and record.** Read the page's newest post with `facebook_pages_new_post_by_you` and confirm the picture, text and that there is one copy. Then run the step 3 command again with `--done <post id>` and give the user the link. After an error or an unclear result, do this check before any second try, so nothing is posted twice.
