#!/usr/bin/env python3
"""Two-way sync between this vault and the Obsidian vault on Android devices (phone, tablet, ...) over adb.

The PC is the hub: each connected device is synced with the PC in turn, so an edit made
on the phone reaches the tablet on the tablet's next sync.

Each device has its own record of the state at its last sync (.phone-sync/<serial>/base.json),
so the script can tell "changed on the device" from "changed on the PC" and "deleted on one side":

  * changed on one side only        -> copied to the other side
  * deleted on one side only        -> deleted on the other (moved to a trash folder, never hard-deleted)
  * changed on both sides           -> text files are merged with `git merge-file`;
                                       if the merge has conflicts, the PC version is kept
                                       and the device version is saved next to it as
                                       "<name>.<phone|tablet>-conflict-<date>.<ext>" on both sides
  * first sync (no record yet)      -> files on one side only are copied; differing files are conflicts.
                                       An empty or missing device vault gets the whole vault copied over.

Usage:
  scripts/phone-sync.py --dry-run          # show what would happen, for every connected device
  scripts/phone-sync.py                    # do it
  scripts/phone-sync.py --device SERIAL    # only this device (serial from `adb devices`)
  scripts/phone-sync.py --json             # machine-readable summary

Device vault location: "/sdcard/Obsidian/Vault Desktop" unless .phone-sync/devices.json says otherwise:
  {"<serial>": {"path": "/sdcard/Documents/Vault"}}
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
import tarfile
import tempfile
from dataclasses import dataclass
from pathlib import Path

VAULT = Path(__file__).resolve().parent.parent
STATE = VAULT / ".phone-sync"
DEVICES_JSON = STATE / "devices.json"
DEFAULT_PATH = "/sdcard/Obsidian/Vault Desktop"
BULK_PUSH = 40  # push this many files or more as one tar archive instead of one by one

# Paths never synced (glob patterns against the vault-relative path).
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


def q(p: str) -> str:
    return shlex.quote(p)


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


@dataclass
class Device:
    serial: str
    path: str
    model: str
    label: str  # "phone" or "tablet"

    @property
    def state(self) -> Path:
        return STATE / self.serial

    @property
    def base_json(self) -> Path:
        return self.state / "base.json"

    @property
    def base_dir(self) -> Path:  # copies of text files as of the last sync, for 3-way merges
        return self.state / "base"

    def adb(self, *args: str) -> str:
        r = subprocess.run(["adb", "-s", self.serial, *args], capture_output=True, text=True)
        if r.returncode != 0:
            raise SystemExit(f"[{self.model}] adb {' '.join(args)} failed:\n{r.stderr or r.stdout}")
        return r.stdout

    def sh(self, cmd: str) -> str:
        return self.adb("shell", cmd)

    def scan(self) -> dict[str, str]:
        if self.sh(f"[ -d {q(self.path)} ] && echo ok || echo no").strip() != "ok":
            return {}
        out = self.sh(f"cd {q(self.path)} && find . -type f -print0 | xargs -0 md5sum")
        files = {}
        for line in out.splitlines():
            if not line.strip():
                continue
            h, _, path = line.partition("  ")
            rel = path[2:] if path.startswith("./") else path
            if not excluded(rel):
                files[rel] = h
        return files

    def pull(self, rel: str, dest: Path):
        dest.parent.mkdir(parents=True, exist_ok=True)
        self.adb("pull", f"{self.path}/{rel}", str(dest))

    def push(self, rel: str):
        target = f"{self.path}/{rel}"
        self.sh(f"mkdir -p {q(os.path.dirname(target))}")
        self.adb("push", str(VAULT / rel), target)

    def push_many(self, rels: list[str]):
        if len(rels) < BULK_PUSH:
            for rel in rels:
                self.push(rel)
            return
        with tempfile.TemporaryDirectory(prefix="phone-sync-") as tmp:
            tar_path = Path(tmp) / "push.tar"
            with tarfile.open(tar_path, "w") as tar:
                for rel in rels:
                    tar.add(VAULT / rel, arcname=rel)
            remote = f"/sdcard/Download/.phone-sync-{os.getpid()}.tar"
            self.adb("push", str(tar_path), remote)
            self.sh(f"mkdir -p {q(self.path)} && tar -xf {q(remote)} -C {q(self.path)}; rm -f {q(remote)}")

    def load_base(self) -> dict[str, str] | None:
        return json.loads(self.base_json.read_text()) if self.base_json.exists() else None

    def save_base(self, synced: dict[str, str]):
        self.state.mkdir(parents=True, exist_ok=True)
        self.base_json.write_text(json.dumps(synced, indent=0, sort_keys=True))
        if self.base_dir.exists():
            shutil.rmtree(self.base_dir)
        for rel in synced:
            if Path(rel).suffix.lower() in TEXT_EXT:
                dst = self.base_dir / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(VAULT / rel, dst)


def smallest_width_dp(serial: str) -> float:
    """Android's own phone/tablet line: 600dp or wider is a tablet. (ro.build.characteristics
    is unreliable: some Samsung phones report "tablet".)"""
    def nums(cmd: str) -> list[str]:
        out = subprocess.run(["adb", "-s", serial, "shell", cmd], capture_output=True, text=True).stdout
        return [l.split(":")[-1].strip() for l in out.splitlines() if ":" in l]
    try:
        w, h = map(int, nums("wm size")[-1].split("x"))
        density = int(nums("wm density")[-1])
        return min(w, h) * 160 / density
    except (IndexError, ValueError):
        return 0


def connected_devices(only: str | None) -> list[Device]:
    out = subprocess.run(["adb", "devices"], capture_output=True, text=True).stdout
    lines = [l.split() for l in out.splitlines() if len(l.split()) == 2 and not l.startswith("List")]
    unauthorized = [l[0] for l in lines if l[1] == "unauthorized"]
    serials = [l[0] for l in lines if l[1] == "device"]
    if only:
        serials = [s for s in serials if s == only]
    if not serials:
        msg = "No device found. Plug it in, unlock it, and make sure USB debugging is allowed (`adb devices`)."
        if unauthorized:
            msg += f"\nWaiting for you to tap Allow on: {', '.join(unauthorized)}"
        raise SystemExit(msg)
    config = json.loads(DEVICES_JSON.read_text()) if DEVICES_JSON.exists() else {}
    devices = []
    for s in serials:
        def prop(name: str) -> str:
            return subprocess.run(["adb", "-s", s, "shell", "getprop", name],
                                  capture_output=True, text=True).stdout.strip()
        label = "tablet" if smallest_width_dp(s) >= 600 else "phone"
        devices.append(Device(serial=s, path=config.get(s, {}).get("path", DEFAULT_PATH),
                              model=prop("ro.product.model") or s, label=label))
    return devices


def plan(pc, dev, base):
    first = base is None
    base = base or {}
    actions = []  # (kind, rel)
    for rel in sorted(set(pc) | set(dev) | set(base)):
        d, p, b = pc.get(rel), dev.get(rel), base.get(rel)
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
        if d == b:  # only the device changed
            actions.append(("pull", rel) if p else ("delete_pc", rel))
        elif p == b:  # only the PC changed
            actions.append(("push", rel) if d else ("delete_device", rel))
        elif d is None:  # PC deleted, device edited -> keep the edit
            actions.append(("pull", rel))
        elif p is None:  # device deleted, PC edited -> keep the edit
            actions.append(("push", rel))
        else:
            actions.append(("conflict", rel))
    return actions


def conflict_name(rel: str, label: str) -> str:
    stem, ext = os.path.splitext(rel)
    return f"{stem}.{label}-conflict-{dt.date.today():%Y%m%d}{ext}"


def apply(dev: Device, actions, stamp: str) -> list[dict]:
    results = []
    tmp = Path(tempfile.mkdtemp(prefix="phone-sync-"))
    pc_trash = dev.state / "trash" / stamp
    try:
        pushes = [rel for kind, rel in actions if kind == "push"]
        dev.push_many(pushes)
        for kind, rel in actions:
            res = {"action": kind, "path": rel}
            if kind == "pull":
                dev.pull(rel, VAULT / rel)
            elif kind == "delete_pc":
                (pc_trash / rel).parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(VAULT / rel), pc_trash / rel)
            elif kind == "delete_device":
                t = f"{dev.path}/.trash/phone-sync-{stamp}/{rel}"
                dev.sh(f"mkdir -p {q(os.path.dirname(t))} && mv {q(dev.path + '/' + rel)} {q(t)}")
            elif kind == "conflict":
                theirs = tmp / "device" / rel
                dev.pull(rel, theirs)
                base_copy = dev.base_dir / rel
                merged = False
                if Path(rel).suffix.lower() in TEXT_EXT and base_copy.exists():
                    work = tmp / "merge" / rel
                    work.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(VAULT / rel, work)
                    r = subprocess.run(["git", "merge-file", "-q", str(work), str(base_copy), str(theirs)])
                    if r.returncode == 0:
                        shutil.copy2(work, VAULT / rel)
                        merged = True
                        res["result"] = "merged"
                if not merged:
                    # Keep the PC version; save the device version beside it on both sides.
                    if rel.startswith(".obsidian/"):
                        res["result"] = "kept-pc (settings file)"
                    else:
                        cname = conflict_name(rel, dev.label)
                        shutil.copy2(theirs, VAULT / cname)
                        dev.push(cname)
                        res["result"] = "conflict-copy"
                        res["device_copy"] = cname
                dev.push(rel)
            results.append(res)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return results


LABELS = {"pull": "{d} → PC", "push": "PC → {d}", "delete_pc": "delete on PC ({d} deleted it)",
          "delete_device": "delete on {d} (PC deleted it)", "conflict": "changed on both"}
KINDS = ("pull", "push", "delete_pc", "delete_device", "conflict")


def sync_device(dev: Device, dry_run: bool) -> dict:
    base = dev.load_base()
    pc, remote = scan_pc(), dev.scan()
    actions = plan(pc, remote, base)
    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    if dry_run:
        results = [{"action": k, "path": r} for k, r in actions]
    else:
        results = apply(dev, actions, stamp)
        # Record the synced state; anything still differing stays out of the record.
        pc2, remote2 = scan_pc(), dev.scan()
        dev.save_base({r: h for r, h in pc2.items() if remote2.get(r) == h})
    return {
        "device": dev.model, "serial": dev.serial, "kind": dev.label, "vault": dev.path,
        "first_sync": base is None, "new_vault": not remote, "stamp": stamp,
        "counts": {k: sum(1 for a, _ in actions if a == k) for k in KINDS},
        "actions": results,
    }


def print_summary(s: dict, dry_run: bool):
    d = s["kind"]
    print(f"=== {s['device']} ({d}, {s['serial']}) — {s['vault']}"
          + ("  [first sync]" if s["first_sync"] else ""))
    c = s["counts"]
    if not s["actions"]:
        print("Already in sync.")
    elif s["new_vault"] and c["push"] > 20:
        print(f"Empty vault on the {d}: {'would copy' if dry_run else 'copied'} {c['push']} files to it.")
    else:
        for r in s["actions"]:
            extra = f"  [{r['result']}]" if "result" in r else ""
            if "device_copy" in r:
                extra += f" {d} version saved as {r['device_copy']}"
            print(f"{LABELS[r['action']].format(d=d):<36} {r['path']}{extra}")
    print(f"{'Would sync' if dry_run else 'Synced'}: {c['pull']} pulled, {c['push']} pushed, "
          f"{c['delete_pc'] + c['delete_device']} deleted, {c['conflict']} conflicts.")
    if not dry_run and (c["delete_pc"] or c["delete_device"]):
        print(f"Deleted files went to .phone-sync/{s['serial']}/trash/{s['stamp']}/ (PC) "
              f"and .trash/phone-sync-{s['stamp']}/ ({d}).")
    print()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--device", help="sync only this serial")
    args = ap.parse_args()

    summaries = [sync_device(dev, args.dry_run) for dev in connected_devices(args.device)]
    if args.json:
        print(json.dumps({"dry_run": args.dry_run, "devices": summaries}, indent=2))
    else:
        for s in summaries:
            print_summary(s, args.dry_run)


if __name__ == "__main__":
    sys.exit(main())
