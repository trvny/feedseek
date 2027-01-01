import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "feed_generators"))

import google  # noqa: E402
import medium  # noqa: E402
import skillsllm  # noqa: E402


class NewSourcesTests(unittest.TestCase):
    def test_medium_has_angular_feed(self):
        urls = [url for _, url, _ in medium.SOURCES]
        self.assertIn("https://blog.angular.dev/feed", urls)

    def test_skillsllm_has_webmcp_sitemap_source(self):
        webmcp = [s for s in skillsllm.SOURCES if s.get("label") == "WebMCP Blog"]
        self.assertEqual(len(webmcp), 1)
        src = webmcp[0]
        self.assertEqual(src["sitemap"], "https://webmcp.com/sitemap.xml")
        self.assertTrue(src["include"]("https://webmcp.com/blog/some-post"))
        self.assertFalse(src["include"]("https://webmcp.com/blog"))
        self.assertFalse(src["include"]("https://webmcp.com/"))
        self.assertTrue(callable(src["category"]))
        self.assertEqual(src["category"]("https://webmcp.com/blog/x"), "webmcp")

    def test_google_has_new_chrome_and_webmcp_sources(self):
        by_key = {s.key: s for s in google.SOURCES}
        self.assertEqual(
            by_key["chrome-blog"].url, "https://developer.chrome.com/blog/feed.xml"
        )
        self.assertEqual(
            by_key["chrome-webmcp"].url,
            "https://developer.chrome.com/docs/ai/webmcp/updates/feed.xml",
        )
        self.assertEqual(
            by_key["chromium-google"].url, "https://blog.google/chromium/rss/"
        )
        # web.dev is owned by development.py; one registered owner per source URL.
        self.assertNotIn("https://web.dev/blog/feed.xml", [s.url for s in google.SOURCES])


if __name__ == "__main__":
    unittest.main()
