"""Site adapters. Each control is described several ways (see core.Target); when a site
changes its layout, run `autopost inspect <url>` and add the new label/testid here."""
from __future__ import annotations

import re

from playwright.sync_api import Page

from . import content
from .core import (NeedsHuman, PageClosed, Session, StepFailed, Target, already_posted, confirm, exists, find,
                   pace, paste_html, put_text, record)

# --------------------------------------------------------------------------- X

X_EDITOR = Target("X post editor", roles=[("textbox", r"post text")], testids=["tweetTextarea_0"])
X_SEND = Target("X Post button", testids=["tweetButton", "tweetButtonInline"], roles=[("button", r"^post$")])
X_TOAST_LINK = Target("X sent toast link", css=['[data-testid="toast"] a[href*="/status/"]'])
X_LOGGED_IN = Target("X account menu", testids=["SideNav_AccountSwitcher_Button", "AppTabBar_Profile_Link"])
X_DISCARD = Target("X discard", testids=["confirmationSheetConfirm"], roles=[("button", r"^discard$")])

# --------------------------------------------------------------------------- Facebook (Page)

FB_PAGE_URL = "https://www.facebook.com/profile.php?id=61596013522180"
FB_SWITCH = Target("Facebook switch into Page", roles=[("button", r"^switch( now)?$")])
FB_COMPOSER = Target("Facebook composer", roles=[("button", r"what'?s on your mind|create post"),
                                                  ("button", r"^write something")])
FB_DIALOG = Target("Facebook create-post dialog", roles=[("dialog", r"create post")], css=['div[role="dialog"]'])
FB_TEXT = Target("Facebook post text", roles=[("textbox", r"what'?s on your mind|write something|create a public post")],
                 css=['div[role="textbox"][contenteditable="true"]'])
FB_NEXT = Target("Facebook Next", roles=[("button", r"^next$")])
FB_POST = Target("Facebook Post", roles=[("button", r"^post$")])
FB_LOGGED_IN = Target("Facebook account", roles=[("button", r"your profile|account controls"), ("link", r"^home$")])

# --------------------------------------------------------------------------- Patreon

PATREON_URL = "https://www.patreon.com/c/ManOfGodSA"
PT_CREATE = Target("Patreon Create", css=["button[data-tag='create-content-button']",
                                          "a[data-tag='create-content-button']"],
                   roles=[("button", r"^create( on patreon)?$"), ("link", r"^create( on patreon)?$")])
PT_POST_TYPE = Target("Patreon Post (type)", roles=[("menuitem", r"^(text )?post$"), ("button", r"^(text )?post$"),
                                                     ("link", r"^(text )?post$")])
PT_TITLE = Target("Patreon title", css=["textarea[placeholder*='title' i]", "input[placeholder*='title' i]",
                                        "input[name='title']"], roles=[("textbox", r"^title")])
PT_BODY = Target("Patreon body", css=[".ProseMirror[contenteditable='true']",
                                      "[data-tag='post-editor'] [contenteditable='true']",
                                      "div[role='textbox'][contenteditable='true']"])
PT_TAGS = Target("Patreon tags", css=["input[placeholder*='tag' i]"], roles=[("combobox", r"tag"), ("textbox", r"tag")])
PT_AUDIENCE = Target("Patreon free/public audience",
                     roles=[("radio", r"public|everyone|free"), ("option", r"public|everyone|free")],
                     texts=[r"^(public|everyone|free members?)$"])
PT_NEXT = Target("Patreon Next", roles=[("button", r"^next$")])
PT_PUBLISH = Target("Patreon Publish", roles=[("button", r"^publish( now)?$")])


class Site:
    name = ""
    home = ""

    def logged_in(self, page: Page) -> bool:
        raise NotImplementedError

    def post(self, s: Session, page: Page, post: content.Post, publish: bool, yes: bool) -> str | None:
        raise NotImplementedError


