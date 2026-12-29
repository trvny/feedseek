"""SpaceXSI / Grok.com sources belong to the existing xAI aggregate."""

import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "feed_generators"))
import xai


class SpaceXSIGrokSourcesTests(unittest.TestCase):
    def test_source_urls(self):
        self.assertEqual(xai.SPACEXSI_NEWS_URL, "https://spacexsi.com/news")
        self.assertEqual(xai.GROK_NEWS_URL, "https://grok.com/news")
        self.assertEqual(
            xai.GROK_PRODUCT_CHANGELOG_URL, "https://grok.com/product/changelog"
        )

    def test_spacexsi_news_scraper(self):
        html = """
        <article>
          <a href="/news/grok-4-7"><h2>Read post : Introducing Grok 4.7</h2></a>
          <time datetime="2026-12-20">Dec 20, 2026</time>
        </article>
        <a href="/news">All news</a>
        """
        with patch.object(xai, "_get_html", return_value=html):
            entries = xai.scrape_spacexsi_news(set())
        self.assertEqual(len(entries), 1)
        e = entries[0]
        self.assertEqual(e["title"], "Introducing Grok 4.7")
        self.assertEqual(e["link"], "https://spacexsi.com/news/grok-4-7")
        self.assertEqual(e["date"], datetime(2026, 12, 20, tzinfo=timezone.utc))
        self.assertEqual(e["source"], "SpaceXSI News")

    def test_grok_news_scraper(self):
        html = """
        <article>
          <a href="/news/how-we-built-grok-android"><h2>How we built Grok for Android</h2></a>
          <time datetime="2026-12-22">22 Dec 2026</time>
        </article>
        """
        with patch.object(xai, "_get_html", return_value=html):
            entries = xai.scrape_grok_news(set())
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["link"], "https://grok.com/news/how-we-built-grok-android")
        self.assertEqual(entries[0]["date"], datetime(2026, 12, 22, tzinfo=timezone.utc))
        self.assertEqual(entries[0]["source"], "Grok.com News")

    def test_grok_product_changelog_keeps_fragment(self):
        html = """
        <article>
          <a href="/product/bot/changelog#2026-12-20"><h3>Grok Bot update</h3></a>
          <time datetime="2026-12-20">Dec 20, 2026</time>
        </article>
        <a href="/product/changelog">Overview</a>
        """
        with patch.object(xai, "_get_html", return_value=html):
            entries = xai.scrape_grok_product_changelog(set())
        self.assertEqual(len(entries), 1)
        self.assertEqual(
            entries[0]["link"],
            "https://grok.com/product/bot/changelog#2026-12-20",
        )
        self.assertEqual(entries[0]["source"], "Grok Product Changelog")

    def test_scrapers_respect_known_links_and_failures(self):
        html = '<article><a href="/news/x"><h2>Some title here</h2></a><time datetime="2026-12-01"></time></article>'
        with patch.object(xai, "_get_html", return_value=html):
            self.assertEqual(
                xai.scrape_grok_news({"https://grok.com/news/x"}), []
            )
        with patch.object(xai, "_get_html", return_value=None):
            self.assertEqual(xai.scrape_spacexsi_news(set()), [])
            self.assertEqual(xai.scrape_grok_product_changelog(set()), [])


if __name__ == "__main__":
    unittest.main()
