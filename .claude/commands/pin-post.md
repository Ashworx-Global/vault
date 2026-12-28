---
description: Publish a word-art pin to Pinterest (manofgodsa) with a clickable link to a Patreon post
argument-hint: "<passage or pin, e.g. genesis-3-9/night> <post url>"
---

Publish a pin to Pinterest: `$ARGUMENTS`

The post URL is where people land when they click the pin. If it is missing, ask for it. Use it exactly as given.

1. **Find or make the pin.** Look in `Resources/Pinterest-Pins/`. If that passage has no pin yet, make one by following `.claude/commands/pin.md`. If there are several styles and the user named none, pick the strongest and say which.
2. **Prepare it:** `python3 scripts/pin_post.py <folder>/<style> --link "<post url>"`. This prints the request body.
   - `NOT PUSHED`: commit only that passage's folder (signed, `git commit -S -m "pins: <passage>" -- Resources/Pinterest-Pins/<folder>`) and run `git push origin main`. The user has approved this for pin pictures. If `git log origin/main..main` shows any other unpushed commit, name it and ask first.
   - `ALREADY POSTED`: stop and give the user the existing pin.
3. **Check the account, then choose the board.** With Zapier's Pinterest raw request action, `GET https://api.pinterest.com/v5/user_account`: `username` must be `manofgodsa`. If it is any other account, stop and tell the user. Then use Zapier's Pinterest `list_boards` action (`inspect_zapier_actions` first). If Pinterest is not connected, give the user the connect link and stop. Pick the board that fits; if none clearly does, ask.
4. **Ask once before publishing.** Show the picture, title, description, board and link. Wait for a clear yes in chat.
5. **Publish.** Run Zapier's Pinterest raw request action: method `POST`, url `https://api.pinterest.com/v5/pins`, header `Content-Type: application/json`, fail on errors `true`, and the prepared JSON plus `"board_id"` as the body. Never send it twice: after an unclear result, read the board's newest pins first. On a `throttling` error, wait at least 5 minutes, check the board, and try once more. If it is still refused, stop: give the user the picture, title, description and link to post by hand, or offer to try again later.
6. **Confirm and record.** Read the response: it must have an `id` and the right `link`. Then run `python3 scripts/pin_post.py <folder>/<style> --link "<post url>" --done <id>` and give the user `https://www.pinterest.com/pin/<id>/`, asking them to click it once to check where it lands.

Do not post more than a few pins a day, and make a new design (`--seed` or another style) rather than repeating the same picture: Pinterest treats repeats as spam.

The same picture can go to Facebook with `/facebook-post` and LinkedIn with `/linkedin-post`.
