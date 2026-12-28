"""The report must read saved Buffer answers and add the numbers up correctly."""

import json
from pathlib import Path
import tempfile
import unittest

import social_report as sr


def post(i, service, clicks, media):
    return {"id": i, "profile_service": service, "sent_at": 1798471101, "text": f"Post {i}\nmore",
            "media": media, "statistics": {"clicks": clicks, "likes": None}}


class ReportTests(unittest.TestCase):
    def test_reads_saved_result_with_trailing_note(self):
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / "r.json"
            f.write_text(json.dumps([{"type": "text", "text": json.dumps({"results": [post("a", "facebook", 1, {})]}) + "Action run ID"}]))
            self.assertEqual(sr.load(f)[0]["id"], "a")

    def test_totals_and_averages_by_kind(self):
        out = sr.summary([post("a", "facebook", 4, {"picture": "x"}), post("b", "facebook", 2, {"picture": "x"}),
                          post("c", "facebook", 0, {"link": "x"})])
        self.assertIn("Facebook: 3 posts\n  totals: clicks 6, likes 0", out)
        self.assertIn("picture posts (2), average: clicks 3.0", out)
        self.assertIn("link posts (1), average: clicks 0.0", out)


if __name__ == "__main__":
    unittest.main()
