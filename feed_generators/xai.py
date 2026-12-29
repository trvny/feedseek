from datetime import UTC

"""xAI feed generator.

Aggregates xAI's update sources into one **Atom** feed written to
``feeds/feed_xai.xml``:

    - xAI News               https://x.ai/news                          (HTML)
    - xAI Console changelog  https://grok.com/product/api/changelog/rss.xml (RSS)
    - Grok Bot changelog     https://x.ai/changelog/bot/rss.xml        (RSS)
    - Tesla Blog             https://www.tesla.com/blog                (HTML)
    - Grok Build changelog   https://x.ai/changelog/build/rss.xml       (RSS)
    - xAI API release notes  https://docs.x.ai/developers/release-notes (Mintlify .md)
    - Grok release notes     https://grok.com/product/grok/changelog/rss.xml (RSS)
    - X Blog                 https://blog.x.com/                         (HTML)
    - X Engineering          https://blog.x.com/engineering/en_us        (HTML)
    - X API changelog        https://docs.x.com/changelog                (HTML)
    - Cursor Changelog       https://cursor.com/changelog/rss.xml        (RSS)
    - Cursor Release Notes   https://cursor.com/docs/release-notes/rss.xml (RSS)
    - Cursor Blog            https://cursor.com/blog                     (HTML)
    - SpaceXSI News          https://spacexsi.com/news                   (HTML)
    - Grok.com News          https://grok.com/news                       (HTML)
    - Grok Product Changelog https://grok.com/product/changelog          (HTML)

Source handling:
  * News — server-rendered listing cards: ``<a href="/news/...">`` with an
    ``<h1-3>`` title and a "Jun 3, 2026" date node in or next to the card; a
    card with no heading falls back to a slug-derived title. x.ai 403s plain
    requests, so fetches go through curl_cffi Chrome impersonation.
  * API release notes — fetched as Mintlify raw markdown (``<path>.md``),
    organized as ``## <Month>`` (no year, newest first) containing ``###``
    feature sections. The year is inferred by rolling back whenever the month
    jumps upward while walking down; entries are dated to the 1st of their
    month and linked by the Mintlify heading anchor (fragments are the only
    differentiator between entries — preserve them).

History accumulates across runs via the shared JSON cache
(``cache/xai_posts.json``); entries dedupe by link, then cross-source by
normalized URL/title.
"""

import argparse
from decimal import InvalidOperation
import re
import sys
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup
from dateutil import parser as date_parser
from enrich import enrich_entries
from entry_identity import entry_id_for
from feedgen.feed import FeedGenerator
from utils import (
    add_entry_media,
    dedupe_entries,
    deserialize_entries,
    load_cache,
    merge_entries,
    sanitize_xml,
    save_atom_feed,
    save_cache,
    setup_feed_extensions,
    setup_feed_links,
    setup_logging,
    sort_posts_for_feed,
    stable_fallback_date,
)
from multi_rss import scrape_feed
from x_changelog import BLOG_URL as X_API_CHANGELOG_URL
from x_changelog import fetch_text as fetch_x_api_changelog
from x_changelog import parse_items as parse_x_api_items

logger = setup_logging()

FEED_NAME = "xai"
BLOG_URL = "https://x.ai/news"

NEWS_URL = "https://x.ai/news"
NEWS_BASE = "https://x.ai"
CONSOLE_CHANGELOG_RSS_URL = "https://grok.com/product/api/changelog/rss.xml"
GROK_BOT_RSS_URL = "https://x.ai/changelog/bot/rss.xml"
TESLA_BLOG_URL = "https://www.tesla.com/blog"
BUILD_RSS_URL = "https://x.ai/changelog/build/rss.xml"
RELEASE_NOTES_URL = "https://docs.x.ai/developers/release-notes"
RELEASE_NOTES_MD_URL = "https://docs.x.ai/developers/release-notes.md"
GROK_CHANGELOG_RSS_URL = "https://grok.com/product/grok/changelog/rss.xml"
X_BLOG_URL = "https://blog.x.com/"
X_ENGINEERING_URL = "https://blog.x.com/engineering/en_us"
CURSOR_CHANGELOG_URL = "https://cursor.com/changelog/rss.xml"
CURSOR_RELEASE_NOTES_RSS_URL = "https://cursor.com/docs/release-notes/rss.xml"
CURSOR_BLOG_URL = "https://cursor.com/blog"
SPACEXSI_NEWS_URL = "https://spacexsi.com/news"
SPACEXSI_BASE = "https://spacexsi.com"
GROK_NEWS_URL = "https://grok.com/news"
GROK_NEWS_BASE = "https://grok.com"
GROK_PRODUCT_CHANGELOG_URL = "https://grok.com/product/changelog"

