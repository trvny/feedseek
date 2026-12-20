"""Combined Topaz Labs feed: community release announcements plus news, tutorials and product updates.

Sources:

* Topaz Photo releases    https://community.topazlabs.com/c/topaz-photo/topaz-photo-releases/117.rss
* Topaz Video releases    https://community.topazlabs.com/c/topaz-video/topaz-video-releases/122.rss
* Web Apps releases      https://community.topazlabs.com/c/web-apps/web-releases/141.rss
* API releases           https://community.topazlabs.com/c/api/api-releases/136.rss
* News                   https://www.topazlabs.com/news   (scraped; no native feed)
* Learn                  https://www.topazlabs.com/learn  (scraped; no native feed)
* Updates                https://www.topazlabs.com/updates (scraped; no native feed)

The community categories are Discourse forums and publish native RSS (the
category URL with an .rss suffix). www.topazlabs.com is a Webflow site with
no feed: the index pages are server-rendered card lists in two layouts
(v26-news-link / v26-update-split hero cards and v25-medium-news grid cards),
so the scrapers read the cards directly. News cards carry no reliable date,
so each new news article page is fetched once for its visible date label and
body excerpt; learn and updates cards carry their date inline (updates also
a blurb and image). Entries without a truthful date are skipped rather than
stamped with a fabricated fallback, so failed lookups stay eligible for
retry on later runs. Cards cross-linking between sections are attributed to
the section that owns the link target.

Usage:
    python topaz.py          # fetch all sources, merge into cache
    python topaz.py --full   # ignore cache, rebuild from current sources only

Output:
    feeds/feed_topaz.xml           # combined Atom feed
    cache/topaz_posts.json         # entry cache (rolling archive)
"""

import argparse
import re
import sys
from datetime import datetime
from urllib.parse import urljoin

from bs4 import BeautifulSoup
from multi_rss import get_html, parse_date, run
from utils import sanitize_xml, setup_logging

logger = setup_logging()

FEED_NAME = "topaz"
BASE_URL = "https://www.topazlabs.com"

# Native Discourse RSS feeds, one per release-announcement category.
SOURCES = [
    ("Topaz Photo releases", "https://community.topazlabs.com/c/topaz-photo/topaz-photo-releases/117.rss", 20),
    ("Topaz Video releases", "https://community.topazlabs.com/c/topaz-video/topaz-video-releases/122.rss", 20),
    ("Topaz Web Apps releases", "https://community.topazlabs.com/c/web-apps/web-releases/141.rss", 20),
    ("Topaz API releases", "https://community.topazlabs.com/c/api/api-releases/136.rss", 20),
]

NEWS_URL = f"{BASE_URL}/news"
LEARN_URL = f"{BASE_URL}/learn"
UPDATES_URL = f"{BASE_URL}/updates"

# Caps apply to NEW entries only (known links are skipped first), so older
# cards keep backfilling through the cache on later runs instead of stalling
# once the newest slice is known.
NEWS_MAX_NEW = 15
LEARN_MAX_NEW = 20
UPDATES_MAX_NEW = 10
NEWS_DESC_LIMIT = 500

# Card date labels appear as "December 15, 2026", "May 13, 2026" or the
# abbreviated "Dec 16 2026".
_DATE_LABEL_RE = re.compile(
    r"\b(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|"
    r"Aug(?:ust)?|Sep(?:tember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)"
    r"\s+\d{1,2},?\s+\d{4}\b"
)


def _label_date(container) -> datetime | None:
    """First date-like label text inside a card, parsed to a datetime or None.

    Index cards label dates with div.tnb-label; the news article page uses
    div.v26-h-label (its second label is the read time, e.g. "5 min", which
    the date regex rejects).
    """
    if container is None:
        return None
    for label in container.select("div.tnb-label, div.v26-h-label"):
        text = label.get_text(" ", strip=True)
        match = _DATE_LABEL_RE.search(text)
        if match:
            return parse_date(match.group(0))
    return None


def _news_article_details(link: str) -> tuple[datetime | None, str]:
    """Fetch one news article page for its visible date and body excerpt.

    News cards carry no date; the article page shows it as the first label in
    div.v26-news-info-left (the second label is the read time, e.g. "5 min").
    Returns (date_or_None, description).
    """
    html = get_html(link)
    if not html:
        return None, ""
    soup = BeautifulSoup(html, "html.parser")
    date = _label_date(soup.select_one("div.v26-news-info-left"))
    body = soup.select_one("div.v26-news-main-content")
    description = ""
    if body is not None:
        description = re.sub(r"\s+", " ", body.get_text(" ", strip=True)).strip()
        if len(description) > NEWS_DESC_LIMIT:
            description = description[: NEWS_DESC_LIMIT - 1].rstrip() + "\u2026"
    return date, description


