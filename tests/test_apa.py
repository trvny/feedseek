import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "feed_generators"))

import apa  # noqa: E402


class ApaFeedTests(unittest.TestCase):
    def test_all_14_sources_registered(self):
        self.assertEqual(len(apa.SOURCES), 14)
        urls = [url for _, url, _ in apa.SOURCES]
        self.assertIn("https://www.apa.org/news/apa/rss.xml", urls)
        self.assertIn("https://apastyle.apa.org/blog/rss.xml", urls)
        self.assertIn("https://www.apa.org/monitor/monitor-rss.xml", urls)
        for code in ("rev", "tmb", "emo", "epp", "zea", "ppm", "men", "pha", "adb", "drm", "bul"):
            self.assertIn(f"https://psycnet.apa.org/journals/{code}.rss", urls)

    def test_source_caps_positive(self):
        for label, url, cap in apa.SOURCES:
            self.assertGreater(cap, 0, label)
            self.assertTrue(url.startswith("https://"), url)


if __name__ == "__main__":
    unittest.main()