DATE_RE = re.compile(
    r"((?:January|February|March|April|May|June|July|August|September|October|November|December"
    r"|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)\.?\s+\d{1,2},?\s+\d{4})"
)
MONTH_NAMES = {
    "january": 1, "february": 2, "march": 3, "april": 4, "may": 5, "june": 6,
    "july": 7, "august": 8, "september": 9, "october": 10, "november": 11, "december": 12,
}
_X_BLOG_DATE_RE = re.compile(
    r"(?:Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday),\s+"
    r"(\d{1,2}\s+(?:January|February|March|April|May|June|July|August|"
    r"September|October|November|December)\s+\d{4})",
    re.IGNORECASE,
)
DESC_LIMIT = 500
MAX_ENTRIES = 200
X_API_MAX_ENTRIES = 50
CURSOR_BLOG_MAX = 12
_CURSOR_BLOG_PATH = re.compile(r"^/blog/[a-z0-9][a-z0-9-]*/?$", re.I)


def _get_html(url):
    """Fetch a URL impersonating Chrome (x.ai 403s plain clients);
    fall back to plain requests if curl_cffi is unavailable. Returns text or None."""
    try:
        from curl_cffi import requests as creq

        resp = creq.get(url, impersonate="chrome", timeout=30)
    except ImportError:
        logger.warning("curl_cffi unavailable; using plain requests for %s", url)
        try:
            resp = requests.get(
                url,
                headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/124.0"},
                timeout=30,
            )
        except Exception as e:
            logger.warning("Fetch failed for %s: %s", url, e)
            return None
    except Exception as e:
        logger.warning("Fetch failed for %s: %s", url, e)
        return None
    if resp.status_code != 200:
        logger.warning("Fetch for %s returned HTTP %s", url, resp.status_code)
        return None
    return resp.text


def parse_date(date_str):
    """Parse a date string into a UTC datetime, or None on failure."""
    try:
        dt = date_parser.parse(date_str)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=UTC)
        return dt.astimezone(UTC)
    except (ValueError, TypeError, OverflowError, InvalidOperation) as e:
        logger.warning("Could not parse date '%s': %s", date_str, e)
        return None


def slugify(text):
    """Mintlify/GitHub-style heading anchor: lowercase, non-alnum -> hyphen."""
    return re.sub(r"[^a-z0-9]+", "-", (text or "").lower()).strip("-")


def title_from_slug(href):
    slug = href.rstrip("/").split("/")[-1]
    return slug.replace("-", " ").replace("_", " ").strip().capitalize()


def clean_markdown(text, limit=DESC_LIMIT):
    """Reduce markdown to readable plain text for a feed summary."""
    text = re.sub(r"<[^>]+>", " ", text)                    # JSX/HTML components
    text = re.sub(r"!\[[^\]]*\]\([^)]*\)", " ", text)        # images
    text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text)     # links -> link text
    text = re.sub(r"[`*_>#]", " ", text)                     # md punctuation
    text = re.sub(r"^\s*[-+]\s+", "", text, flags=re.MULTILINE)  # bullets
    text = re.sub(r"\s+", " ", text).strip()
    return text[:limit]


# --------------------------------------------------------------------------- #
# xAI News (server-rendered listing cards)
# --------------------------------------------------------------------------- #


def _news_card(anchor, href):
    """The link itself, or the nearest wrapper of that one article, that has a date."""
    for card in [anchor, *list(anchor.parents)[:5]]:
        if card is not anchor and {
            a["href"] for a in card.find_all("a", href=True) if a["href"].startswith("/news/")
        } != {href}:
            break
        match = DATE_RE.search(card.get_text(" ", strip=True))
        if match:
            return card, parse_date(match.group(1))
    return anchor, None


