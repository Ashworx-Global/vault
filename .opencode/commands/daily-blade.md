---
description: Extract a Daily devotional note into linked Bible verse pages with tags, commit and push using this repository's local GPG key, then post it to Patreon through the browser.
---

Run the verse-pages skill workflow against one Daily note in the current
Obsidian vault.

Argument: $ARGUMENTS - a Daily note identifier, for example `2026-10-02` or
`2026-10-02 (When Love Is Lost, Labor Is in Vain)`.

Vault: the current Git worktree (remote `origin`, branch `main`). Run every
command from the repository root.

Steps:

1. **Resolve the note.** Glob `Daily/*$ARGUMENTS*`. If zero or multiple matches, stop and ask the user. Read the note fully, including frontmatter, readings, and reflection, before changing anything.
2. **Ensure harvestable reading links.** The harvester (`.opencode/skills/verse-pages/harvest_verses.py`, run from the vault root) builds reading-block pages from Bible callout headers with any translation label and from markdown links `[ref](url)`. If the note's first lines list readings as plain text with no Bible callouts or `ref.ly` links, prepend one link line in this format:
   `[Eze 3:16-5:17](https://ref.ly/logosres/esv?ref=BibleESV.Eze3.16) * [Rev 2:1-11](https://ref.ly/logosres/esv?ref=BibleESV.Re2.1) * [Job 32:11-22](https://ref.ly/logosres/esv?ref=BibleESV.Job32.11)`
   Use short refs the parser knows (`Eze`, `Rev`, `Zec`, `Ac`, `Mal`, `Job`). NEVER use bare `Re` for Revelation - the parser has no `re` key, so use `Rev` in link text (the URL may keep Logos' own `Re` abbreviation). Report any link line you add.
   Then run `python3 scripts/note_links.py "<note>"`: it fills empty `logos:` / `bible_gateway:` from the reading link. Report what it changed.
3. **Dry-run, then harvest.** Run `python3 .opencode/skills/verse-pages/harvest_verses.py --dry-run "<note>"`, show the planned pages, then run it for real. NEVER overwrite an existing `Bible/` page - report skips.
4. **Refinement pass.** Read each created page and upgrade it to hand-made quality:
   - Tags (all lowercase): keep the book slug; add 2-5 thematic tags drawn from the actual verse content and the daily reflection (for example, `watchman`, `first-love`, `breath-of-god`).
   - Aliases: keep the `Book C:V` resolvable alias; add one thematic Title Case alias (for example, `Watchman To Israel`).
   - Cross-links: append related pages on the backlink line with `·` (block <-> focused pages, sequential passages, for example, `[[Acts 27 v 1-44]]`, `[[Revelation 1 v 1-20]]`).
5. **Daily note frontmatter.** Prepend thematic tags (lowercase) matching the note's threads. `---` MUST be line 1 - if the file starts with blank lines, remove them in the same edit (a leading blank line breaks frontmatter parsing and renders tags as page text).
5b. **Header picture (Gemini painted illustration).** Every note run through this command from 2026-12-06 on gets one header picture: pixel art (PixelLab) until 2026-12-16, a painted illustration from Google Gemini from 2026-12-17 on. Don't backfill older notes unless the user asks. `--no-pixel` in `$ARGUMENTS` skips this step: remove that flag before resolving the note in step 1.
   - Run `python3 scripts/pixel_header.py --dry-run "<note>"` and show the verse reference and prompt it found.
     - It takes the verse from the note's heading (for example `Genesis 1 v 1-2`). If the heading isn't a reference, it uses the first reading callout or link line.
     - The prompt names the passage (Gemini knows the text) and quotes that reading's ESV text from the note when it has been pasted, falling back to the first other translation block. It asks for the people, places and events the passage describes.
     - If the user describes what the picture should show, pass it with `--scene "..."`. `--overlay "verse text"` writes a verse over the bottom of the picture.
   - Then run it for real (one image, roughly US$0.04, 1280x720).
     - It saves `Daily/Pixel-Headers/<note-slug>.png` (the folder keeps its old name) and inserts `![[Daily/Pixel-Headers/<note-slug>.png|Illustration: <Ref>]]` as the first line after the frontmatter.
     - It never adds a second header. If the note already has one, it skips unless you pass `--force`, and `--force` only when the user asks for a new picture.
   - View the PNG with the Read tool. If it contains lettering, doesn't match the passage, or shows anything immodest, tell the user and offer `--force` (optionally with `--scene`). Don't regenerate repeatedly on your own.
   - If it exits because `GEMINI_API_KEY` is not set, or with a 403 or 429 error (bad key, API not enabled, or no quota/billing), report it and carry on without a header. Never ask for the key in chat. The user puts it in the vault's git-ignored `.env` as `GEMINI_API_KEY=...` (from https://aistudio.google.com/apikey). A 404 means the model name has changed: pass a current one with `--gemini-model` (or set `GEMINI_IMAGE_MODEL` in `.env`).
   - `--provider pixellab` still makes the old pixel art (`PIXELLAB_API_KEY`, 400x224, `--model`, `--seed`).
   - Patreon skips the embed line: the picture is uploaded into the post in step 7.
6. **Commit and push.** Stage ONLY the changed `Bible/` and `Daily/` files (including the note's `Daily/Pixel-Headers/` image from step 5b) (never `.obsidian/` editor noise). Confirm `git config --local --get user.signingkey` returns a key and `git config --local --get commit.gpgsign` returns `true`. Commits MUST be GPG-signed with message `vault: harvest verse pages for <YYYY-MM-DD>`. Set `GPG_TTY`, commit explicitly with `-S`, verify with `git log -1 --show-signature`, then `git push origin main`. Do not source a shell profile or modify global Git/GPG configuration: this repository's local `gpg.program` wrapper and signing key are authoritative.
7. **Post to Patreon (browser).** The Patreon API is read-only, so this is done in the user's default browser, which is already signed in. Do this only after step 6's push succeeded. Branch on the platform:
   - **All platforms:** `--no-patreon` in `$ARGUMENTS` skips this step. Remove that flag before resolving the note in step 1. Never publish until title, formatted body, tags, free audience and the note's publish date have each been re-read and confirmed. After Publish, confirm the post on the creator page and report its URL; never retry Publish blindly.
   - **What the post builder adds (all platforms):** a bare-reference note title gets a theme in front (`Formed from the Dust: Genesis 2:3–7`: frontmatter `patreon_title:`, else the first harvested verse page's thematic alias from step 4, else the first tag), so use the JSON `title`, not the note name. The body ends with a question for the comments (frontmatter `question:`, or a default, skipped when the note has its own question section) and a "join free" line. The JSON also has `image`, the header's local PNG path (`null` without a header): upload that file at the top of the body before publishing.
   - **Linux:** skip the Windows and AppleScript flows. Build with
     `python3 scripts/patreon_post.py "<note path>" --out "/tmp/opencode/patreon-<YYYY-MM-DD>" --copy`.
     It writes `post.json` and `post.html`, prints JSON (`title`, `date`,
     `tags`, `image`), and copies only the formatted body as `text/html`.
     Clipboard support requires `wl-copy` (package `wl-clipboard`) in a
     Wayland desktop session or `xclip` in an X11 session. Do not install
     packages or change the desktop environment without permission. If the
     clipboard is unavailable, the files are still saved: open `post.html`
     with `xdg-open` and copy just the rendered body, excluding its title and
     tags. Do not paste raw HTML or the full verse dumps from the callouts.
     Load the `browser` skill before using browser tools. Use an available
     browser connection to the user's signed-in browser; `xdg-open` alone
     does not give browser tools control of that session. If no controllable
     signed-in session is available, stop and report the prepared files for
     manual posting; do not use AppleScript, guess coordinates, or claim
     the post was published.
     Open `https://www.patreon.com/c/ManOfGodSA` (with browser tools, or
     `xdg-open` for manual posting), inspect the actual page controls, and
     click "Create" / "Make a post" / "Make your first post" as shown.
     Fill title from `title`, paste the rich-text body with Ctrl+V, add the
     `tags`, leave the default free audience, and set publish date to `date`.
     Confirm the body retained its linked reading headings, quoted
     reflections, without including the review title or tags.
     If any field, rich-text paste, or requested date cannot be confirmed,
     stop before publishing and report it. Otherwise publish once, confirm
     the resulting post on the creator page, and report its URL.
   - **Windows:** skip the AppleScript flow below, but keep the Patreon intent
     gate (`--no-patreon` in `$ARGUMENTS` skips this step). Run the Patreon
     build exactly as the `patreon-post` command does:
     `pwsh scripts/patreon_post.ps1 "<note path>" -Open -Copy`
     It prints JSON (`title`, `date`, `tags`, `image`), opens the interactive
     `post.html` review page in the default browser and puts the formatted body
     on the clipboard. The article is editable, so click into it, type any extra
     comments the user asks for, then press **Copy post body** and paste
     (Ctrl+V) into the Patreon body editor. Use the review page buttons for the
     other composer fields: title, tags (comma list), publish date.
     Open `https://www.patreon.com/c/ManOfGodSA`, click "Make your first post" /
     "Create" / "Make a post", fill and re-read each field as described, and
     stop and report if any field cannot be confirmed. Skip the AppleScript
     instructions below.
   - **macOS:**
   - Build the post: `python3 scripts/patreon_post.py "<note path>" --out "$TMPDIR/patreon-<YYYY-MM-DD>" --copy`. It prints JSON (`title`, `date`, `tags`, `image`) and puts the formatted body on the clipboard. The body is the intro, then per reading a heading linked to its `[!bible]` BibleGateway link, the quoted verses with their `ref.ly` links, and the user's comments. Do not paste the full verse text from the callouts.
   - Open `https://www.patreon.com/c/ManOfGodSA` in the default browser (`open`; at the time of writing that is Edge) and click "Make your first post" or "Create"/"Make a post", whichever the page shows. Drive the page with AppleScript `execute javascript` (Edge/Chrome need View > Developer > Allow JavaScript from Apple Events). If that is not enabled, stop and tell the user rather than guessing at coordinates.
   - Fill in: title = `title`; body = paste the clipboard (Cmd+V) and check the links and headings survived; "Add tags" = the `tags` list; audience = leave on the default free option and confirm it reads free; "Set publish date" = `date`.
   - Inspect the real DOM for each control before using it, and re-read the field afterwards to confirm it took. If any field cannot be confirmed, stop before publishing and report which one.
   - Click Publish, then confirm the post appears on the creator page. Report the post URL. Never retry Publish blindly: check the creator page first so a post is not duplicated.
   - Skip this step and say so if the user passed no Patreon intent (`--no-patreon` in `$ARGUMENTS`).
8. **Offer a Pinterest pin.** Once the Patreon post has a public URL, offer to run `/pin-post` for the passage with that URL.
