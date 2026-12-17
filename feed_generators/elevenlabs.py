"""ElevenLabs feed: EN + PL blog (native RSS) plus EN + PL docs changelog (HTML).

The blog exposes per-locale RSS feeds. The docs changelog has no feed, so both
locale pages are scraped: each dated ``h3``/``h2`` heading (id carries a
``YYYY-MM-DD`` prefix) becomes one entry, linked to its anchor.
"""

import argparse
import re
import sys

from bs4 import BeautifulSoup
from multi_rss import get_html, parse_date, run
from utils import sanitize_xml

FEED_NAME = "elevenlabs"
BLOG_URL = "https://elevenlabs.io/blog"

SOURCES = [
    ("ElevenLabs Blog (EN)", "https://elevenlabs.io/blog/rss.xml", 60),
    ("ElevenLabs Blog (PL)", "https://elevenlabs.io/pl/blog/rss.xml", 60),
]

CHANGELOGS = [
    ("ElevenLabs Changelog (EN)", "https://elevenlabs.io/docs/changelog"),
    ("ElevenLabs Changelog (PL)", "https://elevenlabs.io/docs/pl/changelog"),
]

_ANCHOR_DATE_RE = re.compile(r"^(20\d{2})-(\d{2})-(\d{2})-")


def parse_changelog(html, base_url, known_links=None, label="Changelog"):
    """One entry per dated heading (h2 section or h3 change) under the changelog."""
    known = set(known_links or set())
    soup = BeautifulSoup(html or "", "html.parser")
    seen = set()
    entries = []
    for heading in soup.find_all(["h2", "h3"]):
        anchor = heading.get("id") or ""
        m = _ANCHOR_DATE_RE.match(anchor)
        if not m:
            continue
        date = parse_date(f"{m.group(1)}-{m.group(2)}-{m.group(3)}")
        if date is None:
            continue
        title = re.sub(r"\s+", " ", heading.get_text(" ", strip=True)).strip()
        if len(title) < 4:
            continue
        link = f"{base_url.rstrip('/')}#{anchor}"
        if link in known or link in seen:
            continue
        notes = []
        for el in heading.find_all_next(["h2", "h3", "p", "li"]):
            if el.name in ("h2", "h3"):
                break
            text = el.get_text(" ", strip=True)
            if text and text not in notes:
                notes.append(text)
            if len(notes) >= 6:
                break
        seen.add(link)
        entries.append(
            {
                "title": sanitize_xml(title[:200]),
                "link": link,
                "date": date,
                "description": sanitize_xml(" ".join(notes)[:500] or title),
                "source": label,
            }
        )
    return entries[:60]


def scrape_changelog(label, url):
    def scraper(known_links):
        html = get_html(url)
        return parse_changelog(html, url, known_links, label) if html else []
    return scraper


def main(full=False):
    return run(
        feed_name=FEED_NAME,
        title="ElevenLabs",
        subtitle="ElevenLabs blog (EN/PL) and API changelog (EN/PL).",
        blog_url=BLOG_URL,
        author="ElevenLabs",
        sources=SOURCES,
        extra_scrapers=[
            scrape_changelog("ElevenLabs Changelog (EN)", "https://elevenlabs.io/docs/changelog"),
            scrape_changelog("ElevenLabs Changelog (PL)", "https://elevenlabs.io/docs/pl/changelog"),
        ],
        max_entries=240,
        per_source_cap={
            "ElevenLabs Blog (EN)": 60,
            "ElevenLabs Blog (PL)": 60,
            "ElevenLabs Changelog (EN)": 60,
            "ElevenLabs Changelog (PL)": 60,
        },
        full=full,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Generate the ElevenLabs Atom feed")
    parser.add_argument(
        "--full", action="store_true", help="Ignore cache and rebuild from scratch"
    )
    sys.exit(0 if main(full=parser.parse_args().full) else 1)
