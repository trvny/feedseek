"""Elektrobeats release metadata from native RSS and public listing."""

import argparse
import re
import sys
from datetime import UTC, datetime
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup
from multi_rss import run
from utils import fetch_page, sanitize_xml

FEED_NAME = "elektrobeats"
BLOG_URL = "https://elektrobeats.org/music"
RSS_URL = BLOG_URL + "?task=rss"
SOURCES = [("Elektrobeats", RSS_URL, 50)]
HEADERS = {"User-Agent": "Feedseek/1.0 (+https://github.com/trvny/feedseek)"}


def parse_listing(document, known_links=()):
    """Public numeric release links; use discovery time when no date is verified."""
    seen = set(known_links)
    entries = []
    now = datetime.now(UTC)
    for anchor in BeautifulSoup(document or "", "html.parser").select("a[href]"):
        try:
            url = urlsplit(urljoin(BLOG_URL, anchor["href"]))
        except ValueError:
            continue
        if url.scheme != "https" or url.netloc != "elektrobeats.org":
            continue
        if not re.fullmatch(r"/[0-9]+/?", url.path):
            continue
        link = "https://elektrobeats.org" + url.path.rstrip("/")
        title = sanitize_xml(anchor.get_text(" ", strip=True))
        # Release titles use artist/title separators; ignore repeated More links.
        if not re.search(r"\s[-\u2013\u2014]\s", title) or link in seen:
            continue
        seen.add(link)
        entries.append({
            "title": title,
            "link": link,
            "date": now,
            "date_kind": "first_seen",
            "description": title,
            "source": "Elektrobeats",
        })
    return entries[::-1]


def scrape_listing(known_links):
    return parse_listing(fetch_page(BLOG_URL, headers=HEADERS), known_links)


def main(full=False):
    return run(
        feed_name=FEED_NAME,
        title="Elektrobeats",
        subtitle="Music release metadata from Elektrobeats.",
        blog_url=BLOG_URL,
        author="Elektrobeats",
        sources=SOURCES,
        extra_scrapers=(scrape_listing,),
        dedupe_title_field=None,
        max_entries=150,
        image_backfill=False,
        full=full,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Generate Elektrobeats Atom feed")
    parser.add_argument("--full", action="store_true", help="Ignore cache and rebuild from scratch")
    sys.exit(0 if main(full=parser.parse_args().full) else 1)
