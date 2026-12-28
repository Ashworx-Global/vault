"""autopost — post a Daily reading to Facebook and X (Patreon retired 2026-12-28) by driving Chrome like a person.

  ./scripts/autopost.sh login                 # once: sign in to each site in the automation window
  ./scripts/autopost.sh doctor                # check each site is still signed in
  ./scripts/autopost.sh post 2026-11-22       # fill each post, show a preview, ask before publishing
  ./scripts/autopost.sh post 2026-11-22 --dry-run          # fill everything, publish nothing
  ./scripts/autopost.sh post 2026-11-22 --sites x,facebook --yes   # unattended (no prompts)
  ./scripts/autopost.sh inspect https://x.com/compose/post # dump the page's controls to fix a selector
  ./scripts/autopost.sh preview 2026-11-22    # print the text each site will get

Runs keep screenshots, a step log and (on failure) a control dump in .autopost-runs/.
Already-posted readings are recorded in .published-ui.json and skipped unless --force.
"""
from __future__ import annotations

import argparse
import os
import re
import sys

from . import content
from .core import Session, StepFailed, NeedsHuman, wait_for_human
from .sites import SITES, SUBSTACK, SUBSTACK_URL, run_site


def cmd_login(args):
    print("A separate Chrome window (the automation profile) is opening. If you can't see it,\n"
          "check behind other windows or your taskbar. Don't close it until this finishes.")
    with Session() as s:
        try:
            login_sites = dict(SITES, **({"substack": SUBSTACK} if SUBSTACK_URL else {}))
            if args.only:
                login_sites = {n: login_sites[n] for n in args.only.split(",") if n in login_sites}
            for name, site in login_sites.items():
                url = site.home if name != "facebook" else "https://www.facebook.com/"
                page = s.ctx.new_page()          # one tab per site; survives a closed tab
                page.goto(url)
                page.bring_to_front()
                print(f"\n{name}: sign in in the '{name}' tab if you aren't already "
                      "(you type your own password, passkey or codes; this tool never does).")
                input("  Press Enter when this site shows you signed in… ")
            for p in s.ctx.pages[:-1]:
                p.close()
            cmd_doctor_in(s)
        except Exception as exc:
            if "closed" in str(exc).lower():
                print("\nThe automation Chrome window was closed. Run `./scripts/autopost.sh login` again;\n"
                      "sign-ins you already finished are kept.")
                return 1
            raise


def cmd_doctor_in(s: Session) -> bool:
    ok = True
    page = s.page()
    for name, site in dict(SITES, **({"substack": SUBSTACK} if SUBSTACK_URL else {})).items():
        try:
            good = site.logged_in(page)
        except Exception as exc:
            good = False
            print(f"  {name}: error {exc}")
        print(f"  {name}: {'signed in' if good else 'NOT signed in — run: autopost login'}")
        ok &= good
    return ok


def cmd_doctor(args):
    with Session(headless=args.headless) as s:
        return 0 if cmd_doctor_in(s) else 1


def cmd_preview(args):
    post = content.build(content.seo.resolve_note(args.note))
    for label, text in (("X", post.x_text), ("Facebook", post.facebook_text), ("Patreon (plain)", post.patreon_plain)):
        shown = len(re.sub(r"https?://\S+", "x" * 23, text)) if label == "X" else len(text)
        print(f"===== {label} ({shown} chars{', links counted as 23' if label == 'X' else ''})\n{text.strip()}\n")


