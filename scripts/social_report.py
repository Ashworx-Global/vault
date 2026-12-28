#!/usr/bin/env python3
"""Summarise what Buffer recorded for the Facebook, LinkedIn and Pinterest posts.

  python3 scripts/social_report.py <saved buffer result>... [--days 30]

Each file is the saved answer of Zapier's Buffer "New Sent Item" action for one channel (the
/social-report command fetches them). Buffer also records posts that were not sent through it.
It returns only recent posts, so totals cover those posts and not all time.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import datetime
from pathlib import Path

NAMES = {"facebook": "Facebook", "linkedin": "LinkedIn", "pinterest": "Pinterest"}


def load(path: Path) -> list[dict]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(data, list) and data and "text" in data[0] and "statistics" not in data[0]:
        data = json.JSONDecoder().raw_decode(data[0]["text"])[0]     # saved tool result, with a note after the JSON
    return data["results"] if isinstance(data, dict) else data


def kind(post: dict) -> str:
    media = post.get("media") or {}
    return "picture" if media.get("picture") else "link" if media.get("link") else "text"


def summary(posts: list[dict]) -> str:
    out = []
    for service in sorted({p["profile_service"] for p in posts}):
        mine = sorted((p for p in posts if p["profile_service"] == service), key=lambda p: p["sent_at"], reverse=True)
        stats = sorted({k for p in mine for k in p.get("statistics") or {}})
        out += [f"\n{NAMES.get(service, service)}: {len(mine)} posts",
                "  totals: " + (", ".join(f"{k} {sum((p.get('statistics') or {}).get(k) or 0 for p in mine)}" for k in stats) or "none")]
        for k in ("picture", "link", "text"):
            group = [p for p in mine if kind(p) == k]
            if group:
                means = ", ".join(f"{s} {sum((p.get('statistics') or {}).get(s) or 0 for p in group) / len(group):.1f}" for s in stats)
                out.append(f"  {k} posts ({len(group)}), average: {means}")
        for p in mine:
            title = (p.get("title") or p.get("text") or "").strip().split("\n")[0][:60]
            nums = " ".join(f"{k}={v}" for k, v in (p.get("statistics") or {}).items() if v)
            out.append(f"    {datetime.fromtimestamp(p['sent_at']):%d %b}  {kind(p):7} {title}  {nums or '-'}")
    return "\n".join(out).strip()


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("files", nargs="+", type=Path)
    ap.add_argument("--days", type=int, default=30)
    a = ap.parse_args()
    since = time.time() - a.days * 86400
    posts = {p["id"]: p for f in a.files for p in load(f) if p.get("sent_at", 0) >= since}
    if not posts:
        sys.exit(f"No posts in the last {a.days} days.")
    print(summary(list(posts.values())))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
