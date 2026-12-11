"""TorrentClaw RSS metadata and newsroom (activation pending origin access)."""

import argparse
import sys
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup
from multi_rss import get_html, run
from utils import normalize_link, sanitize_xml

FEED_NAME = "torrentclaw"
BLOG_URL = "https://torrentclaw.com/"
NEWS_URL = "https://torrentclaw.com/news"
SOURCES = [
    ("TorrentClaw Popular", "https://torrentclaw.com/api/rss/popular", 10),
    ("TorrentClaw Recent", "https://torrentclaw.com/api/rss/recent", 10),
]


def parse_news(document, known_links=()):
    """Only same-origin newsroom article links; no invented dates."""
    seen = set(known_links)
    entries = []
    for anchor in BeautifulSoup(document or "", "html.parser").select("a[href]"):
        url = urlsplit(urljoin(NEWS_URL, anchor["href"]))
        if url.scheme != "https" or url.netloc != "torrentclaw.com":
            continue
        if not url.path.startswith("/news/") or not url.path.removeprefix(
            "/news/"
        ).strip("/"):
            continue
        link = normalize_link(url._replace(query="", fragment="").geturl())
        heading = anchor.select_one("h1, h2, h3, h4")
        title = sanitize_xml((heading or anchor).get_text(" ", strip=True))
        if not title or link in seen:
            continue
        seen.add(link)
        entries.append(
            {
                "title": title,
                "link": link,
                "date": None,
                "description": title,
                "source": "TorrentClaw News",
            }
        )
    return entries[::-1]


def scrape_news(known_links):
    return parse_news(get_html(NEWS_URL), known_links)


def main(full=False):
    return run(
        feed_name=FEED_NAME,
        title="TorrentClaw",
        subtitle="Popular and recently indexed torrent metadata, plus TorrentClaw news.",
        blog_url=BLOG_URL,
        author="TorrentClaw",
        sources=SOURCES,
        extra_scrapers=(scrape_news,),
        max_entries=150,
        per_source_cap=50,
        image_backfill=False,
        full=full,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Generate TorrentClaw Atom feed")
    parser.add_argument("--full", action="store_true", help="Ignore cache and rebuild from scratch")
    sys.exit(0 if main(full=parser.parse_args().full) else 1)