def cmd_post(args):
    post = content.build(content.seo.resolve_note(args.note))
    names = [n.strip() for n in args.sites.split(",") if n.strip()]
    if "patreon" in names and os.environ.get("PATREON_POST_ENABLE") != "1":
        sys.exit("Patreon post generation is switched off (retired 2026-12-28). Use --sites facebook,x")
    bad = [n for n in names if n not in SITES]
    if bad:
        sys.exit(f"unknown site(s): {bad}; choose from {list(SITES)}")
    print(f"Posting {post.title!r} ({post.date}) to {', '.join(names)}"
          f"{' — DRY RUN' if args.dry_run else ''}")
    results, failed = {}, False
    with Session() as s:
        for n in names:
            print(f"\n[{n}]")
            try:
                results[n] = run_site(s, SITES[n], post, publish=not args.dry_run, yes=args.yes,
                                      force=args.force, interactive=sys.stdin.isatty())
            except (StepFailed, NeedsHuman) as exc:
                results[n] = f"FAILED: {exc}"
                failed = True
        if args.dry_run and sys.stdin.isatty():
            input("\nDry run: look over the window, then press Enter to close it… ")
        print(f"\nRun log and screenshots: {s.run_dir}")
    print("\nSummary")
    for n, r in results.items():
        print(f"  {n:9} {r}")
    return 1 if failed else 0


def cmd_article(args):
    """Every three readings: build the Substack article and save it as a draft (or publish on request)."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("substack_article", content.VAULT / "scripts/substack_article.py")
    sa = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(sa)
    if args.notes:
        paths = [sa.resolve(n) for n in args.notes]
    else:
        paths, why = sa.next_batch()
        if not paths:
            print(why)
            return 0
    article = sa.build([sa.Note(p) for p in paths], SUBSTACK_URL)
    print(f"Article: {article['title']}\n  {article['subtitle']}")
    if not SUBSTACK_URL:
        sys.exit("Set SUBSTACK_URL first, e.g. export SUBSTACK_URL=https://yourname.substack.com")
    with Session() as s:
        page = s.page()
        for _ in range(3):
            try:
                url = SUBSTACK.draft(s, page, article, publish=args.publish, yes=args.yes)
                break
            except NeedsHuman as exc:
                wait_for_human(page, str(exc), sys.stdin.isatty())
        else:
            return 1
        print(f"\nRun log and screenshots: {s.run_dir}")
    sa.mark_done(article, url)
    print(f"Substack: {url}")
    return 0


def cmd_inspect(args):
    with Session() as s:
        page = s.page()
        page.goto(args.url)
        input("Get the page into the state you want captured, then press Enter… ")
        print("controls:", s.dump_controls(page, "inspect"))
        print("screenshot:", s.shot(page, "inspect"))


def main() -> int:
    ap = argparse.ArgumentParser(prog="autopost", description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    lg = sub.add_parser("login")
    lg.add_argument("--only", help="comma list of sites, e.g. substack")
    lg.set_defaults(fn=cmd_login)
    d = sub.add_parser("doctor")
    d.add_argument("--headless", action="store_true")
    d.set_defaults(fn=cmd_doctor)
    pv = sub.add_parser("preview")
    pv.add_argument("note")
    pv.set_defaults(fn=cmd_preview)
    p = sub.add_parser("post")
    p.add_argument("note", help="Daily note path or date, e.g. 2026-11-22")
    p.add_argument("--sites", default="facebook,x")
    p.add_argument("--dry-run", action="store_true", help="fill each post but publish nothing")
    p.add_argument("--yes", action="store_true", help="publish without asking (unattended)")
    p.add_argument("--force", action="store_true", help="post again even if the ledger says it's done")
    p.set_defaults(fn=cmd_post)
    a = sub.add_parser("article", help="three readings -> Substack draft")
    a.add_argument("--notes", nargs="+", help="note dates (default: the next three un-used)")
    a.add_argument("--publish", action="store_true", help="send to subscribers (asks first)")
    a.add_argument("--yes", action="store_true", help="don't ask (unattended)")
    a.set_defaults(fn=cmd_article)
    i = sub.add_parser("inspect")
    i.add_argument("url")
    i.set_defaults(fn=cmd_inspect)
    args = ap.parse_args()
    return args.fn(args) or 0


if __name__ == "__main__":
    sys.exit(main())
