---
description: Publish a word-art pin to Pinterest (manofgodsa) with a clickable link to a Patreon post
argument-hint: "<passage or pin, e.g. genesis-3-9/night> <post url>"
---

Publish a pin to Pinterest: `$ARGUMENTS`

The post URL is where people land when they click the pin. If it is missing, ask for it. Pass it to the script exactly as given; the script changes it to the same post's `patreon.com` address (Pinterest refused `manofgod.online` links on 2026-12-28) and adds tracking tags (`utm_...`).

1. **Find or make the pin.** Look in `Resources/Pinterest-Pins/`. If that passage has no pin yet, make one by following `.claude/commands/pin.md`. If there are several styles and the user named none, pick the strongest and say which.
2. **Prepare it:** `python3 scripts/pin_post.py <folder>/<style> --link "<post url>"`. This prints `title`, `description`, `alt_text`, `link` and `image`.
   - `NOT PUSHED`: commit only that passage's folder (signed, `git commit -S -m "pins: <passage>" -- Resources/Pinterest-Pins/<folder>`) and run `git push origin main`. The user has approved this for pin pictures. If `git log origin/main..main` shows any other unpushed commit, name it and ask first.
   - `ALREADY POSTED`: stop and give the user the existing pin.
3. **Choose the board.** "Daily reading" (`6b328046e38f60e7b6df0098`) for scripture pins; "Game Collaberation" (`6b328047e38f60e7b6df0099`) only if the user asks.
4. **Ask once before publishing.** Show the picture, title, description, board and the exact link. Wait for a clear yes in chat.
5. **Publish once.** Zapier's Buffer action `buffer_add_to_queue` (`inspect_zapier_actions` first; if Buffer is not connected, give the user the connect link and stop): organizationId `6b048fb3f40982d4de799e92`, channelId `6b328045ff36e1dda2138528` (Pinterest, manofgodsa), method `share_now`, and under `dynamic_properties`: `text` = `description`, `attachment` = `image`, `image` = `image`, `image_alttext` = `alt_text`, `pin_subprofile` = the board id, `pin_title` = `title`, `pin_source_url` = `link`.
6. **Check and record.** Read `buffer_new_sent_item` for that channel: `status` must be `sent`, and `service_update_id` is the pin id. Then run the step 2 command again with `--done <pin id>` and give the user `https://www.pinterest.com/pin/<pin id>/`, asking them to click it once to check where it lands.
   - After an error or an unclear result, read `buffer_new_queue_item` for that channel before anything else: Buffer keeps a failed pin in its queue. Never send a second one while it is there. Tell the user what the error says and that they can fix or delete it at https://publish.buffer.com/channels/6b328045ff36e1dda2138528/schedule.

Do not post more than a few pins a day, and make a new design (`--seed` or another style) rather than repeating the same picture: Pinterest treats repeats as spam.

The same picture can go to Facebook with `/facebook-post` and LinkedIn with `/linkedin-post`.