def scrape_news(known_links):
    label = "xAI News"
    entries = []
    html = _get_html(NEWS_URL)
    if html is None:
        return entries
    soup = BeautifulSoup(html, "html.parser")

    seen = set()
    for a in soup.find_all("a", href=True):
        href = a["href"]
        if not href.startswith("/news/") or href == "/news/" or href in seen:
            continue
        seen.add(href)
        link = NEWS_BASE + href
        if link in known_links:
            continue
        try:
            card, date_obj = _news_card(a, href)
            heading = card.find(["h1", "h2", "h3"])
            title = heading.get_text(" ", strip=True) if heading else next(
                (
                    text for text in a.stripped_strings
                    if len(text) > 5 and text != "Read post" and not re.search(r"\b20\d{2}$", text)
                ),
                title_from_slug(href),
            )
            date_obj = date_obj or stable_fallback_date(link)
            entries.append({
                "title": sanitize_xml(title),
                "link": link,
                "date": date_obj,
                "description": sanitize_xml(title),
                "source": label,
            })
            logger.info("  [%s] %s", label, title)
        except Exception as e:
            logger.warning("  [%s] skipping malformed card %s: %s", label, href, e)
    return entries


# --------------------------------------------------------------------------- #
# Console and Grok Build changelogs (native RSS)
# --------------------------------------------------------------------------- #


def scrape_console_changelog(known_links):
    """Official API/Console RSS. Items are titled by area ("Voice"), so add the date."""
    entries = scrape_feed(
        "xAI Console changelog", CONSOLE_CHANGELOG_RSS_URL, known_links, cap=60
    )
    for entry in entries:
        entry["title"] = f"Grok API: {entry['title']} — {entry['date']:%b %d, %Y}"
    return entries


def scrape_build_rss(known_links):
    """Official Grok Build RSS."""
    return scrape_feed("Grok Build changelog", BUILD_RSS_URL, known_links, cap=60)


# --------------------------------------------------------------------------- #
# xAI API release notes (Mintlify markdown: ## Month / ### feature)
# --------------------------------------------------------------------------- #


def scrape_release_notes(known_links, today=None):
    import datetime as _dt

    label = "xAI API release notes"
    entries = []
    md = _get_html(RELEASE_NOTES_MD_URL)
    if md is None:
        return entries

    # Walk the markdown line by line: "## <Month>" sets the current month
    # (year inferred newest-first, rolling back when the month jumps upward),
    # "### <heading>" starts a feature section.
    today = today or _dt.datetime.now(UTC)
    year, prev_month = today.year, None
    cur_date = None
    sections = []   # (heading, date, [body lines])

    for line in md.splitlines():
        m2 = re.match(r"^##\s+([A-Za-z]+)\s*$", line)
        if m2 and m2.group(1).lower() in MONTH_NAMES:
            month = MONTH_NAMES[m2.group(1).lower()]
            if prev_month is None:
                if month > today.month:
                    year -= 1
            elif month > prev_month:
                year -= 1
            prev_month = month
            cur_date = _dt.datetime(year, month, 1, tzinfo=UTC)
            continue
        m3 = re.match(r"^###\s+(.+?)\s*$", line)
        if m3 and cur_date is not None:
            sections.append([m3.group(1), cur_date, []])
            continue
        if sections and cur_date is not None:
            sections[-1][2].append(line)

    if not sections:
        logger.warning("  [%s] no sections parsed — page structure may have changed", label)
        return entries

    seen_slugs = {}
    for heading, date_obj, body in sections:
        try:
            slug = slugify(heading)
            # Mintlify suffixes repeated heading anchors with -2, -3, ...
            seen_slugs[slug] = seen_slugs.get(slug, 0) + 1
            if seen_slugs[slug] > 1:
                slug = f"{slug}-{seen_slugs[slug]}"
            link = f"{RELEASE_NOTES_URL}#{slug}"
            if link in known_links:
                continue
            desc = clean_markdown("\n".join(body)) or heading
            entries.append({
                "title": sanitize_xml(heading),
                "link": link,
                "date": date_obj,
                "description": sanitize_xml(desc),
                "source": label,
            })
            logger.info("  [%s] %s", label, heading)
        except Exception as e:
            logger.warning("  [%s] skipping malformed section: %s", label, e)
    return entries



