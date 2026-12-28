"""A pin must open the right post, carry its text, and never be posted twice by accident."""

import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import pin_post as pp

LINK = "https://manofgod.online/posts/where-are-you-123"
PATREON = "https://www.patreon.com/ManOfGodSA/posts/where-are-you-123"


class PinPostTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        repo = Path(tmp.name).resolve()
        folder = repo / "pins" / "genesis-3-9"
        folder.mkdir(parents=True)
        (folder / "night.jpg").write_bytes(b"jpg")
        (folder / "pin.txt").write_text("TITLE\nT\n\nDESCRIPTION\n" + "word " * 200 + "\n\nALT TEXT\nA\n\nLINK\nx\n", encoding="utf-8")
        for name, value in (("REPO", repo), ("PINS", repo / "pins"), ("LEDGER", repo / "posted.json")):
            p = patch.object(pp, name, value)
            p.start()
            self.addCleanup(p.stop)

    def run_main(self, *args):
        out = io.StringIO()
        with patch("sys.argv", ["pin_post.py", "genesis-3-9/night", "--link", LINK, *args]), \
             patch.object(pp, "public_url", return_value="https://raw/x.jpg"), contextlib.redirect_stdout(out):
            pp.main()
        return out.getvalue()

    def test_request_has_link_picture_and_text_within_limits(self):
        body = json.loads(self.run_main())
        self.assertEqual(body["link"], PATREON + "?utm_source=pinterest&utm_medium=social&utm_campaign=genesis-3-9")
        self.assertEqual(body["image"], "https://raw/x.jpg")
        self.assertLessEqual(len(body["description"]), 500)
        self.assertEqual((body["title"], body["alt_text"]), ("T", "A"))

    def test_same_pin_and_link_is_not_posted_twice(self):
        self.run_main("--done", "987")
        with self.assertRaisesRegex(SystemExit, "ALREADY POSTED"):
            self.run_main()
        self.assertIn(PATREON, self.run_main("--force"))
        with self.assertRaisesRegex(SystemExit, "ALREADY POSTED"):
            self.run_main("--link", PATREON + "?pr=true")   # the same post by its other address

    def test_facebook_post_has_verse_link_and_join_line(self):
        (pp.PINS / "genesis-3-9" / "pin.txt").write_text(
            "TITLE\nT\n\nDESCRIPTION\n“Where are you?” Genesis 3:9 (ESV). Read.\n\n"
            "ALT TEXT\nTypographic design of Genesis 3:9: Where are you?\n\nLINK\nx\n", encoding="utf-8")
        post = json.loads(self.run_main("--facebook"))
        self.assertEqual(post["source"], "https://raw/x.jpg")
        self.assertTrue(post["message"].startswith("“Where are you?”\nGenesis 3:9 (ESV)\n\n"))
        self.assertIn(LINK, post["message"])
        self.assertIn(pp.JOIN, post["message"])
        self.run_main("--facebook", "--done", "55")
        with self.assertRaisesRegex(SystemExit, "ALREADY POSTED"):
            self.run_main("--facebook")
        self.run_main()   # the pin and the other site are recorded separately
        linkedin = json.loads(self.run_main("--linkedin"))["message"]
        self.assertTrue(linkedin.startswith("“Where are you?”\nGenesis 3:9 · ESV\n\n"))
        self.assertNotIn("(", linkedin)

    def test_pins_use_the_patreon_address(self):
        self.assertEqual(pp.patreon_link(LINK + "?synced=1"), PATREON)
        self.assertEqual(pp.patreon_link("https://manofgod.online/"), "https://www.patreon.com/ManOfGodSA")
        with self.assertRaises(SystemExit):
            pp.patreon_link("https://manofgod.online/daily/2026-12-08-genesis/")

    def test_tracking_keeps_the_address_and_replaces_old_tags(self):
        self.assertEqual(pp.tracked(LINK + "?synced=1&utm_source=copyLink", "facebook", "x"),
                         LINK + "?synced=1&utm_source=facebook&utm_medium=social&utm_campaign=x")

    def test_only_links_to_the_authors_site(self):
        self.assertEqual(pp.check_link(LINK), LINK)
        for bad in ("http://manofgod.online/posts/1", "https://manofgod.online.evil.com/x", "https://www.patreon.com/posts/1/edit"):
            with self.assertRaises(SystemExit):
                pp.check_link(bad)


if __name__ == "__main__":
    unittest.main()
