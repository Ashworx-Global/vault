#!/usr/bin/env bash
# Make the next Substack article (every three readings) and open it ready to copy:
#   ./scripts/substack-article.sh                 next three readings
#   ./scripts/substack-article.sh --notes 2026-11-20 2026-11-21 2026-11-22
cd "$(dirname "$0")/.." || exit 1
exec python3 scripts/substack_article.py --open "$@"
