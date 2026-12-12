"""Meta AI developer sources: public article cards and dated releases."""

import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "feed_generators"))

import meta  # noqa: E402


class MetaAiSourcesTests(unittest.TestCase):
    def test_blog_cards_and_canonical_links(self):
        html = """
        <a href="/resources/blog">All posts</a>
        <a href="https://other.example/resources/blog/not-meta">External article title</a>
        <article><h2>Build with Muse Ember</h2>
          <a href="/resources/blog/build-with-muse-ember?team_id=123">Read more</a>
        </article>
        <a href="/resources/blog/build-with-muse-ember#details">Duplicate article title</a>
        <a href="/resources/blog/another"><h3>Another developer announcement</h3></a>
        <a href="/resources/blog/known">Known developer announcement</a>
        """
        entries = meta.parse_meta_ai_blog(html, {"https://dev.meta.ai/resources/blog/known"})
        self.assertEqual([e["title"] for e in entries], [
            "Build with Muse Ember", "Another developer announcement",
        ])
        self.assertEqual(entries[0]["link"], "https://dev.meta.ai/resources/blog/build-with-muse-ember")
        self.assertIsNone(entries[0]["date"])

    def test_version_sections_require_verified_dates(self):
        html = """
        <h2 id="1-4-28">1.4.28</h2><p>December 8, 2026</p>
        <h3>Highlights</h3><ul><li>Improve session resume.</li></ul>
        <h2 id="1-4-27">1.4.27</h2><p>December 7, 2026</p>
        <ul><li>Previous release.</li></ul>
        <h2 id="1-4-26">1.4.26</h2><ul><li>Undated release.</li></ul>
        """
        entries = meta.parse_muse_changelog(html, {meta.MUSE_CHANGELOG_URL + "#1-4-27"})
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["title"], "Muse Code 1.4.28")
        self.assertEqual(entries[0]["date"].date().isoformat(), "2026-12-08")
        self.assertEqual(entries[0]["description"], "Improve session resume.")

    def test_unavailable_pages_are_empty(self):
        with patch.object(meta, "fetch_text", return_value=None):
            self.assertEqual(meta.scrape_meta_ai_blog(set()), [])
            self.assertEqual(meta.scrape_muse_changelog(set()), [])
