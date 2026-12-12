"""Regression tests for the public release-link fallback."""

import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "feed_generators"))

import elektrobeats


class ElektrobeatsTests(unittest.TestCase):
    def test_listing_uses_canonical_release_links(self):
        entries = elektrobeats.parse_listing("""
            <a href="/123">More &gt;</a>
            <a href="/123?ref=music">Artist - Release</a>
            <a href="/123#detail">Artist - Release</a>
            <a href="/124/">Other - Album</a>
            <a href="/125">Cached - Release</a>
            <a href="https://example.test/126">External - Release</a>
            <a href="https://[broken">Invalid - Link</a>
            <a href="/music/label/test">Artist - Label</a>
        """, {"https://elektrobeats.org/125"})
        self.assertEqual([entry["link"] for entry in entries], [
            "https://elektrobeats.org/124", "https://elektrobeats.org/123",
        ])
        self.assertEqual(entries[1]["title"], "Artist - Release")
        self.assertTrue(all(entry["date_kind"] == "first_seen" for entry in entries))

    def test_challenge_page_has_no_entries(self):
        self.assertEqual(elektrobeats.parse_listing("<title>Just a moment...</title>"), [])

    def test_native_rss_and_listing_share_pipeline(self):
        with patch.object(elektrobeats, "run", return_value=True) as run:
            self.assertTrue(elektrobeats.main())
        self.assertEqual(run.call_args.kwargs["sources"], elektrobeats.SOURCES)
        self.assertEqual(run.call_args.kwargs["extra_scrapers"], (elektrobeats.scrape_listing,))

    def test_listing_uses_identified_client(self):
        with patch.object(elektrobeats, "fetch_page", return_value="") as fetch:
            self.assertEqual(elektrobeats.scrape_listing(set()), [])
        fetch.assert_called_once_with(elektrobeats.BLOG_URL, headers=elektrobeats.HEADERS)
