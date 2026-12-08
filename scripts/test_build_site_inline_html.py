"""Tests for the small set of HTML notes may use directly (Hebrew/Greek words, aligned paragraphs)."""

import importlib.util
import unittest
from pathlib import Path


spec = importlib.util.spec_from_file_location("build_site", Path(__file__).with_name("build-site.py"))
build_site = importlib.util.module_from_spec(spec)
spec.loader.exec_module(build_site)


def render(body: str) -> str:
    return build_site.render_blocks(body, {}, "", set(), daily_headings=True)


class InlineHtmlTests(unittest.TestCase):
    def test_hebrew_paragraph_renders_as_html(self):
        html = render('<p style="text-align: right"><em>yǝhî</em> (<span dir="rtl" lang="he">יְהִי</span>)</p>')
        self.assertEqual(
            html,
            '<p style="text-align:right"><em>yǝhî</em> (<span dir="rtl" lang="he">יְהִי</span>)</p>',
        )
        self.assertNotIn("&lt;", html)

    def test_inline_span_inside_markdown_paragraph(self):
        html = render('The word **light** is <span lang="he" dir="rtl">אוֹר</span> in _Hebrew_.')
        self.assertEqual(
            html,
            '<p>The word <strong>light</strong> is <span lang="he" dir="rtl">אוֹר</span> in <em>Hebrew</em>.</p>',
        )

    def test_html_paragraph_is_not_merged_into_previous_text(self):
        html = render('using the imperative form:\n<p style="text-align: right"><em>yǝhî</em></p>')
        self.assertEqual(html.splitlines(), ["<p>using the imperative form:</p>",
                                             '<p style="text-align:right"><em>yǝhî</em></p>'])

    def test_unsafe_tags_and_attributes_stay_escaped_or_dropped(self):
        html = render('<span onclick="alert(1)" style="color:red" lang="he">x</span> <script>alert(1)</script>')
        self.assertIn('<span lang="he">x</span>', html)
        self.assertNotIn("onclick", html)
        self.assertNotIn("color:red", html)
        self.assertNotIn("<script>", html)
        self.assertIn("&lt;script&gt;", html)

    def test_html_inside_code_span_stays_literal(self):
        html = render('Write `<span dir="rtl">` around Hebrew.')
        self.assertIn("<code>", html)
        self.assertNotIn('<span dir="rtl">', html)


if __name__ == "__main__":
    unittest.main()
