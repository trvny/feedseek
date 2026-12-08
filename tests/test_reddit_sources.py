"""Official Reddit source configuration."""

import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "feed_generators"))

import reddit  # noqa: E402


class RedditSourcesTests(unittest.TestCase):
    """Verify native sources and publication settings."""

    def test_native_sources_and_fair_share(self):
        """Use both official sources through the shared aggregator."""
        expected = [
            ("Reddit Newsroom", "https://redditinc.com/news/rss.xml", 25),
            ("Reddit Developers", "https://developers.reddit.com/docs/blog/atom.xml", 25),
        ]
        with patch.object(reddit, "run", return_value=True) as run:
            self.assertTrue(reddit.main(full=True))
        args = run.call_args.kwargs
        self.assertEqual(args["sources"], expected)
        self.assertEqual(args["feed_name"], "reddit")
        self.assertEqual(args["title"], "Reddit")
        self.assertEqual(args["max_entries"], 100)
        self.assertEqual(args["per_source_cap"], 50)
        self.assertTrue(args["full"])
