"""Tests for pixel_header.py (run from scripts/: python3 -m unittest test_pixel_header)."""
import base64
import io
import json
import unittest
from unittest import mock

import pixel_header as ph


class PromptTests(unittest.TestCase):
    def test_pretty_ref_handles_to(self):
        self.assertEqual(ph.pretty_ref("Genesis 2 v 15 to 25"), "Genesis 2:15–25")
        self.assertEqual(ph.pretty_ref("Genesis 1 v 3- 5"), "Genesis 1:3–5")

    def test_empty_esv_block_does_not_borrow_a_reflection_quote(self):
        body = ("## ESV\n\n\t%% Paste the ESV text here. %%\n\n\nMy reflection.\n\n"
                "\tIt is not good that the man should be alone (Ge 2:18)\n")
        self.assertEqual(ph.verse_text(body), (None, None))

    def test_esv_block_is_used(self):
        body = "## ESV\n\n\tAnd God said, “Let there be light,”\n\tand there was light.\n\nReflection.\n"
        self.assertEqual(ph.verse_text(body), ("And God said, “Let there be light,” and there was light.", "ESV"))

    def test_painted_prompt_names_passage_quotes_text_and_bans_lettering(self):
        p = ph.build_painted_prompt("Genesis 2:15–25", "The LORD God took the man.", "Adam naming the animals")
        self.assertIn("Genesis 2:15–25", p)
        self.assertIn('"The LORD God took the man"', p)
        self.assertIn("Show this: Adam naming the animals.", p)
        self.assertIn("no text", p)
        self.assertNotIn("Pixel", ph.build_painted_prompt("Genesis 1:1", None))


class BannerTests(unittest.TestCase):
    def test_reference_is_taken_from_the_end_of_a_titled_heading(self):
        from pathlib import Path
        for stem in ("2026-12-22 (Blame - Genesis 3 v 11 to 13)", "2026-12-21 (Shame Genesis 3 v 7 to 11)"):
            self.assertIn(ph.heading_ref(Path(stem + ".md"), ""), ("Genesis 3:11–13", "Genesis 3:7–11"))

    def test_esv_text_without_indent_and_verse_numbers_removed(self):
        body = "## ESV\n\n 11 He said, “Who told you?” 12 The man said, “The woman.”\n\n## Observations\n\nMine.\n"
        self.assertEqual(ph.banner_verse_text(body),
                         ("He said, “Who told you?” The man said, “The woman.”", "ESV"))

    def test_long_passage_is_cut_at_a_sentence(self):
        text = "First sentence here. " * 60
        out = ph.shorten(text)
        self.assertTrue(out.endswith("here. …"))
        self.assertLessEqual(len(out), ph.BANNER_MAX_CHARS + 2)

    def test_banner_is_a_png_of_the_banner_size(self):
        from PIL import Image
        png = ph.make_banner("In the beginning, God created the heavens and the earth.", "Genesis 1:1", "ESV")
        img = Image.open(io.BytesIO(png))
        self.assertEqual((img.format, img.size), ("PNG", ph.BANNER_SIZE))


class VerseBannerTests(unittest.TestCase):
    def test_theme_follows_the_verse(self):
        import verse_banner as vb
        self.assertEqual(vb.pick_theme("The serpent deceived me, and I ate."), "fall")
        self.assertEqual(vb.pick_theme("The LORD God planted a garden in Eden"), "eden")
        self.assertEqual(vb.pick_theme("For I know the plans I have for you"), "parchment")

    def test_key_phrase_is_the_first_spoken_sentence_but_never_the_whole_verse(self):
        import verse_banner as vb
        self.assertEqual(vb.key_phrase("He said, “Who told you that you were naked? Have you eaten?” The man said."),
                         "Who told you that you were naked?")
        self.assertIsNone(vb.key_phrase("God said, “Let the waters swarm with swarms of living creatures.”"))

    def test_every_theme_renders(self):
        import verse_banner as vb
        from PIL import Image
        for theme in vb.THEMES:
            png = vb.make_banner("He said, “Who told you?” and I ate.", "Genesis 3:11", "ESV", theme=theme)
            self.assertEqual(Image.open(io.BytesIO(png)).size, vb.SIZE, theme)


class GeminiTests(unittest.TestCase):
    def _reply(self, w, h):
        from PIL import Image
        buf = io.BytesIO()
        Image.new("RGB", (w, h), (200, 150, 90)).save(buf, "JPEG")
        data = {"candidates": [{"content": {"parts": [
            {"text": "here you go"},
            {"inlineData": {"mimeType": "image/jpeg", "data": base64.b64encode(buf.getvalue()).decode()}}]}}]}
        resp = mock.MagicMock()
        resp.__enter__.return_value = io.BytesIO(json.dumps(data).encode())
        return resp

    def test_square_reply_is_cropped_to_a_16_9_png(self):
        from PIL import Image
        with mock.patch("urllib.request.urlopen", return_value=self._reply(1024, 1024)) as op:
            png = ph.generate_gemini("prompt", "some-model", "KEY")
        req = op.call_args[0][0]
        self.assertTrue(req.full_url.endswith("/some-model:generateContent"))
        self.assertEqual(req.get_header("X-goog-api-key"), "KEY")
        body = json.loads(req.data)
        self.assertEqual(body["generationConfig"]["responseModalities"], ["IMAGE"])
        img = Image.open(io.BytesIO(png))
        self.assertEqual((img.format, img.size), ("PNG", ph.PAINTED_SIZE))

    def test_blocked_reply_exits_with_reason(self):
        resp = mock.MagicMock()
        resp.__enter__.return_value = io.BytesIO(json.dumps({"promptFeedback": {"blockReason": "SAFETY"}}).encode())
        with mock.patch("urllib.request.urlopen", return_value=resp):
            with self.assertRaises(SystemExit) as cm:
                ph.generate_gemini("prompt", "m", "KEY")
        self.assertIn("SAFETY", str(cm.exception))


if __name__ == "__main__":
    unittest.main()
