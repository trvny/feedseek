import io
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "feed_generators"))

import discover  # noqa: E402
from section_discovery import section_candidates  # noqa: E402

PAGE = """
<nav>
  <a href="/">Home</a>
  <a href="/pricing">Pricing</a>
  <a href="/docs/">Docs</a>
  <a href="/blog/">Blog</a>
  <a href="/blog/2026/release-notes-2-0">Release notes 2.0</a>
  <a href="https://blog.example.com/engineering">Engineering</a>
  <a href="/changelog#latest">What's new</a>
  <a href="/aktualnosci">Aktualności</a>
  <a href="/newsletter">News in your inbox</a>
  <a href="https://other.example.org/news">Partner news</a>
  <a href="/feed.xml">RSS</a>
</nav>
"""


class SectionDiscoveryTests(unittest.TestCase):
    def test_ranks_section_roots_and_skips_noise(self):
        urls = [item.url for item in section_candidates(PAGE, "https://www.example.com/", limit=10)]
        self.assertEqual(urls[0], "https://www.example.com/feed.xml")
        self.assertIn("https://www.example.com/changelog", urls)
        self.assertIn("https://www.example.com/blog/", urls)
        self.assertIn("https://www.example.com/aktualnosci", urls)
        self.assertNotIn("https://www.example.com/blog/2026/release-notes-2-0", urls)  # child of /blog/
        self.assertNotIn("https://www.example.com/newsletter", urls)
        self.assertNotIn("https://other.example.org/news", urls)
        self.assertNotIn("https://www.example.com/docs/", urls)
        self.assertNotIn("https://www.example.com/pricing", urls)

    def test_subdomain_needs_a_section_signal(self):
        urls = [item.url for item in section_candidates(PAGE, "https://example.com/", limit=10)]
        self.assertNotIn("https://blog.example.com/engineering", urls)  # title/path carry no section hint
        page = '<a href="https://blog.example.com/">Company blog</a>'
        self.assertEqual(
            [item.url for item in section_candidates(page, "https://example.com/")],
            ["https://blog.example.com/"],
        )

    def test_limit(self):
        self.assertEqual(len(section_candidates(PAGE, "https://www.example.com/", limit=2)), 2)

    def test_main_probes_sections_and_lists_scraper_candidates(self):
        def target(url):
            if url == "https://example.com/changelog":
                return [{"url": "https://example.com/changelog.atom", "version": "atom10"}], "local"
            return [], "hosted"

        stdout, stderr = io.StringIO(), io.StringIO()
        with (
            patch.object(discover, "discover_target", side_effect=target),
            patch.object(discover, "llms_candidates", return_value=[]),
            patch.object(discover, "fetch_public_text", return_value=PAGE),
            redirect_stdout(stdout),
            redirect_stderr(stderr),
        ):
            discover.main(["https://example.com/", "--sections", "4"])

        self.assertIn("https://example.com/changelog.atom", stdout.getvalue())
        self.assertIn("# sources: section-local", stderr.getvalue())
        self.assertIn("scraper candidate (no native feed): Blog -> https://example.com/blog/", stderr.getvalue())

    def test_sections_zero_skips_page_fetch(self):
        with (
            patch.object(discover, "discover_target", return_value=([{"url": "https://example.com/rss"}], "local")),
            patch.object(discover, "llms_candidates", return_value=[]),
            patch.object(discover, "fetch_public_text") as fetch,
            redirect_stdout(io.StringIO()),
            redirect_stderr(io.StringIO()),
        ):
            discover.main(["https://example.com/", "--sections", "0"])
        fetch.assert_not_called()


if __name__ == "__main__":
    unittest.main()
