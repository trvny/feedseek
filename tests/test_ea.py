import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "feed_generators"))

import ea


class EANewsTests(unittest.TestCase):
    """Franchise listing and cached history."""

    def test_franchise_news_preserves_article_urls_and_featured_entry(self):
        """Match edition links, including shared slugs and reused titles."""
        featured = {
            "slug": "featured",
            "title": "Title update",
            "publishingDate": "2026-12-04T15:00:00+01:00",
            "linkedTo": [{"type": "Game", "slug": "fc-27"}],
        }
        items = [
            {
                "slug": "featured",
                "title": "Title update",
                "linkedTo": [{"type": "Game", "slug": "fc-26"}],
            },
            {"slug": "series-update", "title": "Series update"},
            {
                "slug": "old-update",
                "title": "FC 26 update",
                "linkedTo": [{"type": "Game", "slug": "fc-26"}],
            },
            {"slug": "offsite", "title": "Unlinked news"},
            featured,
            None,
        ]
        page = {"props": {"pageProps": {
            "initialNewsData": {"featured": featured, "items": items},
        }}}
        html = (
            f'<script id="__NEXT_DATA__">{json.dumps(page)}</script>'
            '<a href="/pl/games/ea-sports-fc/fc-26/news/featured">FC 26</a>'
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
            "https://www.ea.com/pl/games/ea-sports-fc/fc-26/news/featured",
            "https://www.ea.com/pl/games/ea-sports-fc/news/series-update",
        ])
        self.assertEqual(posts[0]["date"].isoformat(), "2026-12-04T14:00:00+00:00")
        self.assertIsNone(posts[1]["date"])

    def test_franchise_cache_migration_preserves_entry_identity(self):
        """Reuse the franchise label while preserving the original article ID."""
        cached = {
            "source": "EA Sports FC 26 News PL",
            "link": "https://www.ea.com/pl/games/ea-sports-fc/fc-26/news/old",
        }
        with patch.object(ea, "run") as run:
            ea.main()

        options = run.call_args.kwargs
        migrated = options["cache_transform"](cached.copy())
        self.assertEqual(migrated, {**cached, "source": ea.FC_NEWS_LABEL})
        self.assertIsNone(options["dedupe_title_field"])
