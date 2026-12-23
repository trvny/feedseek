import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "feed_generators"))

import epicgames  # noqa: E402


class EpicGamesTests(unittest.TestCase):
    def test_store_rss_sources_registered(self):
        urls = {label: url for label, url, _ in epicgames.SOURCES}
        self.assertEqual(
            urls["Epic Games Store News (EN)"],
            "https://store.epicgames.com/news/rss?lang=en",
        )
        self.assertEqual(
            urls["Epic Games Store News (PL)"],
            "https://store.epicgames.com/pl/news/rss",
        )

    def test_recent_updates_parser_extracts_dated_h3_sections(self):
        import json as _json
        compiled = (
            'var x = _jsx(_components.h3, {id: "december-07-2026-docs-update", children: "December 07, 2026 Docs Update"}), " ", '
            '_jsx(_components.p, {children: "Store publishing tools updated."}), '
            '_jsx(_components.h3, {id: "november-30-2026-release", children: "November 30, 2026 Release"}), '
            '_jsx(_components.p, {children: "EOS SDK 1.17."}), '
            '_jsx(_components.h3, {id: "about", children: "About"})'
        )
        payload = {"props": {"pageProps": {"pageSource": {"compiledSource": compiled}}}}
        html = f'<script type="application/json">{_json.dumps(payload)}</script>'
        entries = epicgames.parse_recent_updates(html)
        titles = [e["title"] for e in entries]
        self.assertIn("December 07, 2026 Docs Update", titles)
        self.assertIn("November 30, 2026 Release", titles)
        self.assertNotIn("About", titles)
        first = entries[0]
        self.assertEqual(
            first["link"],
            "https://dev.epicgames.com/docs/epic-games-store/whats-new/recent-updates#december-07-2026-docs-update",
        )
        self.assertEqual(first["date"], datetime(2026, 12, 7, tzinfo=timezone.utc))
        self.assertEqual(first["source"], "EOS / Epic Games Store Recent Updates")
        self.assertIn("publishing tools", first["description"])

    def test_recent_updates_bad_html(self):
        self.assertEqual(epicgames.parse_recent_updates(None), [])
        self.assertEqual(epicgames.parse_recent_updates("<html>no json</html>"), [])

    def test_recent_updates_respects_known_links(self):
        import json as _json
        compiled = '_jsx(_components.h3, {id: "december-07-2026-docs-update", children: "December 07, 2026 Docs Update"})'
        payload = {"props": {"pageProps": {"pageSource": {"compiledSource": compiled}}}}
        html = f'<script type="application/json">{_json.dumps(payload)}</script>'
        known = {
            "https://dev.epicgames.com/docs/epic-games-store/whats-new/recent-updates#december-07-2026-docs-update"
        }
        self.assertEqual(epicgames.parse_recent_updates(html, known), [])

    def test_site_news_scraper(self):
        html = """
        <a href="/site/news/kitbash-acquires-artstation">KitBash Acquires ArtStation</a>
        <a href="/site/en-US/news">All news</a>
        """
        scraper = epicgames.make_site_news_scraper(
            "EpicGames.com News (EN)", "https://www.epicgames.com/site/en-US/news", "https://www.epicgames.com"
        )
        with patch.object(epicgames, "get_html", return_value=html):
            entries = scraper(set())
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["link"], "https://www.epicgames.com/site/news/kitbash-acquires-artstation")
        self.assertEqual(entries[0]["source"], "EpicGames.com News (EN)")
        self.assertIsNone(entries[0]["date"])

    def test_free_games_parser_keeps_only_zero_discount(self):
        payload = {
            "data": {"Catalog": {"searchStore": {"elements": [
                {"title": "Fortune Seller", "id": "abc", "namespace": "ns",
                 "productSlug": "fortune-seller-218103",
                 "promotions": {"promotionalOffers": [{"promotionalOffers": [
                     {"startDate": "2026-12-23T16:00:00.000Z", "endDate": "2026-12-24T16:00:00.000Z",
                      "discountSetting": {"discountType": "PERCENTAGE", "discountPercentage": 0}}]}]}},
                {"title": "Mystery Game 9", "id": "xyz", "namespace": "ns", "productSlug": "[]",
                 "promotions": {"promotionalOffers": []}},
                {"title": "Paid Game", "id": "p", "namespace": "ns", "productSlug": "paid-game",
                 "promotions": {"promotionalOffers": [{"promotionalOffers": [
                     {"startDate": "2026-12-20T00:00:00.000Z", "endDate": "2026-12-27T00:00:00.000Z",
                      "discountSetting": {"discountType": "PERCENTAGE", "discountPercentage": 50}}]}]}},
            ]}}}
        }
        entries = epicgames.parse_free_games(payload, "en-US", "US")
        self.assertEqual(len(entries), 1)
        e = entries[0]
        self.assertEqual(e["title"], "Free: Fortune Seller")
        self.assertEqual(e["link"], "https://store.epicgames.com/en-US/product/fortune-seller-218103")
        self.assertEqual(e["date"], datetime(2026, 12, 23, 16, tzinfo=timezone.utc))
        self.assertEqual(e["source"], "Epic Free Games (US)")

    def test_free_games_mystery_gets_stable_fragment_link(self):
        payload = {
            "data": {"Catalog": {"searchStore": {"elements": [
                {"title": "Mystery Game 9", "id": "xyz", "namespace": "ns", "productSlug": "[]",
                 "promotions": {"promotionalOffers": [{"promotionalOffers": [
                     {"startDate": "2026-12-23T16:00:00.000Z", "endDate": "2026-12-24T16:00:00.000Z",
                      "discountSetting": {"discountPercentage": 0}}]}]}},
            ]}}}
        }
        entries = epicgames.parse_free_games(payload, "pl", "PL")
        self.assertEqual(len(entries), 1)
        self.assertEqual(
            entries[0]["link"], "https://store.epicgames.com/pl/free-games#free-ns-xyz"
        )
        self.assertEqual(entries[0]["source"], "Epic Free Games (PL)")

    def test_free_games_bad_payload(self):
        self.assertEqual(epicgames.parse_free_games({}, "en-US", "US"), [])
        self.assertEqual(epicgames.parse_free_games({"data": {}}, "en-US", "US"), [])

    def test_free_games_scraper_failure_returns_empty(self):
        scraper = epicgames.make_free_games_scraper("en-US", "US")
        with patch.object(epicgames.requests, "post", side_effect=Exception("boom")):
            self.assertEqual(scraper(set()), [])


if __name__ == "__main__":
    unittest.main()
