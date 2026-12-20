import json
import sys
import unittest
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "feed_generators"))

import development
import js_node
import multi_rss
from utils import merge_entries


class DevelopmentSourceTests(unittest.TestCase):
    def test_latest_packages_is_capped_at_three(self):
        source = next(item for item in development.SOURCES if item[0] == "Django Packages latest")
        self.assertEqual(source[2], 3)

    def test_requested_development_sources_are_present(self):
        urls = {label: url for label, url, _ in development.SOURCES}
        self.assertEqual(urls["Changelog News"], "https://changelog.com/news/feed")
        self.assertEqual(urls["Scripting News"], "http://scripting.com/rss.xml")
        self.assertEqual(urls["Development Seed"], "https://developmentseed.org/rss.xml")
        self.assertEqual(urls["Coding Horror"], "https://blog.codinghorror.com/rss/")
        self.assertEqual(urls["RubyGems Blog"], "https://blog.rubygems.org/atom.xml")
        self.assertEqual(urls["RubyInstaller"], "https://rubyinstaller.org/feed.xml")
        self.assertEqual(urls["JetBrains Blog"], "https://blog.jetbrains.com/feed/")
        self.assertEqual(urls["web.dev Blog"], "https://web.dev/blog/feed.xml")
        self.assertEqual(
            [url for label, url, _ in development.SOURCES if label == "Jupyter Blog"],
            ["https://blog.jupyter.org/feeds/all.atom.xml"],
        )
        self.assertEqual(urls["Standard C++"], "https://isocpp.org/blog/rss")
        self.assertEqual(development.DEV_TOP_MONTH_URL, "https://dev.to/top/month")
        self.assertEqual(
            development.DEV_TOP_MONTH_API_URL,
            "https://dev.to/api/articles?top=30&per_page=30",
        )

    def test_direct_django_sources_precede_community_aggregator(self):
        labels = [label for label, _, _ in development.SOURCES]
        community = labels.index("Django Community")
        self.assertLess(labels.index("TestDriven.io"), community)
        self.assertLess(labels.index("Django News"), community)
        self.assertLess(labels.index("Django Weblog"), community)

        direct = {
            "link": "https://example.com/post",
            "date": datetime(2026, 8, 10, tzinfo=UTC),
            "source": "TestDriven.io",
        }
        republished = {
            "link": direct["link"],
            "date": datetime(2026, 8, 11, tzinfo=UTC),
            "source": "Django Community",
        }
        merged = merge_entries([direct, republished], [])
        self.assertEqual(len(merged), 1)
        self.assertEqual(merged[0]["source"], "TestDriven.io")

    def test_rust_releases_parse_dates_and_skip_known_links(self):
        html = """
        <table>
          <tr><td class="bn"><a href="https://blog.rust-lang.org/2026/07/16/Rust-1.97.1/">Announcing Rust 1.97.1</a></td></tr>
          <tr><td class="bn"><a href="https://blog.rust-lang.org/2026/07/09/Rust-1.97.0/">Announcing Rust 1.97.0</a></td></tr>
        </table>
        """
        known = {"https://blog.rust-lang.org/2026/07/16/Rust-1.97.1/"}

        with patch.object(development, "get_html", return_value=html):
            entries = development.scrape_rust_releases(known)

        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["title"], "Announcing Rust 1.97.0")
        self.assertEqual(entries[0]["source"], "Rust Releases")
        self.assertEqual(entries[0]["date"].isoformat(), "2026-07-09T00:00:00+00:00")

    def test_rust_releases_warn_when_layout_has_no_matches(self):
        html = '<a href="https://blog.rust-lang.org/2026/07/09/Rust-1.97.0/">Rust 1.97.0</a>'
        with (
            patch.object(development, "get_html", return_value=html),
            patch.object(development.logger, "warning") as warning,
        ):
            entries = development.scrape_rust_releases(set())

        self.assertEqual(entries, [])
        warning.assert_called_once_with("  [Rust Releases] no release links matched the index layout")

    def test_django_packages_changelog_targets_date_node(self):
        html = """
        <div class="flex-shrink-0 md:w-1/3">
          <div class="text-muted-foreground mb-1 text-sm">March 7, 2026</div>
          <span>Featured</span>
          <h2 class="text-foreground text-xl font-bold">
            <a href="/changelog/postgresql-fts/">🔎 PostgreSQL full-text search for djangopackages</a>
          </h2>
        </div>
        """

        with patch.object(development, "get_html", return_value=html):
            entries = development.scrape_django_packages_changelog(set())

        self.assertEqual(len(entries), 1)
        self.assertEqual(
            entries[0]["link"],
            "https://djangopackages.org/changelog/postgresql-fts/",
        )
        self.assertEqual(entries[0]["date"].isoformat(), "2026-03-07T00:00:00+00:00")
        self.assertEqual(entries[0]["source"], "Django Packages changelog")

    def test_dev_top_month_uses_api_data_and_skips_known_links(self):
        payload = json.dumps(
            [
                {
                    "title": "Already cached",
                    "url": "https://dev.to/example/already-cached",
                    "description": "old",
                    "published_at": "2026-08-01T12:00:00Z",
                    "cover_image": None,
                    "social_image": "https://example.com/old.png",
                },
                {
                    "title": "Useful developer post",
                    "url": "https://dev.to/example/useful-developer-post",
                    "description": "A useful summary.",
                    "published_at": "2026-08-20T12:34:56Z",
                    "cover_image": "https://example.com/cover.png",
                    "social_image": "https://example.com/social.png",
                },
            ]
        )

        with patch.object(development, "get_html", return_value=payload):
            entries = development.scrape_dev_top_month(
                {"https://dev.to/example/already-cached"}
            )

        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["title"], "Useful developer post")
        self.assertEqual(entries[0]["source"], "DEV Top Month")
        self.assertEqual(entries[0]["date"].isoformat(), "2026-08-20T12:34:56+00:00")
        self.assertEqual(entries[0]["image"], "https://example.com/cover.png")


    def test_react_native_native_rss_is_registered(self):
        sources = {label: url for label, url, _ in development.SOURCES}
        self.assertEqual(
            sources["React Native Blog"], "https://reactnative.dev/blog/rss.xml"
        )

    def test_react_and_tailwind_are_native_sources(self):
        """Keep both official blogs in the shared RSS/Atom pipeline."""
        self.assertIn(("React Blog", "https://react.dev/rss.xml", 30), development.SOURCES)
        self.assertNotIn("https://react.dev/rss.xml", {source[1] for source in js_node.SOURCES})
        self.assertIn(
            ("Tailwind CSS", "https://tailwindcss.com/feeds/atom.xml", 30),
            development.SOURCES,
        )

    def test_react_and_tailwind_parse_native_formats(self):
        """Parse representative RSS and Atom entries using the shared parser."""
        cases = [
            ("React Blog", "https://react.dev/rss.xml", """
                <rss version="2.0"><channel><item><title>React release</title>
                  <link>https://react.dev/blog/release</link>
                  <pubDate>Tue, 08 Dec 2026 10:00:00 GMT</pubDate>
                  <description>React update</description></item></channel></rss>
            """, "https://react.dev/blog/release"),
            ("Tailwind CSS", "https://tailwindcss.com/feeds/atom.xml", """
                <feed xmlns="http://www.w3.org/2005/Atom"><entry>
                  <title>Tailwind release</title>
                  <link href="https://tailwindcss.com/blog/release"/>
                  <updated>2026-12-08T10:00:00Z</updated>
                  <summary>Tailwind update</summary></entry></feed>
            """, "https://tailwindcss.com/blog/release"),
        ]
        for label, url, xml, link in cases:
            with self.subTest(label=label), patch.object(multi_rss, "get_html", return_value=xml):
                entries = multi_rss.scrape_feed(label, url, set(), cap=30)
                self.assertEqual(len(entries), 1)
                self.assertEqual(entries[0]["link"], link)
                self.assertEqual(entries[0]["source"], label)
                self.assertEqual(entries[0]["date"], datetime(2026, 12, 8, 10, tzinfo=UTC))

    def test_pubdev_atom_is_a_native_development_source(self):
        """Register pub.dev as native Atom, not an extra HTML scraper."""
        source = ("pub.dev packages", "https://pub.dev/feed.atom", 40)
        self.assertIn(source, development.SOURCES)
        with patch.object(development, "run", return_value=True) as native_run:
            self.assertTrue(development.main())
        arguments = native_run.call_args.kwargs
        self.assertIn(source, arguments["sources"])
        self.assertEqual(arguments["source_workers"], 6)
        self.assertTrue(all(scraper.__name__ != "scrape_pubdev" for scraper in arguments["extra_scrapers"]))

    def test_jacky_zhao_uses_post_listing_not_root_rss(self):
        urls = {label: url for label, url, _ in development.SOURCES}
        self.assertEqual(urls["Dev TLDRLSS"], "https://dev.tldrlss.com/index.xml")
        self.assertNotIn("Jacky Zhao", urls)
        self.assertEqual(development.JACKY_POSTS_URL, "https://jzhao.xyz/posts/")
        with patch.object(development, "run", return_value=True) as run:
            self.assertTrue(development.main())
        self.assertIn(
            development.scrape_jacky_zhao_posts,
            run.call_args.kwargs["extra_scrapers"],
        )

    def test_jacky_zhao_emits_dated_posts_not_navigation(self):
        html = """
        <a href="/posts/">All Posts</a>
        <ul class="section-ul">
          <li class="section-li"><div class="section">
            <p class="meta"><time datetime="2026-03-23">Mar 23, 2026</time></p>
            <div class="desc"><h3><a href="./eg-strider">Race telemetry for Honda</a></h3></div>
            <ul class="tags"><li><a class="tag-link" href="../tags/technical">technical</a></li></ul>
          </div></li>
          <li class="section-li"><div class="section">
            <p class="meta">Jul 21, 2026</p>
            <div class="desc"><h3><a href="./beating-myers">Already cached</a></h3></div>
          </div></li>
          <li class="section-li"><div class="section">
            <p class="meta">Mar 23, 2026</p>
            <div class="desc"><h3><a href="./eg-strider?utm_source=blog">Duplicate</a></h3></div>
          </div></li>
          <li class="section-li"><div class="section">
            <p class="meta">Mar 23, 2026</p>
            <div class="desc"><h3><a href="/tags/technical">Tag index</a></h3></div>
          </div></li>
          <li class="section-li"><div class="section">
            <p class="meta">Mar 23, 2026</p>
            <div class="desc"><h3><a href="/posts/">All Posts index</a></h3></div>
          </div></li>
        </ul>
        """
        with patch.object(development, "get_html", return_value=html) as fetch:
            entries = development.scrape_jacky_zhao_posts(
                {"https://jzhao.xyz/posts/beating-myers"}
            )
        fetch.assert_called_once_with("https://jzhao.xyz/posts/")
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["link"], "https://jzhao.xyz/posts/eg-strider")
        self.assertEqual(entries[0]["title"], "Race telemetry for Honda")
        self.assertEqual(entries[0]["date"].isoformat(), "2026-03-23T00:00:00+00:00")
        self.assertEqual(entries[0]["source"], "Jacky Zhao")
        self.assertEqual(entries[0]["categories"], ["technical"])

    def test_jacky_zhao_failed_index_does_not_emit_navigation(self):
        with patch.object(development, "get_html", return_value=None):
            self.assertEqual(development.scrape_jacky_zhao_posts(set()), [])

    def test_justjoin_discovery_excludes_navigation_duplicates_and_other_hosts(self):
        index = """
        <a href="/blog/">Index</a>
        <a href="/blog/testowanie-api">Testowanie API</a>
        <a href="/blog/testowanie-api?utm_source=home">Duplicate</a>
        <a href="/blog/sztuczna-inteligencja">AI</a>
        <a href="/blog/category/ai">Category</a>
        <a href="/blog/category">Category index</a>
        <a href="https://example.com/blog/external">External</a>
        """
        self.assertEqual(
            development.justjoin_article_links(
                index, {"https://justjoin.it/blog/sztuczna-inteligencja"}
            ),
            ["https://justjoin.it/blog/testowanie-api"],
        )

    def test_justjoin_post_retains_real_polish_date_and_metadata(self):
        link = "https://justjoin.it/blog/konkurs-ugotit"
        index = '<a href="/blog/konkurs-ugotit">Read more</a>'
        detail = """
        <html><head>
          <meta name="description" content="A developer hackathon">
          <meta property="og:image" content="https://justjoin.it/cover.jpg">
        </head><body>
          <h1>UGotIT developer challenge</h1>
          <main><span>6 sierpnia 2026 Artykuł sponsorowany</span></main>
        </body></html>
        """
        with patch.object(
            development, "get_justjoin_html",
            side_effect=lambda url: {
                development.JUSTJOIN_BLOG_URL: index,
                link: detail,
            }.get(url),
        ):
            result = development.scrape_justjoin_blog(set())
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["link"], link)
        self.assertEqual(result[0]["source"], "Just Geek IT")
        self.assertEqual(result[0]["title"], "UGotIT developer challenge")
        self.assertEqual(result[0]["description"], "A developer hackathon")
        self.assertEqual(result[0]["date"].isoformat(), "2026-08-06T00:00:00+00:00")
        self.assertEqual(result[0]["image"], "https://justjoin.it/cover.jpg")

    def test_justjoin_fetches_have_bounded_timeout(self):
        with patch.object(development, "fetch_page", return_value="post") as fetch:
            self.assertEqual(
                development.get_justjoin_html("https://justjoin.it/blog/example"),
                "post",
            )
        fetch.assert_called_once_with(
            "https://justjoin.it/blog/example", timeout=8, browser_fallback=True
        )

    def test_justjoin_fetch_error_is_isolated(self):
        with patch.object(development, "fetch_page", side_effect=TimeoutError):
            self.assertIsNone(
                development.get_justjoin_html("https://justjoin.it/blog/example")
            )

    def test_justjoin_failed_index_is_isolated(self):
        with patch.object(development, "get_justjoin_html", return_value=None):
            self.assertEqual(development.scrape_justjoin_blog(set()), [])

    DEVOLUTIONS_FIXTURE = """
    <article data-rn-version>
      <header><div>
        <h2 id="v2027.1.0.0" class="rn-ver-number">2027.1.0.0</h2>
        <span class="rn-ver-date">December 9, 2026</span>
      </div></header>
      <div class="rn-cs-bar"><h3 class="rn-cs-bar-label">New features</h3></div>
      <ul>
        <li><span class="rn-change-text">Added a MacPorts package manager</span></li>
        <li><span class="rn-change-text">Added a uv package manager</span></li>
      </ul>
      <div class="rn-cs-bar"><h3 class="rn-cs-bar-label">Fixes</h3></div>
      <ul><li><span class="rn-change-text">Fixed empty tooltips</span></li></ul>
    </article>
    <article data-rn-version>
      <header><div>
        <h2 id="v2026.3.6.0" class="rn-ver-number">2026.3.6.0</h2>
        <span class="rn-ver-date">December 2, 2026</span>
      </div></header>
      <div class="rn-cs-bar"><h3 class="rn-cs-bar-label">Improvements</h3></div>
      <ul><li><span class="rn-change-text">Improved update reliability</span></li></ul>
    </article>
    """

    def test_devolutions_blog_is_native_source(self):
        self.assertIn(
            ("Devolutions Blog", "https://devolutions.net/blog/rss.xml", 40),
            development.SOURCES,
        )

    def test_devolutions_release_notes_parse_versions(self):
        known = {"https://devolutions.net/unigetui/release-notes/#v2026.3.6.0"}
        with patch.object(development, "get_html", return_value=self.DEVOLUTIONS_FIXTURE):
            entries = development.scrape_devolutions_release_notes(known)

        # Two versions per product page minus the one known UniGetUI link.
        self.assertEqual(len(entries), 9)
        self.assertNotIn(
            "https://devolutions.net/unigetui/release-notes/#v2026.3.6.0",
            {entry["link"] for entry in entries},
        )
        entry = entries[0]
        self.assertEqual(entry["title"], "UniGetUI 2027.1.0.0")
        self.assertEqual(
            entry["link"], "https://devolutions.net/unigetui/release-notes/#v2027.1.0.0"
        )
        self.assertEqual(entry["date"].isoformat(), "2026-12-09T00:00:00+00:00")
        self.assertEqual(entry["source"], "UniGetUI")
        self.assertEqual(
            entry["description"],
            "New features: Added a MacPorts package manager; Added a uv package manager"
            " | Fixes: Fixed empty tooltips",
        )

    def test_devolutions_release_notes_caps_new_entries_per_run(self):
        with (
            patch.object(development, "get_html", return_value=self.DEVOLUTIONS_FIXTURE),
            patch.object(development, "DEVOLUTIONS_RELEASES_MAX", 1),
        ):
            entries = development.scrape_devolutions_release_notes(set())
        self.assertEqual([e["title"] for e in entries[:1]], ["UniGetUI 2027.1.0.0"])
        self.assertEqual(len(entries), 5)

    def test_devolutions_release_notes_backfill_advances_past_known_slice(self):
        """Known newest versions must not stall collection of older ones."""
        known = {
            f"{url}#v2027.1.0.0" for _, url in development.DEVOLUTIONS_RELEASE_PAGES
        }
        with (
            patch.object(development, "get_html", return_value=self.DEVOLUTIONS_FIXTURE),
            patch.object(development, "DEVOLUTIONS_RELEASES_MAX", 1),
        ):
            entries = development.scrape_devolutions_release_notes(known)

        self.assertEqual(len(entries), 5)
        self.assertEqual(
            {entry["title"] for entry in entries},
            {
                "UniGetUI 2026.3.6.0",
                "Devolutions PowerShell 2026.3.6.0",
                "PowerShell Universal 2026.3.6.0",
                "Devolutions Password Manager 2026.3.6.0",
                "Remote Desktop Manager 2026.3.6.0",
            },
        )

    def test_devolutions_release_notes_warn_when_layout_changes(self):
        with (
            patch.object(development, "get_html", return_value="<h2>Release notes</h2>"),
            patch.object(development.logger, "warning") as warning,
        ):
            entries = development.scrape_devolutions_release_notes(set())
        self.assertEqual(entries, [])
        warning.assert_any_call(
            "  [%s] no release versions matched — layout may have changed", "UniGetUI"
        )

    def test_devolutions_release_notes_isolate_product_failures(self):
        def fake_get_html(url):
            if "unigetui" in url:
                return None
            return self.DEVOLUTIONS_FIXTURE

        with patch.object(development, "get_html", side_effect=fake_get_html):
            entries = development.scrape_devolutions_release_notes(set())

        sources = {entry["source"] for entry in entries}
        self.assertNotIn("UniGetUI", sources)
        self.assertEqual(
            sources,
            {
                "Devolutions PowerShell",
                "PowerShell Universal",
                "Devolutions Password Manager",
                "Remote Desktop Manager",
            },
        )

    def test_main_registers_devolutions_sources(self):
        with patch.object(development, "run", return_value=True) as native_run:
            self.assertTrue(development.main())
        arguments = native_run.call_args.kwargs
        self.assertIn(
            ("Devolutions Blog", "https://devolutions.net/blog/rss.xml", 40),
            arguments["sources"],
        )
        self.assertIn(
            development.scrape_devolutions_release_notes,
            arguments["extra_scrapers"],
        )


if __name__ == "__main__":
    unittest.main()
