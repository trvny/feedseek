"""Bluesky, protocol services, AT Protocol and Python SDK releases."""

import argparse
import sys
from datetime import UTC, datetime

from bs4 import BeautifulSoup
from multi_rss import get_html, run
from utils import sanitize_xml

FEED_NAME = "bsky"
BLOG_URL = "https://bsky.social/about/blog"
SOURCES = [
    ("Bluesky", "https://bsky.social/about/rss.xml", 80),
    ("Bluesky Protocol Services", "https://bsky.network/blog/atom.xml", 50),
    ("AT Protocol", "https://atproto.com/feed.xml", 50),
]
CHANGELOG_URL = "https://atproto.blue/change_log/"


def scrape_releases(known_links):
    soup = BeautifulSoup(get_html(CHANGELOG_URL) or "", "lxml")
    entries = []
    for section in soup.select('section[id^="version-"]'):
        link = CHANGELOG_URL + "#" + section["id"]
        heading = section.find("h2")
        stamp = section.select_one("p strong")
        if link in known_links or not heading or not stamp:
            continue
        try:
            date = datetime.strptime(stamp.get_text(strip=True), "%d.%m.%Y").replace(
                tzinfo=UTC
            )
        except ValueError:
            continue
        title = "AT Protocol Python SDK " + heading.get_text(" ", strip=True)
        stamp.decompose()
        heading.decompose()
        entries.append(
            {
                "link": link,
                "title": sanitize_xml(title),
                "date": date,
                "description": sanitize_xml(section.get_text(" ", strip=True)) or title,
                "source": "AT Protocol Python SDK",
            }
        )
    return entries


def main(full=False):
    return run(
        feed_name=FEED_NAME,
        title="bsky",
        subtitle="Bluesky news, protocol services, AT Protocol and Python SDK releases.",
        blog_url=BLOG_URL,
        author="Feedseek",
        sources=SOURCES,
        extra_scrapers=(scrape_releases,),
        source_workers=3,
        image_backfill=False,
        full=full,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Generate the bsky Atom feed")
    parser.add_argument(
        "--full", action="store_true", help="Ignore cache and rebuild from scratch"
    )
    sys.exit(0 if main(full=parser.parse_args().full) else 1)
