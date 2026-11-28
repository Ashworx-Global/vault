#!/usr/bin/env bash
# Local SEO pipeline for one vault note: ./scripts/seo-page.sh 2026-11-22 [--dry-run]
cd "$(dirname "$0")/.." || exit 1
PY=.venv/bin/python; [ -x "$PY" ] || PY=python3
exec "$PY" scripts/seo_pipeline.py "$@"
