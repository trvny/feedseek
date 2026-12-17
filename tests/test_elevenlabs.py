import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "feed_generators"))

import elevenlabs  # noqa: E402


class ElevenLabsTests(unittest.TestCase):
    def test_blog_rss_sources_registered(self):
        urls = {label: url for label, url, _ in elevenlabs.SOURCES}
        self.assertEqual(urls["ElevenLabs Blog (EN)"], "https://elevenlabs.io/blog/rss.xml")
        self.assertEqual(urls["ElevenLabs Blog (PL)"], "https://elevenlabs.io/pl/blog/rss.xml")

    def test_changelog_parser_extracts_dated_headings(self):
        html = """
        <h1>Changelog</h1>
        <h3 id="2026-12-14-voice-changer-v2">Voice Changer v2</h3>
        <p>Improved quality.</p>
        <h2 id="2026-12-14-new-endpoints">New endpoints</h2>
        <h3 id="2026-12-14-receptionai">Reception.ai</h3>
        <h3 id="no-date-here">Undated entry</h3>
        """
        entries = elevenlabs.parse_changelog(
            html, "https://elevenlabs.io/docs/changelog", label="ElevenLabs Changelog (EN)"
        )
        titles = [e["title"] for e in entries]
        self.assertIn("Voice Changer v2", titles)
        self.assertIn("New endpoints", titles)
        self.assertIn("Reception.ai", titles)
        self.assertNotIn("Undated entry", titles)
        first = entries[0]
        self.assertEqual(
            first["link"], "https://elevenlabs.io/docs/changelog#2026-12-14-voice-changer-v2"
        )
        self.assertEqual(first["date"], datetime(2026, 12, 14, tzinfo=timezone.utc))
        self.assertEqual(first["source"], "ElevenLabs Changelog (EN)")
        self.assertIn("Improved quality", first["description"])

    def test_changelog_respects_known_links(self):
        html = """
        <h3 id="2026-12-14-known">Known change</h3>
        """
        known = {"https://elevenlabs.io/docs/changelog#2026-12-14-known"}
        entries = elevenlabs.parse_changelog(
            html, "https://elevenlabs.io/docs/changelog", known, "X"
        )
        self.assertEqual(entries, [])

    def test_changelog_empty_html(self):
        self.assertEqual(elevenlabs.parse_changelog(None, "https://x", label="X"), [])
        self.assertEqual(elevenlabs.parse_changelog("", "https://x", label="X"), [])

    def test_scraper_returns_empty_on_fetch_failure(self):
        scraper = elevenlabs.scrape_changelog("X", "https://elevenlabs.io/docs/changelog")
        with patch.object(elevenlabs, "get_html", return_value=None):
            self.assertEqual(scraper(set()), [])


if __name__ == "__main__":
    unittest.main()