class XSite(Site):
    name, home = "x", "https://x.com/home"

    def logged_in(self, page: Page) -> bool:
        page.goto(self.home)
        return exists(page, X_LOGGED_IN, 8)

    def post(self, s, page, post, publish, yes):
        s.step(page, "x", "open composer", lambda: page.goto("https://x.com/compose/post"))
        editor = s.step(page, "x", "find editor", lambda: find(page, X_EDITOR))
        s.step(page, "x", "type post", lambda: put_text(page, editor, post.x_text))
        pace(page, 1500)
        send = s.step(page, "x", "find Post button", lambda: find(page, X_SEND))
        shot = s.shot(page, "x-ready")
        if not publish or not confirm(f"Publish to X? (preview: {shot})", yes):
            self._discard(page)
            return None
        s.step(page, "x", "click Post", lambda: send.click())
        link = s.step(page, "x", "confirm sent", lambda: find(page, X_TOAST_LINK, 20))
        href = link.get_attribute("href") or ""
        return href if href.startswith("http") else f"https://x.com{href}"

    @staticmethod
    def _discard(page):
        page.keyboard.press("Escape")
        if exists(page, X_DISCARD, 3):
            find(page, X_DISCARD).click()


class FacebookSite(Site):
    name, home = "facebook", FB_PAGE_URL

    def logged_in(self, page: Page) -> bool:
        page.goto("https://www.facebook.com/")
        return exists(page, FB_LOGGED_IN, 8) and not exists(page, Target("login", css=["input[name='pass']"]), 1)

    def post(self, s, page, post, publish, yes):
        s.step(page, "facebook", "open Page", lambda: page.goto(FB_PAGE_URL))
        pace(page, 2000)
        if exists(page, FB_SWITCH, 4):            # act as the Page, not your personal profile
            s.step(page, "facebook", "switch into Page", lambda: find(page, FB_SWITCH).click())
            pace(page, 4000)
            s.step(page, "facebook", "reopen Page", lambda: page.goto(FB_PAGE_URL))
            pace(page, 2000)
        page_name = page.title().split("|")[0].strip()
        s.step(page, "facebook", "open composer", lambda: find(page, FB_COMPOSER).click())
        dialog = s.step(page, "facebook", "find dialog", lambda: find(page, FB_DIALOG))
        box = s.step(page, "facebook", "find text box", lambda: find(dialog, FB_TEXT))
        who = box.get_attribute("aria-label") or ""
        s.step(page, "facebook", "type post", lambda: put_text(page, box, post.facebook_text))
        pace(page, 4000)                          # let the link preview load
        if exists(dialog, FB_NEXT, 2):
            s.step(page, "facebook", "click Next", lambda: find(dialog, FB_NEXT).click())
            pace(page, 1500)
        btn = s.step(page, "facebook", "find Post button", lambda: find(page, FB_POST))
        shot = s.shot(page, "facebook-ready")
        warn = ""
        if page_name and page_name.split()[0].lower() not in who.lower() and "public post" not in who.lower():
            warn = f" — WARNING: composer says {who!r}; this may post as your personal profile, not {page_name!r}"
        if not publish or not confirm(f"Publish to Facebook{warn}? (preview: {shot})", yes and not warn):
            page.keyboard.press("Escape")
            return None
        s.step(page, "facebook", "click Post", lambda: btn.click())
        s.step(page, "facebook", "confirm posted", lambda: dialog.wait_for(state="detached", timeout=45_000))
        return FB_PAGE_URL


