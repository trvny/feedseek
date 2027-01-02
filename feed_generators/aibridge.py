"""AI-bridge feed: one combined Atom stream of AI labs and newsletters.

Native RSS sources: Ollama, Mistral, Interconnected
(Matt Webb), AI Clock (Substack), the Polish AI blogs Bielik, SpeakLeash,
Promptowy and Innowacje.ai, plus Stability AI (news-updates, via the
Squarespace ?format=rss trick — see note below). On top of those it reuses
the existing scrapers for Perplexity's Framer sites (Blog/Changelog/Research
+ API docs changelog RSS) and The Batch / DeepLearning.AI —
same parsers, separate cache, so this feed stands alone even though the
sources overlap with feed_perplexity.xml and feed_thebatch.xml. Groq
(blog/newsroom/changelog + groq-changelog commits) is folded in the same way
via groq.scrape_all. Thinking Machines, MiniMax Research/Blog, MiniMax News and the PLLuM blog are
scraped from their HTML listings. Goodfire Research is scraped from its public
research index.

Stability AI: plain /news?format=rss and /news/rss.xml both 301-redirect to
the client-rendered /news-updates page, dropping the query string — but
appending the same ?format=rss straight onto /news-updates works (Squarespace
serves the collection's native RSS from there instead). /blog/rss.xml still
404s and isn't used.
"""

import argparse
import re
import sys
import time
from urllib.parse import urljoin

from bs4 import BeautifulSoup
from groq import scrape_all as scrape_groq
from multi_rss import get_html, parse_date, run, scrape_feed
from perplexity import RSS_SOURCES as PERPLEXITY_RSS
from perplexity import scrape_framer_listings
from thebatch import scrape_blog as scrape_dlai_blog
from thebatch import scrape_thebatch
from utils import favicon_proxy, sanitize_xml, setup_logging, stable_fallback_date
from widocznosc import WIDOCZNOSC_NEWS_URL as WIDOCZNOSC_NEWS_URL
from widocznosc import scrape_widocznosc_news

logger = setup_logging()
FEED_NAME = "aibridge"

# Slots in the written feed, per source. The "" key is the default.
PER_SOURCE_QUOTA = {
    "": 40,
    "CrewClaw": 12,
    "MiniMax": 30,
    "Perplexity Blog": 30,
    "Promptowy": 30,
}

MISTRAL_RELEASE_NOTES_URL = "https://docs.mistral.ai/resources/release-notes"
THINKING_MACHINES_URL = "https://thinkingmachines.ai/blog/"
ANSWER_AI_FEED = "https://www.answer.ai/index.xml"
ANSWER_AI_TOOLCALLING = "https://www.answer.ai/posts/2026-01-20-toolcalling.html"
ANSWER_AI_TOOLCALLING_DESCRIPTION = (
    "A security analysis of language models calling tools that were not explicitly "
    "provided, with demonstrations across several major AI providers."
)

SOURCES = [
    ("Ollama", "https://ollama.com/blog/rss.xml", 40),
    ("Mistral", "https://mistral.ai/rss.xml", 40),
    ("Interconnected", "https://interconnected.org/home/feed", 40),
    ("AI Clock", "https://aiclock.substack.com/feed", 40),
    ("Stability AI", "https://stability.ai/news-updates?format=rss", 30),
    ("Bielik", "https://www.bielik.ai/rss.xml", 40),
    ("SpeakLeash", "https://speakleash.org/feed/", 40),
    ("Promptowy", "https://promptowy.com/feed/", 40),
    ("Karpathy", "https://karpathy.bearblog.dev/feed/", 40),
    ("Karpathy (blog)", "https://karpathy.github.io/feed.xml", 40),
    ("Transformer", "https://www.transformernews.ai/feed", 40),
    ("Innowacje.ai", "https://innowacje.ai/blog/feed.xml", 40),
    ("AI Darwin Awards", "https://aidarwinawards.org/rss.xml", 30),
] + list(PERPLEXITY_RSS)


