import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "feed_generators"))

import anthropic  # noqa: E402
import aibridge  # noqa: E402
import claude  # noqa: E402
import development  # noqa: E402
import europa  # noqa: E402
import github  # noqa: E402
import google  # noqa: E402
import huggingface  # noqa: E402
import js_node  # noqa: E402
import microsoft  # noqa: E402
import medium  # noqa: E402
import netflix  # noqa: E402
import opensource  # noqa: E402
import pap  # noqa: E402
import python  # noqa: E402
import rutracker  # noqa: E402
import saas  # noqa: E402
import skillsllm  # noqa: E402
import spotify  # noqa: E402


class RequestedFeedSourcesTests(unittest.TestCase):
    def test_js_node_aggregates_unified_and_mdx_rss_once(self):
        sources = {(label, url): cap for label, url, cap in js_node.SOURCES}
        expected = {
            ("unified", "https://unifiedjs.com/rss.xml"),
            ("MDX", "https://mdxjs.com/rss.xml"),
        }
        self.assertEqual({source for source in sources if source in expected}, expected)
        for label, url in expected:
            self.assertEqual(sources[(label, url)], 30)
            self.assertEqual(sum(src_url == url for _, src_url, _ in js_node.SOURCES), 1)

    def test_anthropic_research_is_aggregated(self):
        urls = {source[1] for source in anthropic.SOURCES}
        self.assertIn("https://www.anthropic.com/research", urls)

    def test_skillsllm_native_feeds_include_requested_sources(self):
        urls = {source[1] for source in skillsllm.NATIVE_FEEDS}
        self.assertNotIn("https://huggingface.co/blog/feed.xml", urls)
        self.assertIn("https://www.mindstudio.ai/rss.xml", urls)
        self.assertIn("https://www.mintlify.com/docs/changelog/rss.xml", urls)
        self.assertIn("https://www.mintlify.com/feed.xml", urls)

    def test_huggingface_owns_its_blog_source(self):
        sources = dict(huggingface.doc_sources())
        self.assertEqual(
            sources["Hugging Face Blog"],
            "https://huggingface.co/blog/feed.xml",
        )
        self.assertEqual(sources["Hugging Face Posts"], "https://huggingface.co/posts")
        self.assertEqual(
            sources["Hugging Face Trending Papers"],
            "https://huggingface.co/papers/trending",
        )

    def test_claude_includes_platform_release_notes_feed(self):
        urls = {source[1] for source in claude.RSS_SOURCES}
        self.assertIn(
            "https://platform.claude.com/docs/en/release-notes/feed.xml", urls
        )

    def test_claude_migrates_legacy_platform_rows_after_rss_success(self):
        legacy_link = (
            "https://platform.claude.com/docs/en/release-notes/"
            "overview#example"
        )
        legacy = {
            "link": legacy_link,
            "source": claude.LEGACY_PLATFORM_RELEASE_SOURCE,
        }
        other = {
            "link": "https://claude.com/blog/example",
            "source": "Claude Blog",
        }
        native = {"link": legacy_link, "source": "Claude Platform"}

        known = claude._known_links_for_refresh([legacy, other])
        self.assertNotIn(legacy_link, known)
        self.assertIn(other["link"], known)
        self.assertEqual(
            claude._cache_for_merge([legacy, other], []),
            [legacy, other],
        )
        self.assertEqual(
            claude._cache_for_merge([legacy, other], [native]),
            [other],
        )

    def test_refreshed_fallback_sources_are_registered(self):
        europa_urls = {source[1] for source in europa.SOURCES}
        pap_urls = {source[1] for source in pap.SOURCES}
        saas_urls = {source[1] for source in saas.NATIVE_FEEDS}

        self.assertIn(
            "https://news.google.com/rss/search"
            "?q=site:europeanlawblog.eu&hl=en&gl=US&ceid=US:en",
            europa_urls,
        )
        self.assertIn(
            "https://news.google.com/rss/search"
            "?q=site:naukawpolsce.pl&hl=pl&gl=PL&ceid=PL:pl",
            pap_urls,
        )
        self.assertNotIn(
            "https://github.com/upstash/workflow-js/releases.atom",
            saas_urls,
        )

    def test_netflix_includes_requested_feeds(self):
        urls = {source[1] for source in netflix.SOURCES}
        self.assertEqual(
            urls,
            {
                "https://about.netflix.com/feed.xml",
                "https://about.netflix.com/pl/feed.xml",
                "https://netflixlife.com/feed/",
                "https://news.newonnetflix.info/feed/",
                "https://usa.newonnetflix.info/feed/",
                "https://uk.newonnetflix.info/feed/",
                "https://www.whats-on-netflix.com/feed/",
            },
        )
    def test_opensource_includes_posit_blog(self):
        urls = {source[1] for source in opensource.SOURCES}
        self.assertIn("https://opensource.posit.co/blog/index.xml", urls)

    def test_saas_includes_netlify_sources(self):
        urls = {source[1] for source in saas.NATIVE_FEEDS}
        self.assertIn("https://www.netlify.com/feed.xml", urls)
        self.assertIn("https://www.netlify.com/changelog/feed.xml", urls)
        self.assertIn("https://www.netlify.com/knowledge-base/feed.xml", urls)

    def test_saas_retires_ai_elements_docs_feed(self):
        urls = {source[1] for source in saas.NATIVE_FEEDS}
        self.assertNotIn("https://elements.ai-sdk.dev/rss.xml", urls)
        self.assertIn("AI Elements", saas.RETIRED_CACHE_SOURCES)
        cached = [
            {"source": "AI Elements", "link": "https://elements.ai-sdk.dev/components/foo"},
            {"source": "Vercel", "link": "https://vercel.com/blog/example"},
        ]
        self.assertEqual(saas._active_cached_entries(cached), [cached[1]])

    def test_medium_includes_requested_sources_once(self):
        sources = {(label, url) for label, url, _ in medium.SOURCES}
        requested = {
            ("Google Cloud", "https://medium.com/feed/google-cloud"),
            ("Artificial Intelligence in Plain English", "https://ai.plainenglish.io/feed"),
            ("David Rodenas PhD", "https://drpicox.medium.com/feed"),
            ("Towards AI", "https://pub.towardsai.net/feed"),
            ("AI Advances", "https://aiadvances.org/feed"),
            ("Predict", "https://medium.com/feed/predict"),
            ("Data Science Collective", "https://medium.com/feed/data-science-collective"),
            ("Netflix TechBlog", "https://netflixtechblog.com/feed"),
            ("Netflix Technology Blog – Medium", "https://netflixtechblog.medium.com/feed"),
            ("Omio Engineering", "https://engineering.omio.com/feed"),
            ("Level Up Coding", "https://levelup.gitconnected.com/feed"),
            ("Skill Stuff", "https://medium.com/feed/skillstuff"),
            ("Stackademic", "https://blog.stackademic.com/feed"),
            ("Let’s Code Future", "https://medium.com/feed/lets-code-future"),
            ("Artificial Corner", "https://medium.com/feed/artificial-corner"),
        }
        self.assertTrue(requested <= sources)
        labels = [label for label, _, _ in medium.SOURCES]
        self.assertEqual(labels.count("Google Cloud"), 1)
        self.assertEqual(labels.count("Predict"), 1)

    def test_medium_uses_hard_caps_for_broad_publications(self):
        self.assertEqual(medium.PER_SOURCE_CAPS[""], 6)
        for label in (
            "Artificial Intelligence in Plain English",
            "Towards AI",
            "AI Advances",
            "Predict",
            "Data Science Collective",
            "Level Up Coding",
            "Skill Stuff",
            "Stackademic",
            "Let’s Code Future",
            "Artificial Corner",
        ):
            self.assertEqual(medium.PER_SOURCE_CAPS[label], 4)

    def test_microsoft_includes_requested_sources(self):
        urls = {source[1] for source in microsoft.SOURCES}
        self.assertIn("https://opensource.microsoft.com/blog/feed/", urls)
        self.assertIn("https://microsoft.github.io/mcscatblog/feed.xml", urls)
        self.assertIn("https://www.firegiant.com/blog/rss.xml", urls)
        self.assertIn("https://blog.pwabuilder.com/feed.xml", urls)
        self.assertNotIn(
            "https://blog.pwabuilder.com/feed.xml",
            {source[1] for source in js_node.SOURCES},
        )

    def test_skillsllm_retires_mem0_sitemap_sources(self):
        self.assertNotIn(
            "https://mem0.ai/sitemap.xml",
            {source["sitemap"] for source in skillsllm.SOURCES},
        )
        self.assertTrue(
            {"Mem0 Blog", "Mem0 Research"}.issubset(skillsllm._RETIRED_CACHE_SOURCES)
        )
        self.assertTrue(callable(skillsllm.collect_mem0_changelog))
        self.assertEqual(
            skillsllm._active_retry_counts({
                "Mem0 Blog": {"https://mem0.ai/blog/post": 3},
                "Mem0 Research": {"https://mem0.ai/research": 1},
                "Desktop Commander": {"https://desktopcommander.app/blog/test": 2},
            }),
            {"Desktop Commander": {"https://desktopcommander.app/blog/test": 2}},
        )

    def test_aibridge_mistral_release_notes(self):
        index = """
        <a href="/resources/release-note/2026-10-30-example">
          <time datetime="2026-10-30T00:00:00.000Z">October 30, 2026</time>
          <span>What's new</span><span>Models</span>
          <h3>Example Mistral release</h3>
        </a>
        <a href="/resources/changelogs"><h3>Not a release</h3></a>
        """
        with patch.object(aibridge, "get_html", return_value=index):
            entries = aibridge.scrape_mistral_release_notes(set())
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["source"], "Mistral Release Notes")
        self.assertEqual(entries[0]["categories"], ["mistral-release-notes"])
        self.assertEqual(entries[0]["date"].strftime("%Y-%m-%d"), "2026-10-30")
        self.assertEqual(
            entries[0]["link"],
            "https://docs.mistral.ai/resources/release-note/2026-10-30-example",
        )
        with patch.object(aibridge, "get_html", return_value=index):
            self.assertEqual(
                aibridge.scrape_mistral_release_notes({entries[0]["link"]}), []
            )

    def test_skillsllm_includes_desktop_commander_blog(self):
        sources = {source["label"]: source for source in skillsllm.SOURCES}
        desktop_commander = sources["Desktop Commander"]
        self.assertEqual(
            desktop_commander["sitemap"],
            "https://desktopcommander.app/sitemap.xml",
        )
        self.assertTrue(
            desktop_commander["include"](
                "https://desktopcommander.app/blog/ai-code-review-with-desktop-commander-a-practical-guide/"
            )
        )
        self.assertFalse(
            desktop_commander["include"](
                "https://desktopcommander.app/blog/category/mcp/"
            )
        )
        self.assertFalse(
            desktop_commander["include"]("https://desktopcommander.app/blog/about/")
        )
        self.assertFalse(
            desktop_commander["include"]("https://desktopcommander.app/blog/contact/")
        )

    def test_rutracker_contains_all_requested_atom_feeds(self):
        urls = {source[1] for source in rutracker.SOURCES}
        self.assertEqual(
            urls,
            {
                "https://feed.rutracker.cc/atom/f/0.atom",
                "https://feed.rutracker.cc/atom/f/1960.atom",
                "https://feed.rutracker.cc/atom/f/1880.atom",
                "https://feed.rutracker.cc/atom/f/1893.atom",
                "https://feed.rutracker.cc/atom/f/1397.atom",
                "https://feed.rutracker.cc/atom/f/1857.atom",
                "https://feed.rutracker.cc/atom/f/784.atom",
                "https://feed.rutracker.cc/atom/f/786.atom",
                "https://feed.rutracker.cc/atom/f/1631.atom",
                "https://feed.rutracker.cc/atom/f/2331.atom",
            },
        )

    def test_spotify_includes_distrokid_blog(self):
        self.assertIn(
            (spotify.DISTROKID_LABEL, spotify.DISTROKID_BLOG_URL),
            spotify.doc_sources(),
        )

    def test_github_includes_beeware_news(self):
        self.assertIn(
            (github.BEEWARE_LABEL, github.BEEWARE_NEWS_URL),
            github.doc_sources(),
        )

    def test_github_includes_star_history_sources(self):
        urls = {source[1] for source in github.SOURCES}
        self.assertIn(github.STAR_HISTORY_NEWSLETTER_RSS_URL, urls)
        docs = dict(github.doc_sources())
        self.assertEqual(docs["Star History"], github.STAR_HISTORY_URL)
        self.assertEqual(
            docs[github.STAR_HISTORY_BLOG_LABEL], github.STAR_HISTORY_BLOG_URL
        )

    def test_github_parses_star_history_blog_index(self):
        html = """
        <a href="/blog/example-post">
          <div><h2>Example post</h2><span>Sep 2, 2026</span></div>
        </a>
        """
        entries = github._parse_star_history_blog(html)
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["title"], "Example post")
        self.assertEqual(
            entries[0]["link"], "https://www.star-history.com/blog/example-post"
        )
        self.assertEqual(entries[0]["date"].isoformat(), "2026-09-02T00:00:00+00:00")
        self.assertEqual(entries[0]["source"], github.STAR_HISTORY_BLOG_LABEL)

    def test_development_includes_paolino_feed(self):
        urls = {source[1] for source in development.SOURCES}
        self.assertIn("https://paolino.me/feed.xml", urls)

    def test_saas_includes_genymotion_blog(self):
        urls = {source[1] for source in saas.NATIVE_FEEDS}
        self.assertIn("https://www.genymotion.com/blog/feed/", urls)

    def test_python_includes_anaconda_feed(self):
        urls = {source[1] for source in python.SOURCES}
        self.assertIn("https://www.anaconda.com/feed", urls)

    def test_google_already_includes_firebase_feed(self):
        urls = {source.url for source in google.SOURCES}
        self.assertIn("https://firebase.blog/rss.xml", urls)

    def test_google_includes_requested_cloud_release_note_feeds(self):
        urls = {source.url for source in google.SOURCES}
        self.assertIn(
            "https://docs.cloud.google.com/feeds/architecture-center-release-notes.xml",
            urls,
        )
        self.assertIn(
            "https://docs.cloud.google.com/feeds/gcp-release-notes.xml",
            urls,
        )

    def test_google_parses_gemini_release_notes(self):
        html = """
        <main>
          <div><h2>2026.11.17</h2><h3>Nowe funkcje</h3><ul><li>Bez akapitu.</li><li><p>Opis aktualizacji.</p></li></ul></div>
          <div><h2>2026.10.13</h2><h3>Druga funkcja</h3><p>Inny opis.</p></div>
          <div><h2>2026.99.99</h2><p>Invalid date</p></div>
        </main>
        """
        entries = google._parse_gemini_release_notes(html)
        self.assertEqual(len(entries), 2)
        self.assertEqual(entries[0]["date"].isoformat(), "2026-11-17T00:00:00+00:00")
        self.assertEqual(
            entries[0]["description"], "Nowe funkcje Bez akapitu. Opis aktualizacji."
        )
        self.assertTrue(entries[0]["image_checked"])
        self.assertNotIn("Inny opis.", entries[0]["description"])
        self.assertEqual(entries[0]["source"], google.GEMINI_RELEASE_NOTES_LABEL)
        self.assertEqual(
            entries[0]["link"],
            "https://gemini.google/pl/release-notes/?hl=pl#:~:text=2026.11.17",
        )
        self.assertNotEqual(entries[0]["link"], entries[1]["link"])

    def test_google_includes_antigravity_blog_and_changelog(self):
        self.assertIn(
            "https://antigravity.google/blog/rss.xml", {src.url for src in google.SOURCES}
        )
        self.assertEqual(
            google.ANTIGRAVITY_CHANGELOG,
            "https://antigravity.google/docs/changelog/",
        )

    def test_google_parses_antigravity_changelog_release(self):
        html = """
        <article>
          <div><h3><a href="/releases?tab=hub&amp;version=2.6.0">v2.6.0</a></h3>
          <time>August 7, 2026</time></div>
          <h3>Faster long conversations, more reliable hooks and subagents</h3>
          <p>Conversations with long histories now open faster.</p>
          <h4>Improvements<span>(9)</span></h4>
          <ul><li>Improved the ask questions panel.</li></ul>
        </article>
        """
        entries = google._parse_antigravity_changelog(html)
        self.assertEqual(len(entries), 1)
        self.assertEqual(
            entries[0]["title"],
            "Antigravity 2.6.0 — Faster long conversations, more reliable hooks and subagents",
        )
        self.assertEqual(entries[0]["date"].isoformat(), "2026-08-07T00:00:00+00:00")
        self.assertEqual(
            entries[0]["description"],
            "Conversations with long histories now open faster.",
        )
        self.assertEqual(entries[0]["source"], "Antigravity Changelog")

    def test_google_parses_gemini_api_markdown_changelog(self):
        markdown = (
            "# Release notes\n\nIntro.\n\n"
            "## December 22, 2026 {#12-22-2026}\n\n"
            "*   **Agent templates**: Released [templates](/docs/custom-agents) for `v1beta`.\n\n"
            "## December 18, 2026 {#12-18-2026}\n\n*   Gemini Helium.\n"
        )
        entries = google._parse_geminiapi_changelog(markdown)
        self.assertEqual(
            [(entry["title"], entry["link"]) for entry in entries],
            [
                ("Gemini API — 2026-12-22", "https://ai.google.dev/gemini-api/docs/changelog#12-22-2026"),
                ("Gemini API — 2026-12-18", "https://ai.google.dev/gemini-api/docs/changelog#12-18-2026"),
            ],
        )
        self.assertEqual(
            entries[0]["description"], "Agent templates: Released templates for v1beta."
        )

    def test_development_includes_webassembly_feed(self):
        urls = {source[1] for source in development.SOURCES}
        self.assertIn("https://webassembly.org/feed.xml", urls)

    def test_microsoft_includes_devblogs_bing_and_api_changelog(self):
        urls = {source[1] for source in microsoft.SOURCES}
        self.assertIn("https://devblogs.microsoft.com/feed", urls)
        self.assertIn("https://blogs.bing.com/feed/", urls)
        self.assertIn("https://developer.microsoft.com/api/changelog/rss", urls)



if __name__ == "__main__":
    unittest.main()
