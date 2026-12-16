"""Anthropic Alignment team and Claude developer RSS source regressions."""

import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "feed_generators"))

import _anthropic_base as base  # noqa: E402
import claude  # noqa: E402


class NewAnthropicClaudeSourcesTests(unittest.TestCase):
    def test_requested_sources_are_registered_once(self):
        anthology = [url for _, url, *_ in base.SOURCES]
        self.assertEqual(anthology.count("https://www.anthropic.com/research"), 1)
        self.assertEqual(anthology.count("https://www.anthropic.com/engineering"), 1)
        self.assertEqual(
            anthology.count("https://www.anthropic.com/research/team/alignment"), 1
        )
        self.assertEqual(anthology.count("https://www.anthropic.com/science"), 1)
        rss = [url for _, url in claude.RSS_SOURCES]
        for url in (
            "https://claude.dev/rss.xml",
            "https://claude.com/changelog/rss.xml",
            "https://claude.com/docs/cowork/changelog/rss.xml",
            "https://claude.com/docs/claude-science/changelog/rss.xml",
            "https://claude.com/docs/third-party/claude-desktop/configuration-changelog/rss.xml",
        ):
            self.assertEqual(rss.count(url), 1, url)

    def test_science_listing_uses_nearby_date(self):
        """Science cards keep the date beside the link; undated featured cards are skipped."""
        html = """
        <main>
          <div><a href="/research/featured-post">Featured</a></div>
          <div><span>Nov 9, 2026</span><a href="/research/claude-electronics-design">Electronics</a></div>
        </main>
        """
        with (
            patch.object(base, "fetch_page", return_value=html),
            patch.object(base, "fetch_article_meta", return_value={"title": "T", "summary": "S"}),
        ):
            posts = base.scrape_source(
                "Anthropic Science",
                "https://www.anthropic.com/science",
                "https://www.anthropic.com",
                "/research/",
                set(),
            )
        self.assertEqual([p["link"] for p in posts],
                         ["https://www.anthropic.com/research/claude-electronics-design"])
        self.assertEqual(posts[0]["date"].isoformat()[:10], "2026-11-09")

    def test_claude_changelog_articles(self):
        """Each changelog <article> yields title, link, date and summary."""
        html = """
        <article><div><span>Dec 4, 2026</span>
          <h2><a href="/changelog/inference-hooks">Inference hooks can check files</a></h2>
          <p>File checks are in beta.</p></div></article>
        <article><a href="/blog/other">not changelog</a></article>
        """
        with patch.object(claude, "fetch_page", return_value=html):
            posts = claude.scrape_claude_changelog(set())
        self.assertEqual(len(posts), 1)
        self.assertEqual(posts[0]["link"], "https://claude.com/changelog/inference-hooks")
        self.assertEqual(posts[0]["title"], "Inference hooks can check files")
        self.assertEqual(posts[0]["description"], "File checks are in beta.")
        self.assertEqual(posts[0]["date"].isoformat()[:10], "2026-12-04")

    def test_version_titles_only_dedupe_within_source(self):
        """Version titles dedupe by link only; ordinary titles still dedupe across sources."""
        entries = [
            {"title": "v18.1", "link": "https://a/1", "date": None, "source": "Claude Cowork"},
            {"title": "v18.1", "link": "https://b/1", "date": None,
             "source": "Claude Desktop configuration"},
            {"title": "v18.1", "link": "https://a/2", "date": None, "source": "Claude Cowork"},
            {"title": "Post", "link": "https://c/1", "date": None, "source": "Claude Blog"},
            {"title": "Post", "link": "https://d/1", "date": None, "source": "Claude Developer"},
            {"title": "Post", "link": "https://e/1", "date": None, "source": "Claude Cowork"},
            {"title": "Claude Code v18.1", "link": "https://f/1", "date": None,
             "source": "Claude Blog"},
        ]
        kept = claude.dedupe_by_link_and_title(entries)
        self.assertEqual(
            [e["link"] for e in kept],
            ["https://a/1", "https://b/1", "https://a/2", "https://c/1", "https://f/1"],
        )
        self.assertFalse([e for e in kept if claude._TITLE_KEY in e])

    def test_changelog_cached_page_is_not_empty(self):
        """All-cached page logs no empty-page warning."""
        html = '<article><span>Dec 4, 2026</span><h2><a href="/changelog/x">X</a></h2></article>'
        with (
            patch.object(claude, "fetch_page", return_value=html),
            self.assertNoLogs(claude.logger, level="WARNING"),
        ):
            self.assertEqual(claude.scrape_claude_changelog({"https://claude.com/changelog/x"}), [])

    def test_rss_body_falls_back_to_content_encoded(self):
        """Mintlify feeds without <description> use content:encoded."""
        xml = """<?xml version="1.0"?><rss xmlns:content="http://purl.org/rss/1.0/modules/content/"><channel>
        <item><title>0.1.76</title><link>https://claude.com/docs/x#0-1-76</link>
        <pubDate>Tue, 01 Dec 2026 23:06:27 GMT</pubDate>
        <content:encoded><![CDATA[<p>Windows fix.</p>]]></content:encoded></item>
        </channel></rss>"""
        with patch.object(claude, "fetch_page", return_value=xml):
            posts = claude.scrape_rss("Claude Science", "https://claude.com/x.xml", set())
        self.assertEqual(posts[0]["description"], "Windows fix.")

    def test_alignment_team_uses_nearby_date_and_ignores_team_links(self):
        html = """
        <main><table>
          <tr><td>May 7, 2026</td>
            <td><a href="/research/donating-our-open-source-alignment-tool">Study</a></td>
          </tr>
          <tr><td>May 8, 2026</td>
            <td><a href="/research/team/alignment">Alignment team</a></td>
          </tr>
        </table></main>
        """
        with (
            patch.object(base, "fetch_page", return_value=html),
            patch.object(
                base,
                "fetch_article_meta",
                return_value={"title": "Study", "summary": "Research", "image": None},
            ) as fetch_meta,
        ):
            posts = base.scrape_source(
                "Anthropic Alignment Research",
                "https://www.anthropic.com/research/team/alignment",
                "https://www.anthropic.com",
                "/research/",
                set(),
            )

        self.assertEqual(len(posts), 1)
        self.assertEqual(
            posts[0]["link"],
            "https://www.anthropic.com/research/donating-our-open-source-alignment-tool",
        )
        self.assertEqual(posts[0]["date"].strftime("%Y-%m-%d"), "2026-05-07")
        fetch_meta.assert_called_once()

    def test_overlapping_research_article_is_fetched_only_once(self):
        research = '<a href="/research/overlap">May 8, 2026 Overlap</a>'
        alignment = """
        <main>
          <div class="featured">
            <a href="/research/unique">Undated featured link</a>
          </div>
          <div><span>May 8, 2026</span><a href="/research/overlap/?utm_source=team">Overlap</a></div>
          <div><span>May 7, 2026</span><a href="/research/unique">Unique</a></div>
        </main>
        """

        def fetch(url):
            return alignment if url.endswith("/research/team/alignment") else research

        sources = [
            ("Anthropic Research", "https://www.anthropic.com/research",
             "https://www.anthropic.com", "/research/"),
            ("Anthropic Alignment Research",
             "https://www.anthropic.com/research/team/alignment",
             "https://www.anthropic.com", "/research/"),
        ]
        with (
            patch.object(base, "SOURCES", sources),
            patch.object(base, "fetch_page", side_effect=fetch),
            patch.object(
                base, "fetch_article_meta",
                return_value={"title": "Article", "summary": "", "image": None},
            ) as fetch_meta,
            patch.object(base, "scrape_red", return_value=[]),
        ):
            posts = base.scrape_all(set())

        self.assertEqual(
            [post["link"] for post in posts],
            ["https://www.anthropic.com/research/overlap",
             "https://www.anthropic.com/research/unique"],
        )
        self.assertEqual(fetch_meta.call_count, 2)
        self.assertEqual(posts[0]["source"], "Anthropic Research")
        self.assertEqual(posts[1]["source"], "Anthropic Alignment Research")

    def test_alignment_ignores_undated_link_in_shared_publication_wrapper(self):
        html = """
        <main><section>
          <a href="/research/undated">Undated report</a>
          <div><span>May 8, 2026</span>
            <a href="/research/dated">Dated report</a></div>
        </section></main>
        """
        with (
            patch.object(base, "fetch_page", return_value=html),
            patch.object(
                base, "fetch_article_meta",
                return_value={"title": "Paper", "summary": "", "image": None},
            ),
        ):
            posts = base.scrape_source(
                "Anthropic Alignment Research",
                "https://www.anthropic.com/research/team/alignment",
                "https://www.anthropic.com",
                "/research/",
                set(),
            )
        self.assertEqual(
            [post["link"] for post in posts],
            ["https://www.anthropic.com/research/dated"],
        )

    def test_new_source_empty_parses_warn_without_failing_other_sources(self):
        with (
            patch.object(base, "fetch_page", return_value="<html>Challenge</html>"),
            patch.object(base.logger, "warning") as warning,
        ):
            posts = base.scrape_source(
                "Anthropic Alignment Research",
                "https://www.anthropic.com/research/team/alignment",
                "https://www.anthropic.com",
                "/research/",
                set(),
            )
        self.assertEqual(posts, [])
        self.assertTrue(warning.called)

        with (
            patch.object(claude, "fetch_page", return_value="<rss><channel/></rss>"),
            patch.object(claude.logger, "warning") as warning,
        ):
            self.assertEqual(
                claude.scrape_rss("Claude Developer", "https://claude.dev/rss.xml", set()),
                [],
            )
        self.assertTrue(warning.called)

    def test_claude_dev_native_rss_uses_link_identity(self):
        cached = "https://claude.dev/blog/already-known"
        xml = f"""
        <rss version="2.0"><channel>
          <item>
            <title>New developer article</title>
            <link>https://claude.dev/blog/new-post</link>
            <pubDate>Thu, 15 Oct 2026 12:00:00 GMT</pubDate>
            <description>Engineering write-up</description>
          </item>
          <item><title>Cached</title><link>{cached}</link></item>
        </channel></rss>
        """
        with patch.object(claude, "fetch_page", return_value=xml):
            posts = claude.scrape_rss("Claude Developer", "https://claude.dev/rss.xml", {cached})
        self.assertEqual(len(posts), 1)
        self.assertEqual(posts[0]["link"], "https://claude.dev/blog/new-post")
        self.assertEqual(posts[0]["source"], "Claude Developer")
        self.assertEqual(posts[0]["date"].strftime("%Y-%m-%d"), "2026-10-15")


if __name__ == "__main__":
    unittest.main()
