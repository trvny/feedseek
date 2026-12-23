"""CD PROJEKT RED feed: Beyond the Game blog API plus news listings from the
press center, cyberpunk.net (EN/PL) and thewitcher.com (PL).

cdprojektred.com/en/blog is a client-rendered SPA; its listing comes from a POST
JSON endpoint (``/en/blog/list``) that returns full items with ``publishedAt``.
The other three sites server-render article cards as ``/.../news/<id>/<slug>``
anchors whose card text carries a date (``DD.MM.YYYY`` on cyberpunk.net,
Polish long form on the press center).
"""

import argparse
import re
import sys
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup
from multi_rss import get_html, parse_date, run
from utils import sanitize_xml

FEED_NAME = "cdpr"
BLOG_URL = "https://www.cdprojektred.com/en/blog"

BLOG_API_URL = "https://www.cdprojektred.com/en/blog/list"

# (label, listing URL, link prefix, base)
LISTING_SOURCES = [
    ("CD PROJEKT RED Press (PL)", "https://press.cdprojektred.com/pl/news", "/pl/news/", "https://press.cdprojektred.com"),
    ("Cyberpunk.net News (EN)", "https://www.cyberpunk.net/news", "/en/news/", "https://www.cyberpunk.net"),
    ("Cyberpunk.net News (PL)", "https://www.cyberpunk.net/pl/news/", "/pl/news/", "https://www.cyberpunk.net"),
    ("TheWitcher.com News (PL)", "https://www.thewitcher.com/pl/pl/news", "/pl/pl/news/", "https://www.thewitcher.com"),
]

_DD_MM_YYYY_RE = re.compile(r"\b(\d{1,2})\.(\d{1,2})\.(20\d{2})\b")
_PL_LONG_DATE_RE = re.compile(
    r"\b\d{1,2}\s+(?:stycznia|lutego|marca|kwietnia|maja|czerwca|lipca|"
    r"sierpnia|września|października|listopada|grudnia)\s+(20\d{2})\b",
    re.IGNORECASE,
)

BLOG_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/124.0",
    "Accept": "application/json",
    "X-Requested-With": "XMLHttpRequest",
    "Content-Type": "application/json",
    "Referer": BLOG_URL,
}


def parse_dd_mm_yyyy(text):
    m = _DD_MM_YYYY_RE.search(text or "")
    if not m:
        return None
    return parse_date(f"{m.group(3)}-{m.group(2)}-{m.group(1)}")


def extract_date(text):
    """Date from a card's text: DD.MM.YYYY (cyberpunk.net) or Polish long form
    (press center). Only the matched fragment is parsed, never the whole blob
    (titles can contain a bare year)."""
    m = _DD_MM_YYYY_RE.search(text or "")
    if m:
        return parse_dd_mm_yyyy(text)
    m = _PL_LONG_DATE_RE.search(text or "")
    if m:
        return parse_date(m.group(0))
    return None


def _clean_title(text):
    text = re.sub(r"\s+", " ", text or "").strip()
    return text


def scrape_blog_api(known_links):
    """POST the SPA listing endpoint; each item has slug + publishedAt."""
    entries = []
    seen = set()
    offset = 0
    for _ in range(5):  # up to 5 pages of 20
        try:
            resp = requests.post(
                BLOG_API_URL,
                headers=BLOG_HEADERS,
                json={"locale": "en", "offset": offset, "limit": 20},
                timeout=30,
            )
            if resp.status_code != 200:
                break
            payload = resp.json()
        except Exception as e:
            break
        items = payload.get("data") or []
        if not items:
            break
        for item in items:
            slug = item.get("slug") or ""
            if not slug:
                continue
            link = f"{BLOG_URL}/{slug}"
            if link in known_links or link in seen:
                continue
            title = _clean_title(BeautifulSoup(item.get("title") or "", "html.parser").get_text(" ", strip=True))
            if len(title) < 8:
                continue
            date = parse_date(item.get("publishedAt") or item.get("updatedAt") or "")
            desc = _clean_title(BeautifulSoup(item.get("contentShort") or "", "html.parser").get_text(" ", strip=True))
            seen.add(link)
            entries.append({
                "title": sanitize_xml(title[:200]),
                "link": link,
                "date": date,
                "description": sanitize_xml((desc or title)[:500]),
                "source": "Beyond the Game Blog",
                "image": item.get("imagePanoramic"),
            })
        total = payload.get("count")
        offset += len(items)
        if not total or offset >= total or len(items) < 20:
            break
    return entries[:60]


def make_listing_scraper(label, listing_url, prefix, base):
    def scraper(known_links):
        html = get_html(listing_url)
        if not html:
            return []
        soup = BeautifulSoup(html, "html.parser")
        seen = set()
        entries = []
        for a in soup.find_all("a", href=True):
            href = a["href"].split("?")[0].split("#")[0]
            if not href.startswith(prefix) or href.rstrip("/") == prefix.rstrip("/"):
                continue
            link = urljoin(base, href)
            if link in known_links or link in seen:
                continue
            card = a.find_parent(["article", "li"]) or a.parent
            ctx = re.sub(r"\s+", " ", card.get_text(" ", strip=True)).strip() if card else ""
            title = _clean_title(a.get_text(" ", strip=True))
            if len(title) < 8:
                continue
            date = extract_date(ctx)
            seen.add(link)
            entries.append({
                "title": sanitize_xml(title[:200]),
                "link": link,
                "date": date,
                "description": sanitize_xml(ctx[:500] or title),
                "source": label,
            })
        return entries[:40]
    return scraper


def main(full=False):
    return run(
        feed_name=FEED_NAME,
        title="CD PROJEKT RED",
        subtitle="Beyond the Game blog, CD PROJEKT RED press center, and "
                 "cyberpunk.net / thewitcher.com news (EN/PL).",
        blog_url=BLOG_URL,
        author="CD PROJEKT RED",
        sources=[],
        extra_scrapers=[scrape_blog_api] + [
            make_listing_scraper(label, url, prefix, base)
            for label, url, prefix, base in LISTING_SOURCES
        ],
        max_entries=240,
        per_source_cap={
            "Beyond the Game Blog": 60,
            "CD PROJEKT RED Press (PL)": 40,
            "Cyberpunk.net News (EN)": 40,
            "Cyberpunk.net News (PL)": 40,
            "TheWitcher.com News (PL)": 40,
        },
        full=full,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Generate the CD PROJEKT RED Atom feed")
    parser.add_argument(
        "--full", action="store_true", help="Ignore cache and rebuild from scratch"
    )
    sys.exit(0 if main(full=parser.parse_args().full) else 1)
