#!/usr/bin/env bash
# Post a Daily reading to Patreon, Facebook and X through Chrome: ./scripts/autopost.sh post 2026-11-22
cd "$(dirname "$0")" || exit 1
PY=../.venv/bin/python; [ -x "$PY" ] || PY=python3
exec "$PY" -m autopost "$@"
