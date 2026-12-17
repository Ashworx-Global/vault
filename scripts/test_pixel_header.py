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
