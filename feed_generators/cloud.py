"""European cloud news, engineering blogs and release notes."""

import argparse
import sys
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup
from multi_rss import get_html, parse_date, run
from utils import normalize_link, sanitize_xml

FEED_NAME = "cloud"
BLOG_URL = "https://european.cloud/"
SOURCES = [
    ("European Cloud", "https://european.cloud/feed/", 40),
    ("OVHcloud Blog PL", "https://blog.ovhcloud.com/pl/feed.xml", 40),
    ("Hetzner", "https://www.hetzner.com/blog/rss.xml", 40),
    ("Exoscale Blog", "https://www.exoscale.com/blog/rss.xml", 40),
    ("Exoscale Changelog", "https://changelog.exoscale.com/rss.xml", 40),
]
NEWS_URL = "https://corporate.ovhcloud.com/pl/newsroom/news/"
CHANGELOG_URL = "https://developers.eu.ovhcloud.com/changelog/"


def _cards(known_links, url, selector, title_selector, summary_selector, label):
    soup = BeautifulSoup(get_html(url) or "", "lxml")
    seen = {normalize_link(link) for link in known_links}
    entries = []
    for card in soup.select(selector):
        time = card.select_one("time[datetime]")
        title = card.select_one(title_selector)
        anchor = card if card.name == "a" else card.select_one("a[href]")
        if not time or not title or not anchor or not anchor["href"].strip():
            continue
        try:
            link = urljoin(url, anchor["href"])
            parts = urlsplit(link)
            if (
                parts.scheme != "https"
                or not parts.hostname
                or parts.username is not None
            ):
                continue
        except ValueError:
            continue
        # Older news cards also link directly under /pl/ and /pl/newsroom/.
        if url == NEWS_URL and (
            parts.netloc != urlsplit(NEWS_URL).netloc
            or not parts.path.startswith("/pl/")
            or parts.path.rstrip("/") in {"/pl", "/pl/newsroom", "/pl/newsroom/news"}
        ):
            continue
        key = normalize_link(link)
        name = sanitize_xml(title.get_text(" ", strip=True))
        date = parse_date(time["datetime"])
        if key in seen or not name or not date:
            continue
        seen.add(key)
        summary = card.select_one(summary_selector)
        entries.append(
            {
                "title": name,
                "link": link,
                "date": date,
                "description": sanitize_xml(summary.get_text(" ", strip=True))
                if summary
                else name,
                "source": label,
            }
        )
    return entries


def scrape_news(known_links):
    return _cards(
        known_links,
        NEWS_URL,
        "main a[href]",
        '[level="heading"]',
        '[level="body"][size="400"]',
        "OVHcloud News PL",
    )


def scrape_changelog(known_links):
    return _cards(
        known_links, CHANGELOG_URL, "main li", "h3", "p", "OVHcloud Developer Hub"
    )


def main(full=False):
    return run(
        feed_name=FEED_NAME,
        title="Cloud",
        subtitle="European Cloud, OVHcloud news and developer releases, Hetzner and Exoscale.",
        blog_url=BLOG_URL,
        author="Feedseek",
        sources=SOURCES,
        extra_scrapers=(scrape_news, scrape_changelog),
        source_workers=4,
        extra_workers=2,
        image_backfill=False,
        full=full,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Generate the Cloud Atom feed")
    parser.add_argument(
        "--full", action="store_true", help="Ignore cache and rebuild from scratch"
    )
    sys.exit(0 if main(full=parser.parse_args().full) else 1)
