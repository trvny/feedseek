import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "feed_generators"))

import aibridge  # noqa: E402


class AiBridgeTests(unittest.TestCase):
    def test_speakleash_source_is_registered(self):
        urls = {label: url for label, url, _ in aibridge.SOURCES}
        self.assertEqual(urls["SpeakLeash"], "https://speakleash.org/feed/")

    def test_innowacje_ai_source_is_registered(self):
        urls = {label: url for label, url, _ in aibridge.SOURCES}
        self.assertEqual(
            urls["Innowacje.ai"], "https://innowacje.ai/blog/feed.xml"
        )

    def test_repairs_answer_ai_toolcalling_entry(self):
        original = {
            "title": "The unauthorized tool call problem",
            "link": aibridge.ANSWER_AI_TOOLCALLING,
            "date": None,
            "description": "Getting requirements to build wheel ... done",
            "source": "Answer.AI",
        }

        repaired = aibridge.repair_answer_ai_entry(original)

        self.assertIsNot(repaired, original)
        self.assertIsNone(original["date"])
        self.assertEqual(
            repaired["date"], datetime(2026, 2, 18, tzinfo=timezone.utc)
        )
        self.assertEqual(
            repaired["description"], aibridge.ANSWER_AI_TOOLCALLING_DESCRIPTION
        )

    def test_answer_ai_scraper_applies_repair_to_fresh_entries(self):
        source_entry = {
            "title": "The unauthorized tool call problem",
            "link": aibridge.ANSWER_AI_TOOLCALLING,
            "date": datetime(2026, 7, 30, tzinfo=timezone.utc),
            "description": "bad generated summary",
            "source": "Answer.AI",
        }
        known_links = {"https://example.com/already-seen"}

        with patch.object(aibridge, "scrape_feed", return_value=[source_entry]) as scrape:
            entries = aibridge.scrape_answer_ai(known_links)

        scrape.assert_called_once_with(
            "Answer.AI", aibridge.ANSWER_AI_FEED, known_links, cap=40
        )
        self.assertEqual(
            entries[0]["date"], datetime(2026, 2, 18, tzinfo=timezone.utc)
        )
        self.assertEqual(
            entries[0]["description"], aibridge.ANSWER_AI_TOOLCALLING_DESCRIPTION
        )

    def test_minimax_news_scraper_parses_listing_cards(self):
        html = """
        <main>
          <a href="/news/minimax-m25/">
            <span>2026.2.12</span>
            <h3>MiniMax M2.5:\n Built for Real-World Productivity.</h3>
            <p>Frontier coding and agentic productivity model.</p>
            <span>Read More</span>
          </a>
          <a href="/news/minimax-m25">
            <span>2026.2.12</span><h3>Duplicate spelling</h3>
          </a>
          <a href="https://www.minimax.io/news/already-seen/">
            <span>Mar. 02 , 2026</span><h3>Already seen</h3>
          </a>
          <a href="/about">About MiniMax</a>
        </main>
        """
        known_links = {"https://www.minimax.io/news/already-seen"}

        with patch.object(aibridge, "get_html", return_value=html) as get_html:
            entries = aibridge.scrape_minimax_news(known_links)

        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["source"], "MiniMax")
        self.assertEqual(
            entries[0]["link"], "https://www.minimax.io/news/minimax-m25"
        )
        self.assertEqual(
            entries[0]["title"], "MiniMax M2.5: Built for Real-World Productivity."
        )
        self.assertEqual(
            entries[0]["date"], datetime(2026, 2, 12, tzinfo=timezone.utc)
        )
        self.assertEqual(
            entries[0]["description"],
            "Frontier coding and agentic productivity model.",
        )
        self.assertEqual(get_html.call_count, 1)

    def test_minimax_blog_scraper_parses_research_cards(self):
        html = """
        <main>
          <a href="/blog/minimax-h3/">
            <span>2026-07-31</span>
            <h3>MiniMax H3: An Open Model Breaking the Boundaries Between Tasks and Modalities</h3>
            <p>General-purpose omni-modal generation model.</p>
          </a>
          <a href="/news/company-update">Company news</a>
        </main>
        """

        with patch.object(aibridge, "get_html", return_value=html) as get_html:
            entries = aibridge.scrape_minimax_blog(set())

        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["source"], "MiniMax")
        self.assertEqual(
            entries[0]["link"], "https://www.minimax.io/blog/minimax-h3"
        )
        self.assertEqual(
            entries[0]["date"], datetime(2026, 7, 31, tzinfo=timezone.utc)
        )
        self.assertEqual(
            entries[0]["description"], "General-purpose omni-modal generation model."
        )
        self.assertEqual(get_html.call_count, 1)

    def test_minimax_news_scraper_uses_hydration_paths_as_fallback(self):
        listing_html = r'<script>window.__next_f.push(["\/news\/minimax-agent"])</script>'
        article_html = """
        <html>
          <head>
            <meta name="description" content="MiniMax Agent launch details.">
          </head>
          <body>
            <nav><h2>Company</h2></nav>
            <main>
              <span>06.19.2025</span>
              <h1>MiniMax Agent — Code is Cheap, Show Me the Requirement</h1>
            </main>
          </body>
        </html>
        """

        with patch.object(
            aibridge, "get_html", side_effect=[listing_html, article_html]
        ) as get_html:
            entries = aibridge.scrape_minimax_news(set())

        self.assertEqual(len(entries), 1)
        self.assertEqual(
            entries[0]["link"], "https://www.minimax.io/news/minimax-agent"
        )
        self.assertEqual(
            entries[0]["title"],
            "MiniMax Agent — Code is Cheap, Show Me the Requirement",
        )
        self.assertEqual(
            entries[0]["date"], datetime(2025, 6, 19, tzinfo=timezone.utc)
        )
        self.assertEqual(entries[0]["description"], "MiniMax Agent launch details.")
        self.assertEqual(get_html.call_count, 2)

    def test_minimax_hydration_scan_ignores_foreign_news_urls(self):
        listing_html = (
            '<script>const external="https://techcrunch.com/news/not-minimax";'
            'const local="/news/real-minimax";</script>'
        )
        article_html = "<main><h1>Real MiniMax</h1><time datetime='2026-05-25'></time></main>"

        with patch.object(
            aibridge, "get_html", side_effect=[listing_html, article_html]
        ) as get_html:
            entries = aibridge.scrape_minimax_news(set())

        self.assertEqual(len(entries), 1)
        self.assertEqual(
            entries[0]["link"], "https://www.minimax.io/news/real-minimax"
        )
        self.assertEqual(
            entries[0]["date"], datetime(2026, 5, 25, tzinfo=timezone.utc)
        )
        self.assertEqual(get_html.call_count, 2)

    def test_minimax_known_cards_do_not_log_layout_warning(self):
        listing_html = """
        <a href="/news/already-known">
          <span>2026-05-25</span><h3>Already known</h3>
        </a>
        """
        known_links = {"https://www.minimax.io/news/already-known"}

        with (
            patch.object(aibridge, "get_html", return_value=listing_html),
            patch.object(aibridge.logger, "warning") as warning,
        ):
            entries = aibridge.scrape_minimax_news(known_links)

        self.assertEqual(entries, [])
        warning.assert_not_called()

    def test_minimax_anchor_without_date_fetches_article_metadata(self):
        listing_html = """
        <a href="/news/hyperbond">
          <h3>MiniMax and Hyperbond Studio</h3>
          <p>Partner update.</p>
        </a>
        """
        article_html = """
        <html>
          <head><meta property="og:title" content="Wrong fallback title"></head>
          <body>
            <nav><h1>Navigation heading</h1></nav>
            <main>
              <time datetime="2026-02-04"></time>
              <h1>MiniMax and Hyperbond Studio: Bringing AI Companions to Life</h1>
              <p>Speech 2.8 powers every AI companion.</p>
            </main>
          </body>
        </html>
        """

        with patch.object(
            aibridge, "get_html", side_effect=[listing_html, article_html]
        ) as get_html:
            entries = aibridge.scrape_minimax_news(set())

        self.assertEqual(len(entries), 1)
        self.assertEqual(
            entries[0]["title"],
            "MiniMax and Hyperbond Studio: Bringing AI Companions to Life",
        )
        self.assertEqual(
            entries[0]["date"], datetime(2026, 2, 4, tzinfo=timezone.utc)
        )
        self.assertEqual(
            entries[0]["description"], "Speech 2.8 powers every AI companion."
        )
        self.assertEqual(get_html.call_count, 2)

    def test_minimax_month_name_date_accepts_ordinal_suffix(self):
        entry = aibridge._minimax_entry(
            "https://www.minimax.io/news/hyperbond",
            "<main><h1>Hyperbond</h1><p>Feb. 4th, 2026 Partner news</p></main>",
            full_page=True,
            fallback_date=False,
        )

        self.assertEqual(entry["date"], datetime(2026, 2, 4, tzinfo=timezone.utc))


    def test_pllum_blog_scraper_parses_listing_cards_and_dedupes(self):
        html = """
        <main>
          <article>
            <a href="/blog/posts/trzecie-sniadanie" aria-label="Trzecie Śniadanie z PLLuM za nami"></a>
            <h2>Trzecie Śniadanie z PLLuM za nami</h2>
            <div class="text-base line-clamp-3">Krótki opis wydarzenia.</div>
            <time datetime="2026-06-29T00:00:00.000Z">2026-06-29</time>
          </article>
          <article>
            <a href="/blog/posts/already-seen" aria-label="Already seen"></a>
            <h2>Already seen</h2>
            <time datetime="2026-05-21T00:00:00.000Z">2026-05-21</time>
          </article>
        </main>
        """
        known_links = {"https://pllum.org.pl/blog/posts/already-seen"}

        with patch.object(aibridge, "get_html", return_value=html):
            entries = aibridge.scrape_pllum_blog(known_links)

        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["source"], "PLLuM")
        self.assertEqual(entries[0]["link"], "https://pllum.org.pl/blog/posts/trzecie-sniadanie")
        self.assertEqual(entries[0]["title"], "Trzecie Śniadanie z PLLuM za nami")
        self.assertEqual(entries[0]["date"], datetime(2026, 6, 29, tzinfo=timezone.utc))
        self.assertEqual(entries[0]["description"], "Krótki opis wydarzenia.")


    def test_goodfire_research_scraper_parses_cards_and_dedupes(self):
        html = """
        <main>
          <article>
            <a href="/research/reward-hacking-activation-monitors">
              <h2>Models know when they’re reward hacking — and we can catch them at scale</h2>
            </a>
            <span>September 17, 2026</span>
            <p>Activation monitors reveal when agents know they are gaming rewards.</p>
          </article>
          <article>
            <a href="/research/reward-hacking-activation-monitors">
              <h2>Duplicate card</h2>
            </a>
            <span>September 17, 2026</span>
          </article>
          <a href="/research">Research index</a>
        </main>
        """

        with patch.object(aibridge, "get_html", return_value=html):
            entries = aibridge.scrape_goodfire_research(set())

        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["source"], "Goodfire Research")
        self.assertEqual(
            entries[0]["link"],
            "https://www.goodfire.com/research/reward-hacking-activation-monitors",
        )
        self.assertEqual(
            entries[0]["date"], datetime(2026, 9, 17, tzinfo=timezone.utc)
        )
        self.assertIn("Activation monitors", entries[0]["description"])

    def test_deepseek_news_scraper(self):
        html = """
        <div><a href="/en/news/deepseek-v4-1-flash/">News September 10, 2026 Introducing DeepSeek-V4.1-Flash</a></div>
        """
        with patch.object(aibridge, "get_html", return_value=html):
            entries = aibridge.scrape_deepseek_news(set())
        self.assertEqual(len(entries), 1)
        e = entries[0]
        self.assertEqual(e["source"], "DeepSeek News")
        self.assertEqual(e["link"], "https://www.deepseek.com/en/news/deepseek-v4-1-flash/")
        self.assertEqual(e["date"], datetime(2026, 9, 10, tzinfo=timezone.utc))
        self.assertIn("V4.1-Flash", e["title"])

    def test_deepseek_api_updates_scraper(self):
        html = """
        <main>
          <h2>Date: 2026-12-14 ​</h2>
          <h3>DeepSeek-V4.1-Flash-1214 Update ​</h3>
          <h2>Date: 2026-12-25</h2>
          <h3>Search API now supports image search</h3>
        </main>
        """
        with patch.object(aibridge, "get_html", return_value=html):
            entries = aibridge.scrape_deepseek_api_updates(set())
        self.assertEqual(len(entries), 2)
        self.assertEqual(entries[0]["date"], datetime(2026, 12, 14, tzinfo=timezone.utc))
        self.assertEqual(entries[0]["source"], "DeepSeek API Updates")
        self.assertIn("V4.1-Flash-1214", entries[0]["title"])
        self.assertIn("2026-12-14", entries[0]["link"])

    def test_deepseek_scrapers_fail_closed(self):
        with patch.object(aibridge, "get_html", return_value=None):
            self.assertEqual(aibridge.scrape_deepseek_news(set()), [])
            self.assertEqual(aibridge.scrape_deepseek_api_updates(set()), [])


if __name__ == "__main__":
    unittest.main()
