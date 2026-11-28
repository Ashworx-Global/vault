"""Browser automation core: one fixed-size Chrome session, robust element finding,
step logging with screenshots, human hand-off for logins and checks, and a
confirmation gate before anything is published.

Design rules (why it is "rock solid"):
  * Elements are found by meaning (ARIA role + accessible name, data-testid,
    placeholder), never by screen coordinates. Each control has several
    fallback strategies; the first visible match wins.
  * The window is always the same size and locale, so layouts are consistent.
  * Every step is retried, logged and screenshotted; a failure leaves a
    screenshot and a list of the controls on the page, so selectors can be fixed.
  * Logins, two-factor prompts, CAPTCHAs and security checks are never automated:
    the run pauses and asks you to handle them in the window.
  * Nothing is published without a yes (terminal prompt) unless --yes is given.
"""
from __future__ import annotations

import json
import re
import sys
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Callable

from playwright.sync_api import BrowserContext, Locator, Page, TimeoutError as PWTimeout, sync_playwright

VAULT = Path(__file__).resolve().parents[2]
PROFILE = Path.home() / ".local/share/manofgod-autopost/chrome-profile"
RUNS = VAULT / ".autopost-runs"
LEDGER = VAULT / ".published-ui.json"
VIEWPORT = {"width": 1366, "height": 900}


class NeedsHuman(Exception):
    """A login, check or CAPTCHA that only the user may complete."""


class StepFailed(Exception):
    pass


# --------------------------------------------------------------------------- locators

@dataclass
class Target:
    """A control described several ways. Strategies are tried in order."""
    name: str
    roles: list[tuple[str, str]] = field(default_factory=list)   # (role, accessible-name regex)
    testids: list[str] = field(default_factory=list)
    css: list[str] = field(default_factory=list)
    texts: list[str] = field(default_factory=list)               # visible-text regex

    def candidates(self, scope) -> list[Locator]:
        out = []
        for role, name in self.roles:
            out.append(scope.get_by_role(role, name=re.compile(name, re.I)))
        for t in self.testids:
            out.append(scope.locator(f'[data-testid="{t}"]'))
        for c in self.css:
            out.append(scope.locator(c))
        for t in self.texts:
            out.append(scope.get_by_text(re.compile(t, re.I)))
        return out


def find(scope, target: Target, timeout: float = 15.0) -> Locator:
    """First visible element matching any strategy, waiting up to `timeout` seconds."""
    end = time.time() + timeout
    while time.time() < end:
        for loc in target.candidates(scope):
            try:
                n = loc.count()
            except Exception:
                continue
            for i in range(min(n, 8)):
                el = loc.nth(i)
                try:
                    if el.is_visible():
                        return el
                except Exception:
                    pass
        time.sleep(0.4)
    raise StepFailed(f"could not find {target.name!r}")


def exists(scope, target: Target, timeout: float = 2.0) -> bool:
    try:
        find(scope, target, timeout)
        return True
    except StepFailed:
        return False


# --------------------------------------------------------------------------- session

class Session:
    """A persistent, dedicated Chrome profile (log in once with `autopost login`)."""

    def __init__(self, headless: bool = False):
        self.headless = headless
        self.run_dir = RUNS / datetime.now().strftime("%Y-%m-%d_%H%M%S")
        self.log: list[dict] = []
        self._pw = None
        self.ctx: BrowserContext | None = None

    def __enter__(self) -> "Session":
        PROFILE.mkdir(parents=True, exist_ok=True)
        self.run_dir.mkdir(parents=True, exist_ok=True)
        self._pw = sync_playwright().start()
        self.ctx = self._pw.chromium.launch_persistent_context(
            str(PROFILE), channel="chrome", headless=self.headless,
            viewport=VIEWPORT, screen=VIEWPORT, locale="en-US", timezone_id="Africa/Johannesburg",
            args=[f"--window-size={VIEWPORT['width']},{VIEWPORT['height'] + 120}"])
        self.ctx.set_default_timeout(20_000)
        return self

    def __exit__(self, *exc):
        (self.run_dir / "log.json").write_text(json.dumps(self.log, indent=2))
        try:
            self.ctx.close()
        except Exception:
            pass                                  # window already closed or Ctrl-C: nothing to tidy
        finally:
            self._pw.stop()

    def page(self) -> Page:
        open_pages = [p for p in self.ctx.pages if not p.is_closed()]
        page = open_pages[-1] if open_pages else self.ctx.new_page()
        page.bring_to_front()
        return page

    def grant_clipboard(self, origin: str) -> None:
        self.ctx.grant_permissions(["clipboard-read", "clipboard-write"], origin=origin)

    # ---- evidence
    def shot(self, page: Page, label: str) -> Path:
        path = self.run_dir / f"{len(self.log):02d}-{re.sub(r'[^a-z0-9]+', '-', label.lower())}.png"
        try:
            page.screenshot(path=str(path))
        except Exception:
            pass
        return path

    def dump_controls(self, page: Page, label: str) -> Path:
        """Every visible button, link, textbox and their labels: the material for fixing a selector."""
        data = page.evaluate("""() => [...document.querySelectorAll(
            'button,a,input,textarea,[role],[contenteditable="true"],[data-testid]')]
          .filter(e => { const r = e.getBoundingClientRect(); return r.width > 0 && r.height > 0; })
          .slice(0, 400).map(e => ({tag: e.tagName.toLowerCase(), role: e.getAttribute('role'),
            label: e.getAttribute('aria-label'), testid: e.getAttribute('data-testid'),
            placeholder: e.getAttribute('placeholder'), text: (e.innerText || '').trim().slice(0, 80)}))""")
        path = self.run_dir / f"controls-{re.sub(r'[^a-z0-9]+', '-', label.lower())}.json"
        path.write_text(json.dumps(data, indent=2))
        return path

    # ---- steps
    def step(self, page: Page, site: str, label: str, fn: Callable[[], object], retries: int = 2):
        """Run one step with retries; record it; on final failure keep a screenshot and control dump."""
        for attempt in range(retries + 1):
            try:
                check_for_human(page, site)
                result = fn()
                self.log.append({"site": site, "step": label, "ok": True, "attempt": attempt + 1})
                print(f"  ✓ {site}: {label}")
                return result
            except NeedsHuman:
                raise
            except (StepFailed, PWTimeout, Exception) as exc:  # noqa: B014 - keep the message
                try:
                    page.wait_for_timeout(1000)
                    check_for_human(page, site)        # a failure is often a login wall
                except NeedsHuman:
                    raise
                except Exception:
                    pass
                if attempt < retries:
                    time.sleep(1.5 * (attempt + 1))
                    continue
                shot = self.shot(page, f"{site}-{label}-failed")
                dump = self.dump_controls(page, f"{site}-{label}")
                self.log.append({"site": site, "step": label, "ok": False, "error": str(exc)[:300],
                                 "screenshot": str(shot), "controls": str(dump)})
                raise StepFailed(f"{site}: {label} failed: {str(exc)[:200]}\n"
                                 f"    screenshot: {shot}\n    controls:   {dump}") from exc