class PatreonSite(Site):
    name, home = "patreon", PATREON_URL

    def logged_in(self, page: Page) -> bool:
        page.goto(PATREON_URL)
        return exists(page, PT_CREATE, 10)

    def post(self, s, page, post, publish, yes):
        s.grant_clipboard("https://www.patreon.com")
        s.step(page, "patreon", "open creator page", lambda: page.goto(PATREON_URL))
        before = set(s.ctx.pages)
        s.step(page, "patreon", "click Create", lambda: find(page, PT_CREATE).click())
        pace(page, 1500)
        if not exists(page, PT_POST_TYPE, 6) and not exists(page, PT_TITLE, 1) and len(s.ctx.pages) == len(before):
            # Clicked before the page was ready: the menu never opened. Create only opens a menu, so retry once.
            pace(page, 2000)
            s.step(page, "patreon", "click Create again", lambda: find(page, PT_CREATE).click())
            pace(page, 1500)
        if exists(page, PT_POST_TYPE, 4):
            s.step(page, "patreon", "choose Post", lambda: find(page, PT_POST_TYPE).click())
        pace(page, 2500)
        new = [p for p in s.ctx.pages if p not in before]
        if new:                                    # the editor may open in a new tab
            page = new[0]
            page.bring_to_front()
        title = s.step(page, "patreon", "find title", lambda: find(page, PT_TITLE, 25))
        s.step(page, "patreon", "fill title", lambda: put_text(page, title, post.title))
        body = s.step(page, "patreon", "find body", lambda: find(page, PT_BODY))
        s.step(page, "patreon", "paste body", lambda: paste_html(page, body, post.patreon_html, post.patreon_plain))
        if post.tags and exists(page, PT_TAGS, 3):
            def add_tags():
                box = find(page, PT_TAGS)
                for t in post.tags[:5]:
                    box.click()
                    page.keyboard.insert_text(t)
                    page.keyboard.press("Enter")
                    pace(page, 400)
            s.step(page, "patreon", "add tags", add_tags)
        if exists(page, PT_NEXT, 2):
            s.step(page, "patreon", "click Next", lambda: find(page, PT_NEXT).click())
            pace(page, 2000)
        audience = "not found — check it in the preview"
        if exists(page, PT_AUDIENCE, 4):
            el = find(page, PT_AUDIENCE)
            s.step(page, "patreon", "choose free audience", lambda: el.click())
            audience = (el.inner_text() or el.get_attribute("aria-label") or "selected").strip()[:40]
        btn = s.step(page, "patreon", "find Publish", lambda: find(page, PT_PUBLISH))
        shot = s.shot(page, "patreon-ready")
        if not publish or not confirm(f"Publish to Patreon? audience: {audience} (preview: {shot})", yes):
            print("  · Patreon keeps unpublished posts as drafts; delete it there if you don't want it.")
            return None
        # Publish is clicked once, never retried: a retry after a slow or closed page risks a duplicate.
        url = None
        try:
            s.step(page, "patreon", "click Publish", lambda: btn.click(), retries=0)
            page.wait_for_url(POST_URL, timeout=45_000)
            url = page.url.split("?")[0]
            s.log.append({"site": "patreon", "step": "confirm published", "ok": True, "url": url})
        except (PageClosed, StepFailed, Exception) as exc:  # noqa: B014
            print(f"  · Publish didn't land on the post ({str(exc).splitlines()[0][:80]}); checking your posts list…")
            url = self.find_published(s, post.title)
            if not url:
                raise StepFailed("patreon: Publish was clicked but the post isn't on your posts list. "
                                 f"Check {PATREON_URL}/posts before trying again (no retry, to avoid a duplicate).")
        s.flush_log()
        print(f"  ✓ patreon: confirmed on posts list: {url}")
        content.save_patreon_url(post.note, url)
        print(f"  · saved patreon: {url} into {post.note.name}")
        return url


    def find_published(self, s, title: str) -> str | None:
        """The newest post on the creator's posts list, if it has this title."""
        check = s.ctx.new_page()
        try:
            for _ in range(3):                     # the list can lag a few seconds behind Publish
                check.goto(f"{PATREON_URL}/posts", wait_until="domcontentloaded")
                pace(check, 5000)
                links = check.eval_on_selector_all(
                    "a[href*='/posts/']", "els => els.map(e => [e.innerText.trim(), e.href.split('?')[0]])")
                posts = [(txt, href) for txt, href in links if POST_URL.search(href) and txt]
                if posts and posts[0][0] == title:
                    return posts[0][1]
        finally:
            check.close()
        return None


POST_URL = re.compile(r"patreon\.com/(?:[^/]+/)?posts/[^/?]+-\d+")
SITES = {s.name: s for s in (PatreonSite(), FacebookSite(), XSite())}


