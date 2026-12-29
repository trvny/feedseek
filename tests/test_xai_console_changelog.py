import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "feed_generators"))

import xai

RSS = """<rss version="2.0"><channel><item>
<title>Voice</title>
<link>https://grok.com/product/api/changelog#2026-09-29-voice</link>
<pubDate>Tue, 29 Sep 2026 00:00:00 GMT</pubDate>
<description>Export conversations from voice logs</description>
</item></channel></rss>"""


class XAIChangelogTests(unittest.TestCase):
    def test_console_rss_titles_carry_the_date(self):
        with patch("multi_rss.get_html", return_value=RSS) as fetch:
            entries = xai.scrape_console_changelog(set())

        fetch.assert_called_once_with("https://grok.com/product/api/changelog/rss.xml")
        self.assertEqual(entries[0]["title"], "Grok API: Voice — Sep 29, 2026")
        self.assertEqual(entries[0]["source"], "xAI Console changelog")

    def test_grok_release_notes_use_native_rss(self):
        with patch("multi_rss.get_html", return_value=RSS) as fetch:
            entries = xai.scrape_grok_release_notes(set())

        fetch.assert_called_once_with("https://grok.com/product/grok/changelog/rss.xml")
        self.assertEqual(entries[0]["source"], "Grok release notes")
        self.assertEqual(entries[0]["title"], "Voice — Sep 29, 2026")

    def test_news_date_comes_from_the_wrapper_of_one_article(self):
        html = """
        <main>
          <div><span>Oct 22, 2026</span><h2>Our Partner Network</h2>
            <a href="/news/partner-network">Read post</a></div>
          <div><a href="/news/undated">Undated</a></div>
        </main>
        """
        with patch.object(xai, "_get_html", return_value=html):
            entries = {entry["link"]: entry for entry in xai.scrape_news(set())}

        self.assertEqual(
            entries["https://x.ai/news/partner-network"]["date"].date().isoformat(), "2026-10-22"
        )
        self.assertEqual(
            entries["https://x.ai/news/partner-network"]["title"], "Our Partner Network"
        )
        self.assertEqual(
            entries["https://x.ai/news/undated"]["date"],
            xai.stable_fallback_date("https://x.ai/news/undated"),
        )

    def test_cached_news_with_made_up_date_is_corrected(self):
        link = "https://x.ai/news/grok"
        cached = {"title": "Grok", "link": link, "date": xai.stable_fallback_date(link),
                  "description": "Grok", "source": "xAI News", "entry_id": "tag:kept"}
        fresh = {**cached, "title": "Introducing Grok", "description": "Introducing Grok",
                 "date": xai.parse_date("Oct 22, 2026")}
        del fresh["entry_id"]
        with (
            patch.object(xai, "load_cache", return_value={"entries": [cached]}),
            patch.object(xai, "deserialize_entries", side_effect=lambda rows, **_: [dict(r) for r in rows]),
            patch.object(xai, "_seed_legacy_x_api_cache", side_effect=lambda rows: rows),
            patch.object(xai, "scrape_all", return_value=[fresh]) as scrape,
            patch.object(xai, "enrich_entries"),
            patch.object(xai, "save_cache") as save,
            patch.object(xai, "save_atom_feed"),
        ):
            self.assertTrue(xai.main())
        scrape.assert_called_once_with(set())
        (entry,) = save.call_args.args[1]
        self.assertEqual(
            (entry["entry_id"], entry["title"], entry["description"], entry["date"]),
            ("tag:kept", "Introducing Grok", "Introducing Grok", fresh["date"]),
        )


if __name__ == "__main__":
    unittest.main()
