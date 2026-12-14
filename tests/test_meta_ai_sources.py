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
        <a href="./another"><h3>Another developer announcement</h3></a>
        <a href="relative-post"><h3>Relative developer article</h3></a>
        <a href="/resources/blog/known">Known developer announcement</a>
        """
        entries = meta.parse_meta_ai_blog(html, {"https://dev.meta.ai/resources/blog/known"})
        self.assertEqual([e["title"] for e in entries], [
            "Build with Muse Ember", "Another developer announcement", "Relative developer article",
        ])
        self.assertEqual(entries[0]["link"], "https://dev.meta.ai/resources/blog/build-with-muse-ember")
        self.assertEqual(entries[1]["link"], "https://dev.meta.ai/resources/blog/another")
        self.assertEqual(entries[2]["link"], "https://dev.meta.ai/resources/blog/relative-post")
        self.assertIsNone(entries[0]["date"])

    def test_listing_heading_cannot_override_article_titles(self):
        html = """
        <div><h3>Search blog posts</h3>
          <div><a href="/resources/blog/first">First real developer article</a></div>
          <div><a href="/resources/blog/second">Second real developer article</a></div>
          <div><a href="/resources/blog/unknown">Read more</a></div>
        </div>
        """
        entries = meta.parse_meta_ai_blog(html, set())
        self.assertEqual([entry["title"] for entry in entries], [
            "First real developer article", "Second real developer article",
        ])

    def test_version_sections_preserve_date_provenance(self):
        html = """
        <h2 id="1-4-28">1.4.28</h2><p>December 8, 2026</p>
        <h3>Highlights</h3><ul><li>Improve session resume.</li></ul>
        <h2 id="1-4-27">1.4.27</h2><p>December 7, 2026</p>
        <ul><li>Previous release.</li></ul>
        <h2 id="1-4-26">1.4.26</h2><ul><li>Undated release.</li></ul>
        """
        entries = meta.parse_muse_changelog(html, {meta.MUSE_CHANGELOG_URL + "#1-4-27"})
        self.assertEqual(len(entries), 2)
        undated, dated = entries
        self.assertEqual(undated["title"], "Muse Code 1.4.26")
        self.assertEqual(undated["date_kind"], "first_seen")
        self.assertEqual(dated["title"], "Muse Code 1.4.28")
        self.assertEqual(dated["date"].date().isoformat(), "2026-12-08")
        self.assertEqual(dated["date_kind"], "published")
        self.assertEqual(dated["description"], "Improve session resume.")
        from bs4 import BeautifulSoup
        xml = BeautifulSoup(meta.generate_atom_feed(entries).atom_str(), "xml")
        by_title = {e.title.get_text(): e for e in xml.find_all("entry")}
        self.assertIsNone(by_title["Muse Code 1.4.26"].find("published"))
        self.assertIsNotNone(by_title["Muse Code 1.4.28"].find("published"))

    def test_unavailable_pages_are_empty(self):
        with patch.object(meta, "fetch_text", return_value=None):
            self.assertEqual(meta.scrape_meta_ai_blog(set()), [])
            self.assertEqual(meta.scrape_muse_changelog(set()), [])

    def test_muse_ai_blog_scraper(self):
        html = """
        <a href="/blog/">Blog</a>
        <a href="/blog/introducing-muse-2">
          <h3>Introducing Muse 2</h3>
          <p>January 5, 2027</p>
        </a>
        <a href="/blog/new-features-january-2027-01-10">
          <h3>New Features in January</h3>
        </a>
        <a href="/other-page"><h3>Not a blog post</h3></a>
        """
        with patch.object(meta, "fetch_text", return_value=html):
            entries = meta.scrape_muse_ai_blog(set())
        titles = [e["title"] for e in entries]
        self.assertIn("Introducing Muse 2", titles)
        self.assertIn("New Features in January", titles)
        self.assertEqual(entries[0]["source"], "muse.ai Blog")
        self.assertEqual(
            entries[0]["link"], "https://muse.ai/blog/introducing-muse-2"
        )

    def test_muse_ai_blog_respects_known_links(self):
        html = """
        <a href="/blog/known-post"><h3>Known Muse Blog Post</h3></a>
        """
        with patch.object(meta, "fetch_text", return_value=html):
            entries = meta.scrape_muse_ai_blog({"https://muse.ai/blog/known-post"})
        self.assertEqual(entries, [])
