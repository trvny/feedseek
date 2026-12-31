import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "feed_generators"))

import critic  # noqa: E402


class CriticFeedTests(unittest.TestCase):
    def test_rt_native_source(self):
        self.assertEqual(
            critic.SOURCES,
            [("Rotten Tomatoes Editorial", "https://editorial.rottentomatoes.com/feed", 40)],
        )

    def test_opencritic_scraper(self):
        html = """
        <div class="row article">
          <a href="/news/42484/some-great-story"></a>
          <h3>Some Great Story</h3>
          <p>Summary text here.</p>
          <span>December 31, 2026</span>
        </div>
        """
        with patch.object(critic, "get_html", return_value=html):
            entries = critic.scrape_opencritic_news(set())
        self.assertEqual(len(entries), 1)
        e = entries[0]
        self.assertEqual(e["title"], "Some Great Story")
        self.assertEqual(e["link"], "https://opencritic.com/news/42484/some-great-story")
        self.assertEqual(e["date"], datetime(2026, 12, 31, tzinfo=timezone.utc))
        self.assertEqual(e["source"], "OpenCritic News")

    def test_metacritic_scraper_relative_dates(self):
        html = """
        <div><a href="/news/cool-thing/">Cool Thing</a><time>8 hours ago</time></div>
        <a href="/news/">News hub</a>
        """
        before = datetime.now(timezone.utc)
        with patch.object(critic, "get_html", return_value=html):
            entries = critic.scrape_metacritic_news(set())
        after = datetime.now(timezone.utc)
        self.assertEqual(len(entries), 1)
        e = entries[0]
        self.assertEqual(e["title"], "Cool Thing")
        self.assertEqual(e["link"], "https://www.metacritic.com/news/cool-thing/")
        self.assertEqual(e["source"], "Metacritic News")
        self.assertTrue(before - timedelta(hours=8, minutes=1) <= e["date"] <= after - timedelta(hours=7, minutes=59))

    def test_scrapers_fail_closed(self):
        with patch.object(critic, "get_html", return_value=None):
            self.assertEqual(critic.scrape_opencritic_news(set()), [])
            self.assertEqual(critic.scrape_metacritic_news(set()), [])

    def test_relative_date_parser(self):
        now = datetime.now(timezone.utc)
        d = critic._relative_date("posted 3 days ago")
        self.assertIsNotNone(d)
        self.assertAlmostEqual((now - d).total_seconds(), 3 * 86400, delta=5)
        self.assertIsNone(critic._relative_date("no date here"))


if __name__ == "__main__":
    unittest.main()
