import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "feed_generators"))

import ea


class EANewsTests(unittest.TestCase):
    def test_franchise_news_preserves_article_urls_and_featured_entry(self):
        featured = {
            "slug": "featured",
            "title": "New in FC 27",
            "publishingDate": "2026-12-04T15:00:00+01:00",
        }
        items = [
            {"slug": "series-update", "title": "Series update"},
            {"slug": "old-update", "title": "FC 26 update"},
            {"slug": "offsite", "title": "Unlinked news"},
            featured,
            None,
        ]
        page = {"props": {"pageProps": {
            "initialNewsData": {"featured": featured, "items": items},
        }}}
        html = (
            f'<script id="__NEXT_DATA__">{json.dumps(page)}</script>'
            '<a href="/pl/games/ea-sports-fc/fc-27/news/featured?utm_source=ea">Featured</a>'
            '<a href="/pl/games/ea-sports-fc/news/series-update">Series update</a>'
            '<a href="/pl/games/ea-sports-fc/fc-26/news/old-update">FC 26 update</a>'
            '<a href="https://example.com/pl/games/ea-sports-fc/news/offsite">Offsite</a>'
        )
        known = {"https://www.ea.com/pl/games/ea-sports-fc/fc-26/news/old-update"}

        with patch.object(ea, "get_html", return_value=html) as fetch:
            posts = ea.scrape_fc_news(known)

        fetch.assert_called_once_with(ea.FC_NEWS_URL)
        self.assertEqual([post["link"] for post in posts], [
            "https://www.ea.com/pl/games/ea-sports-fc/fc-27/news/featured",
            "https://www.ea.com/pl/games/ea-sports-fc/news/series-update",
        ])
        self.assertEqual(posts[0]["date"].isoformat(), "2026-12-04T14:00:00+00:00")
        self.assertIsNone(posts[1]["date"])