# Answer.AI shipped this item without a usable per-entry date and with build
# output as its summary. Without a fixed date feedgen assigns the generation
# time on every run, so readers repeatedly surface the same stable entry.
def repair_answer_ai_entry(entry):
    repaired = dict(entry)
    if repaired.get("link") == ANSWER_AI_TOOLCALLING:
        repaired["date"] = parse_date("2026-02-18")
        repaired["description"] = ANSWER_AI_TOOLCALLING_DESCRIPTION
    return repaired


def scrape_answer_ai(known_links):
    entries = scrape_feed("Answer.AI", ANSWER_AI_FEED, known_links, cap=40)
    return [repair_answer_ai_entry(entry) for entry in entries]



def doc_sources():
    return [("Mistral Release Notes", MISTRAL_RELEASE_NOTES_URL)]


def scrape_mistral_release_notes(known_links):
    """Collect dated Mistral Docs releases from their public HTML index."""
    html = get_html(MISTRAL_RELEASE_NOTES_URL)
    if not html:
        return []
    soup = BeautifulSoup(html, "html.parser")
    known = {str(link).rstrip("/") for link in known_links}
    entries, seen = [], set()
    for anchor in soup.select('a[href^="/resources/release-note/"]'):
        href = anchor.get("href", "").split("?", 1)[0].split("#", 1)[0].rstrip("/")
        if not re.fullmatch(r"/resources/release-note/[a-z0-9][a-z0-9-]*", href):
            continue
        link = "https://docs.mistral.ai" + href
        if link in known or link in seen:
            continue
        heading = anchor.find("h3")
        time_tag = anchor.find("time", attrs={"datetime": True})
        if heading is None or time_tag is None:
            continue
        title = heading.get_text(" ", strip=True)
        date = parse_date(time_tag["datetime"])
        if not title or date is None:
            continue
        labels = [
            span.get_text(" ", strip=True)
            for span in anchor.find_all("span")
            if span.get_text(" ", strip=True).lower() != "read release note"
        ]
        description = title + (f" ({', '.join(labels[:3])})" if labels else "")
        seen.add(link)
        entries.append({
            "title": sanitize_xml(title[:200]),
            "link": link,
            "date": date,
            "description": sanitize_xml(description[:500]),
            "source": "Mistral Release Notes",
            "categories": ["mistral-release-notes"],
        })
        if len(entries) >= 40:
            break
    entries.sort(key=lambda entry: entry["date"], reverse=True)
    return entries


MINIMAX_BLOG_URL = "https://www.minimax.io/blog"
MINIMAX_NEWS_URL = "https://www.minimax.io/news"
MINIMAX_BASE_URL = "https://www.minimax.io"
MINIMAX_DETAIL_LIMIT = 30
MINIMAX_DETAIL_DELAY = 0.3
_MINIMAX_DATE_RE = re.compile(
    r"(20\d{2}[./-]\d{1,2}[./-]\d{1,2}|"
    r"\d{1,2}[./-]\d{1,2}[./-]20\d{2}|"
    r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|"
    r"Jul(?:y)?|Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|"
    r"Dec(?:ember)?)\.?\s+\d{1,2}(?:st|nd|rd|th)?\s*,?\s*20\d{2})",
    re.IGNORECASE,
)
_MINIMAX_LINK_RE = re.compile(
    r"(?:https?:)?//www\.minimax\.io/(?:news|blog)/[A-Za-z0-9][A-Za-z0-9_-]*"
    r"|(?<![A-Za-z0-9:/])/(?:news|blog)/[A-Za-z0-9][A-Za-z0-9_-]*"
    r"(?![/A-Za-z0-9_-])"
)
_MINIMAX_RESERVED_SLUGS = {"page", "tag", "tags", "category", "search"}


def _minimax_title_from_slug(link):
    slug = link.rstrip("/").split("/")[-1]
    title = re.sub(r"[-_]+", " ", slug).strip()
    return title[:1].upper() + title[1:]


