#!/usr/bin/env python3
"""Two-way sync between this vault and the Obsidian vault on an Android phone (over adb).

Uses a three-way comparison against the state recorded at the last sync
(.phone-sync/base.json), so it can tell "changed on the phone" from
"changed on the PC" and "deleted on one side":

  * changed on one side only        -> copied to the other side
  * deleted on one side only        -> deleted on the other (moved to a trash folder, never hard-deleted)
  * changed on both sides           -> text files are merged with `git merge-file`;
                                       if the merge has conflicts, the PC version is kept
                                       and the phone version is saved next to it as
                                       "<name>.phone-conflict-<date>.<ext>" on both sides
  * first sync (no base yet)        -> files on one side only are copied; differing files are conflicts

Usage:
  scripts/phone-sync.py --dry-run     # show what would happen
  scripts/phone-sync.py               # do it
  scripts/phone-sync.py --json        # machine-readable summary (with or without --dry-run)

Env: PHONE_VAULT (default "/sdcard/Obsidian/Vault Desktop"), ANDROID_SERIAL (pick a device).
"""
from __future__ import annotations

import argparse
import datetime as dt
import fnmatch
import hashlib
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

VAULT = Path(__file__).resolve().parent.parent
PHONE = os.environ.get("PHONE_VAULT", "/sdcard/Obsidian/Vault Desktop")
STATE = VAULT / ".phone-sync"
BASE_JSON = STATE / "base.json"
BASE_DIR = STATE / "base"  # copies of text files as of the last sync, for 3-way merges

# Paths never synced (glob patterns against the vault-relative path, or a top-level prefix).
EXCLUDE = [
    ".git/*", ".venv/*", ".cache/*", ".autopost-runs/*", ".phone-sync/*", ".trash/*",
    ".claude/*", ".stfolder/*", ".stversions/*", "dist/*", "site/dist/*",
    "*/__pycache__/*", "__pycache__/*", "*/node_modules/*", "*.pyc",
    ".obsidian/workspace.json", ".obsidian/workspace-mobile.json",
    ".obsidian/plugins/*/.hotreload",
]
TEXT_EXT = {".md", ".canvas", ".base", ".txt", ".json", ".css", ".js", ".yml", ".yaml", ".html", ".py", ".sh"}


def excluded(rel: str) -> bool:
    return any(fnmatch.fnmatch(rel, pat) for pat in EXCLUDE)


def adb(*args: str, capture=True, check=True) -> str:
    r = subprocess.run(["adb", *args], capture_output=capture, text=True)
    if check and r.returncode != 0:
        raise SystemExit(f"adb {' '.join(args)} failed:\n{r.stderr or r.stdout}")
    return r.stdout if capture else ""


def sh(cmd: str) -> str:
    return adb("shell", cmd)


def q(p: str) -> str:
    return shlex.quote(p)


def check_device():
    out = subprocess.run(["adb", "devices"], capture_output=True, text=True).stdout
    devs = [l.split()[0] for l in out.splitlines()[1:] if l.strip().endswith("device")]
    if not devs:
        raise SystemExit("No phone found. Plug it in, unlock it, and make sure USB debugging is allowed (`adb devices`).")
    if len(devs) > 1 and not os.environ.get("ANDROID_SERIAL"):
        raise SystemExit(f"Several devices connected ({', '.join(devs)}); set ANDROID_SERIAL.")
    if sh(f"[ -d {q(PHONE)} ] && echo ok").strip() != "ok":
        raise SystemExit(f"Phone vault not found at {PHONE}")


def md5_file(p: Path) -> str:
    h = hashlib.md5()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def scan_pc() -> dict[str, str]:
    files = {}
    for root, dirs, names in os.walk(VAULT):
        rroot = os.path.relpath(root, VAULT)
        rroot = "" if rroot == "." else rroot + "/"
        dirs[:] = [d for d in dirs if not excluded(f"{rroot}{d}/x")]
        for n in names:
            rel = rroot + n
            p = Path(root) / n
            if p.is_symlink() or excluded(rel):
                continue
            files[rel] = md5_file(p)
    return files


def scan_phone() -> dict[str, str]:
    out = sh(f"cd {q(PHONE)} && find . -type f -print0 | xargs -0 md5sum")
    files = {}
    for line in out.splitlines():
        if not line.strip():
            continue
        h, _, path = line.partition("  ")
        rel = path[2:] if path.startswith("./") else path
        if not excluded(rel):
            files[rel] = h
    return files


def load_base() -> dict[str, str] | None:
    if BASE_JSON.exists():
        return json.loads(BASE_JSON.read_text())
    return None


def plan(pc, ph, base):
    first = base is None
    base = base or {}
    actions = []  # (kind, rel)
    for rel in sorted(set(pc) | set(ph) | set(base)):
        d, p, b = pc.get(rel), ph.get(rel), base.get(rel)
        if d == p:
            continue  # in step (both same, or both gone)
        if first:
            if d and not p:
                actions.append(("push", rel))
            elif p and not d:
                actions.append(("pull", rel))
            else:
                actions.append(("conflict", rel))
            continue
        if d == b:  # only phone changed
            actions.append(("pull", rel) if p else ("delete_pc", rel))
        elif p == b:  # only pc changed
            actions.append(("push", rel) if d else ("delete_phone", rel))
        elif d is None:  # pc deleted, phone edited -> keep phone edit
            actions.append(("pull", rel))
        elif p is None:  # phone deleted, pc edited -> keep pc edit
            actions.append(("push", rel))
        else:
            actions.append(("conflict", rel))
    return actions


