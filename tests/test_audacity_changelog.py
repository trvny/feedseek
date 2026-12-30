import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "feed_generators"))

import audacity  # noqa: E402


class AudacityChangelogTests(unittest.TestCase):
    def test_changelog_scraper(self):
        html = """
        <a href="/changelog/4.0.2/">4.0.2 Current 2 Nov 2026</a>
        <a href="/changelog/4.0.1/">4.0.1 30 Sept 2026</a>
        <a href="/changelog/">All releases</a>
        """
        with patch.object(audacity, "get_html", return_value=html):
            entries = audacity.scrape_audacity_changelog(set())
        self.assertEqual(len(entries), 2)
        first = entries[0]
        self.assertEqual(first["title"], "Audacity 4.0.2")
        self.assertEqual(first["link"], "https://www.audacityteam.org/changelog/4.0.2/")
        self.assertEqual(first["date"], datetime(2026, 11, 2, tzinfo=timezone.utc))
        self.assertEqual(first["source"], "Audacity Changelog")
        self.assertEqual(entries[1]["date"], datetime(2026, 9, 30, tzinfo=timezone.utc))

    def test_changelog_respects_known_links(self):
        html = '<a href="/changelog/4.0.2/">4.0.2 2 Nov 2026</a>'
        with patch.object(audacity, "get_html", return_value=html):
            entries = audacity.scrape_audacity_changelog(
                {"https://www.audacityteam.org/changelog/4.0.2/"}
            )
        self.assertEqual(entries, [])

    def test_changelog_skips_undated_and_failures(self):
        html = '<a href="/changelog/4.0.2/">4.0.2 no date</a>'
        with patch.object(audacity, "get_html", return_value=html):
            self.assertEqual(audacity.scrape_audacity_changelog(set()), [])
        with patch.object(audacity, "get_html", return_value=None):
            self.assertEqual(audacity.scrape_audacity_changelog(set()), [])


if __name__ == "__main__":
    unittest.main()