def scrape_topaz_news(known_links):
    """Read the /news card list; fetch each new article page for its date.

    Two card layouts appear on the page: v26-news-link cards (category label,
    no date) and v25-medium-news grid cards (inline date label). Every new
    /news/ article page is fetched once for its visible date and body excerpt;
    the inline card date is only a fallback. Cards cross-linking to /updates/
    are left to the updates scraper so provenance stays correct.
    """
    html = get_html(NEWS_URL)
    if not html:
        logger.warning("  [Topaz News] index fetch failed; continuing")
        return []

    soup = BeautifulSoup(html, "html.parser")
    cards = soup.select("div.v26-news-link, div.v25-medium-news")
    if not cards:
        logger.warning("  [Topaz News] no cards matched — layout may have changed")
        return []

    entries, seen = [], set()
    for card in cards:
        anchor = card.select_one("a.v26-news-link-float[href]")
        title_el = card.select_one("h2")
        if anchor is None or title_el is None:
            continue
        link = urljoin(BASE_URL, anchor["href"])
        if "/news/" not in link:
            continue  # cross-promo card; owned by the updates scraper
        if link in known_links or link in seen:
            continue
        title = sanitize_xml(title_el.get_text(" ", strip=True))
        if not title:
            continue
        if len(entries) >= NEWS_MAX_NEW:
            break

        date, description = _news_article_details(link)
        if date is None:
            date = _label_date(card)
        if date is None:
            # No truthful date available (article fetch failed and the card
            # carries no inline date). Skip rather than stamp a fabricated
            # fallback date: the link stays unknown, so a later run retries
            # the lookup once the article page answers again.
            logger.warning("  [Topaz News] no date for %s; skipping until datable", link)
            continue
        seen.add(link)

        image_el = card.select_one("img")
        category_el = card.select_one("div.v26-news-link-content div.tnb-label")
        category = category_el.get_text(" ", strip=True) if category_el else ""
        entries.append(
            {
                "title": title,
                "link": link,
                "date": date,
                "description": sanitize_xml(description) or title,
                "source": "Topaz News",
                "image": image_el.get("src") if image_el else None,
                "categories": [category] if category else [],
            }
        )
        logger.info("  [Topaz News] %s", title)
    return entries


def scrape_topaz_learn(known_links):
    """Read the /learn card list; cards carry their date inline."""
    html = get_html(LEARN_URL)
    if not html:
        logger.warning("  [Topaz Learn] index fetch failed; continuing")
        return []

    soup = BeautifulSoup(html, "html.parser")
    cards = soup.select("div.v25-article-card")
    if not cards:
        logger.warning("  [Topaz Learn] no cards matched — layout may have changed")
        return []

    entries, seen = [], set()
    for card in cards:
        anchor = card.select_one("a.v25-link-fill[href]")
        title_el = card.select_one("h2")
        if anchor is None or title_el is None:
            continue
        link = urljoin(BASE_URL, anchor["href"])
        if link in known_links or link in seen:
            continue
        title = sanitize_xml(title_el.get_text(" ", strip=True))
        if not title:
            continue
        if len(entries) >= LEARN_MAX_NEW:
            break

        date = _label_date(card.select_one("div.v25-article-content"))
        if date is None:
            # No inline date label (layout change). Skip rather than fabricate
            # one; the link stays unknown so a later run retries.
            logger.warning("  [Topaz Learn] no date label for %s; skipping", link)
            continue
        seen.add(link)

        image_el = card.select_one("img")
        entries.append(
            {
                "title": title,
                "link": link,
                "date": date,
                "description": title,
                "source": "Topaz Learn",
                "image": image_el.get("src") if image_el else None,
            }
        )
        logger.info("  [Topaz Learn] %s", title)
    return entries


def scrape_topaz_updates(known_links):
    """Read the /updates card list; cards carry date, blurb and image inline.

    Recent updates are v26-update-split cards (date, blurb, image); older ones
    are v25-medium-news grid cards (date label, image, no blurb).
    """
    html = get_html(UPDATES_URL)
    if not html:
        logger.warning("  [Topaz Updates] index fetch failed; continuing")
        return []

    soup = BeautifulSoup(html, "html.parser")
    cards = soup.select("div.v26-update-split, div.v25-medium-news")
    if not cards:
        logger.warning("  [Topaz Updates] no cards matched — layout may have changed")
        return []

    entries, seen = [], set()
    for card in cards:
        anchor = card.select_one('a[href*="/updates/"]')
        title_el = card.select_one("h2")
        if anchor is None or title_el is None:
            continue
        link = urljoin(BASE_URL, anchor["href"])
        if "/updates/" not in link:
            continue
        if link in known_links or link in seen:
            continue
        title = sanitize_xml(title_el.get_text(" ", strip=True))
        if not title:
            continue
        if len(entries) >= UPDATES_MAX_NEW:
            break

        date = _label_date(card)
        if date is None:
            logger.warning("  [Topaz Updates] no date label for %s; skipping", link)
            continue
        seen.add(link)

        blurb_el = card.select_one("p.tnb-p-medium")
        blurb = blurb_el.get_text(" ", strip=True) if blurb_el else ""
        # The split card's first <img> is a decorative star icon; the real
        # thumbnail carries an explicit class on both card layouts.
        image_el = (
            card.select_one("img.v26-update-image")
            or card.select_one("img.v25-medium-news-image")
            or card.select_one("img")
        )
        entries.append(
            {
                "title": title,
                "link": link,
                "date": date,
                "description": sanitize_xml(blurb) or title,
                "source": "Topaz Updates",
                "image": image_el.get("src") if image_el else None,
            }
        )
        logger.info("  [Topaz Updates] %s", title)
    return entries


def main(full=False):
    return run(
        feed_name=FEED_NAME,
        title="Topaz Labs",
        subtitle="Topaz Labs news, tutorials, product updates and community release announcements.",
        blog_url=NEWS_URL,
        author="Topaz Labs",
        sources=SOURCES,
        extra_scrapers=[scrape_topaz_news, scrape_topaz_learn, scrape_topaz_updates],
        max_entries=200,
        source_workers=4,
        extra_workers=3,
        full=full,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Generate the combined Topaz Labs feed")
    parser.add_argument("--full", action="store_true", help="Ignore cache and rebuild from current sources only")
    args = parser.parse_args()
    sys.exit(0 if main(full=args.full) else 1)