# --------------------------------------------------------------------------- #
# Grok Bot RSS and Tesla Blog
# --------------------------------------------------------------------------- #


def scrape_grok_bot_changelog(known_links):
    """Use the official changelog RSS instead of parsing the release page."""
    return scrape_feed(
        "Grok Bot changelog", GROK_BOT_RSS_URL, known_links, cap=60
    )


def _parse_tesla_blog(html):
    """Read dated Tesla news cards without inventing missing publication dates."""
    soup = BeautifulSoup(html or "", "html.parser")
    entries = []
    seen = set()

    for anchor in soup.find_all("a", href=True):
        link = urljoin(TESLA_BLOG_URL, anchor.get("href", "")).split("#", 1)[0]
        parsed = urlparse(link)
        if parsed.netloc not in {"www.tesla.com", "tesla.com"}:
            continue
        if not parsed.path.startswith("/blog/") or link in seen:
            continue

        for card in [anchor, *list(anchor.parents)[:5]]:
            if card.name in {"main", "body", "html"}:
                break
            post_links = {
                urlparse(urljoin(TESLA_BLOG_URL, a.get("href", ""))).path
                for a in card.find_all("a", href=True)
                if urlparse(urljoin(TESLA_BLOG_URL, a.get("href", ""))).path.startswith("/blog/")
            }
            if len(post_links) > 1:
                break
            card_text = card.get_text(" ", strip=True)
            if len(card_text) > 2500:
                break
            match = DATE_RE.search(card_text)
            if not match:
                continue
            date_obj = parse_date(match.group(1))
            if date_obj is None:
                break
            heading = card.find(["h2", "h3", "h4", "h5"])
            title = heading.get_text(" ", strip=True) if heading else ""
            if not title or title.casefold() == "continue reading":
                title = title_from_slug(parsed.path)
            title = sanitize_xml(re.sub(r"\s+", " ", title).strip())
            if not title:
                break
            summary = next(
                (
                    sanitize_xml(text)[:DESC_LIMIT]
                    for paragraph in card.find_all("p")
                    if (text := paragraph.get_text(" ", strip=True))
                    and not DATE_RE.search(text)
                ),
                title,
            )
            entries.append({
                "title": title,
                "link": link,
                "date": date_obj,
                "description": summary or title,
                "source": "Tesla Blog",
            })
            seen.add(link)
            break

    return entries


def scrape_tesla_blog(known_links):
    html = _get_html(TESLA_BLOG_URL)
    if html is None:
        return []
    candidates = _parse_tesla_blog(html)
    if not candidates:
        logger.warning("  [Tesla Blog] no posts matched; layout may have changed")
    return [entry for entry in candidates if entry["link"] not in known_links]


# --------------------------------------------------------------------------- #
# X Blog / Engineering
# --------------------------------------------------------------------------- #


def _ancestor_with_date(anchor, date_re):
    """Return the nearest ancestor whose text contains a matching date."""
    for parent in [anchor, *anchor.parents]:
        if getattr(parent, "name", None) == "main":
            break
        text = re.sub(r"\s+", " ", parent.get_text(" ", strip=True))
        match = date_re.search(text)
        if match:
            return parent, match
    return anchor, None


def _parse_x_blog_index(html, label, page_url, path_prefix):
    soup = BeautifulSoup(html, "html.parser")
    entries = []
    seen_links = set()

    for anchor in soup.find_all("a", href=True):
        link = urljoin(page_url, anchor.get("href", ""))
        parsed = urlparse(link)
        if parsed.netloc != "blog.x.com" or not parsed.path.startswith(path_prefix):
            continue
        if link in seen_links:
            continue

        title = re.sub(r"\s+", " ", anchor.get_text(" ", strip=True))
        if not title or title.lower() in {"see more", "back"}:
            continue

        card, match = _ancestor_with_date(anchor, _X_BLOG_DATE_RE)
        if match is None:
            continue
        date_obj = parse_date(match.group(1))
        if date_obj is None:
            continue

        description = title
        paragraph = card.find("p") if hasattr(card, "find") else None
        if paragraph:
            paragraph_text = re.sub(r"\s+", " ", paragraph.get_text(" ", strip=True))
            if paragraph_text and paragraph_text != title:
                description = paragraph_text[:DESC_LIMIT]

        entries.append({
            "title": sanitize_xml(title),
            "link": link,
            "date": date_obj,
            "description": sanitize_xml(description),
            "source": label,
        })
        seen_links.add(link)

    return entries


