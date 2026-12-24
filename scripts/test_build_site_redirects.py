"""Old addresses of renamed notes must keep forwarding to the new page."""

import importlib.util
from pathlib import Path
import tempfile
import unittest

spec = importlib.util.spec_from_file_location("build_site", Path(__file__).with_name("build-site.py"))
build_site = importlib.util.module_from_spec(spec)
spec.loader.exec_module(build_site)


class RedirectTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.out = Path(tmp.name)
        self.add_page("daily/new")

    def add_page(self, rel):
        (self.out / rel).mkdir(parents=True)
        (self.out / rel / "index.html").write_text("real", encoding="utf-8")

    def test_old_address_forwards_to_new_page(self):
        build_site.write_redirects(self.out, "", {"daily/old": "daily/new"})
        page = (self.out / "daily/old/index.html").read_text(encoding="utf-8")
        self.assertIn('content="0; url=/daily/new/"', page)
        self.assertIn('<link rel="canonical" href="https://manofgod.online/daily/new/">', page)

    def test_missing_target_stops_the_build(self):
        with self.assertRaises(SystemExit):
            build_site.write_redirects(self.out, "", {"daily/old": "daily/gone"})

    def test_real_page_is_never_replaced(self):
        self.add_page("daily/old")
        with self.assertRaises(SystemExit):
            build_site.write_redirects(self.out, "", {"daily/old": "daily/new"})
        self.assertEqual((self.out / "daily/old/index.html").read_text(encoding="utf-8"), "real")


if __name__ == "__main__":
    unittest.main()
