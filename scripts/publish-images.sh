#!/usr/bin/env bash
# Publish Resources/Scripture-Images to the site: stage new/removed images, make a signed
# commit of ONLY those images and push, so the Scripture Images gallery updates.
#
#   ./scripts/publish-images.sh            # once, now
#   ./scripts/publish-images.sh --wait 30  # wait for a batch of copies to settle first (used by the watcher)
#
# Safe to run any time: it does nothing when the folder matches git, never commits other
# staged files (it stops if anything outside the images folder is staged), and only pushes
# when the image commit is the sole unpushed commit, so it never publishes other work.
# The watcher (scripts/systemd/manofgod-images.path) runs this when the folder changes.
set -euo pipefail

VAULT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
IMAGES="Resources/Scripture-Images"
cd "$VAULT"

log() { printf '%s publish-images: %s\n' "$(date '+%F %T')" "$*"; }

if [[ "${1:-}" == "--wait" ]]; then
  sleep "${2:-30}"
fi

if [[ -e .git/index.lock ]]; then
  log "git is busy (index.lock); will run on the next change"
  exit 0
fi

python3 scripts/sync_scripture_images.py --apply

staged="$(git diff --cached --name-only)"
if [[ -z "$staged" ]]; then
  log "nothing to publish"
  exit 0
fi
if grep -qv "^${IMAGES}/" <<<"$staged"; then
  log "other files are staged (a /daily-blade run?); leaving the images staged for that commit"
  exit 0
fi

added="$(git diff --cached --name-only --diff-filter=A | wc -l)"
removed="$(git diff --cached --name-only --diff-filter=D | wc -l)"
summary="${added} new"
[[ "$removed" -gt 0 ]] && summary="${summary}, ${removed} removed"

git commit -S -q -m "resources: publish scripture images (${summary})

$(git diff --cached --name-status | sed 's/^/  /')"
log "committed $(git log -1 --format=%h): ${summary}"

git fetch -q origin main
ahead="$(git rev-list --count origin/main..HEAD)"
behind="$(git rev-list --count HEAD..origin/main)"
if [[ "$behind" -gt 0 ]]; then
  log "origin/main has ${behind} newer commit(s); not pushing. Pull, then run this again."
  exit 1
fi
if [[ "$ahead" -ne 1 ]]; then
  log "${ahead} local commits are unpushed, not just the image commit; not pushing other work. Push when ready."
  exit 1
fi
git push -q origin main
log "pushed; the site redeploys in a few minutes"
