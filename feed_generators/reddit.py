"""Official Reddit newsroom and developer blog aggregate."""

import argparse
import sys

from multi_rss import run

FEED_NAME = "reddit"
SOURCES = [
    ("Reddit Newsroom", "https://redditinc.com/news/rss.xml", 25),
    ("Reddit Developers", "https://developers.reddit.com/docs/blog/atom.xml", 25),
]


def main(full=False):
    """Combine official RSS and Atom via the shared feed pipeline."""
    return run(
        feed_name=FEED_NAME,
        title="Reddit",
        subtitle="Official Reddit news, product updates, and developer blog.",
        blog_url="https://redditinc.com/news",
        author="Reddit",
        sources=SOURCES,
        source_workers=2,
        max_entries=100,
        per_source_cap=50,
        full=full,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Generate the Reddit Atom feed")
    parser.add_argument("--full", action="store_true", help="Ignore cache and rebuild from scratch")
    sys.exit(0 if main(full=parser.parse_args().full) else 1)