def _normalize_minimax_link(href, section="news"):
    href = (href or "").split("?", 1)[0].split("#", 1)[0].rstrip("/")
    prefix = f"/{section}/"
    if href.startswith(f"//www.minimax.io{prefix}"):
        href = "https:" + href
    if re.match(rf"^https?://www\.minimax\.io{re.escape(prefix)}", href):
        href = MINIMAX_BASE_URL + href.split("www.minimax.io", 1)[1]
    elif href.startswith(prefix):
        href = MINIMAX_BASE_URL + href
    else:
        return None

    slug = href.rsplit("/", 1)[-1].lower()
    if not slug or slug in _MINIMAX_RESERVED_SLUGS:
        return None
    return href


def _minimax_date(soup, text):
    for attrs in (
        {"property": "article:published_time"},
        {"name": "date"},
        {"name": "publish_date"},
    ):
        meta = soup.find("meta", attrs=attrs)
        if meta and meta.get("content"):
            parsed = parse_date(meta["content"])
            if parsed:
                return parsed

    time_tag = soup.find("time", attrs={"datetime": True})
    if time_tag:
        parsed = parse_date(time_tag.get("datetime"))
        if parsed:
            return parsed

    for script in soup.find_all("script"):
        script_text = script.string or script.get_text(" ", strip=True)
        match = re.search(r'"datePublished"\s*:\s*"([^"]+)"', script_text or "")
        if match:
            parsed = parse_date(match.group(1))
            if parsed:
                return parsed

    match = _MINIMAX_DATE_RE.search(text)
    return parse_date(match.group(0)) if match else None


def _minimax_entry(link, html, *, full_page=False, fallback_date=True):
    soup = BeautifulSoup(html, "html.parser")
    scope = soup
    if full_page:
        scope = soup.find("article") or soup.find("main") or soup.body or soup

    heading_tags = ["h1"] if full_page else ["h1", "h2", "h3", "h4"]
    heading = scope.find(heading_tags)
    title = heading.get_text(" ", strip=True) if heading else ""
    if not title and full_page:
        og_title = soup.find("meta", attrs={"property": "og:title"})
        if og_title and og_title.get("content"):
            title = og_title["content"]
    title = re.sub(r"\s+", " ", title or _minimax_title_from_slug(link)).strip()

    text = re.sub(r"\s+", " ", scope.get_text(" ", strip=True)).strip()
    date = _minimax_date(soup, text)

    description = ""
    meta = soup.find("meta", attrs={"name": "description"})
    if meta and meta.get("content"):
        description = meta["content"]
    if not description:
        paragraph = scope.find("p")
        if paragraph:
            description = paragraph.get_text(" ", strip=True)
    if not description:
        description = text
        date_match = _MINIMAX_DATE_RE.search(description)
        if date_match:
            description = description.replace(date_match.group(0), " ", 1)
        if title and title in description:
            description = description.replace(title, " ", 1)
        description = re.sub(
            r"\bRead More\b", " ", description, flags=re.IGNORECASE
        )
    description = re.sub(r"\s+", " ", description).strip()

    return {
        "title": sanitize_xml(title[:200]),
        "link": link,
        "date": date or (stable_fallback_date(link) if fallback_date else None),
        "description": sanitize_xml((description or title)[:500]),
        "source": "MiniMax",
    }


