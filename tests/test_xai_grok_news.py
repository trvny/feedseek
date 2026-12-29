"""Grok.com news belongs to the existing xAI aggregate."""

import sys
import unittest
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "feed_generators"))

import xai

HTML = """
<a href="/news/forrester"><span>Grok Build</span><span>22 Dec 2026</span><span>2 min<!-- --> read</span>
  <span>Named a Leader</span><span>Eleven vendors.</span><span>Read the post</span></a>
<a href="/news/android"><p><span>Grok Build</span><span>22 Dec 2026</span></p><h4>Order to agents</h4></a>
<a href="/news/memory"><time datetime="2026-09-16">16 Sept 2026</time>
  <span>Grok Build</span><span>Memory</span><span>Carries conventions.</span><span>Read</span></a>
<a href="/news">All news</a>
"""


class GrokNewsTests(unittest.TestCase):
    def test_card_layouts(self):
        with patch.object(xai, "_get_html", return_value=HTML):
            entries = xai.scrape_grok_news(set())
        self.assertEqual(
            [(e["title"], e["description"], e["date"].date().isoformat()) for e in entries],
            [
                ("Named a Leader", "Eleven vendors.", "2026-12-22"),
                ("Order to agents", "Order to agents", "2026-12-22"),
                ("Memory", "Carries conventions.", "2026-09-16"),
            ],
        )

    def test_posts_known_from_either_site_are_skipped(self):
        known = {"https://x.ai/news/forrester", "https://grok.com/news/android"}
        with patch.object(xai, "_get_html", return_value=HTML):
            entries = xai.scrape_grok_news(known)
        self.assertEqual([e["link"] for e in entries], ["https://grok.com/news/memory"])

    def test_overlapping_cached_rows_are_dropped(self):
        def row(source, link):
            return {"source": source, "link": link}

        keep = [
            row("xAI News", "https://x.ai/news/bot"),
            row("Grok.com News", "https://grok.com/news/memory"),
        ]
        drop = [
            row("Grok.com News", "https://grok.com/news/bot"),
            row("SpaceXSI News", "https://spacexsi.com/news/grok-4-7"),
            row("Grok Product Changelog", "https://grok.com/product/bot/changelog"),
        ]
        self.assertEqual(xai._drop_overlapping_news(keep + drop), keep)

    def test_cached_card_text_titles_are_repaired(self):
        cached = {
            "title": "16 Sept 2026 Grok Build Memory", "link": "https://grok.com/news/memory",
            "date": datetime(2026, 9, 16, tzinfo=UTC), "description": "x",
            "source": "Grok.com News", "entry_id": "tag:kept",
        }
        with (
            patch.object(xai, "load_cache", return_value={"entries": []}),
            patch.object(xai, "_seed_legacy_x_api_cache", return_value=[cached]),
            patch.object(xai, "scrape_all", side_effect=xai.scrape_grok_news),
            patch.object(xai, "_get_html", return_value=HTML),
            patch.object(xai, "enrich_entries"),
            patch.object(xai, "save_cache") as save,
            patch.object(xai, "save_atom_feed"),
        ):
            xai.main()
        rows = {e["link"]: e for e in save.call_args.args[1]}
        self.assertEqual(rows[cached["link"]]["title"], "Memory")
        self.assertEqual(rows[cached["link"]]["entry_id"], "tag:kept")


if __name__ == "__main__":
    unittest.main()
