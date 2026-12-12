import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "feed_generators"))

import torrentclaw


class TorrentClawTests(unittest.TestCase):
    def test_native_sources_and_news_use_shared_pipeline(self):
        with patch.object(torrentclaw, "run", return_value=True) as run:
            self.assertTrue(torrentclaw.main())
        kwargs = run.call_args.kwargs
        self.assertEqual(kwargs["sources"], torrentclaw.SOURCES)
        self.assertEqual(kwargs["extra_scrapers"], (torrentclaw.scrape_news,))

    def test_news_links_are_scoped_and_deduplicated(self):
        entries = torrentclaw.parse_news("""
            <a href="https://[broken">Invalid</a>
            <a href="/news">News</a>
            <a href="/news/one?ref=home"><h2>One</h2></a>
            <a href="/news/one#more">Duplicate</a>
            <a href="https://other.example/news/two">External</a>
            <a href="/popular">Popular</a>
        """)
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["link"], "https://torrentclaw.com/news/one")
        self.assertEqual(entries[0]["title"], "One")
        self.assertIsNone(entries[0]["date"])
        self.assertEqual(entries[0]["date_kind"], "first_seen")

    def test_live_news_card_shape(self):
        entries = torrentclaw.parse_news("""
            <li><div><a href="/news/one">One</a>
            <p>Announcement summary.</p><p>November 26, 2026</p></div></li>
        """)
        self.assertEqual(entries[0]["description"], "Announcement summary.")
        self.assertEqual(entries[0]["date"].date().isoformat(), "2026-11-26")
        self.assertEqual(entries[0]["date_kind"], "published")

    def test_unavailable_news_returns_no_entries(self):
        with patch.object(torrentclaw, "get_html", return_value=None):
            self.assertEqual(torrentclaw.scrape_news(set()), [])
