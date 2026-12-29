import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "feed_generators"))

import apple  # noqa: E402


class AppleNewSourcesTests(unittest.TestCase):
    def test_source_urls(self):
        self.assertEqual(
            apple.UPDATES_JSON,
            "https://developer.apple.com/tutorials/data/documentation/updates.json",
        )
        self.assertEqual(
            apple.XCODE_CLOUD_RN_URL,
            "https://developer.apple.com/xcode-cloud/release-notes/",
        )
        urls = dict(apple.doc_sources())
        self.assertEqual(
            urls["Documentation Updates"],
            "https://developer.apple.com/documentation/updates",
        )
        self.assertEqual(
            urls["Xcode Cloud Release Notes"], apple.XCODE_CLOUD_RN_URL
        )

    def test_doc_updates_scraper(self):
        payload = {
            "references": {
                "doc://a": {"kind": "article", "title": "ARKit updates",
                            "url": "/documentation/updates/arkit", "abstract": [{"text": "New in ARKit."}]},
                "doc://b": {"kind": "article", "title": "Not updates",
                            "url": "/documentation/some/thing"},
                "doc://c": {"kind": "image", "title": "Pic", "url": "/documentation/updates/pic.png"},
            }
        }
        with patch.object(apple.requests, "get") as get:
            get.return_value.json.return_value = payload
            entries = apple.scrape_doc_updates(set())
        self.assertEqual(len(entries), 1)
        e = entries[0]
        self.assertEqual(e["title"], "ARKit updates")
        self.assertEqual(e["link"], "https://developer.apple.com/documentation/updates/arkit")
        self.assertEqual(e["source"], "Documentation Updates")
        self.assertIsNotNone(e["date"])
        self.assertIn("New in ARKit.", e["description"])

    def test_doc_updates_failure(self):
        with patch.object(apple.requests, "get", side_effect=Exception("boom")):
            self.assertEqual(apple.scrape_doc_updates(set()), [])

    def test_xcode_cloud_scraper(self):
        html = """
        <main>
          <h1>Xcode Cloud Release Notes</h1>
          <h4>(Xcode 26.2)</h4>
          <p>December 15, 2026</p>
          <p>Builds run faster with the new cache.</p>
          <h4>(Xcode 26.1)</h4>
          <p>November 3, 2026</p>
          <p>Old release.</p>
        </main>
        """
        with patch.object(apple, "get_html", return_value=html):
            entries = apple.scrape_xcode_cloud_release_notes(set())
        self.assertEqual(len(entries), 2)
        first = entries[0]
        self.assertEqual(first["title"], "Xcode Cloud — (Xcode 26.2)")
        self.assertEqual(
            first["link"],
            "https://developer.apple.com/xcode-cloud/release-notes/#xcode-26-2",
        )
        self.assertEqual(first["date"], datetime(2026, 12, 15, tzinfo=timezone.utc))
        self.assertEqual(first["source"], "Xcode Cloud Release Notes")
        self.assertIn("faster", first["description"])

    def test_xcode_cloud_respects_known_links_and_failures(self):
        html = '<main><h4>(Xcode 26.2)</h4><p>December 15, 2026</p></main>'
        known = {"https://developer.apple.com/xcode-cloud/release-notes/#xcode-26-2"}
        with patch.object(apple, "get_html", return_value=html):
            self.assertEqual(apple.scrape_xcode_cloud_release_notes(known), [])
        with patch.object(apple, "get_html", return_value=None):
            self.assertEqual(apple.scrape_xcode_cloud_release_notes(set()), [])


if __name__ == "__main__":
    unittest.main()