def scrape_x_blog(label, page_url, path_prefix, known_links):
    html = _get_html(page_url)
    if html is None:
        return []
    candidates = _parse_x_blog_index(html, label, page_url, path_prefix)
    entries = [entry for entry in candidates if entry["link"] not in known_links]
    if not candidates:
        logger.warning("  [%s] no posts matched — layout may have changed", label)
    for entry in entries:
        logger.info("  [%s] %s", label, entry['title'])
    return entries


# --------------------------------------------------------------------------- #
# Grok release notes
# --------------------------------------------------------------------------- #


def scrape_grok_release_notes(known_links):
    """Official Grok app changelog RSS. Titles repeat ("Bug fixes"), so add the date."""
    entries = scrape_feed("Grok release notes", GROK_CHANGELOG_RSS_URL, known_links, cap=60)
    for entry in entries:
        entry["title"] = f"{entry['title']} — {entry['date']:%b %d, %Y}"
    return entries


# --------------------------------------------------------------------------- #
# X (Twitter) API changelog
# --------------------------------------------------------------------------- #


def scrape_x_api_changelog(known_links):
    label = "X API changelog"
    html = fetch_x_api_changelog(X_API_CHANGELOG_URL)
    if html is None:
        logger.warning("  [%s] fetch failed", label)
        return []

    entries = []
    items = sort_posts_for_feed(parse_x_api_items(html), date_field="date")
    for item in items[-X_API_MAX_ENTRIES:]:
        if item["link"] in known_links:
            continue
        item["source"] = label
        entries.append(item)
        logger.info("  [%s] %s", label, item['title'])
    return entries


def _cap_x_api_history(entries):
    """Keep only the newest X API changelog slice in the aggregate cache."""
    x_api = [entry for entry in entries if entry.get("source") == "X API changelog"]
    if len(x_api) <= X_API_MAX_ENTRIES:
        return entries
    x_api = sort_posts_for_feed(x_api, date_field="date")[-X_API_MAX_ENTRIES:]
    keep = {entry["link"] for entry in x_api}
    return [
        entry
        for entry in entries
        if entry.get("source") != "X API changelog" or entry["link"] in keep
    ]


def _seed_legacy_x_api_cache(cached):
    """Migrate the old standalone X API cache on the first grouped run."""
    if any(entry.get("source") == "X API changelog" for entry in cached):
        return cached

    legacy = deserialize_entries(
        load_cache("x_changelog").get("entries", []), date_field="date"
    )
    if not legacy:
        return cached

    for entry in legacy:
        entry["source"] = "X API changelog"
    logger.info("Migrating %d entries from the legacy X API cache", len(legacy))
    merged = merge_entries(legacy, cached, id_field="link", date_field="date")
    return _cap_x_api_history(merged)



# --------------------------------------------------------------------------- #
# Cursor: official changelog RSS and blog listing
# --------------------------------------------------------------------------- #


def scrape_cursor_release_notes(known_links):
    """Official release-notes RSS across Cursor products."""
    return scrape_feed(
        "Cursor Release Notes", CURSOR_RELEASE_NOTES_RSS_URL, known_links, cap=60
    )


def scrape_cursor_changelog(known_links):
    """Official RSS, not a re-scrape of the long changelog page."""
    return scrape_feed(
        "Cursor Changelog", CURSOR_CHANGELOG_URL, known_links, cap=50
    )


