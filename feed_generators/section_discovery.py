"""Rank same-site section links (blog, news, changelog...) for the manual source scout."""

from __future__ import annotations

import re
from urllib.parse import unquote, urlsplit

from bs4 import BeautifulSoup
from llms_discovery import LlmsCandidate, candidate_score, safe_web_url

DEFAULT_SECTION_LIMIT = 6
MIN_SECTION_SCORE = 70  # blog/news-level signal; docs/api-only links stay out
MAX_ANCHORS = 2000
# Two-letter ccTLDs whose second level is a public suffix (example.co.uk, example.com.pl).
_SECOND_LEVEL = {"co", "com", "org", "net", "gov", "edu", "ac", "or", "ne", "go"}
# Multi-tenant hosts: each subdomain is its own site (alice.github.io != bob.github.io).
_SHARED_HOSTS = {
    "github.io", "gitlab.io", "pages.dev", "workers.dev", "netlify.app", "vercel.app",
    "web.app", "firebaseapp.com", "herokuapp.com", "blogspot.com", "wordpress.com",
    "substack.com", "medium.com", "tumblr.com", "wixsite.com",
}
# Query keys that only page or track; other keys (?section=news) identify a section.
_IGNORED_QUERY = re.compile(
    r"^(?:page|p|paged|start|offset|sort|ref|fbclid|gclid|utm_\w+)$", re.IGNORECASE
)
_NOISE = re.compile(
    r"newsletter|subscribe|\bsign[-_ ]?(?:up|in)\b|\blog[-_ ]?in\b"
    r"|account|privacy|terms|cookie|careers|jobs",
    re.IGNORECASE,
)
_DATE_PATH = re.compile(r"/(?:19|20)\d{2}/")
_LONG_NUMBER = re.compile(r"\d{4,}")
_FEED_PATH = re.compile(r"(?:^|[._/-])(?:rss|atom|feed)(?:[._/-]|$)|\.(?:rss|atom|xml)$")
# Narrower: last segment names a feed (feed.xml, rss, blog-atom.xml, index.rss), not sitemap.xml.
_FEED_ENDPOINT = re.compile(
    r"(?:^|/)(?:[\w.-]*[._-])?(?:rss|atom|feed)(?:\.(?:xml|rss|atom|json))?/?$|\.(?:rss|atom)$"
)


def site_root(hostname: str) -> str:
    """Approximate registrable domain: ``docs.example.com`` -> ``example.com``.

    Heuristic, no public-suffix list: handles ``example.co.uk``-style ccTLD
    second levels and keeps tenants of multi-tenant hosts (``*.github.io``)
    apart. IP literals and two-label hosts are returned as-is.
    """
    labels = hostname.lower().rstrip(".").removeprefix("www.").split(".")
    if len(labels) <= 2 or labels[-1].isdigit():
        return ".".join(labels)
    shared = ".".join(labels[-2:]) in _SHARED_HOSTS
    keep = 3 if shared or (len(labels[-1]) == 2 and labels[-2] in _SECOND_LEVEL) else 2
    return ".".join(labels[-keep:])


def _subdomain(hostname: str, root: str) -> str:
    """Labels left of ``root`` (``blog`` for blog.example.com), ``www`` ignored."""
    prefix = hostname.removesuffix(root).rstrip(".")
    return "" if prefix == "www" else prefix.removeprefix("www.")


def _looks_like_article(path: str) -> bool:
    """Dated path, long slug or numeric id; feed URLs never count."""
    if _FEED_PATH.search(path.lower()):
        return False  # direct feed links are always worth probing
    last = path.rstrip("/").rsplit("/", 1)[-1]
    return bool(
        _DATE_PATH.search(path) or last.count("-") >= 3 or _LONG_NUMBER.search(last)
    )


def _base_url(soup: BeautifulSoup, page_url: str) -> str:
    """Effective link base: ``<base href>`` when valid, else the page URL."""
    base = soup.find("base", href=True)
    href = base.get("href") if base else None
    if not isinstance(href, str):
        return page_url
    return safe_web_url(href, page_url) or page_url


def _section_key(host: str, path: str, query: str) -> tuple[str, str, str]:
    """Same section regardless of ``www.``, pagination or tracking params."""
    parts = (part for part in query.split("&") if part)
    kept = "&".join(sorted(part for part in parts if not _IGNORED_QUERY.match(part.split("=")[0])))
    return host.removeprefix("www."), path, kept


def _depth(url: str) -> int:
    """Path depth, for ranking section roots before nested sections."""
    return urlsplit(url).path.rstrip("/").count("/")


def section_candidates(
    html: str, page_url: str, limit: int = DEFAULT_SECTION_LIMIT
) -> list[LlmsCandidate]:
    """Feed-worthy section links on the same registrable domain, best first.

    ``page_url`` must be the final URL after redirects. Article-like links
    (dated paths, long slugs, numeric ids) are dropped so the probe budget goes
    to sections; nested sections (``/news/releases``) and direct feed links stay.
    """
    page = urlsplit(page_url)
    page_host = (page.hostname or "").lower()
    root = site_root(page_host)
    soup = BeautifulSoup(html, "html.parser")
    base = _base_url(soup, page_url)
    best: dict[tuple[str, str, str], LlmsCandidate] = {}
    for anchor in soup.find_all("a", href=True, limit=MAX_ANCHORS):
        href = anchor.get("href")
        target = safe_web_url(href, base) if isinstance(href, str) else None
        if not target:
            continue
        parsed = urlsplit(target)
        host = (parsed.hostname or "").lower()
        if site_root(host) != root:
            continue
        path = parsed.path.rstrip("/")
        if host == page_host and path in ("", page.path.rstrip("/")) and not parsed.query:
            continue
        title = " ".join(anchor.get_text(" ", strip=True).split())[:300] or parsed.path
        decoded = unquote(parsed.path)
        # Direct feed endpoints stay even under /subscribe/ or "Subscribe" text.
        is_feed = _FEED_ENDPOINT.search(decoded.lower())
        if not is_feed and (_NOISE.search(decoded) or _NOISE.search(title)):
            continue
        subdomain = _subdomain(host, root) if host != page_host else ""
        score = candidate_score(title, target, subdomain or None, None)
        if score < MIN_SECTION_SCORE:
            continue
        if _looks_like_article(decoded):
            continue
        key = _section_key(host, path, parsed.query)
        current = best.get(key)
        # Same section via ?page=2 / tracking params: higher score, then the bare URL.
        rank = (score, not parsed.query)
        if current is None or rank > (current.score, not urlsplit(current.url).query):
            best[key] = LlmsCandidate(title, target, "page", None, score)

    ranked = sorted(best.values(), key=lambda item: (-item.score, _depth(item.url), item.url))
    return ranked[:limit]
