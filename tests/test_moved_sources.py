"""Parsers rewritten after their source sites moved or changed layout."""

import json
import sys
import unittest
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "feed_generators"))

import aibridge
import cognition
import ea
import meta
import multi_rss
import pekao
import skillsllm
import thebatch
import youtube
from entry_identity import ENTRY_ID_FIELD, entry_id_for


class SharedTests(unittest.TestCase):
    def test_missing_space_in_root_tag_is_repaired(self):
        xml = (
            '<?xml version="1.0"?><rss version="2.0" xmlns:a="http://a/"xmlns:media="http://m/">'
            "<channel><item><title>Moon</title><link>https://example.com/moon</link>"
            "<pubDate>Tue, 22 Dec 2026 00:00:00 GMT</pubDate></item></channel></rss>"
        )
        with patch.object(multi_rss, "get_html", return_value=xml):
            entries = multi_rss.scrape_feed("NASA", "https://example.com/feed", set())
        self.assertEqual([entry["link"] for entry in entries], ["https://example.com/moon"])

    def test_moved_source_keeps_published_identity(self):
        def entry(link, source="Moved"):
            return {"title": "Same post", "link": link, "date": None, "source": source}

        cached = [entry("https://old.example/post"), entry("https://old.example/other", "Other")]
        published = entry_id_for("feed", cached[0])
        fresh = [
            entry("https://new.example/post", "Specific"),
            entry("https://new.example/post", "Moved"),
            entry("https://new.example/other", "Other"),
        ]

        multi_rss._relink_moved_entries("feed", fresh, cached, {"Moved", "Specific"})

        self.assertEqual(cached[0]["link"], "https://new.example/post")
        self.assertEqual(cached[0]["source"], "Specific")
        self.assertEqual(cached[0][ENTRY_ID_FIELD], published)
        self.assertEqual(entry_id_for("feed", cached[0]), published)
        self.assertEqual(cached[1], entry("https://old.example/other", "Other"))

    def test_moved_source_skips_ambiguous_titles(self):
        cached = [{"title": "Update", "link": "https://old.example/1", "date": None, "source": "Moved"}]
        fresh = [{**cached[0], "link": f"https://new.example/{n}"} for n in (1, 2)]
        multi_rss._relink_moved_entries("feed", fresh, cached, {"Moved"})
        self.assertEqual(cached[0]["link"], "https://old.example/1")

    def test_moved_source_leaves_recurring_titles_alone(self):
        def entry(link, day, title="Rider&#039;s Pitch Notes"):
            return {"title": title, "link": link, "date": datetime(2026, 12, day, tzinfo=UTC),
                    "source": "Moved"}

        for day, expected in ((1, "https://old.example/1"), (20, "https://new.example/2")):
            cached = [entry("https://old.example/1", day)]
            fresh = [entry("https://new.example/2", 21, "Rider's Pitch Notes")]
            multi_rss._relink_moved_entries("feed", fresh, cached, {"Moved"})
            self.assertEqual(cached[0]["link"], expected)

    def test_only_common_double_escapes_are_decoded_in_titles(self):
        xml = (
            "<rss><channel><item><title>Mercury&amp;#039;s orbit, &amp;notin kept</title>"
            "<link>https://example.com/a</link></item></channel></rss>"
        )
        with patch.object(multi_rss, "get_html", return_value=xml):
            entries = multi_rss.scrape_feed("ESA", "https://example.com/feed", set())
        self.assertEqual(entries[0]["title"], "Mercury's orbit, &notin kept")