def _scrape_minimax_listing(known_links, listing_url, section):
    html = get_html(listing_url)
    if not html:
        return []

    known = {link.rstrip("/") for link in known_links}
    soup = BeautifulSoup(html, "html.parser")
    candidates = {}
    for anchor in soup.select("a[href]"):
        link = _normalize_minimax_link(anchor.get("href", ""), section)
        if link:
            candidates.setdefault(link, anchor)

    # MiniMax has served listings both with cards in HTML and with paths only
    # in its hydrated payload. Only scan the payload fallback when cards are
    # absent, and keep candidates scoped to the requested section.
    hydration_only = not candidates
    if hydration_only:
        scan_html = html.replace("\\/", "/").replace("\\u002F", "/")
        for match in _MINIMAX_LINK_RE.finditer(scan_html):
            link = _normalize_minimax_link(match.group(0), section)
            if link:
                candidates.setdefault(link, None)

    if not candidates:
        logger.warning(
            "  [MiniMax] no %s entries matched; layout or rendering may have changed",
            section,
        )
        return []

    pending = [(link, anchor) for link, anchor in candidates.items() if link not in known]
    entries = []
    detail_fetches = 0

    def fetch_detail(link):
        nonlocal detail_fetches
        if detail_fetches >= MINIMAX_DETAIL_LIMIT:
            return None
        if detail_fetches:
            time.sleep(MINIMAX_DETAIL_DELAY)
        detail_fetches += 1
        return get_html(link)

    for link, anchor in pending:
        if anchor is not None:
            entry = _minimax_entry(link, str(anchor), fallback_date=False)
            if entry["date"] is None:
                article_html = fetch_detail(link)
                if article_html:
                    entry = _minimax_entry(link, article_html, full_page=True)
                else:
                    entry["date"] = stable_fallback_date(link)
            entries.append(entry)
            if len(entries) >= 40:
                break
            continue

        article_html = fetch_detail(link)
        if not article_html:
            if detail_fetches >= MINIMAX_DETAIL_LIMIT:
                break
            continue
        entry = _minimax_entry(
            link, article_html, full_page=True, fallback_date=False
        )
        # Hydration payloads may contain utility paths. Real MiniMax articles
        # carry a publication date, so dateless pages are ignored here.
        if entry["date"] is not None:
            entries.append(entry)
        if len(entries) >= 40:
            break

    if pending and not entries:
        logger.warning("  [MiniMax] %s paths found but no article pages parsed", section)
        return []

    entries.sort(key=lambda entry: entry["date"], reverse=True)
    return entries[:40]


def scrape_minimax_news(known_links):
    return _scrape_minimax_listing(known_links, MINIMAX_NEWS_URL, "news")


def scrape_minimax_blog(known_links):
    return _scrape_minimax_listing(known_links, MINIMAX_BLOG_URL, "blog")


# CrewClaw blog has no native feed: a static grid of /blog/<slug> cards whose
# text is "<Category> <Title> YYYY-MM-DD · N min read <Title again>...".
CREWCLAW_URL = "https://crewclaw.com/blog"
_CC_DATE_RE = re.compile(r"(20\d\d-\d\d-\d\d)")


def scrape_crewclaw(known_links):
    html = get_html(CREWCLAW_URL)
    if not html:
        return []
    soup = BeautifulSoup(html, "html.parser")
    seen, entries = set(), []
    for a in soup.select("a[href*='/blog/']"):
        href = a.get("href", "").split("?")[0].split("#")[0]
        # real posts are /blog/<slug>; /blog and /blog/<category> hubs are skipped
        if len([p for p in href.split("/blog/")[-1].split("/") if p]) != 1:
            continue
        text = a.get_text(" ", strip=True)
        m = _CC_DATE_RE.search(text)
        if not m:
            continue
        link = href if href.startswith("http") else "https://crewclaw.com" + href
        if link in seen or link in known_links:
            continue
        # Title is the prose after "min read"; fall back to the card's heading.
        title = ""
        if "min read" in text:
            title = text.split("min read", 1)[1].strip()
        if len(title) < 12:
            h = a.find(["h2", "h3"])
            title = h.get_text(" ", strip=True) if h else title
        title = re.sub(r"\s+", " ", title).strip()
        if len(title) < 12:
            continue
        seen.add(link)
        entries.append(
            {
                "title": sanitize_xml(title[:200]),
                "link": link,
                "date": parse_date(m.group(1)),
                "description": sanitize_xml(title[:200]),
                "source": "CrewClaw",
            }
        )
    # CrewClaw lists a large SEO archive; keep only the newest so it doesn't
    # swamp the combined feed (undated cards sink to the bottom).
    entries.sort(key=lambda e: (e["date"] is not None, e["date"] or ""), reverse=True)
    return entries[:40]



