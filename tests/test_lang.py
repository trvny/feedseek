import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "feed_generators"))

import aibridge  # noqa: E402
import lang  # noqa: E402


class LangFeedTests(unittest.TestCase):
    def test_six_native_sources(self):
        self.assertEqual(len(lang.SOURCES), 6)
        urls = [url for _, url, _ in lang.SOURCES]
        self.assertIn("https://www.langchain.com/blog/rss.xml", urls)
        self.assertIn(
            "https://docs.langchain.com/langsmith/changelog/rss.xml", urls
        )
        self.assertIn(
            "https://docs.langchain.com/langsmith/python/managed-agents-changelog/rss.xml",
            urls,
        )
        self.assertIn(
            "https://docs.langchain.com/langsmith/javascript/managed-agents-changelog/rss.xml",
            urls,
        )
        self.assertIn(
            "https://docs.langchain.com/oss/javascript/releases/changelog/rss.xml",
            urls,
        )
        self.assertIn(
            "https://docs.langchain.com/oss/python/releases/changelog/rss.xml",
            urls,
        )

    def test_aibridge_includes_ai_darwin_awards(self):
        urls = {source[1] for source in aibridge.SOURCES}
        self.assertIn("https://aidarwinawards.org/rss.xml", urls)


if __name__ == "__main__":
    unittest.main()
