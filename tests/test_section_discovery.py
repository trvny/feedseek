"""Tests for section_discovery and discover.py nearby probing."""

import io
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "feed_generators"))

import discover  # noqa: E402
from section_discovery import section_candidates, site_root  # noqa: E402

PAGE = """
<nav>
  <a href="/">Home</a>
  <a href="/pricing">Pricing</a>
  <a href="/docs/">Docs</a>
  <a href="/blog/">Blog</a>
  <a href="/blog?page=2">Blog</a>
  <a href="/blog/2026/release-notes-2-0">Release notes 2.0</a>
  <a href="/news/">News</a>
  <a href="/news/releases/">Press releases</a>
  <a href="https://blog.example.com/engineering">Engineering</a>
  <a href="/changelog#latest">What's new</a>
  <a href="/aktualno%C5%9Bci">Czytaj</a>
  <a href="/newsletter">News in your inbox</a>
  <a href="/blog-insights">Blog insights</a>
  <a href="https://other.example.org/news">Partner news</a>
  <a href="/feed.xml">RSS</a>
</nav>
"""
EXAMPLE_FEED = {"url": "https://example.com/feed.xml", "version": "rss20"}


def urls(html, page_url, limit=20):
    """Section candidate URLs for a page."""
    return [item.url for item in section_candidates(html, page_url, limit=limit)]


def run_main(argv, target, page=("https://example.com/", PAGE)):
    """Run discover.main with stubbed probes; return stdout, stderr, probed URLs."""
    stdout, stderr = io.StringIO(), io.StringIO()
    with (
        patch.object(discover, "discover_target", side_effect=target) as probe,
        patch.object(discover, "llms_candidates", return_value=[]),
        patch.object(discover, "fetch_public_page", return_value=page),
        redirect_stdout(stdout),
        redirect_stderr(stderr),
    ):
        try:
            discover.main(argv)
        except SystemExit:
            pass
    return stdout.getvalue(), stderr.getvalue(), [call.args[0] for call in probe.call_args_list]


def no_feeds(_url):
    """Probe stub: never finds a feed."""
    return [], "hosted"