def _cursor_blog_index(html, known_links):
    """Find canonical article permalinks; reject navigation and off-site links."""
    soup = BeautifulSoup(html, "html.parser")
    candidates, seen = [], set()
    for anchor in soup.find_all("a", href=True):
        try:
            link = urljoin(CURSOR_BLOG_URL, anchor["href"])
            parsed = urlparse(link)
            if (
                parsed.scheme != "https"
                or parsed.hostname != "cursor.com"
                or not _CURSOR_BLOG_PATH.fullmatch(parsed.path)
            ):
                continue
            link = f"https://cursor.com{parsed.path.rstrip('/')}"
            if link in known_links or link in seen:
                continue
            seen.add(link)

            # Reject shared wrappers: their dates can belong to sibling posts.
            date_obj = None
            for card in [anchor, *list(anchor.parents)[:4]]:
                if getattr(card, "name", None) in {"main", "body", "html"}:
                    break
                post_paths = {
                    urlparse(urljoin(CURSOR_BLOG_URL, child.get("href", ""))).path
                    for child in card.find_all("a", href=True)
                    if _CURSOR_BLOG_PATH.fullmatch(
                        urlparse(urljoin(CURSOR_BLOG_URL, child.get("href", ""))).path
                    )
                }
                if len(post_paths) > 1:
                    break
                match = DATE_RE.search(card.get_text(" ", strip=True)[:900])
                if match:
                    date_obj = parse_date(match.group(1))
                    break
                if getattr(card, "name", None) == "article":
                    break
            heading = anchor.find(["h2", "h3"])
            title = heading.get_text(" ", strip=True) if heading else ""
            candidates.append((link, date_obj, title))
            if len(candidates) >= CURSOR_BLOG_MAX:
                break
        except (ValueError, TypeError, AttributeError) as exc:
            logger.warning("  [Cursor Blog] malformed listing link: %s", exc)
    return candidates


def _cursor_blog_article(html, link, index_date, index_title=""):
    soup = BeautifulSoup(html, "html.parser")
    heading = soup.find("h1")
    title = heading.get_text(" ", strip=True) if heading else index_title
    if not title:
        return None

    def meta(key, value):
        return soup.find("meta", attrs={key: value})

    desc_el = meta("name", "description") or meta("property", "og:description")
    description = desc_el.get("content", "").strip() if desc_el else ""
    published = meta("property", "article:published_time")
    time_el = soup.find("time", datetime=True)
    # Broken metadata must not erase a valid date from the listing.
    date_obj = (
        (parse_date(published.get("content")) if published and published.get("content") else None)
        or (parse_date(time_el.get("datetime")) if time_el else None)
        or index_date
    )
    if date_obj is None:
        return None

    image_el = meta("property", "og:image")
    image = image_el.get("content") if image_el else None
    if image:
        image = urljoin(link, image)
        if urlparse(image).scheme != "https":
            image = None
    title = sanitize_xml(title)
    return {
        "title": title,
        "link": link,
        "date": date_obj,
        "description": sanitize_xml(description)[:DESC_LIMIT] or title,
        "source": "Cursor Blog",
        "image": image,
    }


def scrape_cursor_blog(known_links):
    """Get uncached blog posts; fall back to dated listing cards when detail fails."""
    index = _get_html(CURSOR_BLOG_URL)
    if not index:
        return []
    entries = []
    for link, date_obj, title in _cursor_blog_index(index, known_links):
        detail = _get_html(link)
        if not detail:
            # Listing metadata can be sufficient without an extra page.
            if title and date_obj:
                entries.append({
                    "title": sanitize_xml(title),
                    "link": link,
                    "date": date_obj,
                    "description": sanitize_xml(title),
                    "source": "Cursor Blog",
                })
            continue
        try:
            entry = _cursor_blog_article(detail, link, date_obj, title)
            if entry:
                entries.append(entry)
        except (ValueError, TypeError, AttributeError) as exc:
            logger.warning("  [Cursor Blog] malformed article %s: %s", link, exc)
    return entries


# --------------------------------------------------------------------------- #
# SpaceXSI news, Grok.com news, Grok product changelog (server-rendered cards)
# --------------------------------------------------------------------------- #

_SPACEXSI_NEWS_PATH = re.compile(r"^/news/[a-z0-9-]+/?$", re.I)
_GROK_NEWS_PATH = re.compile(r"^/news/[a-z0-9-]+/?$", re.I)
_GROK_CHANGELOG_PATH = re.compile(r"^/product/[a-z0-9-]+/changelog$", re.I)


