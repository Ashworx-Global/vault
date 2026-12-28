"""The pin must show the verse's own words, and never flip its meaning by shouting half a phrase."""

from pathlib import Path
import tempfile
import unittest

import verse_pin as vp


class VersePinTests(unittest.TestCase):
    def test_auto_emphasis_keeps_negatives_with_their_phrase(self):
        self.assertIn("*Don’t be afraid.*", vp.auto_emphasis("Be strong. Don’t be afraid. God is with you."))

    def test_emphasis_never_changes_the_words(self):
        for text in ("Be still, and know that I am God.", "Jesus wept.", "In the beginning, God created the heavens."):
            self.assertEqual(vp.auto_emphasis(text).replace("*", ""), text)

    def test_big_marks_phrases_from_the_verse(self):
        self.assertEqual(vp.mark("Don’t be afraid, for God is good.", "don't be afraid|god"),
                         "*Don’t be afraid*, for *God* is good.")
        with self.assertRaises(SystemExit):
            vp.mark("Jesus wept.", "rejoiced")

    def test_punctuation_stays_with_the_big_words(self):
        self.assertEqual(vp.segments("*Be still*, and know"),
                         [{"t": "Be still,", "big": True}, {"t": "and know", "big": False}])

    def test_quote_marks_stay_with_the_big_words(self):
        self.assertEqual(vp.segments("he said, “*Where are you*?”"),
                         [{"t": "he said,", "big": False}, {"t": "“Where are you?”", "big": True}])

    def test_unbalanced_quotes_are_removed(self):
        self.assertEqual(vp.clean("God is\n with you.”"), "God is with you.")
        self.assertEqual(vp.clean("He said, “Where are you?”"), "He said, “Where are you?”")

    def test_vault_page_must_match_the_whole_passage(self):
        with tempfile.TemporaryDirectory() as tmp:
            page = Path(tmp) / "Genesis 3 v 14–20.md"
            page.write_text("> **NIV** — From NIV.\n\n> **ESV** — _paste from Logos:_\n", encoding="utf-8")
            self.assertEqual(vp.vault_verse("Genesis 3:14–20", Path(tmp)), ("From NIV.", "NIV"))
            self.assertIsNone(vp.vault_verse("Genesis 3:14", Path(tmp)))

    def test_long_passage_is_cut_at_a_sentence(self):
        out = vp.shorten("One sentence here. " * 40)
        self.assertLessEqual(len(out), vp.MAX_CHARS)
        self.assertTrue(out.endswith("here."))

    def test_every_style_builds_a_page_with_the_words(self):
        for style in vp.STYLES:
            page = vp.build_html(style, [{"t": "Jesus wept.", "big": True}], "John 11:35", "WEB", "b", "", 1)
            self.assertIn("Jesus wept.", page)
            self.assertNotIn("@@", page)


if __name__ == "__main__":
    unittest.main()
