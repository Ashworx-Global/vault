---
description: Publish a generated Pinterest pin to https://za.pinterest.com/leeroya0189/ with a clickable link to a Patreon post
argument-hint: "<passage or pin, e.g. genesis-3-9/night> <post url>"
---

Publish a pin to Pinterest: `$ARGUMENTS`

The post URL is where people land when they click the pin. If it is missing, ask for it. Use it exactly as given.

1. **Find or make the pin.** Look in `Resources/Pinterest-Pins/`. If that passage has no pin yet, make one by following `.claude/commands/pin.md`. If there are several styles and the user named none, pick the strongest and say which.
2. **Prepare it:** `python3 scripts/pin_post.py <folder>/<style> --link "<post url>"`. This prints the request body.
   - `NOT PUSHED`: the picture must be on GitHub first. Check `git log origin/main..main` and `git status`. Commit only the pin's files (signed), and include the push in the question in step 4, naming every other unpushed commit it would publish.
   - `ALREADY POSTED`: stop and give the user the existing pin.
3. **Check the account, then choose the board.** With Zapier's Pinterest raw request action, `GET https://api.pinterest.com/v5/user_account`: `username` must be `leeroya0189`. If it is any other account, stop and tell the user. Then use Zapier's Pinterest `list_boards` action (`inspect_zapier_actions` first). If Pinterest is not connected, give the user the connect link and stop. Pick the board that fits; if none clearly does, ask.
4. **Ask once before publishing.** Show the picture, title, description, board and link. Wait for a clear yes in chat.
5. **Publish.** Run Zapier's Pinterest raw request action: method `POST`, url `https://api.pinterest.com/v5/pins`, header `Content-Type: application/json`, fail on errors `true`, and the prepared JSON plus `"board_id"` as the body. Never send it twice: after an unclear result, read the board's newest pins first.
6. **Confirm and record.** Read the response: it must have an `id` and the right `link`. Then run `python3 scripts/pin_post.py <folder>/<style> --link "<post url>" --done <id>` and give the user `https://www.pinterest.com/pin/<id>/`, asking them to click it once to check where it lands.

Do not post more than a few pins a day, and make a new design (`--seed` or another style) rather than repeating the same picture: Pinterest treats repeats as spam.
