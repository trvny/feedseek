"""Khronos Group feed: native news, blog and press release RSS feeds."""

import argparse
import sys

from multi_rss import run

FEED_NAME = "khronos"
BLOG_URL = "https://www.khronos.org/blog/"

SOURCES = [
    ("Khronos News", "https://www.khronos.org/feeds/news_feed", 30),
    ("Khronos Blog", "https://www.khronos.org/feeds/blog_feed", 30),
    ("Khronos Press Releases", "https://www.khronos.org/feeds/press_feed", 30),
]


def main(full=False):
    return run(
        feed_name=FEED_NAME,
        title="Khronos Group",
        subtitle="Khronos Group news, blog posts, and press releases (Vulkan, OpenGL, WebGL, glTF, OpenXR).",
        blog_url=BLOG_URL,
        author="Khronos Group",
        sources=SOURCES,
        max_entries=120,
        full=full,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Generate the Khronos Atom feed")
    parser.add_argument(
        "--full", action="store_true", help="Ignore cache and rebuild from scratch"
    )
    sys.exit(0 if main(full=parser.parse_args().full) else 1)