def _card_date(card):
    time_el = card.find("time", datetime=True) if hasattr(card, "find") else None
    if time_el and time_el.get("datetime"):
        return parse_date(time_el["datetime"].strip()[:10])
    return None


def _scrape_listing_cards(page_url, base, path_re, label, known_links, cap=40,
                          fragment=False):
    """Generic server-rendered listing scraper: article anchors + card dates."""
    html = _get_html(page_url)
    if html is None:
        return []
    soup = BeautifulSoup(html, "html.parser")
    entries = []
    seen = set()
    for a in soup.find_all("a", href=True):
        href = a["href"]
        parsed = urlparse(urljoin(base, href))
        if parsed.netloc not in {urlparse(base).netloc, "www." + urlparse(base).netloc}:
            continue
        if not path_re.match(parsed.path):
            continue
        link = f"{base}{parsed.path.rstrip('/')}"
        if fragment and parsed.fragment:
            link += f"#{parsed.fragment}"
        if link in seen or link in known_links:
            continue
        card = a.find_parent(["article", "li"]) or a.parent
        heading = a.find(["h1", "h2", "h3"]) or (card.find(["h1", "h2", "h3"]) if card else None)
        title = re.sub(r"\s+", " ", (heading or a).get_text(" ", strip=True)).strip()
        title = re.sub(r"^Read post\s*:\s*", "", title, flags=re.I)
        if not title or len(title) < 4:
            title = title_from_slug(parsed.path)
        date_obj = _card_date(card) or stable_fallback_date(link)
        seen.add(link)
        entries.append({
            "title": sanitize_xml(title[:200]),
            "link": link,
            "date": date_obj,
            "description": sanitize_xml(title[:DESC_LIMIT]),
            "source": label,
        })
        logger.info("  [%s] %s", label, title)
        if len(entries) >= cap:
            break
    return entries


def scrape_spacexsi_news(known_links):
    return _scrape_listing_cards(
        SPACEXSI_NEWS_URL, SPACEXSI_BASE, _SPACEXSI_NEWS_PATH,
        "SpaceXSI News", known_links,
    )


def scrape_grok_news(known_links):
    return _scrape_listing_cards(
        GROK_NEWS_URL, GROK_NEWS_BASE, _GROK_NEWS_PATH,
        "Grok.com News", known_links,
    )


def scrape_grok_product_changelog(known_links):
    return _scrape_listing_cards(
        GROK_PRODUCT_CHANGELOG_URL, GROK_NEWS_BASE, _GROK_CHANGELOG_PATH,
        "Grok Product Changelog", known_links, cap=60, fragment=True,
    )


def doc_sources():
    """Public Cursor source URLs for the generated Feedseek documentation."""
    return [
        ("Grok Build changelog RSS", BUILD_RSS_URL),
        ("Cursor Release Notes", CURSOR_RELEASE_NOTES_RSS_URL),
        ("Cursor Changelog", CURSOR_CHANGELOG_URL),
        ("Cursor Blog", CURSOR_BLOG_URL),
    ]


# --------------------------------------------------------------------------- #
# Orchestration
# --------------------------------------------------------------------------- #


def scrape_all(known_links):
    new_entries = []
    logger.info("Scraping xAI News ...")
    new_entries += scrape_news(known_links)
    logger.info("Scraping xAI Console changelog ...")
    new_entries += scrape_console_changelog(known_links)
    logger.info("Scraping Grok Bot changelog RSS ...")
    new_entries += scrape_grok_bot_changelog(known_links)
    logger.info("Scraping Tesla Blog ...")
    new_entries += scrape_tesla_blog(known_links)
    logger.info("Scraping Grok Build RSS ...")
    new_entries += scrape_build_rss(known_links)
    logger.info("Scraping xAI API release notes ...")
    new_entries += scrape_release_notes(known_links)
    logger.info("Scraping Grok release notes ...")
    new_entries += scrape_grok_release_notes(known_links)
    logger.info("Scraping X Blog ...")
    new_entries += scrape_x_blog("X Blog", X_BLOG_URL, "/en_us/topics/", known_links)
    logger.info("Scraping X Engineering ...")
    new_entries += scrape_x_blog(
        "X Engineering", X_ENGINEERING_URL, "/engineering/en_us/", known_links
    )
    logger.info("Scraping X API changelog ...")
    new_entries += scrape_x_api_changelog(known_links)
    logger.info("Scraping Cursor Release Notes ...")
    new_entries += scrape_cursor_release_notes(known_links)
    logger.info("Scraping Cursor Changelog ...")
    new_entries += scrape_cursor_changelog(known_links)
    logger.info("Scraping Cursor Blog ...")
    new_entries += scrape_cursor_blog(known_links)
    logger.info("Scraping SpaceXSI News ...")
    new_entries += scrape_spacexsi_news(known_links)
    logger.info("Scraping Grok.com News ...")
    new_entries += scrape_grok_news(known_links)
    logger.info("Scraping Grok Product Changelog ...")
    new_entries += scrape_grok_product_changelog(known_links)
    return new_entries


