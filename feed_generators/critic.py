"""Critic feed: OpenCritic news, Metacritic news, and Rotten Tomatoes editorial.

Sources:
  * Rotten Tomatoes Editorial — native RSS (editorial.rottentomatoes.com/feed).
  * OpenCritic News — server-rendered cards (``div.row.article``) with an h3
    title, summary, and an absolute date ("December 31, 2026") in the card text;
    the link is ``/news/<id>/<slug>`` on the wrapping anchor.
  * Metacritic News — server-rendered ``/news/<slug>/`` cards; dates are
    relative ("8 hours ago"), converted to absolute timestamps.
"""

import argparse
import re
import sys
from datetime import datetime, timedelta, timezone
from urllib.parse import urljoin

from bs4 import BeautifulSoup
from multi_rss import get_html, parse_date, run
from utils import sanitize_xml, stable_fallback_date

FEED_NAME = "critic"
BLOG_URL = "https://www.metacritic.com/news/"

RT_FEED = "https://editorial.rottentomatoes.com/feed"
OPENEws_URL = "https://opencritic.com/news"
OC_BASE = "https://opencritic.com"
META_NEWS_URL = "https://www.metacritic.com/news/"
META_BASE = "https://www.metacritic.com"

SOURCES = [
    ("Rotten Tomatoes Editorial", RT_FEED, 40),
]

_OC_PATH = re.compile(r"^/news/\d+/[^/]+/?$")
_META_PATH = re.compile(r"^/news/[a-z0-9-]+/?$")
_ABS_DATE_RE = re.compile(
    r"\b(\d{1,2}\s+(?:January|February|March|April|May|June|July|August|"
    r"September|October|November|December)\s+\d{4}|"
    r"(?:January|February|March|April|May|June|July|August|September|October|"
    r"November|December)\s+\d{1,2},\s+\d{4})\b"
)
_REL_DATE_RE = re.compile(
    r"(\d+)\s+(minute|hour|day|week|month)s?\s+ago", re.IGNORECASE
)
_REL_UNITS = {
    "minute": "minutes", "hour": "hours", "day": "days",
    "week": "weeks", "month": "days",
}


def _relative_date(text):
    m = _REL_DATE_RE.search(text or "")
    if not m:
        return None
    amount = int(m.group(1))
    unit = m.group(2).lower()
    kwargs = {_REL_UNITS[unit]: amount * (30 if unit == "month" else 1)}
    return datetime.now(timezone.utc) - timedelta(**kwargs)


def scrape_opencritic_news(known_links):
    html = get_html(OPENEws_URL)
    if not html:
        return []
    soup = BeautifulSoup(html, "html.parser")
    entries = []
    seen = set()
    for card in soup.select("div.row.article"):
        anchor = card.find("a", href=True)
        if not anchor:
            continue
        href = anchor["href"].split("?", 1)[0].split("#", 1)[0]
        if not _OC_PATH.match(href):
            continue
        link = urljoin(OC_BASE, href)
        if link in known_links or link in seen:
            continue
        heading = card.find(["h3", "h4", "h5"])
        title = re.sub(r"\s+", " ", heading.get_text(" ", strip=True)) if heading else ""
        if not title:
            title = href.rstrip("/").split("/")[-1].replace("-", " ").strip().title()
        card_text = re.sub(r"\s+", " ", card.get_text(" ", strip=True))
        dm = _ABS_DATE_RE.search(card_text)
        date = parse_date(dm.group(1)) if dm else stable_fallback_date(link)
        summary_m = re.search(re.escape(title) + r"\s+(.*?)(?:\s+from\s+\w+|\s*" + (dm.group(0) if dm else "") + r")", card_text)
        description = sanitize_xml((summary_m.group(1) if summary_m else title)[:500])
        seen.add(link)
        entries.append({
            "title": sanitize_xml(title[:200]),
            "link": link,
            "date": date,
            "description": description or title,
            "source": "OpenCritic News",
        })
    return entries[:40]


def scrape_metacritic_news(known_links):
    html = get_html(META_NEWS_URL)
    if not html:
        return []
    soup = BeautifulSoup(html, "html.parser")
    entries = []
    seen = set()
    for anchor in soup.find_all("a", href=True):
        href = anchor["href"].split("?", 1)[0].split("#", 1)[0]
        if not _META_PATH.match(href):
            continue
        link = urljoin(META_BASE, href)
        if link in known_links or link in seen:
            continue
        title = re.sub(r"\s+", " ", anchor.get_text(" ", strip=True))
        if not title or len(title) < 6:
            continue
        card = anchor.find_parent(["article", "li", "div"]) or anchor
        card_text = re.sub(r"\s+", " ", card.get_text(" ", strip=True))
        date = _relative_date(card_text) or stable_fallback_date(link)
        seen.add(link)
        entries.append({
            "title": sanitize_xml(title[:200]),
            "link": link,
            "date": date,
            "description": sanitize_xml(title[:500]),
            "source": "Metacritic News",
        })
    return entries[:40]


def main(full=False):
    return run(
        feed_name=FEED_NAME,
        title="Critic — reviews & entertainment news",
        subtitle="OpenCritic news, Metacritic news, and Rotten Tomatoes editorial.",
        blog_url=BLOG_URL,
        author="OpenCritic · Metacritic · Rotten Tomatoes",
        sources=SOURCES,
        extra_scrapers=[scrape_opencritic_news, scrape_metacritic_news],
        max_entries=200,
        per_source_cap={
            "Rotten Tomatoes Editorial": 40,
            "OpenCritic News": 40,
            "Metacritic News": 40,
        },
        full=full,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Generate the Critic Atom feed")
    parser.add_argument(
        "--full", action="store_true", help="Ignore cache and rebuild from scratch"
    )
    sys.exit(0 if main(full=parser.parse_args().full) else 1)
