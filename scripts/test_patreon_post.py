"""Patreon formatting and desktop clipboard routing; no real clipboard touched."""
import os
import subprocess
import unittest
from unittest.mock import patch

import patreon_post


class FormattingTests(unittest.TestCase):
    def test_unicode_preview_declares_utf8(self):
        preview = patreon_post.render_preview(
            "What’s Inside", "<h1>Mark 7:14–8:10</h1>", ["heart"])
        self.assertIn('<meta charset="utf-8">', preview)
        self.assertIn("What’s Inside", preview)
        self.assertIn("Mark 7:14–8:10", preview)
        self.assertIn("<!doctype html>", preview)

    def test_sections_are_h1_and_reading_is_linked_once(self):
        body = """## Daily prayer
Please guide us.

## Mark 7:14–8:10
> [!bible]- [Mark 7:14-8:10 - WEB-OFFLINE](https://example.com/reading)
> [[Mark 7#^14|14]]. Verse dump.
 %% #Mark %%>
 [[Mark]] [[Mark 7]]

Our reflection.
## Daily question
What is happening “in” you?
"""
        result = patreon_post.build_body(body)
        self.assertIn("<h1>Daily prayer</h1>", result)
        self.assertIn("<h1>Daily question</h1>", result)
        self.assertIn('<h1><a href="https://example.com/reading">Mark 7:14–8:10</a></h1>', result)
        self.assertEqual(result.count("Mark 7:14"), 1)
        self.assertNotIn("Verse dump", result)
        self.assertNotIn("<h3>", result)
        self.assertNotIn("<h4>", result)
        self.assertIn("Our reflection.", result)

    def test_callout_without_preceding_heading_is_h1(self):
        result = patreon_post.build_body(
            "> [!bible]- [Mark 8:1-10 - WEB-OFFLINE](https://example.com/reading)\n"
            " %% #Mark %%>\nReflection.")
        self.assertIn('<h1><a href="https://example.com/reading">Mark 8:1-10</a></h1>', result)

    def test_source_heading_keeps_ascii_verse_range(self):
        result = patreon_post.build_body(
            "## Mark 8:1-10\n"
            "> [!bible]- [Mark 8:1-10 - WEB-OFFLINE](https://example.com/reading)\n"
            " %% #Mark %%>")
        self.assertIn('>Mark 8:1-10</a></h1>', result)


class ClipboardTests(unittest.TestCase):
    @patch("patreon_post.subprocess.run")
    def test_macos(self, run):
        with patch("patreon_post.sys.platform", "darwin"):
            patreon_post.copy_html("<p>Hello</p>")
        self.assertEqual(run.call_args.args[0][0], "osascript")

    @patch("patreon_post.subprocess.run")
    def test_wayland_prefers_html(self, run):
        with patch("patreon_post.sys.platform", "linux"), \
             patch.dict(os.environ, {"WAYLAND_DISPLAY": "wayland-0", "DISPLAY": ":0"}, clear=True), \
             patch("patreon_post.shutil.which", return_value="/usr/bin/wl-copy"):
            patreon_post.copy_html("<p>Grace</p>")
        self.assertEqual(run.call_args.args[0], ["wl-copy", "--type", "text/html"])
        self.assertEqual(run.call_args.kwargs["input"], b"<p>Grace</p>")
        self.assertEqual(run.call_args.kwargs["stdout"], subprocess.DEVNULL)

    @patch("patreon_post.subprocess.run")
    def test_x11_fallback(self, run):
        with patch("patreon_post.sys.platform", "linux"), \
             patch.dict(os.environ, {"WAYLAND_DISPLAY": "wayland-0", "DISPLAY": ":0"}, clear=True), \
             patch("patreon_post.shutil.which", side_effect=lambda name: name if name == "xclip" else None):
            patreon_post.copy_html("<p>Peace</p>")
        self.assertEqual(run.call_args.args[0],
                         ["xclip", "-selection", "clipboard", "-t", "text/html", "-i"])

    @patch("patreon_post.subprocess.run")
    def test_headless_does_not_invoke_clipboard(self, run):
        with patch("patreon_post.sys.platform", "linux"), \
             patch.dict(os.environ, {}, clear=True):
            with self.assertRaisesRegex(RuntimeError, "Linux HTML clipboard unavailable"):
                patreon_post.copy_html("<p>Hello</p>")
        run.assert_not_called()

    @patch("patreon_post.subprocess.run")
    def test_missing_tools(self, run):
        with patch("patreon_post.sys.platform", "linux"), \
             patch.dict(os.environ, {"WAYLAND_DISPLAY": "wayland-0", "DISPLAY": ":0"}, clear=True), \
             patch("patreon_post.shutil.which", return_value=None):
            with self.assertRaises(RuntimeError):
                patreon_post.copy_html("<p>Hello</p>")
        run.assert_not_called()