GOODFIRE_RESEARCH_URL = "https://www.goodfire.com/research"
GOODFIRE_BASE_URL = "https://www.goodfire.com"
_GOODFIRE_DATE_RE = re.compile(
    r"\b(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|"
    r"Jul(?:y)?|Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|"
    r"Dec(?:ember)?)\.?\s+\d{1,2}(?:st|nd|rd|th)?,?\s+20\d{2}\b",
    re.IGNORECASE,
)


def scrape_goodfire_research(known_links):
    html = get_html(GOODFIRE_RESEARCH_URL)
    if not html:
        return []

    known = {(link or "").rstrip("/") for link in known_links}
    soup = BeautifulSoup(html, "html.parser")
    seen, entries = set(), []

    for anchor in soup.select("a[href]"):
        href = (anchor.get("href", "") or "").split("?", 1)[0].split("#", 1)[0]
        if href.startswith("//"):
            link = "https:" + href
        elif href.startswith("/"):
            link = GOODFIRE_BASE_URL + href
        else:
            link = href
        link = link.rstrip("/")
        if not link.startswith(f"{GOODFIRE_BASE_URL}/research/"):
            continue
        if link in known or link in seen:
            continue

        scope = anchor
        date = None
        for _ in range(7):
            if scope is None:
                break
            text = re.sub(r"\s+", " ", scope.get_text(" ", strip=True)).strip()
            match = _GOODFIRE_DATE_RE.search(text)
            if match:
                date = parse_date(match.group(0))
                break
            scope = scope.parent
        if date is None:
            continue

        heading = anchor.find(["h1", "h2", "h3", "h4"])
        if heading is None and scope is not None:
            heading = scope.find(["h1", "h2", "h3", "h4"])
        title = (
            heading.get_text(" ", strip=True)
            if heading is not None
            else anchor.get_text(" ", strip=True)
        )
        title = re.sub(r"\s+", " ", title).strip()
        if len(title) < 8 or title.lower() == "research":
            continue

        description = title
        if scope is not None:
            for paragraph in scope.find_all("p"):
                value = re.sub(
                    r"\s+", " ", paragraph.get_text(" ", strip=True)
                ).strip()
                if (
                    len(value) >= 20
                    and value != title
                    and not _GOODFIRE_DATE_RE.fullmatch(value)
                ):
                    description = value
                    break

        seen.add(link)
        entries.append(
            {
                "title": sanitize_xml(title[:200]),
                "link": link,
                "date": date,
                "description": sanitize_xml(description[:500]),
                "source": "Goodfire Research",
            }
        )

    entries.sort(key=lambda entry: entry["date"], reverse=True)
    return entries[:40]


PLLUM_BLOG_URL = "https://pllum.org.pl/blog"
DEEPSEEK_NEWS_URL = "https://www.deepseek.com/en/news/"
DEEPSEEK_BASE = "https://www.deepseek.com"
DEEPSEEK_API_UPDATES_URL = "https://api-docs.deepseek.com/updates/"
DEEPSEEK_API_BASE = "https://api-docs.deepseek.com"


def scrape_pllum_blog(known_links):
    html = get_html(PLLUM_BLOG_URL)
    if not html:
        return []

    soup = BeautifulSoup(html, "html.parser")
    seen, entries = set(), []
    for article in soup.select("article"):
        anchor = article.select_one("a[href^='/blog/posts/']")
        if not anchor:
            continue
        href = anchor.get("href", "").split("?", 1)[0].split("#", 1)[0]
        link = href if href.startswith("http") else "https://pllum.org.pl" + href
        if link in seen or link in known_links:
            continue

        heading = article.find(["h2", "h3"])
        title = (
            heading.get_text(" ", strip=True)
            if heading
            else anchor.get("aria-label", "")
        )
        time_tag = article.find("time", attrs={"datetime": True})
        date = parse_date(time_tag.get("datetime")) if time_tag else None
        if not title or date is None:
            continue

        description_node = article.find(
            "div", class_=lambda value: value and "line-clamp-3" in value
        )
        description = (
            description_node.get_text(" ", strip=True) if description_node else title
        )
        seen.add(link)
        entries.append(
            {
                "title": sanitize_xml(title[:200]),
                "link": link,
                "date": date,
                "description": sanitize_xml(description[:500]),
                "source": "PLLuM",
            }
        )

    entries.sort(key=lambda entry: entry["date"], reverse=True)
    return entries[:40]