# --------------------------------------------------------------------------- human hand-off

LOGIN_URL = re.compile(r"/(login|signin|i/flow/login|checkpoint|two_step|challenge|captcha|recover)", re.I)
CHECK_TEXT = re.compile(r"(verify (it'?s|that it'?s) you|confirm (it'?s|your) identity|security check|"
                        r"enter the code|i'?m not a robot|unusual activity|two-factor|log in to continue)", re.I)


def check_for_human(page: Page, site: str) -> None:
    url = page.url
    if LOGIN_URL.search(url):
        raise NeedsHuman(f"{site} needs you: sign-in or security page at {url}")
    try:
        if page.locator('iframe[src*="captcha"], iframe[title*="challenge" i]').count():
            raise NeedsHuman(f"{site} is showing a CAPTCHA/challenge")
        head = page.locator("body").inner_text(timeout=1500)[:3000]
    except NeedsHuman:
        raise
    except Exception:
        return
    if CHECK_TEXT.search(head):
        raise NeedsHuman(f"{site} is asking for a security check")


def wait_for_human(page: Page, reason: str, interactive: bool) -> None:
    """Pause so the user can sign in / pass a check in the window. Never automated."""
    print(f"\n  ⏸ {reason}\n    Handle it in the browser window yourself.", flush=True)
    if not interactive:
        raise NeedsHuman(reason + " (non-interactive run: stopped)")
    input("    Press Enter here when you're done (Ctrl+C to stop)… ")


def confirm(question: str, assume_yes: bool) -> bool:
    if assume_yes:
        return True
    if not sys.stdin.isatty():
        print(f"  ✗ {question} — no terminal to confirm; use --yes to publish unattended")
        return False
    return input(f"  ? {question} [y/N] ").strip().lower() in ("y", "yes")


# --------------------------------------------------------------------------- input helpers

def put_text(page: Page, el: Locator, text: str) -> None:
    """Enter plain text into an input or rich editor and verify it landed."""
    el.click()
    tag = el.evaluate("e => e.tagName.toLowerCase()")
    if tag in ("input", "textarea"):
        el.fill(text)
    else:
        page.keyboard.press("Control+A")
        page.keyboard.press("Delete")
        for i, part in enumerate(text.split("\n")):
            if i:
                page.keyboard.press("Shift+Enter")
            if part:
                page.keyboard.insert_text(part)
    landed = el.input_value() if tag in ("input", "textarea") else el.inner_text()
    probe = re.sub(r"\s+", " ", text.strip())[:40]
    if probe and probe not in re.sub(r"\s+", " ", landed):
        raise StepFailed(f"text did not land (wanted {probe!r})")


def paste_html(page: Page, el: Locator, html_doc: str, plain: str) -> None:
    """Paste rich text the way a person does (clipboard + Ctrl+V), so editors keep links and headings."""
    page.evaluate("""async ([h, t]) => { await navigator.clipboard.write([new ClipboardItem({
        'text/html': new Blob([h], {type: 'text/html'}), 'text/plain': new Blob([t], {type: 'text/plain'})})]); }""",
                  [html_doc, plain])
    el.click()
    page.keyboard.press("Control+V")
    page.wait_for_timeout(800)
    probe = re.sub(r"\s+", " ", plain.strip())[:40]
    if probe and probe not in re.sub(r"\s+", " ", el.inner_text()):
        raise StepFailed("pasted body not found in the editor")


def pace(page: Page, ms: int = 700) -> None:
    """A short, human-like pause between actions (also lets the page settle)."""
    page.wait_for_timeout(ms)


# --------------------------------------------------------------------------- ledger

def ledger() -> dict:
    return json.loads(LEDGER.read_text()) if LEDGER.exists() else {}


def record(site: str, key: str, url: str) -> None:
    data = ledger()
    data.setdefault(site, {})[key] = {"url": url, "at": datetime.now().isoformat(timespec="seconds")}
    LEDGER.write_text(json.dumps(data, indent=2))


def already_posted(site: str, key: str) -> dict | None:
    return ledger().get(site, {}).get(key)