class NewTemplateTests(unittest.TestCase):
    """One-line [!bible] callout, ## NIV / ## ESV blocks and no %%> end marker."""

    def test_reflection_kept_and_empty_translation_blocks_dropped(self):
        body = ("> [!bible] [Genesis 2:15-25](https://ref.ly/logosres/esv?ref=BibleESV.Ge2.15)\n\n"
                "## NIV\n\n\t%% Paste the NIV text here. %%\n\n## ESV\n\n\t%% Paste the ESV text here. %%\n\n\n"
                "Man first experiences the sabbath.\n\n\tIt is not good that the man should be alone (Ge 2:18)\n\n"
                "![[Genesis 223 [widescreen].png]]\n\n## Final thoughts\n\nGod created marriage.\n")
        html = patreon_post.build_body(body)
        self.assertIn("Man first experiences the sabbath.", html)
        self.assertIn("God created marriage.", html)
        self.assertIn("alone</em> (Ge 2:18)", html)
        self.assertNotIn("NIV", html)
        self.assertNotIn("ESV</h", html)
        self.assertNotIn("![[", html)
        self.assertNotIn("%%", html)

    def test_filled_translation_blocks_are_left_out(self):
        body = ("> [!bible] [Genesis 2:15-25](https://ref.ly/x)\n\n## NIV\n\n\tThe Lord God took the man.\n\t\n"
                "\tAdam and his wife were both naked.\n\n## ESV\n\n\tThe Lord God took the man and put him.\n\n"
                "## Comments\n\nMy reflection.\n\n\tIt is not good (Ge 2:18)\n")
        html = patreon_post.build_body(body)
        self.assertNotIn("took the man", html)
        self.assertNotIn("NIV", html)
        self.assertIn("My reflection.", html)
        self.assertIn("It is not good", html)
        self.assertIn("Comments", html)