def pull(rel: str, dest: Path):
    dest.parent.mkdir(parents=True, exist_ok=True)
    adb("pull", f"{PHONE}/{rel}", str(dest))


def push(rel: str):
    target = f"{PHONE}/{rel}"
    sh(f"mkdir -p {q(os.path.dirname(target))}")
    adb("push", str(VAULT / rel), target)


def conflict_name(rel: str) -> str:
    stem, ext = os.path.splitext(rel)
    return f"{stem}.phone-conflict-{dt.date.today():%Y%m%d}{ext}"


def apply(actions, stamp: str) -> list[dict]:
    results = []
    tmp = Path(tempfile.mkdtemp(prefix="phone-sync-"))
    pc_trash = STATE / "trash" / stamp
    try:
        for kind, rel in actions:
            res = {"action": kind, "path": rel}
            if kind == "pull":
                pull(rel, VAULT / rel)
            elif kind == "push":
                push(rel)
            elif kind == "delete_pc":
                (pc_trash / rel).parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(VAULT / rel), pc_trash / rel)
            elif kind == "delete_phone":
                t = f"{PHONE}/.trash/phone-sync-{stamp}/{rel}"
                sh(f"mkdir -p {q(os.path.dirname(t))} && mv {q(PHONE + '/' + rel)} {q(t)}")
            elif kind == "conflict":
                theirs = tmp / "phone" / rel
                pull(rel, theirs)
                base_copy = BASE_DIR / rel
                merged = False
                if Path(rel).suffix.lower() in TEXT_EXT:
                    ours = VAULT / rel
                    base_file = base_copy if base_copy.exists() else tmp / "empty"
                    base_file.touch(exist_ok=True)
                    work = tmp / "merge" / rel
                    work.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(ours, work)
                    r = subprocess.run(["git", "merge-file", "-q", str(work), str(base_file), str(theirs)])
                    if r.returncode == 0 and base_copy.exists():
                        shutil.copy2(work, ours)
                        push(rel)
                        merged = True
                        res["result"] = "merged"
                if not merged:
                    # Keep the PC version; save the phone version beside it on both sides.
                    if rel.startswith(".obsidian/"):
                        res["result"] = "kept-pc (settings file)"
                    else:
                        cname = conflict_name(rel)
                        shutil.copy2(theirs, VAULT / cname)
                        push(cname)
                        res["result"] = "conflict-copy"
                        res["phone_copy"] = cname
                    push(rel)
            results.append(res)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return results


def save_base(pc: dict[str, str]):
    STATE.mkdir(exist_ok=True)
    BASE_JSON.write_text(json.dumps(pc, indent=0, sort_keys=True))
    if BASE_DIR.exists():
        shutil.rmtree(BASE_DIR)
    for rel in pc:
        if Path(rel).suffix.lower() in TEXT_EXT:
            dst = BASE_DIR / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(VAULT / rel, dst)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    check_device()
    base = load_base()
    pc, ph = scan_pc(), scan_phone()
    actions = plan(pc, ph, base)
    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")

    if args.dry_run:
        results = [{"action": k, "path": r} for k, r in actions]
    else:
        results = apply(actions, stamp)
        # Re-scan and record the synced state; anything still differing stays out of the base.
        pc2, ph2 = scan_pc(), scan_phone()
        save_base({r: h for r, h in pc2.items() if ph2.get(r) == h})

    summary = {
        "dry_run": args.dry_run, "first_sync": base is None, "phone_vault": PHONE,
        "counts": {k: sum(1 for a, _ in actions if a == k) for k in
                   ("pull", "push", "delete_pc", "delete_phone", "conflict")},
        "actions": results,
    }
    if args.json:
        print(json.dumps(summary, indent=2))
        return
    labels = {"pull": "phone → PC", "push": "PC → phone", "delete_pc": "delete on PC (phone deleted it)",
              "delete_phone": "delete on phone (PC deleted it)", "conflict": "changed on both"}
    if not actions:
        print("Already in sync.")
    for r in results:
        extra = f"  [{r['result']}]" if "result" in r else ""
        if "phone_copy" in r:
            extra += f" phone version saved as {r['phone_copy']}"
        print(f"{labels[r['action']]:<34} {r['path']}{extra}")
    c = summary["counts"]
    print(f"\n{'Would sync' if args.dry_run else 'Synced'}: {c['pull']} pulled, {c['push']} pushed, "
          f"{c['delete_pc'] + c['delete_phone']} deleted, {c['conflict']} conflicts.")
    if not args.dry_run and (c["delete_pc"] or c["delete_phone"]):
        print(f"Deleted files went to .phone-sync/trash/{stamp}/ (PC) and .trash/phone-sync-{stamp}/ (phone).")


if __name__ == "__main__":
    sys.exit(main())