def generate_atom_feed(articles, feed_name=FEED_NAME):
    fg = FeedGenerator()
    fg.id(f"https://x.ai/{feed_name}")
    fg.title("xAI")
    fg.subtitle(
        "xAI and Grok product updates, Console, Build and Bot changelogs, "
        "Tesla Blog, X Blog, X Engineering, X API and Cursor updates."
    )
    setup_feed_links(fg, BLOG_URL, feed_name)
    setup_feed_extensions(fg)
    fg.language("en")
    fg.author({"name": "xAI"})

    for article in articles:
        fe = fg.add_entry()
        fe.id(entry_id_for(FEED_NAME, article))
        fe.title(article["title"])
        fe.link(href=article["link"])
        source = article.get("source")
        if source:
            fe.category(term=source, label=source)
        fe.description(article.get("description") or article["title"])
        add_entry_media(
            fe,
            article.get("image"),
            width=article.get("image_width"),
            height=article.get("image_height"),
        )
        if article.get("date"):
            fe.published(article["date"])
            fe.updated(article["date"])

    logger.info("Generated Atom feed")
    return fg


def _select_feed_items(entries):
    """Keep latest updates plus a small share for infrequent Tesla posts."""
    selected = entries[-MAX_ENTRIES:]
    selected_links = {entry["link"] for entry in selected}
    reserved = [
        entry for entry in entries
        if entry.get("source") == "Tesla Blog" and entry["link"] not in selected_links
    ][-5:]
    if reserved:
        selected = selected[len(reserved):] + reserved
    return sort_posts_for_feed(selected, date_field="date")


def main(full=False):
    if full:
        logger.info("Full reset requested — ignoring existing cache")
        cached = []
    else:
        cache = load_cache(FEED_NAME)
        cached = deserialize_entries(cache.get("entries", []), date_field="date")
        cached = _seed_legacy_x_api_cache(cached)

    # News cached without a readable date sits at a made-up one; look again.
    undated = {
        e["link"]: e for e in cached
        if e.get("source") == "xAI News" and e.get("date") == stable_fallback_date(e["link"])
    }
    known_links = {e["link"] for e in cached} - undated.keys()
    new_articles = scrape_all(known_links)
    for article in new_articles:
        if article["link"] in undated:
            undated[article["link"]].update(
                title=article["title"], date=article["date"], description=article["description"]
            )

    if not new_articles and not cached:
        logger.warning("No articles collected — skipping write to avoid an empty feed")
        return False

    merged = merge_entries(new_articles, cached, id_field="link", date_field="date")
    merged = dedupe_entries(merged, id_field="link", title_field="title", date_field="date")
    merged = _cap_x_api_history(merged)
    merged = sort_posts_for_feed(merged, date_field="date")

    # Keep full (deduplicated) history in the cache so already-seen links are
    # never re-evaluated on later runs; only the rendered feed is capped.
    feed_items = _select_feed_items(merged)
    # Before the cache write: feed_items shares its dicts with merged, so a
    # resolved image is saved and never looked up again.
    enrich_entries(feed_items)
    save_cache(FEED_NAME, merged)

    fg = generate_atom_feed(feed_items)
    save_atom_feed(fg, FEED_NAME)
    return True


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Generate the xAI Atom feed")
    parser.add_argument("--full", action="store_true", help="Ignore cache and rebuild from scratch")
    args = parser.parse_args()
    sys.exit(0 if main(full=args.full) else 1)