class PostExtrasTests(unittest.TestCase):
    """Themed title, pixel header picture, closing question and join line."""

    NOTE_BODY = """![[Daily/Pixel-Headers/2026-12-14-genesis-2-v-3-to-7.png|Pixel art: Genesis 2:7]]

Our reflection.
## Harvested verse pages
%% harvested-verse-pages %%
[[Genesis 2 v 4–7]] · [[Genesis 2 v 7]]
"""

    def setUp(self):
        import tempfile
        from pathlib import Path
        self.tmp = tempfile.TemporaryDirectory()
        self.vault = Path(self.tmp.name)
        (self.vault / "Bible").mkdir()
        (self.vault / "Bible" / "Genesis 2 v 4–7.md").write_text(
            '---\ntags:\n  - genesis\naliases:\n  - "Genesis 2:4–7"\n  - Formed From The Dust\n'
            "cssclasses:\n  - verse\n---\n", encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def test_frontmatter_keeps_tags_and_reads_scalar_fields(self):
        text = '---\ntags:\n  - creation\n  - work\nquestion: "Where do you see God at work?"\n---\nBody\n'
        tags, fields, body = patreon_post.parse_frontmatter(text)
        self.assertEqual(tags, ["creation", "work"])
        self.assertEqual(fields["question"], "Where do you see God at work?")
        self.assertEqual(body, "Body\n")
        self.assertEqual(patreon_post.split_frontmatter(text), (["creation", "work"], "Body\n"))

    def test_pretty_ref_only_for_bare_references(self):
        self.assertEqual(patreon_post.pretty_ref("Genesis 2 v 3 to 7"), "Genesis 2:3–7")
        self.assertEqual(patreon_post.pretty_ref("Genesis 1 v 3- 5"), "Genesis 1:3–5")
        self.assertEqual(patreon_post.pretty_ref("1 John 4 v 8"), "1 John 4:8")
        self.assertEqual(patreon_post.pretty_ref("Song of Solomon 2 v 1-4"), "Song of Solomon 2:1–4")
        self.assertIsNone(patreon_post.pretty_ref("When Love Is Lost, Labor Is in Vain"))

    def test_bare_reference_title_gets_harvested_theme(self):
        title = patreon_post.post_title("Genesis 2 v 3 to 7", {}, ["creation"], self.NOTE_BODY, self.vault)
        self.assertEqual(title, "Formed from the Dust: Genesis 2:3–7")

    def test_title_theme_order(self):
        body = "No harvested pages."
        self.assertEqual(
            patreon_post.post_title("Genesis 2 v 3 to 7", {"patreon_title": "Breath Of Life"}, ["x"],
                                    self.NOTE_BODY, self.vault),
            "Breath of Life: Genesis 2:3–7")
        self.assertEqual(patreon_post.post_title("Genesis 1 v 1", {}, ["first-light"], body, self.vault),
                         "First Light: Genesis 1:1")
        self.assertEqual(patreon_post.post_title("Genesis 1 v 1", {}, [], body, self.vault), "Genesis 1:1")
        self.assertEqual(patreon_post.post_title("Big Picture Hope", {}, ["hope"], body, self.vault),
                         "Big Picture Hope")
        # a descriptive name keeps itself unless patreon_title is a full title with a reference
        self.assertEqual(patreon_post.post_title("Shame", {"patreon_title": "Shame: Genesis 3:7-11"}, [], body,
                                                 self.vault), "Shame: Genesis 3:7-11")
        self.assertEqual(patreon_post.post_title("Shame", {"patreon_title": "Hidden"}, [], body, self.vault),
                         "Shame")
        # a theme that is already a full title is used as it is, not given the reference twice
        self.assertEqual(
            patreon_post.post_title("Genesis 2 v 8 to 14", {"patreon_title": "A Garden Planted in Eden: Genesis 2:8–14"},
                                    [], body, self.vault),
            "A Garden Planted in Eden: Genesis 2:8–14")
        self.assertEqual(
            patreon_post.post_title("Genesis 3 v 14 to 20", {"patreon_title": "The curse: Genesis 3 v 14 to 20"},
                                    [], body, self.vault), "The curse: Genesis 3:14–20")
        self.assertEqual(patreon_post.post_title("Genesis 2 v 8 to 14", {"theme": "Eden"}, [], body, self.vault),
                         "Eden: Genesis 2:8–14")

    def test_pixel_header_picture(self):
        img, local = patreon_post.pixel_header(self.NOTE_BODY, "2026-12-14-genesis-2-v-3-to-7", self.vault)
        self.assertEqual(
            img, '<p><img src="https://manofgod.online/daily/2026-12-14-genesis-2-v-3-to-7/pixel-header.png"'
                 ' alt="Pixel art: Genesis 2:7"></p>')
        self.assertEqual(local, self.vault / "Daily/Pixel-Headers/2026-12-14-genesis-2-v-3-to-7.png")
        self.assertEqual(patreon_post.pixel_header("No picture.", "x", self.vault), (None, None))
        self.assertNotIn("Pixel-Headers", patreon_post.build_body(self.NOTE_BODY))

    def test_closing_default_question_and_join_line(self):
        out = patreon_post.closing({}, "Genesis 2:3–7", "Our reflection.", "https://manofgod.online/daily/x/")
        self.assertIn("<p>What stood out to you in Genesis 2:3–7? Share it in the comments below.</p>", out)
        # site link is tagged for analytics, but its visible text stays the clean address
        self.assertIn('href="https://manofgod.online/daily/x/?utm_source=patreon&amp;utm_medium=post'
                      '&amp;utm_campaign=daily-reading">https://manofgod.online/daily/x/</a>', out)
        self.assertIn("utm_source=patreon&amp;utm_medium=post&amp;utm_campaign=reading-join", out)
        self.assertLess(out.index("Your turn"), out.index("Join free"))

    def test_closing_uses_frontmatter_question_and_respects_own_question_section(self):
        out = patreon_post.closing({"question": "Where is *your* field?"}, None, "", "u")
        self.assertIn("<p>Where is <em>your</em> field?</p>", out)
        out = patreon_post.closing({}, "Genesis 2:3–7", "## Daily question\nWhat now?", "u")
        self.assertNotIn("Your turn", out)
        self.assertIn("Join free", out)


if __name__ == "__main__":
    unittest.main()
