---
description: Post a scripture picture to the Man of God LinkedIn page, with the verse as text, a link to a Patreon post and a join-free line
argument-hint: "<passage or picture, e.g. genesis-4-9/night> <post url> [verse text]"
---

Post a scripture picture to LinkedIn: `$ARGUMENTS`

The post URL is the Patreon post people should read. If it is missing, ask for it. Pass it to the script exactly as given; the script adds tracking tags (`utm_...`) that name the site and the picture.

1. **Find or make the picture.** Look in `Resources/Pinterest-Pins/`. If the passage has none, make one by following `.claude/commands/pin.md` (use the user's verse text if they gave it). If they named no style, pick the strongest and say which. If the words and the reference don't match (for example Genesis 4:9 words labelled Genesis 3), use the correct reference and tell the user.
2. **Commit and push the picture.** Commit only that passage's folder: `git add` it, then `git commit -S -m "pins: <passage>" -- Resources/Pinterest-Pins/<folder>`, then `git push origin main`. The user has approved this for these pictures. If `git log origin/main..main` shows any other unpushed commit, name it and ask first.
3. **Prepare the post:** `python3 scripts/pin_post.py <folder>/<style> --link "<post url>" --linkedin`. It prints `source` (the public picture), `message` (the verse, its reference, the post link and a join-free line) and `alt_text`. On `ALREADY POSTED`, stop and tell the user.
4. **Ask once before publishing.** Show the picture and the exact message, and name the page: man-of-god-south-africa (https://www.linkedin.com/company/145498198/). Wait for a clear yes in chat.
5. **Publish once.** Zapier's Buffer action `buffer_add_to_queue`: organizationId `6b048fb3f40982d4de799e92`, channelId `6b0493b58541f09ecb7bc561` (the LinkedIn page, never another channel), method `share_now`, and under `dynamic_properties`: `text` = `message`, `attachment` = `image`, `image` = `source`, `image_alttext` = `alt_text`.
6. **Check and record.** Read `buffer_new_sent_item` for that channel and confirm `status` is `sent`, with the picture and text. Its `service_link` is the LinkedIn address. LinkedIn may shorten the links to lnkd.in. Then run the step 3 command again with `--done <post id>` and give the user the link. After an error or an unclear result, do this check before any second try, so nothing is posted twice.
