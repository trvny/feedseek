import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "feed_generators"))

import cdpr  # noqa: E402


class CdprTests(unittest.TestCase):
    def test_extract_date_dd_mm_yyyy(self):
        d = cdpr.extract_date("Patch 2.51 hits Cyberpunk 2077! 08.12.2026")
        self.assertEqual(d, datetime(2026, 12, 8, tzinfo=timezone.utc))

    def test_extract_date_polish_long(self):
        d = cdpr.extract_date("CD PROJEKT RED wygrywa dwie nagrody na The Game Awards 2026 11 grudnia 2026")
        self.assertEqual(d, datetime(2026, 12, 11, tzinfo=timezone.utc))

    def test_extract_date_none(self):
        self.assertIsNone(cdpr.extract_date("no date here"))
        self.assertIsNone(cdpr.extract_date(None))

    def test_listing_scraper(self):
        html = """
        <article>
          <a href="/en/news/52196/welcome-to-cyberpunk-night-city-stories">
            Welcome to Cyberpunk: Night City Stories 11.12.2026</a>
        </article>
        <article>
          <a href="/en/news/52183/patch-2-51">Patch 2.51 hits Cyberpunk 2077! 08.12.2026</a>
        </article>
        <a href="/en/news">All news</a>
        """
        scraper = cdpr.make_listing_scraper(
            "Cyberpunk.net News (EN)", "https://www.cyberpunk.net/news", "/en/news/", "https://www.cyberpunk.net"
        )
        with patch.object(cdpr, "get_html", return_value=html):
            entries = scraper(set())
        titles = [e["title"] for e in entries]
        self.assertIn("Welcome to Cyberpunk: Night City Stories 11.12.2026", titles)
        self.assertEqual(entries[0]["link"], "https://www.cyberpunk.net/en/news/52196/welcome-to-cyberpunk-night-city-stories")
        self.assertEqual(entries[0]["date"], datetime(2026, 12, 11, tzinfo=timezone.utc))
        self.assertEqual(entries[0]["source"], "Cyberpunk.net News (EN)")
        # index link excluded
        self.assertEqual(len(entries), 2)

    def test_listing_scraper_respects_known_links(self):
        html = '<a href="/pl/news/1940/some-slug">Some press release 11 grudnia 2026</a>'
        scraper = cdpr.make_listing_scraper(
            "CD PROJEKT RED Press (PL)", "https://press.cdprojektred.com/pl/news", "/pl/news/", "https://press.cdprojektred.com"
        )
        with patch.object(cdpr, "get_html", return_value=html):
            entries = scraper({"https://press.cdprojektred.com/pl/news/1940/some-slug"})
        self.assertEqual(entries, [])

    def test_blog_api_parser(self):
        payload = {
            "success": True,
            "count": 1,
            "data": [{
                "id": 208,
                "title": "Chatting with the first <em>Witcher</em> movie director",
                "slug": "chatting-with-the-first-witcher-movie-director",
                "contentShort": "25 years after its premiere.",
                "publishedAt": "December 15, 2026",
                "updatedAt": "2026-12-17T11:20:43+00:00",
                "imagePanoramic": "https://common.cdn.cdpr.app/x.jpeg",
            }],
        }
        resp = unittest.mock.Mock(status_code=200)
        resp.json.return_value = payload
        with patch.object(cdpr.requests, "post", return_value=resp):
            entries = cdpr.scrape_blog_api(set())
        self.assertEqual(len(entries), 1)
        e = entries[0]
        self.assertEqual(e["title"], "Chatting with the first Witcher movie director")
        self.assertEqual(e["link"], "https://www.cdprojektred.com/en/blog/chatting-with-the-first-witcher-movie-director")
        self.assertEqual(e["date"], datetime(2026, 12, 15, tzinfo=timezone.utc))
        self.assertEqual(e["source"], "Beyond the Game Blog")
        self.assertEqual(e["image"], "https://common.cdn.cdpr.app/x.jpeg")

    def test_blog_api_failure_returns_empty(self):
        with patch.object(cdpr.requests, "post", side_effect=Exception("boom")):
            self.assertEqual(cdpr.scrape_blog_api(set()), [])


if __name__ == "__main__":
    unittest.main()