class ListingTests(unittest.TestCase):
    def test_ea_cards_skip_articles_known_under_the_old_path(self):
        html = """
        <a href="/pl/news/new-game"><span>5 listopada 2026</span><h3>Nowa gra</h3></a>
        <a href="/pl/news/old-game"><span>4 listopada 2026</span><h3>Stara gra</h3></a>
        <a href="/pl/news/undated"><h3>Bez daty</h3></a>
        <a href="/pl/games"><span>5 listopada 2026</span><h3>Gry</h3></a>
        """
        with (
            patch.object(ea, "CARD_PAGES", [("EA News PL", "https://www.ea.com/pl/news")]),
            patch.object(ea, "get_html", return_value=html),
        ):
            entries = ea.scrape_news_cards({"https://www.ea.com/pl-pl/news/old-game"})
        self.assertEqual([entry["link"] for entry in entries], ["https://www.ea.com/pl/news/new-game"])
        self.assertEqual(entries[0]["date"].date().isoformat(), "2026-11-05")

    def test_thinking_machines_posts(self):
        html = """
        <a href="/blog/">Connectionism</a>
        <a href="/blog/taming-reward-seeking/"><h2>Taming Reward Seeking</h2>
          <time datetime="2026-12-23">Dec 23, 2026</time></a>
        """
        with patch.object(aibridge, "get_html", return_value=html):
            entries = aibridge.scrape_thinking_machines(set())
        self.assertEqual(
            [(entry["link"], entry["date"].date().isoformat()) for entry in entries],
            [("https://thinkingmachines.ai/blog/taming-reward-seeking/", "2026-12-23")],
        )

    def test_the_batch_reads_split_page_payload(self):
        payload = "x:" + json.dumps({"cards": [
            {"title": "Issue [384]", "excerpt": "News &amp; Insights", "href": "/the-batch/issue-384",
             "eyebrow": {"title": "Dec 18, 2026"}},
            {"title": "Tag", "href": "/the-batch/tag/letters"},
        ]}, separators=(",", ":"))
        html = "".join(
            f"<script>self.__next_f.push([1,{json.dumps(chunk)}])</script>"
            for chunk in (payload[:40], payload[40:])
        )
        with patch.object(thebatch, "get_html", return_value=html):
            entries = thebatch.scrape_thebatch(set())
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["link"], "https://www.deeplearning.ai/the-batch/issue-384/")
        self.assertEqual(entries[0]["description"], "News & Insights")
        self.assertEqual(entries[0]["date"], datetime(2026, 12, 18, tzinfo=UTC))

    def test_deeplearning_blog_cards(self):
        html = """<a href="/blog/thanks"><h2>Thanks</h2><p>Dear Friends</p>
        <time datetime="2025-12-22T09:12:55">December 22, 2025</time></a>
        <a href="/blog/category/news">News</a>"""
        with patch.object(thebatch, "get_html", return_value=html):
            entries = thebatch.scrape_blog({"https://www.deeplearning.ai/blog/other/"})
        self.assertEqual([entry["link"] for entry in entries], ["https://www.deeplearning.ai/blog/thanks/"])

    def test_cognition_cards_with_time_element(self):
        blog = """<a href="/blog/swe-2-1"><h2>Introducing SWE-2.1</h2>
        <time datetime="2026-11-24T08:00:00-08:00">2026.11.24</time><p>A major upgrade.</p></a>"""
        with patch.object(cognition, "_fetch", side_effect=["", blog]):
            entries = cognition.collect_cognition(set())
        self.assertEqual(entries[0]["title"], "Introducing SWE-2.1")
        self.assertEqual(entries[0]["description"], "A major upgrade.")
        self.assertEqual(entries[0]["date"], datetime(2026, 11, 24, 16, tzinfo=UTC))

    def test_devin_and_mem0_bold_date_headings(self):
        with patch.object(cognition, "_fetch", return_value="**December 23, 2026**\n\n## Sessions\n\nNew mode\n"):
            devin = cognition.collect_devin_release_notes(set())
        self.assertEqual(devin[0]["title"], "Devin updates — December 23, 2026")

        markdown = "# Highlights\n\n**2026-08-24**\n\nHarness plugin\n\n**Mem0 as a Plugin**\n\nText.\n"
        with patch.object(skillsllm, "fetch_url", return_value=markdown):
            mem0 = skillsllm.collect_mem0_changelog(set())
        self.assertEqual(mem0[0]["title"], "Mem0 as a Plugin")
        self.assertEqual(mem0[0]["description"], "Harness plugin")
        self.assertTrue(mem0[0]["link"].endswith("#2026-08-24"))

    def test_pekao_news_rows(self):
        html = """<ul><li class="year-tab"><a href="?year=2026">2026</a></li>
        <li><div class="header-db"><p>04.12.2026</p></div><h2>Uwaga na SMS-y</h2><p></p>
        <a href="/o-banku/aktualnosci/1/sms.html">Zobacz</a></li></ul>"""
        with patch.object(pekao, "get_html", return_value=html):
            entries = pekao.scrape_aktualnosci(set())
        self.assertEqual([entry["title"] for entry in entries], ["Uwaga na SMS-y"])
        self.assertEqual(entries[0]["date"].date().isoformat(), "2026-12-04")

    def test_youtube_trends_reports_have_distinct_titles(self):
        card = """<a class="glue-card" href="/trends/report/{0}/"><p data-cy="card-title">Shopping</p>
        <p data-cy="card-description">{0} edition</p></a>"""
        response = type("Response", (), {
            "text": card.format("tr26") + card.format("tr25"), "raise_for_status": lambda self: None,
        })()
        with patch.object(youtube.requests, "get", return_value=response):
            entries = youtube.collect_trends()
        self.assertEqual(
            [entry["title"] for entry in entries], ["Shopping: tr26 edition", "Shopping: tr25 edition"]
        )

    def test_meta_doc_changelog_titles_name_the_product(self):
        entry = {"title": "December 16, 2026", "link": "https://example.com/?filter=1"}
        with patch.object(meta, "collect_native_feed", return_value=[entry]):
            entries = meta.scrape_fb_doc_changelog("Pages API Changelog", "https://example.com/rss", set())
        self.assertEqual(entries[0]["title"], "Pages API \u2014 December 16, 2026")


if __name__ == "__main__":
    unittest.main()
