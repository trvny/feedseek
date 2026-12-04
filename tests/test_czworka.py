import sys
import unittest
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "feed_generators"))

import czworka
from czworka import (
    FETCH_BASE_URL,
    PUBLIC_BASE_URL,
    _canonical,
    discover_links,
)


class CzworkaTests(unittest.TestCase):
    def test_canonical_keeps_existing_public_article_identity(self):
        self.assertEqual(
            _canonical(
                "https://czworka.online/10/216/Artykul/3718215,"
                "Zdjecia-do-drugiej-czesci"
            ),
            "https://www.polskieradio.pl/10/216/Artykul/3718215",
        )

    def test_discovery_prefers_public_article_host(self):
        html = (
            '<a href="/10/216/Artykul/3718215,example">Czwórka</a>'
            '<a href="/7/123/Artykul/9999999,other">Jedynka</a>'
        )

        self.assertEqual(
            discover_links(html),
            [f"{PUBLIC_BASE_URL}/10/216/Artykul/3718215,example"],
        )

    def test_homepage_discovery_prioritizes_full_listing(self):
        """Use the carousel only when the full portal listing fails."""
        full_url = f"{PUBLIC_BASE_URL}/10"
        article = "/10/218/Artykul/3760165"
        html = f'<a href="{article}">Czwórka</a>'
        expected = [PUBLIC_BASE_URL + article]

        with patch.object(czworka, "fetch_page", return_value=html) as fetch:
            self.assertEqual(czworka.fetch_homepage_links(), expected)
        fetch.assert_called_once_with(full_url, timeout=15)

        responses = [RuntimeError("offline"), html]
        with patch.object(czworka, "fetch_page", side_effect=responses) as fetch:
            self.assertEqual(czworka.fetch_homepage_links(), expected)
        urls = [call.args[0] for call in fetch.call_args_list]
        self.assertEqual(urls, [full_url, czworka.BLOG_URL])

    def test_fetch_article_falls_back_to_dedicated_host(self):
        url = f"{PUBLIC_BASE_URL}/10/218/Artykul/3732406"
        html = (
            '<meta property="og:title" content="Test title">'
            '<meta property="og:description" content="Test lead">'
        )

        with patch.object(czworka, "fetch_page", side_effect=[RuntimeError("404"), html]) as fetch:
            post = czworka.fetch_article(url)

        self.assertEqual(post["link"], url)
        self.assertEqual(post["title"], "Test title")
        self.assertEqual(
            [call.args[0] for call in fetch.call_args_list],
            [url, f"{FETCH_BASE_URL}/10/218/Artykul/3732406"],
        )

    def test_fetch_article_falls_back_from_soft_404(self):
        url = f"{PUBLIC_BASE_URL}/10/218/Artykul/3732406"
        soft_404 = "<html><body>Not found</body></html>"
        article = '<h1>Fallback title</h1><meta property="og:description" content="Lead">'

        with patch.object(czworka, "fetch_page", side_effect=[soft_404, article]) as fetch:
            post = czworka.fetch_article(url)

        self.assertEqual(post["title"], "Fallback title")
        self.assertEqual(len(fetch.call_args_list), 2)

    def test_main_keeps_last_good_feed_when_new_article_fetch_fails(self):
        old = {"link": f"{PUBLIC_BASE_URL}/10/218/Artykul/1"}
        new = f"{PUBLIC_BASE_URL}/10/218/Artykul/2"
        with (
            patch.object(czworka, "load_cache", return_value={"entries": [{}]}),
            patch.object(czworka, "deserialize_entries", return_value=[old]),
            patch.object(czworka, "fetch_homepage_links", return_value=[new]),
            patch.object(czworka, "fetch_new_articles", return_value=([], [new])),
            patch.object(czworka, "save_cache") as save_cache,
            patch.object(czworka, "save_atom_feed") as save_atom_feed,
        ):
            self.assertFalse(czworka.main())

        save_cache.assert_not_called()
        save_atom_feed.assert_not_called()

    def test_incremental_update_keeps_history_and_publishes_successful_articles(self):
        """Publish the new entry once and retain the cached article."""
        old = {
            "link": f"{PUBLIC_BASE_URL}/10/218/Artykul/1",
            "title": "Existing article",
            "description": "Existing lead",
            "date": datetime(2026, 12, 2, tzinfo=UTC),
        }
        new = {
            "link": f"{PUBLIC_BASE_URL}/10/218/Artykul/2",
            "title": "New article",
            "description": "New lead",
            "date": datetime(2026, 12, 4, tzinfo=UTC),
        }
        missing = f"{PUBLIC_BASE_URL}/10/218/Artykul/3"
        with (
            patch.object(czworka, "load_cache", return_value={"entries": [{}]}),
            patch.object(czworka, "deserialize_entries", return_value=[old]),
            patch.object(czworka, "fetch_homepage_links", return_value=[new["link"], missing]),
            patch.object(czworka, "fetch_new_articles", return_value=([new], [missing])) as fetch,
            patch.object(czworka, "enrich_entries"),
            patch.object(czworka, "save_cache") as save_cache,
            patch.object(czworka, "save_atom_feed") as save_atom_feed,
        ):
            self.assertTrue(czworka.main())
            self.assertFalse(czworka.main(full_reset=True))

        self.assertEqual(fetch.call_args_list[0].args[1], {old["link"]})
        save_cache.assert_called_once()
        posts = save_cache.call_args.args[1]
        self.assertEqual({post["link"] for post in posts}, {old["link"], new["link"]})
        save_atom_feed.assert_called_once()
        feed = save_atom_feed.call_args.args[0]
        self.assertCountEqual([entry.id() for entry in feed.entry()], [old["link"], new["link"]])


if __name__ == "__main__":
    unittest.main()