# --------------------------------------------------------------------------- #
# DeepSeek: news listing + API docs change log
# --------------------------------------------------------------------------- #

_DEEPSEEK_NEWS_PATH = re.compile(r"^/en/news/[a-z0-9-]+/?$", re.I)
_DEEPSEEK_NEWS_CARD_DATE = re.compile(
    r"\b(\d{1,2}\s+(?:January|February|March|April|May|June|July|August|"
    r"September|October|November|December)\s+\d{4}|"
    r"(?:January|February|March|April|May|June|July|August|September|October|"
    r"November|December)\s+\d{1,2},\s+\d{4})\b"
)
_DS_UPDATE_DATE_H2 = re.compile(r"^Date:\s*(\d{4}-\d{2}-\d{2})\s*$", re.I)
_DS_NEWS_LINK = re.compile(r"/news/news(\d{6})/?")


def scrape_deepseek_news(known_links):
    """deepseek.com/en/news cards: 'News <Month D, YYYY> <title>'."""
    html = get_html(DEEPSEEK_NEWS_URL)
    if not html:
        return []
    soup = BeautifulSoup(html, "html.parser")
    entries, seen = [], set()
    for a in soup.find_all("a", href=True):
        href = a["href"].split("#", 1)[0].split("?", 1)[0]
        if not _DEEPSEEK_NEWS_PATH.match(href) or href.rstrip("/") == "/en/news":
            continue
        link = urljoin(DEEPSEEK_BASE, href)
        if link in known_links or link in seen:
            continue
        card = a.find_parent(["article", "li", "div"]) or a
        card_text = re.sub(r"\s+", " ", card.get_text(" ", strip=True))
        dm = _DEEPSEEK_NEWS_CARD_DATE.search(card_text)
        title = card_text
        if dm:
            # Card layout: "News <Month D, YYYY> <title>"
            title = card_text[dm.end():]
        title = re.sub(r"^News\s+", "", title).strip(" :")
        if len(title) < 6:
            title = href.rstrip("/").split("/")[-1].replace("-", " ").strip().title()
        seen.add(link)
        entries.append({
            "title": sanitize_xml(title[:200]),
            "link": link,
            "date": parse_date(dm.group(1)) if dm else stable_fallback_date(link),
            "description": sanitize_xml(title[:500]),
            "source": "DeepSeek News",
        })
    return entries[:30]


def scrape_deepseek_api_updates(known_links):
    """api-docs.deepseek.com/updates: h2 'Date: YYYY-MM-DD' sections with h3
    items; a section links its /news/news<YYMMDD>/ article when present."""
    html = get_html(DEEPSEEK_API_UPDATES_URL)
    if not html:
        return []
    soup = BeautifulSoup(html, "html.parser")
    main = soup.find("main") or soup
    # Map YYMMDD -> /news/news<YYMMDD>/ article links found anywhere on the page.
    news_link_by_date = {}
    for a in main.find_all("a", href=True):
        m = _DS_NEWS_LINK.search(a.get("href", ""))
        if m:
            ymd = m.group(1)
            key = f"20{ymd[:2]}-{ymd[2:4]}-{ymd[4:6]}"
            news_link_by_date.setdefault(
                key, f"{DEEPSEEK_API_BASE}/news/news{ymd}/"
            )
    entries, seen = [], set()
    current_date = None
    for el in main.find_all(["h2", "h3"]):
        if el.name == "h2":
            h2_text = el.get_text(" ", strip=True).replace("​", "").strip()
            m = _DS_UPDATE_DATE_H2.match(h2_text)
            current_date = parse_date(m.group(1)) if m else None
            continue
        if current_date is None:
            continue
        title = re.sub(r"\s+", " ", el.get_text(" ", strip=True)).replace("​", "").strip()
        if len(title) < 4:
            continue
        link = news_link_by_date.get(
            current_date.date().isoformat(),
            f"{DEEPSEEK_API_UPDATES_URL}#{current_date.date().isoformat()}",
        )
        if link in known_links or link in seen:
            continue
        seen.add(link)
        entries.append({
            "title": sanitize_xml(f"DeepSeek API: {title}"[:200]),
            "link": link,
            "date": current_date,
            "description": sanitize_xml(title[:500]),
            "source": "DeepSeek API Updates",
        })
    return entries[:40]


