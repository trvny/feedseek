import sys
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "feed_generators"))

import topaz


NEWS_INDEX_HTML = """
<html><body>
<div class="v26-news-link">
  <img class="v26-news-link-image" src="https://cdn.example.com/news1.jpg"/>
  <div class="v26-news-link-content">
    <div class="tnb-label tnb-color-slate no-margin">Product News</div>
    <h2 class="tnb-h-xsmall no-margin text-wrap-normal">Big Release</h2>
  </div>
  <a href="/news/big-release" class="v26-news-link-float w-inline-block"></a>
</div>
<div class="v26-news-link">
  <img class="v26-news-link-image" src="https://cdn.example.com/news2.jpg"/>
  <div class="v26-news-link-content">
    <div class="tnb-label tnb-color-slate no-margin w-dyn-bind-empty"></div>
    <h2 class="tnb-h-xsmall no-margin text-wrap-normal">Case Study Post</h2>
  </div>
  <a href="/news/case-study-post" class="v26-news-link-float w-inline-block"></a>
</div>
</body></html>
"""

NEWS_ARTICLE_HTML = """
<html><body>
<div class="v26-news-info">
  <div class="v26-news-info-left">
    <div class="v26-h-label">December 15, 2026</div>
    <div class="v26-h-label">5 min</div>
  </div>
</div>
<div class="v26-news-main-content"><p>Body text of the announcement.</p></div>
</body></html>
"""

LEARN_INDEX_HTML = """
<html><body>
<div class="v25-article-card-wrap w-dyn-item">
  <div class="v25-article-card">
    <img src="https://cdn.example.com/learn1.jpg"/>
    <div class="v25-article-content">
      <div class="tnb-label tnb-color-slate">May 13, 2026</div>
      <h2 class="tnb-h-small article">How to Enhance Text</h2>
      <a href="/learn/how-to-enhance-text" class="v25-link-fill w-inline-block"></a>
    </div>
  </div>
</div>
<div class="v25-article-card-wrap w-dyn-item">
  <div class="v25-article-card">
    <img src="https://cdn.example.com/learn2.jpg"/>
    <div class="v25-article-content">
      <div class="tnb-label tnb-color-slate">Dec 16 2026</div>
      <h2 class="tnb-h-small article">Denoise Videos</h2>
      <a href="/learn/denoise-videos" class="v25-link-fill w-inline-block"></a>
    </div>
  </div>
</div>
</body></html>
"""

UPDATES_INDEX_HTML = """
<html><body>
<div class="v26-update-split w-dyn-item">
  <div class="v26-update-split-details">
    <div class="flex-h-between-center">
      <div class="v26-tag highlight">
        <img src="https://cdn.example.com/star.svg"/>
        <div class="tnb-label no-margin v26-text-shine">Latest Update</div>
      </div>
      <div class="tnb-label no-margin tnb-color-stone">December 15, 2026</div>
    </div>
    <h2 class="tnb-h-xlarge">Video Update</h2>
    <p class="tnb-p-medium text-wrap-balance">Upscale footage to 4K with Starlight.</p>
    <a href="https://www.topazlabs.com/updates/dec2026" class="tnb-button-medium w-inline-block">
      <div class="tnb-button-content static"><div class="v26-link-text">Read more</div></div>
    </a>
  </div>
  <div class="v26-update-split-visual">
    <a class="v26-update-image-wrap w-inline-block" href="https://www.topazlabs.com/updates/dec2026">
      <img class="v26-update-image" src="https://cdn.example.com/update1.jpg"/>
    </a>
  </div>
</div>
<div class="w-dyn-item">
  <div class="v25-medium-news">
    <div class="v26-medium-news-wrapper">
      <img class="v25-medium-news-image" src="https://cdn.example.com/update2.jpg"/>
    </div>
    <div class="v25-news-content large-copy">
      <div>
        <div class="tnb-label tnb-color-slate">August 4, 2026</div>
        <h2 class="tnb-h-xsmall">Definition Update</h2>
      </div>
    </div>
    <a class="v26-news-link-float w-inline-block" href="/updates/definition"></a>
  </div>
</div>
</body></html>
"""


def fake_get_html(mapping):
    def _get(url, **kwargs):
        return mapping.get(url)
    return _get


