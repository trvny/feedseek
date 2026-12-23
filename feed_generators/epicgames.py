"""Epic Games feed: store news RSS (EN/PL), epicgames.com site news (EN/PL),
dev-portal recent updates, and current free games (store GraphQL, EN/PL).

Sources:
  * Store news has native RSS per locale (?lang=en / /pl/news/rss).
  * www.epicgames.com/site news is server-rendered HTML (/site/news/<slug> cards).
  * dev.epicgames.com recent-updates is a client-rendered Mintlify page; the
    compiled MDX is embedded in the HTML as application/json and carries dated
    h3 sections (id anchor + "Month DD, YYYY ..." title).
  * Free games come from the store's public GraphQL searchStore endpoint
    (category "freegames"); an element is free now when a promotional offer has
    discountPercentage 0. This replaces rss-bridge's EpicGamesFreeBridge with a
    direct, standalone interpretation.
"""

import argparse
import json
import re
import sys
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup
from multi_rss import get_html, parse_date, run
from utils import sanitize_xml

FEED_NAME = "epicgames"
BLOG_URL = "https://www.epicgames.com/site/en-US/news"

SOURCES = [
    ("Epic Games Store News (EN)", "https://store.epicgames.com/news/rss?lang=en", 40),
    ("Epic Games Store News (PL)", "https://store.epicgames.com/pl/news/rss", 40),
]

SITE_NEWS = [
    ("EpicGames.com News (EN)", "https://www.epicgames.com/site/en-US/news", "https://www.epicgames.com"),
    ("EpicGames.com News (PL)", "https://www.epicgames.com/site/pl-PL/news/", "https://www.epicgames.com"),
]

RECENT_UPDATES_URL = "https://dev.epicgames.com/docs/epic-games-store/whats-new/recent-updates"

GQL_URL = "https://store.epicgames.com/graphql"
GQL_QUERY = """
query searchStoreQuery($allowCountries: String, $category: String, $count: Int, $country: String!, $keywords: String, $locale: String, $sortBy: String, $sortDir: String, $start: Int, $tag: String) {
  Catalog {
    searchStore(allowCountries: $allowCountries, category: $category, count: $count, country: $country, keywords: $keywords, locale: $locale, sortBy: $sortBy, sortDir: $sortDir, start: $start, tag: $tag) {
      elements {
        title id namespace productSlug urlSlug
        promotions { promotionalOffers { promotionalOffers { startDate endDate discountSetting { discountType discountPercentage } } } }
      }
    }
  }
}
"""

_H3_RE = re.compile(
    r'_components\.h3,\s*\{\s*id:\s*"([^"]+)",\s*children:\s*"((?:[^"\\]|\\.)*)"',
    re.S,
)
_MONTH_DATE_RE = re.compile(
    r"^(January|February|March|April|May|June|July|August|September|October|November|December)"
    r"\s+\d{1,2},?\s+(20\d{2})\b"
)
_TEXT_RE = re.compile(r'children:\s*"((?:[^"\\]|\\.)*)"')


def parse_recent_updates(html, known_links=None, base_url=RECENT_UPDATES_URL):
    """Dated h3 sections from the Mintlify page's embedded compiled MDX."""
    known = set(known_links or set())
    if not html:
        return []
    m = re.search(r'<script[^>]+type="application/json"[^>]*>(.*?)</script>', html, re.S)
    if not m:
        return []
    try:
        data = json.loads(m.group(1))
        src = data["props"]["pageProps"]["pageSource"]["compiledSource"]
    except (KeyError, TypeError, json.JSONDecodeError):
        return []
    entries = []
    matches = list(_H3_RE.finditer(src))
    for i, hm in enumerate(matches):
        anchor, title_raw = hm.group(1), hm.group(2)
        title = title_raw.encode().decode("unicode_escape")
        dm = _MONTH_DATE_RE.match(title)
        if not dm:
            continue
        date = parse_date(dm.group(0))
        link = f"{base_url}#{anchor}"
        if link in known:
            continue
        end = matches[i + 1].start() if i + 1 < len(matches) else len(src)
        chunk = src[hm.end():end]
        texts = [
            t.encode().decode("unicode_escape")
            for t in _TEXT_RE.findall(chunk)
        ]
        desc = re.sub(r"\s+", " ", " ".join(texts)).strip()
        entries.append({
            "title": sanitize_xml(title[:200]),
            "link": link,
            "date": date,
            "description": sanitize_xml(desc[:500] or title),
            "source": "EOS / Epic Games Store Recent Updates",
        })
    return entries[:60]