def run_site(s: Session, site: Site, post: content.Post, publish: bool, yes: bool, force: bool,
             interactive: bool) -> str:
    prev = already_posted(site.name, post.key)
    if prev and not force:
        return f"skipped (already posted {prev['at']}: {prev['url']})"
    page = s.page()
    for attempt in range(3):
        try:
            url = site.post(s, page, post, publish, yes)
            if url:
                record(site.name, post.key, url)
                return f"posted {url}"
            return "not published (dry run or declined)"
        except NeedsHuman as exc:
            from .core import wait_for_human
            wait_for_human(page, str(exc), interactive)
    raise StepFailed(f"{site.name}: still blocked after 3 hand-offs")


# --------------------------------------------------------------------------- Substack (articles)

import os  # noqa: E402

SUBSTACK_URL = os.environ.get("SUBSTACK_URL", "https://leeroyashworth.substack.com").rstrip("/")
SS_TITLE = Target("Substack title", css=["textarea[placeholder='Title']", "textarea[placeholder*='title' i]",
                                         "[data-testid='post-title'] textarea", "input[placeholder*='title' i]"])
SS_SUBTITLE = Target("Substack subtitle", css=["textarea[placeholder*='subtitle' i]", "input[placeholder*='subtitle' i]"])
SS_BODY = Target("Substack body", css=[".ProseMirror[contenteditable='true']", "[data-testid='editor'] [contenteditable='true']",
                                       "div[role='textbox'][contenteditable='true']"])
SS_CONTINUE = Target("Substack Continue", roles=[("button", r"^continue$"), ("button", r"^publish$")])
SS_SEND = Target("Substack Send", roles=[("button", r"^(send to everyone now|publish now|send now)$")])


class SubstackSite(Site):
    name = "substack"

    @property
    def home(self) -> str:
        if not SUBSTACK_URL:
            raise StepFailed("set SUBSTACK_URL, e.g. export SUBSTACK_URL=https://yourname.substack.com")
        return f"{SUBSTACK_URL}/publish/home"

    def logged_in(self, page: Page) -> bool:
        page.goto(self.home)
        page.wait_for_timeout(2500)
        return "/publish" in page.url and "sign-in" not in page.url and "signin" not in page.url

    def draft(self, s: Session, page: Page, article: dict, publish: bool, yes: bool) -> str:
        """Create the article as a Substack draft; publish only on request and after a yes."""
        s.grant_clipboard(SUBSTACK_URL)
        s.step(page, "substack", "open new post", lambda: page.goto(f"{SUBSTACK_URL}/publish/post?type=newsletter"))
        title = s.step(page, "substack", "find title", lambda: find(page, SS_TITLE, 25))
        s.step(page, "substack", "fill title", lambda: put_text(page, title, article["title"]))
        if exists(page, SS_SUBTITLE, 3):
            sub = find(page, SS_SUBTITLE)
            s.step(page, "substack", "fill subtitle", lambda: put_text(page, sub, article["subtitle"]))
        body = s.step(page, "substack", "find body", lambda: find(page, SS_BODY))
        s.step(page, "substack", "paste article", lambda: paste_html(page, body, article["html"], article["plain"]))
        pace(page, 4000)                           # let Substack autosave the draft
        draft_url = page.url.split("?")[0]
        shot = s.shot(page, "substack-draft")
        print(f"  · draft saved: {draft_url}")
        if not publish or not confirm(f"Send this article to subscribers now? (preview: {shot})", yes):
            return draft_url
        s.step(page, "substack", "click Continue", lambda: find(page, SS_CONTINUE).click())
        pace(page, 2000)
        send = s.step(page, "substack", "find Send", lambda: find(page, SS_SEND, 20))
        if not confirm("Last check: send to everyone now?", yes):
            return draft_url
        s.step(page, "substack", "send", lambda: send.click())
        pace(page, 4000)
        return page.url.split("?")[0]


SUBSTACK = SubstackSite()
