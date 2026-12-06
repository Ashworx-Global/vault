---
description: Two-way sync the vault with the Obsidian vault on the Android phone (over USB/adb), merging changes from both sides
argument-hint: "[--dry-run]"
---

Sync this vault with the copy on the phone (`/sdcard/Obsidian/Vault Desktop`) using `scripts/phone-sync.py`.

1. Run `python3 scripts/phone-sync.py --dry-run` from the vault root.
   - If it says no phone was found, tell the user to plug the phone in, unlock it and allow USB debugging, then stop.
2. Show the user a short summary of the plan: how many files go phone → PC, PC → phone, how many deletions, how many conflicts. List the paths when there are fewer than ~20 per group.
3. If `$ARGUMENTS` contains `--dry-run`, stop here.
4. If the plan deletes any files (on either side), or it is the first sync with more than 20 conflicts, list those and ask the user to confirm before going on. Otherwise go straight on.
5. Run `python3 scripts/phone-sync.py` and report the result.
6. For every `conflict-copy` result (a `*.phone-conflict-<date>.*` file next to the original): show the user a diff between the original (PC version) and the phone copy, and offer to merge them by hand. After merging, write the result to the original, delete the conflict copy on the PC, and run the sync again so the phone gets the merged file and the conflict copy is removed there too (it will show as "delete on phone").
7. Do not commit anything; the user commits vault changes separately.
