"""Electronic Arts feed: combined Atom from EA.com pages.

Sources (none have native RSS; all are scraped):
  * EA News PL (ea.com/pl-pl/news) — server-rendered ``<ea-tile>`` cards
    with ISO dates in ``eyebrow-secondary-text``
  * EA Research & Technology (ea.com/technology) — same ``<ea-tile>``
    markup, relative links, "Mar 21, 2025"-style dates; nav tiles carry
    no date and are skipped
  * EA Sports News PL (ea.com/pl-pl/ea-studios/ea-sports/news) — same
    ``<ea-tile>`` markup
  * SEED (ea.com/seed) — EA's research division; same ``<ea-tile>``
    markup, "Mar 26, 2026"-style dates
  * EA Sports FC News PL — franchise-wide listing. Next.js metadata in
    ``initialNewsData``, article URLs from rendered links.
"""

import argparse
import json
import re
import sys
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup
from multi_rss import get_html, parse_date, run
from utils import favicon_proxy, sanitize_xml

FEED_NAME = "ea"

TILE_PAGES = [
    ("EA News PL", "https://www.ea.com/pl-pl/news"),
    ("EA Research & Technology", "https://www.ea.com/technology"),
    ("EA Sports News PL", "https://www.ea.com/pl-pl/ea-studios/ea-sports/news"),
    ("SEED", "https://www.ea.com/seed"),
]

FC_NEWS_URL = "https://www.ea.com/pl/games/ea-sports-fc/news"
FC_NEWS_LABEL = "EA Sports FC News PL"
FC_ARTICLE_PATH = re.compile(r"/pl/games/ea-sports-fc/(?:([^/]+)/)?news/([^/]+)/?")


def scrape_tile_pages(known_links):
    """Article cards from EA's server-rendered ``<ea-tile>`` pages.

    A tile is an article only when it has both a date
    (``eyebrow-secondary-text``) and an ``<ea-cta>`` link; undated tiles
    are site navigation and are skipped.
    """
    entries = []
    for label, page_url in TILE_PAGES:
        html = get_html(page_url)
        if html is None:
            continue
        soup = BeautifulSoup(html, "html.parser")
        count = 0
        for tile in soup.find_all("ea-tile"):
            date_str = tile.get("eyebrow-secondary-text")
            cta = tile.find("ea-cta")
            link = cta.get("link-url") if cta else None
            if not date_str or not link:
                continue
            link = urljoin(page_url, link)
            if link in known_links:
                continue
            title = sanitize_xml(
                (tile.get("tooltip") or tile.get("title-text") or "").strip()
            )
            if not title:
                continue
            copy = tile.find("ea-tile-copy")
            description = sanitize_xml(copy.get_text(" ", strip=True)) if copy else ""
            entries.append({
                "title": title,
                "link": link,
                "date": parse_date(date_str),
                "description": description or title,
                "source": label,
            })
            count += 1
        print_log(label, count)
    return entries


def scrape_fc_news(known_links):
    """Franchise news with source-provided URLs and dates."""
    entries = []
    html = get_html(FC_NEWS_URL)
    if html is None:
        return entries
    soup = BeautifulSoup(html, "html.parser")
    script = soup.find("script", id="__NEXT_DATA__")
    if script is None:
        print_log(FC_NEWS_LABEL, 0, note="__NEXT_DATA__ missing")
        return entries
    try:
        data = json.loads(script.get_text())
        news = data["props"]["pageProps"]["initialNewsData"]
        items = news["items"]
    except (ValueError, KeyError, TypeError) as e:
        print_log(FC_NEWS_LABEL, 0, note=f"JSON shape changed: {e}")
        return entries
    if not isinstance(items, list):
        print_log(FC_NEWS_LABEL, 0, note="Expected article list")
        return entries

    article_links = {}
    for anchor in soup.select("a[href]"):
        try:
            url = urlsplit(urljoin(FC_NEWS_URL, anchor["href"]))
        except ValueError:
            continue
        match = FC_ARTICLE_PATH.fullmatch(url.path)
        if url.scheme == "https" and url.netloc == "www.ea.com" and match:
            article_links[match.groups()] = f"https://{url.netloc}{url.path.rstrip('/')}"
    if not article_links and (items or news.get("featured")):
        print_log(FC_NEWS_LABEL, 0, note="No rendered franchise article links")
        return entries

    seen = set(known_links)
    for item in (news.get("featured"), *items):
        if not isinstance(item, dict):
            continue
        slug = item.get("slug")
        title = item.get("title")
        if not isinstance(slug, str) or not isinstance(title, str):
            continue
        linked_to = item.get("linkedTo")
        games = [
            target["slug"]
            for target in linked_to
            if isinstance(target, dict) and target.get("type") == "Game"
            and isinstance(target.get("slug"), str)
        ] if isinstance(linked_to, list) else []
        link = next(
            (
                article_links[game, slug]
                for game in games or [None]
                if (game, slug) in article_links
            ),
            None,
        )
        title = sanitize_xml(title.strip())
        if not link or link in seen or not title:
            continue
        date = parse_date(item["publishingDate"]) if item.get("publishingDate") else None
        summary = item.get("summary")
        summary = sanitize_xml(summary.strip()) if isinstance(summary, str) else ""
        entries.append({
            "title": title,
            "link": link,
            "date": date,
            "description": summary or title,
            "source": FC_NEWS_LABEL,
        })
        seen.add(link)
    print_log(FC_NEWS_LABEL, len(entries))
    return entries


def print_log(label, count, note=None):
    from multi_rss import logger
    if note:
        logger.warning("  [%s] %s", label, note)
    logger.info("  [%s] %s new entries", label, count)


def update_cached_source(entry):
    """Keep franchise entries in one publication bucket."""
    if entry.get("source") == "EA Sports FC 26 News PL":
        entry["source"] = FC_NEWS_LABEL
    return entry


def main(full=False):
    return run(
        feed_name=FEED_NAME,
        title="Electronic Arts",
        subtitle="Combined EA feed: EA News (PL), EA Research & Technology, "
                 "EA Sports News (PL), SEED, and EA Sports FC News (PL).",
        blog_url="https://www.ea.com/pl-pl/news",
        icon=favicon_proxy("ea.com"),
        author="Electronic Arts",
        extra_scrapers=(scrape_tile_pages, scrape_fc_news),
        full=full,
        cache_transform=update_cached_source,
        dedupe_title_field=None,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Generate the Electronic Arts Atom feed")
    parser.add_argument("--full", action="store_true", help="Ignore cache and rebuild from scratch")
    sys.exit(0 if main(full=parser.parse_args().full) else 1)
