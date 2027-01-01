import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "feed_generators"))

import khronos  # noqa: E402


class KhronosFeedTests(unittest.TestCase):
    def test_three_native_sources(self):
        self.assertEqual(len(khronos.SOURCES), 3)
        urls = [url for _, url, _ in khronos.SOURCES]
        self.assertIn("https://www.khronos.org/feeds/news_feed", urls)
        self.assertIn("https://www.khronos.org/feeds/blog_feed", urls)
        self.assertIn("https://www.khronos.org/feeds/press_feed", urls)


if __name__ == "__main__":
    unittest.main()