class SectionDiscoveryTests(unittest.TestCase):
    """Section link ranking and discover.py nearby probing."""

    def test_ranks_sections_and_skips_noise_articles_and_offsite(self):
        """Sections kept; noise, articles, pagination and off-site links dropped."""
        found = urls(PAGE, "https://www.example.com/")
        self.assertEqual(found[0], "https://www.example.com/feed.xml")
        for expected in (
            "https://www.example.com/changelog",
            "https://www.example.com/blog/",
            "https://www.example.com/news/",
            "https://www.example.com/news/releases/",  # nested section kept
            "https://www.example.com/aktualno%C5%9Bci",  # percent-encoded Polish slug
            "https://www.example.com/blog-insights",  # "log in" needs word boundaries
            "https://blog.example.com/engineering",  # section-signalling subdomain
        ):
            self.assertIn(expected, found)
        for rejected in (
            "https://www.example.com/blog/2026/release-notes-2-0",  # dated article
            "https://www.example.com/blog?page=2",  # pagination of /blog/
            "https://www.example.com/newsletter",
            "https://other.example.org/news",
            "https://www.example.com/docs/",
            "https://www.example.com/pricing",
        ):
            self.assertNotIn(rejected, found)

    def test_sibling_subdomains_ports_and_base_href(self):
        """Sibling subdomains, explicit ports and <base href> resolve correctly."""
        page = (
            '<base href="/en/"><a href="news/">News</a>'
            '<a href="https://example.com/blog">Blog</a>'
        )
        self.assertEqual(
            set(urls(page, "https://docs.example.com:443/start")),
            {"https://docs.example.com:443/en/news/", "https://example.com/blog"},
        )

    def test_query_sections_www_and_multi_tenant_hosts(self):
        """Query sections stay distinct; www collapses; tenants stay apart."""
        page = (
            '<a href="/index.php?section=news">News</a><a href="/index.php?section=blog">Blog</a>'
            '<a href="/index.php?section=blog&page=2&utm_source=x">Blog</a>'
            '<a href="https://www.example.com/updates">Updates</a>'
            '<a href="https://example.com/updates">Updates</a>'
        )
        found = urls(page, "https://example.com/")
        self.assertEqual(len(found), 3)
        self.assertIn("https://example.com/index.php?section=blog", found)
        tenant = (
            '<a href="https://bob.github.io/news">News</a>'
            '<a href="https://alice.github.io/blog">Blog</a>'
        )
        self.assertEqual(urls(tenant, "https://alice.github.io/"), ["https://alice.github.io/blog"])

    def test_site_root(self):
        """Approximate registrable domain."""
        self.assertEqual(site_root("docs.example.com"), "example.com")
        self.assertEqual(site_root("alice.github.io"), "alice.github.io")
        self.assertEqual(site_root("news.bbc.co.uk"), "bbc.co.uk")
        self.assertEqual(site_root("www.gov.pl"), "gov.pl")
        self.assertEqual(site_root("127.0.0.1"), "127.0.0.1")

    def test_limit(self):
        """Limit caps the candidate list."""
        self.assertEqual(len(section_candidates(PAGE, "https://www.example.com/", limit=2)), 2)

    def test_main_respects_limit_and_lists_only_feedless_sections(self):
        """--sections caps probes; only feedless sections are scraper candidates."""
        changelog = "https://example.com/changelog"

        def target(url):
            """Probe stub."""
            if url == changelog:
                return [{"url": changelog + ".atom", "version": "atom10"}], "local"
            if url == EXAMPLE_FEED["url"]:
                return [EXAMPLE_FEED], "local"
            return [], "hosted"

        stdout, stderr, probed = run_main(["https://example.com/", "--sections", "4"], target)
        self.assertEqual(len(probed), 1 + 4)  # root + exactly four sections
        self.assertIn(changelog + ".atom", stdout)
        self.assertIn("# sources: section-local", stderr)
        scraper = [line for line in stderr.splitlines() if line.startswith("scraper candidate")]
        self.assertTrue(scraper)
        self.assertFalse([line for line in scraper if "changelog" in line or "feed.xml" in line])

    def test_links_resolve_against_final_url(self):
        """Relative links resolve against the post-redirect URL."""
        _, _, probed = run_main(
            ["https://example.com/start", "--sections", "2"],
            no_feeds,
            page=("https://example.com/en/", '<a href="news/">News</a>'),
        )
        self.assertIn("https://example.com/en/news/", probed)

    def test_page_and_probe_failures_keep_root_feeds(self):
        """Page or probe failures never drop root feeds."""
        def target(url):
            """Probe stub."""
            if url == "https://example.com/":
                return [EXAMPLE_FEED], "local"
            if url.endswith("/blog/"):
                raise ValueError("bad JSON")
            raise requests.ConnectionError("down")

        stdout, stderr, _ = run_main(["https://example.com/"], target)
        self.assertIn(EXAMPLE_FEED["url"], stdout)
        self.assertIn("candidate probe failed", stderr)

        stdout, stderr, probed = run_main(["https://example.com/"], target, page=None)
        self.assertIn(EXAMPLE_FEED["url"], stdout)
        self.assertIn("section discovery skipped", stderr)
        self.assertEqual(probed, ["https://example.com/"])

    def test_probe_budget_stops_probing(self):
        """Spent budget stops nearby probes."""
        with patch.object(discover, "NEARBY_PROBE_SECONDS", 0):
            _, stderr, probed = run_main(["https://example.com/"], no_feeds)
        self.assertEqual(probed, ["https://example.com/"])
        self.assertIn("probe budget spent", stderr)

    def test_sections_zero_skips_page_fetch(self):
        """--sections 0 skips the page fetch."""
        with (
            patch.object(discover, "discover_target", return_value=([EXAMPLE_FEED], "local")),
            patch.object(discover, "llms_candidates", return_value=[]),
            patch.object(discover, "fetch_public_page") as fetch,
            redirect_stdout(io.StringIO()),
            redirect_stderr(io.StringIO()),
        ):
            discover.main(["https://example.com/", "--sections", "0"])
        self.assertFalse(fetch.called)

    def test_subscribe_feed_link_kept_and_encoded_article_dropped(self):
        """Feed link with subscribe text kept; percent-encoded dated article dropped."""
        page = """
        <a href="/news/feed.xml">Subscribe</a>
        <a href="/news/%32%30%32%36/launch">News</a>
        <a href="/subscribe">Subscribe</a>
        <a href="/subscribe/rss">RSS</a>
        <a href="/sitemap.xml">Privacy</a>
        <a href="/news/feed-back">Subscribe</a>
        """
        found = urls(page, "https://example.com/")
        self.assertIn("https://example.com/news/feed.xml", found)
        self.assertIn("https://example.com/subscribe/rss", found)
        for dropped in ("news/%32%30%32%36/launch", "subscribe", "sitemap.xml", "news/feed-back"):
            self.assertNotIn("https://example.com/" + dropped, found)

    def test_discover_target_value_error_falls_through(self):
        """A finder ValueError is logged and the next source is tried."""
        with (
            patch.object(discover, "discover_local", side_effect=ValueError("bad url")),
            patch.object(discover, "discover_seeker", return_value=[EXAMPLE_FEED]),
            redirect_stderr(io.StringIO()) as stderr,
        ):
            self.assertEqual(discover.discover_target("https://example.com/"), ([EXAMPLE_FEED], "seeker"))
        self.assertIn("local discovery failed: bad url", stderr.getvalue())


if __name__ == "__main__":
    unittest.main()