def scrape_recent_updates(known_links):
    html = get_html(RECENT_UPDATES_URL)
    return parse_recent_updates(html, known_links) if html else []


def make_site_news_scraper(label, listing_url, base):
    def scraper(known_links):
        html = get_html(listing_url)
        if not html:
            return []
        soup = BeautifulSoup(html, "html.parser")
        seen = set()
        entries = []
        for a in soup.find_all("a", href=True):
            href = a["href"].split("?")[0].split("#")[0]
            if "/site/news/" not in href or href.rstrip("/").endswith("/news"):
                continue
            link = urljoin(base, href)
            if link in known_links or link in seen:
                continue
            title = re.sub(r"\s+", " ", a.get_text(" ", strip=True)).strip()
            if len(title) < 8:
                continue
            seen.add(link)
            entries.append({
                "title": sanitize_xml(title[:200]),
                "link": link,
                "date": None,
                "description": sanitize_xml(title[:200]),
                "source": label,
            })
        return entries[:40]
    return scraper


def parse_free_games(payload, locale, country, known_links=None):
    """Free-now games from searchStore elements (discountPercentage 0)."""
    known = set(known_links or set())
    entries = []
    try:
        elements = payload["data"]["Catalog"]["searchStore"]["elements"]
    except (KeyError, TypeError):
        return []
    for e in elements:
        offers = []
        for block in (e.get("promotions") or {}).get("promotionalOffers") or []:
            for p in block.get("promotionalOffers") or []:
                ds = p.get("discountSetting") or {}
                if ds.get("discountPercentage") == 0:
                    offers.append(p)
        if not offers:
            continue
        offer = offers[0]
        slug = e.get("productSlug") or e.get("urlSlug") or ""
        if slug and slug != "[]":
            link = f"https://store.epicgames.com/{locale}/product/{slug}"
        else:
            link = f"https://store.epicgames.com/{locale}/free-games#free-{e.get('namespace')}-{e.get('id')}"
        if link in known:
            continue
        title = re.sub(r"\s+", " ", e.get("title") or "").strip()
        if len(title) < 3:
            continue
        entries.append({
            "title": sanitize_xml(f"Free: {title}"[:200]),
            "link": link,
            "date": parse_date(offer.get("startDate") or ""),
            "description": sanitize_xml(
                f"Free on Epic Games Store until {offer.get('endDate', '')[:10]} — {title}"
            ),
            "source": f"Epic Free Games ({country})",
        })
    return entries[:20]


def make_free_games_scraper(locale, country, label_unused=None):
    def scraper(known_links):
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/124.0",
            "Content-Type": "application/json",
            "Referer": f"https://store.epicgames.com/{locale}/free-games",
        }
        variables = {
            "allowCountries": country, "category": "freegames", "count": 40,
            "country": country, "keywords": "", "locale": locale,
            "sortBy": "effectiveDate", "sortDir": "DESC", "start": 0, "tag": "",
        }
        try:
            resp = requests.post(
                GQL_URL, headers=headers,
                json={"query": GQL_QUERY, "variables": variables}, timeout=30,
            )
            if resp.status_code != 200:
                return []
            return parse_free_games(resp.json(), locale, country, known_links)
        except Exception:
            return []
    return scraper


def main(full=False):
    return run(
        feed_name=FEED_NAME,
        title="Epic Games",
        subtitle="Epic Games Store news (EN/PL), epicgames.com news (EN/PL), "
                 "Epic Online Services recent updates, and current free games (EN/PL).",
        blog_url=BLOG_URL,
        author="Epic Games",
        sources=SOURCES,
        extra_scrapers=[
            make_site_news_scraper(label, url, base)
            for label, url, base in SITE_NEWS
        ] + [
            scrape_recent_updates,
            make_free_games_scraper("en-US", "US"),
            make_free_games_scraper("pl", "PL"),
        ],
        max_entries=240,
        per_source_cap={
            "Epic Games Store News (EN)": 40,
            "Epic Games Store News (PL)": 40,
            "EpicGames.com News (EN)": 40,
            "EpicGames.com News (PL)": 40,
            "EOS / Epic Games Store Recent Updates": 60,
            "Epic Free Games (US)": 20,
            "Epic Free Games (PL)": 20,
        },
        full=full,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Generate the Epic Games Atom feed")
    parser.add_argument(
        "--full", action="store_true", help="Ignore cache and rebuild from scratch"
    )
    sys.exit(0 if main(full=parser.parse_args().full) else 1)
