---
description: Two-way sync the vault with the Obsidian vault on the Android phone and/or tablet (over USB/adb), merging changes from both sides
argument-hint: "[--dry-run] [--device SERIAL]"
---

Sync this vault with every connected Android device (phone, tablet) using `scripts/phone-sync.py`. The PC is the hub: each device is synced with the PC in turn, and each device keeps its own last-sync record in `.phone-sync/<serial>/`, so devices can be synced in any order. On each device the vault lives at `/sdcard/Obsidian/Vault Desktop` (unless `.phone-sync/devices.json` overrides it).

1. Run `python3 scripts/phone-sync.py --dry-run` from the vault root (add `--device SERIAL` if `$ARGUMENTS` has one).
   - If it says no device was found (or one is waiting for Allow), tell the user to plug the device in, unlock it and allow USB debugging, then stop.
2. Show the user a short summary per device: how many files go device → PC, PC → device, how many deletions, how many conflicts. List the paths when there are fewer than ~20 per group. A device with an empty vault just gets the whole vault copied; say so in one line.
3. If `$ARGUMENTS` contains `--dry-run`, stop here.
4. If the plan deletes any files (on either side), or a first sync has more than 20 conflicts, list those and ask the user to confirm before going on. Otherwise go straight on.
5. Run `python3 scripts/phone-sync.py` (with the same `--device` if given) and report the result.
6. For every `conflict-copy` result (a `*.phone-conflict-<date>.*` or `*.tablet-conflict-<date>.*` file next to the original): show the user a diff between the original (PC version) and the device copy, and offer to merge them by hand. After merging, write the result to the original, delete the conflict copy on the PC, and run the sync again so the device gets the merged file and the conflict copy is removed there too (it shows as "delete on <device>").
7. If more than one device is connected and the PC received changes from a later device in the run, run the sync once more so the earlier devices get them too.
8. Do not commit anything; the user commits vault changes separately.
