"""LangChain / LangSmith feed: the LangChain blog plus the LangSmith and
OSS release changelog RSS feeds."""

import argparse
import sys

from multi_rss import run

FEED_NAME = "lang"
BLOG_URL = "https://www.langchain.com/blog"

SOURCES = [
    ("LangChain Blog", "https://www.langchain.com/blog/rss.xml", 40),
    (
        "LangSmith Changelog",
        "https://docs.langchain.com/langsmith/changelog/rss.xml",
        30,
    ),
    (
        "LangSmith Managed Agents Changelog (Python)",
        "https://docs.langchain.com/langsmith/python/managed-agents-changelog/rss.xml",
        30,
    ),
    (
        "LangSmith Managed Agents Changelog (JavaScript)",
        "https://docs.langchain.com/langsmith/javascript/managed-agents-changelog/rss.xml",
        30,
    ),
    (
        "LangChain OSS Changelog (JavaScript)",
        "https://docs.langchain.com/oss/javascript/releases/changelog/rss.xml",
        30,
    ),
    (
        "LangChain OSS Changelog (Python)",
        "https://docs.langchain.com/oss/python/releases/changelog/rss.xml",
        30,
    ),
]


def main(full=False):
    return run(
        feed_name=FEED_NAME,
        title="LangChain / LangSmith",
        subtitle="LangChain blog, LangSmith changelog and managed-agents changelogs, "
                 "and LangChain OSS (JS/Python) release changelogs.",
        blog_url=BLOG_URL,
        author="LangChain",
        sources=SOURCES,
        max_entries=200,
        full=full,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Generate the Lang Atom feed")
    parser.add_argument(
        "--full", action="store_true", help="Ignore cache and rebuild from scratch"
    )
    sys.exit(0 if main(full=parser.parse_args().full) else 1)
