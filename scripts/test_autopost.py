#!/usr/bin/env python3
"""Offline end-to-end test of scripts/autopost: x.com, facebook.com and patreon.com are
intercepted and replaced with small pages that use the same control labels, so the full
flow (find, type, paste, publish, confirm, ledger, frontmatter) runs without touching the
real sites. Run: .venv/bin/python scripts/test_autopost.py
"""
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import autopost.core as core  # noqa: E402

TMP = Path(tempfile.mkdtemp(prefix="autopost-test-"))
core.PROFILE = TMP / "profile"
core.RUNS = TMP / "runs"
core.LEDGER = TMP / "ledger.json"

from autopost import content, sites  # noqa: E402

# Hostile touches: a load-time alert (X), a "Leave site?" prompt (Facebook), a notifications
# pop-up covering Create (Patreon), a clipboard that never answers (unfocused window) and an
# editor that only accepts paste events (like ProseMirror).
X_PAGE = """<!doctype html><title>X</title><script>setTimeout(() => alert('Turn on notifications?'), 50)</script>
<div role="textbox" aria-label="Post text" data-testid="tweetTextarea_0" contenteditable="true"></div>
<button data-testid="tweetButton" onclick="document.body.insertAdjacentHTML('beforeend',
 '<div data-testid=toast>Your post was sent. <a href=/ManOfGod/status/123>View</a></div>')">Post</button>"""

FB_PAGE = """<!doctype html><title>Man of God | Facebook</title>
<script>addEventListener('beforeunload', e => { e.preventDefault(); e.returnValue = ''; })</script>
<button onclick="document.getElementById('d').hidden=false">What's on your mind?</button>
<div id="d" role="dialog" aria-label="Create post" hidden>
 <div role="textbox" contenteditable="true" aria-label="What's on your mind, Man of God?"></div>
 <button onclick="this.hidden=true;document.getElementById('p').hidden=false">Next</button>
 <button id="p" hidden onclick="document.getElementById('d').remove()">Post</button></div>"""

PT_CREATOR = """<!doctype html><title>Patreon</title>
<div role="dialog" aria-label="Notifications" style="position:fixed;inset:0;background:#0008;z-index:9">
 <p>Turn on notifications?</p><button onclick="this.parentElement.remove()">Not now</button></div>
<button data-tag="create-content-button" onclick="document.getElementById('m').hidden=false">Create</button>
<div id="m" hidden><div role="menuitem" onclick="location.href='https://www.patreon.com/posts/new'">Post</div></div>"""

PT_EDITOR = """<!doctype html><title>New post</title>
<script>navigator.clipboard.write = () => new Promise(() => {});   // never answers
document.addEventListener('DOMContentLoaded', () => {
  const ed = document.querySelector('.ProseMirror');
  ed.addEventListener('beforeinput', e => e.preventDefault());       // ignore typing/insertHTML
  ed.addEventListener('paste', e => { e.preventDefault();
    ed.insertAdjacentHTML('beforeend', e.clipboardData.getData('text/html')); });
});</script>
<textarea placeholder="Title"></textarea>
<div class="ProseMirror" contenteditable="true" style="min-height:50px"></div>
<input placeholder="Add tags">
<button onclick="this.hidden=true;document.getElementById('a').hidden=false">Next</button>
<div id="a" hidden><label><input type="radio" name="aud"> Public</label>
<button onclick="location.href='https://www.patreon.com/posts/counterfeit-gospels-123456'">Publish</button></div>"""


def serve(route):
    url = route.request.url
    body = ("<!doctype html><title>Done</title>ok" if "/posts/counterfeit" in url else
            PT_EDITOR if "/posts/new" in url else PT_CREATOR if "patreon.com" in url else
            FB_PAGE if "facebook.com" in url else X_PAGE)
    route.fulfill(status=200, content_type="text/html", body=body)


def main() -> int:
    vault = core.VAULT
    (TMP / "Daily").mkdir()
    note = TMP / "Daily" / "2026-11-22 (Counterfeit Gospels).md"
    shutil.copy(vault / "Daily/2026-11-22 (Counterfeit Gospels).md", note)
    post = content.build(note)
    failures = []
    with core.Session(headless=True) as s:
        s.ctx.route("**/*", serve)
        for name in ("x", "facebook", "patreon"):
            try:
                res = sites.run_site(s, sites.SITES[name], post, publish=True, yes=True, force=False, interactive=False)
                print(f"{name:9} {res}")
                if not res.startswith("posted"):
                    failures.append(name)
            except Exception as exc:
                print(f"{name:9} FAILED {exc}")
                failures.append(name)
        again = sites.run_site(s, sites.SITES["x"], post, True, True, False, False)
        print(f"x again   {again}")
        if not again.startswith("skipped"):
            failures.append("ledger")
        events = [e for e in s.log if e.get("event") == "js-dialog"]
        print("js dialogs handled:", [(e["type"], e["action"]) for e in events])
        closed = [c for e in s.log for c in e.get("closed_overlays", [])]
        print("overlays closed:", closed)
        if not any(e["type"] == "alert" for e in events) or "Not now" not in closed:
            failures.append("hostile-handling")
    if "patreon: https://www.patreon.com/posts/counterfeit-gospels-123456" not in note.read_text():
        failures.append("frontmatter")
    print("frontmatter patreon url:", "ok" if "frontmatter" not in failures else "MISSING")
    print("PASS" if not failures else f"FAIL: {failures}")
    shutil.rmtree(TMP, ignore_errors=True)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
