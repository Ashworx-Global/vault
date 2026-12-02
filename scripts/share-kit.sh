#!/usr/bin/env bash
# Daily share kit (WhatsApp Channel/Status, Facebook groups). See scripts/share_kit.py.
cd "$(dirname "$0")/.." && exec python3 scripts/share_kit.py "$@"
