---
name: ai-discovery
description: Use when changing the website build (scripts/build-site.py), adding a new content type, publishing a daily note, article, resource or product, or when the user asks about SEO, AI friendliness, llms.txt, robots, structured data, sharing, or getting the site found by AI models.
---

# AI Discovery — keep the site readable by people, search engines and AI models

The site is static HTML built from the Obsidian vault by `scripts/build-site.py`.
Everything an AI model needs to find and quote the teaching is produced by the build,
so new content is discoverable as soon as it is built and deployed. Never hand-edit
`site/dist`; change the build.

## What the build produces (keep all of it)

| File / feature | Purpose | Where it is made |
| --- | --- | --- |
| `<link rel="canonical">` on every page | one address per page, no duplicates | `render_page()` |
| Open Graph + Twitter tags | link previews on Facebook, X, Patreon, chat apps | `render_page()` |
| Real meta descriptions | the snippet search and AI tools show | `write(...)` desc argument |
| JSON-LD `@graph`: WebSite + Organization on every page | identity, sameAs links to Patreon, Facebook, Pinterest, GitHub; parentOrganization Ashworx | `render_page()` |
| JSON-LD `Article` on daily, verse, blog, resource pages | date, headline, keywords (tags) | `write(..., article=...)` |
| `robots.txt` naming GPTBot, ClaudeBot, PerplexityBot and others, allowed | AI crawlers may read and quote | end of `main()` |
| `sitemap.xml` (POSIX URLs) | discovery by search engines | end of `main()` |
| `llms.txt` | the guide: start pages plus every content URL with a one-line description | end of `main()` |
| `llms-full.txt` | all daily notes, articles and resources as plain text | `to_plain()` + end of `main()` |
| `feed.xml` (RSS 2.0) + `blog/feed.xml` | syndication feed for new readings and articles; auto-discovery on every page | end of `main()` |
| `<link rel="alternate" type="application/rss+xml">` on every page | lets browsers and feed readers find the feed | `render_page()` |
| `index.md` clean markdown copy beside each daily, blog, resource and standalone page | text an AI tool can read without HTML noise (llms.txt v2 convention) | `write_md(...)` |
| Header on daily pages (`<figure class="pixel-header">`, centred above the date and `<h1>`). From 2026-12-22 it is a typographic verse banner (1600x640, `scripts/verse_banner.py`) whose alt text is `<Ref>: <verse>`, so the words in the picture are readable by search and AI tools; older notes keep `Pixel art: <Ref>` / `Illustration: <Ref>` alt text | the reading's header from `Daily/Pixel-Headers/`, made by `scripts/pixel_header.py` (`--provider banner` default; `gemini` and `pixellab` still available; an `--overlay` pixel header is saved at 2x, 800x448, so the lettering stays sharp); the embed line is stripped from the body, the markdown copy and `llms-full.txt` | `split_pixel_header()` + daily page loop |
| `<link rel="alternate" type="text/markdown">` and `<link rel="describedby" href="/llms.txt">` | lets tools find the markdown copy and the guide from the HTML page | `render_page()` |

## Rules when you change content or the build

1. **New content types** (products, courses, videos) must get: a `write(...)` call with a
   real description, an `article=` or a matching JSON-LD type (`Product` with `offers`
   when the shop opens; `VideoObject` for videos), a line in `llms.txt`, and a block in
   `llms-full.txt` if it has text.
2. **Every new daily, blog, resource or scripture-image page must appear in `llms.txt`.**
   `scripts/check_site_ai.py` fails the build check otherwise. Add the list entry in the
   same edit that adds the page. Verse pages are listed through their book index and
   the sitemap, not one by one in `llms.txt`.
3. **Descriptions** are generated from tags for daily and verse pages. Keep tags specific
   (`chaos`, `four-beasts`), not vague (`stuff`), because they feed the description,
   `keywords` and the topic pages.
4. **Frontmatter dates** must be `YYYY-MM-DD`. Articles without a valid date are skipped
   with a warning, so they do not reach the guide or the sitemap.
5. **Plain text.** `to_plain()` strips wikilinks, callout headers and comments. If a new
   syntax leaks into `llms-full.txt`, extend `to_plain()` rather than the content.
6. **Base path.** The site lives at the domain root: build with `--base=` (empty). Never
   reintroduce `/vault` in a link; the checker rejects it.
7. **Scripture text.** Use public-domain (WEB) text or link to the ESV. Never paste ESV text
   (see verse-pages rules). Reflections are the author's thoughts; the guide says so.
7. **RSS feed.** The build generates `/feed.xml` (30 most recent daily readings) and `/blog/feed.xml`. Every page includes a feed autodiscovery `<link>`. The feed is regenerated on every build, so new readings appear automatically after a push. Automation tools (Buffer, Zapier) can watch the feed for new items.

8. **Sharing.** New blog posts and daily notes should be shared to Patreon, Facebook and X (Twitter)
   with their site link (`https://manofgod.online/<kind>/<slug>/`). The link is the thing
   AI tools and search engines follow. X posting is automated via `scripts/social_publisher.py`
   (X API v2, free tier) when `PUBLISH_X` is enabled.

## Verify after every build

```sh
python scripts/build-site.py --base= --out=site/dist
python scripts/check_site_ai.py          # exits 1 on any failure
```

The checker confirms: required files exist; robots allows the AI crawlers and names the
sitemap; every page has a canonical and parseable JSON-LD; every daily, blog and resource
URL is in `llms.txt`; `llms-full.txt` has no wikilink or callout syntax; no `/vault` paths.
Then remove `site/` (it is git-ignored and never pushed).

## What the research has established (see research-log.md for sources)

- **Google** says AI Overviews and AI Mode need no special files or schema. Normal SEO
  (crawlable links, real text, valid structured data that matches the visible page) is what
  counts. Do not tell the author that llms.txt gets them into Google's AI features.
- **llms.txt** is an informal proposal used by tools and coding agents, not by Google. It
  stays because it is cheap, accurate and asked for by agent tools. Keep the links in it
  pointing at the markdown copies.
- **OpenAI**: OAI-SearchBot controls search appearance; GPTBot controls training;
  ChatGPT-User is user-initiated and robots rules may not apply. The current robots.txt
  allows all of them. Decision (author, 2026-11-03): keep training crawlers allowed, so the
  teaching can reach people through chatbots. Applies to GPTBot, CCBot and Google-Extended.
  Do not block any of them without asking the author.
- **IndexNow** (supported by Bing) lets the site announce its URLs. Built: the key lives in
  `indexnow-key.txt` (vault root), the build serves it at `/<key>.txt`, and
  `scripts/submit_indexnow.py` sends the whole sitemap after each deploy (deploy.yml, with
  `continue-on-error` so a failure never blocks the site). Keep the key file; do not rotate
  it without updating the build.

## Ideas that are not built yet (ask before doing)

- Per-page social preview images for verse and blog pages. (Built for daily pages: the
  day's scripture image from `Resources/Scripture-Images/` is `og:image`, the RSS enclosure,
  and a tall 1000x1500 pin at `og/pin/<slug>.jpg` listed in `pinterest.xml`. Resource pages
  use their `image:` cover. Other pages still use the logo.)
- Product structured data once the shop opens.
- Submitting the sitemap to Google Search Console and Bing Webmaster Tools (a manual step
  for the site owner; Bing's index feeds several AI search tools).
- Automatic Facebook sharing of blog posts, the same way daily notes are shared.
