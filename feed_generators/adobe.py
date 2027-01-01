"""Adobe feed: newsroom, blog, developer blog (native RSS), research news,
and the AI overview news page.

Sources:
  * Adobe Developer Blog — native RSS (blog.developer.adobe.com/rss.xml).
  * Adobe Newsroom (news.adobe.com) — press releases at /news/<YYYY>/<MM>/<slug>;
    the date comes from the URL path. The listing is client-rendered, so only
    links present in the server HTML are picked up.
  * Adobe Blog (blog.adobe.com/en/) — posts at /en/publish/<YYYY>/<MM>/<DD>/<slug>,
    date from the URL path.
  * Adobe Research News (research.adobe.com/news/) — server-rendered article
    cards with the date ("December 17, 2026") in the card text.
  * Adobe AI News (adobe.com/ai/overview/news.html) — client-rendered page whose
    content fragments link blog.adobe.com publish posts; those fragment URLs are
    discovered from the page HTML and scraped for dated publish links.
"""

import argparse
import re
import sys
from urllib.parse import urljoin

from bs4 import BeautifulSoup
from multi_rss import get_html, parse_date, run
from utils import sanitize_xml, stable_fallback_date

FEED_NAME = "adobe"
BLOG_URL = "https://blog.adobe.com/"

NEWSROOM_URL = "https://news.adobe.com/"
ADOBE_BLOG_URL = "https://blog.adobe.com/en/"
RESEARCH_NEWS_URL = "https://research.adobe.com/news/"
AI_NEWS_URL = "https://www.adobe.com/ai/overview/news.html"

SOURCES = [
    ("Adobe Developer Blog", "https://blog.developer.adobe.com/rss.xml", 30),
]

_NEWSROOM_PATH = re.compile(r"/news/(\d{4})/(\d{2})/[a-z0-9-]+/?", re.I)
_BLOG_PATH = re.compile(r"/en/publish/(\d{4})/(\d{2})/(\d{2})/[a-z0-9-]+/?", re.I)
_RESEARCH_PATH = re.compile(r"^/news/[a-z0-9-]+/?$", re.I)
_HREF_RE = re.compile(r'href="([^"]+)"')
_CARD_DATE_RE = re.compile(
    r"\b(\d{1,2}\s+(?:January|February|March|April|May|June|July|August|"
    r"September|October|November|December)\s+\d{4}|"
    r"(?:January|February|March|April|May|June|July|August|September|October|"
    r"November|December)\s+\d{1,2},\s+\d{4})\b"
)
_AI_FRAGMENT_RE = re.compile(
    r'href="([^"]*/cc-shared/fragments/ai-hub/overview/news/[^"#]+)"'
)


def _date_from_parts(y, m, d=None):
    try:
        return parse_date(f"{y}-{m}-{d or '01'}")
    except Exception:
        return None


def scrape_newsroom(known_links):
    html = get_html(NEWSROOM_URL)
    if not html:
        return []
    entries = []
    seen = set()
    for href in _HREF_RE.findall(html):
        m = _NEWSROOM_PATH.search(href)
        if not m:
            continue
        path = m.group(0)
        link = urljoin(NEWSROOM_URL, path)
        if link in known_links or link in seen:
            continue
        seen.add(link)
        slug = path.rstrip("/").split("/")[-1].replace("-", " ").strip().title()
        entries.append({
            "title": sanitize_xml(slug[:200]),
            "link": link,
            "date": _date_from_parts(m.group(1), m.group(2)),
            "description": sanitize_xml(slug[:500]),
            "source": "Adobe Newsroom",
        })
    return entries[:30]


def _scrape_publish_links(url, known_links, label, seen_global=None):
    """Dated /en/publish/YYYY/MM/DD/<slug> links from a blog page or fragment."""
    html = get_html(url)
    if not html:
        return []
    entries = []
    seen = seen_global if seen_global is not None else set()
    for href in _HREF_RE.findall(html):
        m = _BLOG_PATH.search(href)
        if not m:
            continue
        path = m.group(0)
        link = urljoin("https://blog.adobe.com", path)
        if link in known_links or link in seen:
            continue
        seen.add(link)
        slug = path.rstrip("/").split("/")[-1].replace("-", " ").strip().title()
        entries.append({
            "title": sanitize_xml(slug[:200]),
            "link": link,
            "date": _date_from_parts(m.group(1), m.group(2), m.group(3)),
            "description": sanitize_xml(slug[:500]),
            "source": label,
        })
    return entries


def scrape_adobe_blog(known_links):
    return _scrape_publish_links(ADOBE_BLOG_URL, known_links, "Adobe Blog")[:30]


def scrape_ai_news(known_links):
    """The AI overview page loads its news cards from AEM fragments; collect the
    fragment URLs from the page HTML and scrape the dated publish links in them."""
    html = get_html(AI_NEWS_URL)
    if not html:
        return []
    seen = set()
    entries = []
    for frag in _AI_FRAGMENT_RE.findall(html):
        frag_url = urljoin(AI_NEWS_URL, frag)
        entries += _scrape_publish_links(
            frag_url, known_links, "Adobe AI News", seen_global=seen
        )
    return entries[:30]


def scrape_research_news(known_links):
    html = get_html(RESEARCH_NEWS_URL)
    if not html:
        return []
    soup = BeautifulSoup(html, "html.parser")
    entries = []
    seen = set()
    for a in soup.find_all("a", href=True):
        href = a["href"].split("?", 1)[0]
        path = re.sub(r"^https?://research\.adobe\.com", "", href)
        if not _RESEARCH_PATH.match(path):
            continue
        link = urljoin(RESEARCH_NEWS_URL, path)
        if link in known_links or link in seen:
            continue
        card = a.find_parent("article") or a
        card_text = re.sub(r"\s+", " ", card.get_text(" ", strip=True))
        heading = card.find(["h2", "h3", "h4"])
        title = re.sub(r"\s+", " ", (heading or a).get_text(" ", strip=True)).strip()
        if len(title) < 6:
            continue
        dm = _CARD_DATE_RE.search(card_text)
        date = parse_date(dm.group(1)) if dm else stable_fallback_date(link)
        seen.add(link)
        entries.append({
            "title": sanitize_xml(title[:200]),
            "link": link,
            "date": date,
            "description": sanitize_xml(title[:500]),
            "source": "Adobe Research News",
        })
    return entries[:30]


def main(full=False):
    return run(
        feed_name=FEED_NAME,
        title="Adobe",
        subtitle="Adobe newsroom, blog, developer blog, research news, and AI news.",
        blog_url=BLOG_URL,
        author="Adobe",
        sources=SOURCES,
        extra_scrapers=[
            scrape_newsroom,
            scrape_adobe_blog,
            scrape_research_news,
            scrape_ai_news,
        ],
        max_entries=200,
        per_source_cap={
            "Adobe Developer Blog": 30,
            "Adobe Newsroom": 30,
            "Adobe Blog": 30,
            "Adobe Research News": 30,
            "Adobe AI News": 30,
        },
        full=full,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Generate the Adobe Atom feed")
    parser.add_argument(
        "--full", action="store_true", help="Ignore cache and rebuild from scratch"
    )
    sys.exit(0 if main(full=parser.parse_args().full) else 1)