def scrape_thinking_machines(known_links):
    """Post list of the Thinking Machines blog, which dropped its RSS feed."""
    label = "Thinking Machines"
    html = get_html(THINKING_MACHINES_URL)
    if html is None:
        return []
    entries = []
    matched = False
    for anchor in BeautifulSoup(html, "html.parser").select("a[href]"):
        link = urljoin(THINKING_MACHINES_URL, anchor["href"])
        heading, stamp = anchor.find("h2"), anchor.find("time", datetime=True)
        if not link.startswith(THINKING_MACHINES_URL) or heading is None or stamp is None:
            continue
        matched = True
        date = parse_date(stamp["datetime"])
        title = sanitize_xml(heading.get_text(" ", strip=True))
        if link in known_links or date is None or not title:
            continue
        entries.append(
            {"title": title, "link": link, "date": date, "description": title, "source": label}
        )
    if not matched:
        logger.warning("  [%s] no posts matched; layout may have changed", label)
    return entries


def main(full=False):
    return run(
        feed_name=FEED_NAME,
        title="AI-bridge",
        subtitle="Combined AI feed: Thinking Machines, Ollama, Mistral (blog + release notes), "
        "Interconnected, AI Clock, Stability AI, Bielik, SpeakLeash, Promptowy, "
        "Karpathy (bearblog + old blog), Transformer, Innowacje.ai, Goodfire Research, MiniMax News/Blog, PLLuM, "
        "Perplexity (blog/changelog/research/API changelog), "
        "The Batch / DeepLearning.AI, and Groq (blog/newsroom/changelog).",
        blog_url="https://thinkingmachines.ai/blog/",
        icon=favicon_proxy("thinkingmachines.ai"),
        author="various",
        sources=SOURCES,
        extra_scrapers=[
            scrape_thinking_machines,
            scrape_mistral_release_notes,
            scrape_answer_ai,
            scrape_minimax_news,
            scrape_minimax_blog,
            scrape_framer_listings,
            scrape_thebatch,
            scrape_dlai_blog,
            scrape_groq,
            scrape_crewclaw,
            scrape_goodfire_research,
            scrape_pllum_blog,
            scrape_widocznosc_news,
            scrape_deepseek_news,
            scrape_deepseek_api_updates,
        ],
        max_entries=400,
        moved_sources=("Bielik",),
        # Volume here is wildly uneven: CrewClaw is an SEO archive that landed
        # 108 posts in a single month and had taken 214 of the feed's slots,
        # while Interconnected publishes a handful. Quotas keep the content
        # farms from burying the labs.
        per_source_cap=PER_SOURCE_QUOTA,
        # Glama (blog, MCP Servers, release notes) all moved to the skillsllm
        # feed; evict any leftover Glama-sourced cache entries so they don't
        # linger here until they age past the cap.
        cache_filter=lambda e: (
            not str(e.get("source", "")).startswith("Glama")
            and e.get("source") != "Groq Changelog commits"
        ),
        cache_transform=repair_answer_ai_entry,
        full=full,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Generate the AI-bridge Atom feed")
    parser.add_argument(
        "--full", action="store_true", help="Ignore cache and rebuild from scratch"
    )
    sys.exit(0 if main(full=parser.parse_args().full) else 1)