class TopazSourceTests(unittest.TestCase):
    def test_community_release_feeds_are_present(self):
        urls = {label: url for label, url, _ in topaz.SOURCES}
        self.assertEqual(
            urls["Topaz Photo releases"],
            "https://community.topazlabs.com/c/topaz-photo/topaz-photo-releases/117.rss",
        )
        self.assertEqual(
            urls["Topaz Video releases"],
            "https://community.topazlabs.com/c/topaz-video/topaz-video-releases/122.rss",
        )
        self.assertEqual(
            urls["Topaz Web Apps releases"],
            "https://community.topazlabs.com/c/web-apps/web-releases/141.rss",
        )
        self.assertEqual(
            urls["Topaz API releases"],
            "https://community.topazlabs.com/c/api/api-releases/136.rss",
        )

    def test_label_date_rejects_read_time_and_keep_dates(self):
        from bs4 import BeautifulSoup

        soup = BeautifulSoup(NEWS_ARTICLE_HTML, "html.parser")
        left = soup.select_one("div.v26-news-info-left")
        date = topaz._label_date(left)
        self.assertEqual(date, datetime(2026, 12, 15, tzinfo=UTC))
        self.assertIsNone(topaz._label_date(None))

    def test_news_scraper_reads_cards_and_article_dates(self):
        mapping = {
            topaz.NEWS_URL: NEWS_INDEX_HTML,
            "https://www.topazlabs.com/news/big-release": NEWS_ARTICLE_HTML,
            "https://www.topazlabs.com/news/case-study-post": NEWS_ARTICLE_HTML,
        }
        with patch.object(topaz, "get_html", side_effect=fake_get_html(mapping)):
            entries = topaz.scrape_topaz_news(frozenset())
        self.assertEqual(len(entries), 2)
        first = entries[0]
        self.assertEqual(first["title"], "Big Release")
        self.assertEqual(first["link"], "https://www.topazlabs.com/news/big-release")
        self.assertEqual(first["date"], datetime(2026, 12, 15, tzinfo=UTC))
        self.assertEqual(first["image"], "https://cdn.example.com/news1.jpg")
        self.assertEqual(first["categories"], ["Product News"])
        self.assertIn("Body text of the announcement.", first["description"])
        self.assertEqual(entries[1]["categories"], [])

    def test_news_scraper_skips_known_links_before_capping(self):
        known = frozenset({"https://www.topazlabs.com/news/big-release"})
        mapping = {
            topaz.NEWS_URL: NEWS_INDEX_HTML,
            "https://www.topazlabs.com/news/case-study-post": NEWS_ARTICLE_HTML,
        }
        with patch.object(topaz, "get_html", side_effect=fake_get_html(mapping)):
            entries = topaz.scrape_topaz_news(known)
        self.assertEqual([e["link"] for e in entries], ["https://www.topazlabs.com/news/case-study-post"])

    def test_news_scraper_survives_index_failure(self):
        with patch.object(topaz, "get_html", return_value=None):
            self.assertEqual(topaz.scrape_topaz_news(frozenset()), [])

    def test_news_scraper_skips_undatable_entries_for_retry(self):
        # Article fetch fails and the card carries no inline date: the entry
        # must be skipped (not stamped with a fabricated fallback date) so a
        # later run retries the lookup.
        mapping = {topaz.NEWS_URL: NEWS_INDEX_HTML}  # no article pages mapped
        with patch.object(topaz, "get_html", side_effect=fake_get_html(mapping)):
            entries = topaz.scrape_topaz_news(frozenset())
        self.assertEqual(entries, [])

    def test_news_scraper_uses_inline_card_date_when_fetch_fails(self):
        html = """
        <div class="v25-medium-news">
          <img class="v25-medium-news-image" src="https://cdn.example.com/n.jpg"/>
          <div class="tnb-label">December 18, 2026</div>
          <h2>Inline Dated News</h2>
          <a class="v26-news-link-float" href="/news/inline-dated"></a>
        </div>
        """
        mapping = {topaz.NEWS_URL: html}  # article page fetch fails
        with patch.object(topaz, "get_html", side_effect=fake_get_html(mapping)):
            entries = topaz.scrape_topaz_news(frozenset())
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["date"], datetime(2026, 12, 18, tzinfo=UTC))
        self.assertEqual(entries[0]["link"], "https://www.topazlabs.com/news/inline-dated")

    def test_learn_scraper_skips_cards_without_date_label(self):
        html = """
        <div class="v25-article-card">
          <img src="https://cdn.example.com/l.jpg"/>
          <div class="v25-article-content">
            <h2>Undated Tutorial</h2>
            <a href="/learn/undated" class="v25-link-fill w-inline-block"></a>
          </div>
        </div>
        """
        mapping = {topaz.LEARN_URL: html}
        with patch.object(topaz, "get_html", side_effect=fake_get_html(mapping)):
            self.assertEqual(topaz.scrape_topaz_learn(frozenset()), [])

    def test_updates_scraper_skips_cards_without_date_label(self):
        html = """
        <div class="v25-medium-news">
          <img class="v25-medium-news-image" src="https://cdn.example.com/u.jpg"/>
          <h2>Undated Update</h2>
          <a class="v26-news-link-float" href="/updates/undated"></a>
        </div>
        """
        mapping = {topaz.UPDATES_URL: html}
        with patch.object(topaz, "get_html", side_effect=fake_get_html(mapping)):
            self.assertEqual(topaz.scrape_topaz_updates(frozenset()), [])

    def test_learn_scraper_reads_inline_dates(self):
        mapping = {topaz.LEARN_URL: LEARN_INDEX_HTML}
        with patch.object(topaz, "get_html", side_effect=fake_get_html(mapping)):
            entries = topaz.scrape_topaz_learn(frozenset())
        self.assertEqual(len(entries), 2)
        self.assertEqual(entries[0]["date"], datetime(2026, 5, 13, tzinfo=UTC))
        self.assertEqual(entries[1]["date"], datetime(2026, 12, 16, tzinfo=UTC))
        self.assertEqual(entries[0]["link"], "https://www.topazlabs.com/learn/how-to-enhance-text")
        self.assertEqual(entries[0]["image"], "https://cdn.example.com/learn1.jpg")
        self.assertEqual(entries[0]["source"], "Topaz Learn")

    def test_updates_scraper_reads_date_blurb_and_image(self):
        mapping = {topaz.UPDATES_URL: UPDATES_INDEX_HTML}
        with patch.object(topaz, "get_html", side_effect=fake_get_html(mapping)):
            entries = topaz.scrape_topaz_updates(frozenset())
        self.assertEqual(len(entries), 2)
        entry = entries[0]
        self.assertEqual(entry["title"], "Video Update")
        self.assertEqual(entry["link"], "https://www.topazlabs.com/updates/dec2026")
        self.assertEqual(entry["date"], datetime(2026, 12, 15, tzinfo=UTC))
        self.assertEqual(entry["description"], "Upscale footage to 4K with Starlight.")
        self.assertEqual(entry["image"], "https://cdn.example.com/update1.jpg")
        self.assertEqual(entry["source"], "Topaz Updates")

        grid = entries[1]
        self.assertEqual(grid["title"], "Definition Update")
        self.assertEqual(grid["link"], "https://www.topazlabs.com/updates/definition")
        self.assertEqual(grid["date"], datetime(2026, 8, 4, tzinfo=UTC))
        self.assertEqual(grid["description"], "Definition Update")
        self.assertEqual(grid["image"], "https://cdn.example.com/update2.jpg")

    def test_updates_scraper_skips_known_links(self):
        known = frozenset({
            "https://www.topazlabs.com/updates/dec2026",
            "https://www.topazlabs.com/updates/definition",
        })
        mapping = {topaz.UPDATES_URL: UPDATES_INDEX_HTML}
        with patch.object(topaz, "get_html", side_effect=fake_get_html(mapping)):
            self.assertEqual(topaz.scrape_topaz_updates(known), [])

    def test_news_scraper_ignores_cross_promo_update_cards(self):
        html = NEWS_INDEX_HTML + """
        <div class="v25-medium-news">
          <img class="v25-medium-news-image" src="https://cdn.example.com/u.jpg"/>
          <div class="tnb-label">November 3, 2026</div>
          <h2>Wonder 4 Update</h2>
          <a class="v26-news-link-float" href="/updates/nov2026"></a>
        </div>
        """
        mapping = {
            topaz.NEWS_URL: html,
            "https://www.topazlabs.com/news/big-release": NEWS_ARTICLE_HTML,
            "https://www.topazlabs.com/news/case-study-post": NEWS_ARTICLE_HTML,
        }
        with patch.object(topaz, "get_html", side_effect=fake_get_html(mapping)):
            entries = topaz.scrape_topaz_news(frozenset())
        links = [e["link"] for e in entries]
        self.assertNotIn("https://www.topazlabs.com/updates/nov2026", links)
        self.assertEqual(len(entries), 2)


if __name__ == "__main__":
    unittest.main()
