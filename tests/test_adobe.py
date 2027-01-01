import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "feed_generators"))

import adobe  # noqa: E402


class AdobeFeedTests(unittest.TestCase):
    def test_developer_rss_registered(self):
        self.assertEqual(
            adobe.SOURCES,
            [("Adobe Developer Blog", "https://blog.developer.adobe.com/rss.xml", 30)],
        )

    def test_newsroom_date_from_url(self):
        html = '<a href="https://news.adobe.com/news/2026/12/adobe-q4fy26-financial-results">Q4</a>'
        with patch.object(adobe, "get_html", return_value=html):
            entries = adobe.scrape_newsroom(set())
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["date"], datetime(2026, 12, 1, tzinfo=timezone.utc))
        self.assertEqual(entries[0]["source"], "Adobe Newsroom")

    def test_blog_publish_date_from_url(self):
        html = '<a href="/en/publish/2026/11/10/adobe-firefly-premiere-mobile">Firefly</a>'
        with patch.object(adobe, "get_html", return_value=html):
            entries = adobe.scrape_adobe_blog(set())
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["date"], datetime(2026, 11, 10, tzinfo=timezone.utc))
        self.assertEqual(
            entries[0]["link"],
            "https://blog.adobe.com/en/publish/2026/11/10/adobe-firefly-premiere-mobile",
        )

    def test_ai_news_scrapes_fragments(self):
        page = '<a href="/cc-shared/fragments/ai-hub/overview/news/6-up-news-media-blocks">x</a>'
        frag = '<a href="https://blog.adobe.com/en/publish/2026/06/18/adobe-firefly-introduces-new-agentic-capabilities">AI</a>'
        with patch.object(adobe, "get_html", side_effect=lambda u: page if u == adobe.AI_NEWS_URL else frag):
            entries = adobe.scrape_ai_news(set())
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["source"], "Adobe AI News")
        self.assertEqual(entries[0]["date"], datetime(2026, 6, 18, tzinfo=timezone.utc))

    def test_research_news_card_date(self):
        html = """
        <article><a href="https://research.adobe.com/news/some-story/">
        <h3>Some Story</h3><span>December 17, 2026</span></a></article>
        """
        with patch.object(adobe, "get_html", return_value=html):
            entries = adobe.scrape_research_news(set())
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["title"], "Some Story")
        self.assertEqual(entries[0]["date"], datetime(2026, 12, 17, tzinfo=timezone.utc))

    def test_scrapers_fail_closed(self):
        with patch.object(adobe, "get_html", return_value=None):
            self.assertEqual(adobe.scrape_newsroom(set()), [])
            self.assertEqual(adobe.scrape_adobe_blog(set()), [])
            self.assertEqual(adobe.scrape_research_news(set()), [])
            self.assertEqual(adobe.scrape_ai_news(set()), [])


if __name__ == "__main__":
    unittest.main()
