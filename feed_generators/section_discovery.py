"""Rank same-site section links (blog, news, changelog...) for the manual source scout."""

from __future__ import annotations

import re
from urllib.parse import urlsplit

from bs4 import BeautifulSoup
from llms_discovery import LlmsCandidate, candidate_score, safe_web_url

DEFAULT_SECTION_LIMIT = 6
MIN_SECTION_SCORE = 70  # blog/news-level signal; docs/api-only links stay out
MAX_ANCHORS = 2000
_NOISE = re.compile(
    r"newsletter|subscribe|sign[-_ ]?(?:up|in)|log[-_ ]?in|account|privacy|terms|cookie|careers|jobs",
    re.IGNORECASE,
)


def _site_root(host: str) -> str:
    return host.lower().removeprefix("www.")


def _same_site(host: str, root: str) -> bool:
    host = _site_root(host)
    return host == root or host.endswith("." + root)


def _is_ancestor(parent: str, child: str) -> bool:
    a, b = urlsplit(parent), urlsplit(child)
    if a.netloc.lower() != b.netloc.lower():
        return False
    base = a.path.rstrip("/") + "/"
    return b.path != a.path and b.path.startswith(base)


def section_candidates(html: str, page_url: str, limit: int = DEFAULT_SECTION_LIMIT) -> list[LlmsCandidate]:
    """Same-site and subdomain links that look like feed-worthy sections, best first.

    Children of a linked section (``/blog/post-1`` under ``/blog``) are dropped so
    the scout probes section roots, not individual articles.
    """
    page = urlsplit(page_url)
    root = _site_root(page.netloc)
    scored: dict[str, LlmsCandidate] = {}
    soup = BeautifulSoup(html, "html.parser")
    for anchor in soup.find_all("a", href=True, limit=MAX_ANCHORS):
        target = safe_web_url(anchor["href"], page_url)
        if not target:
            continue
        parsed = urlsplit(target)
        if not _same_site(parsed.netloc, root):
            continue
        if parsed.netloc.lower() == page.netloc.lower() and parsed.path.rstrip("/") in ("", page.path.rstrip("/")):
            continue
        title = " ".join(anchor.get_text(" ", strip=True).split())[:300] or parsed.path
        if _NOISE.search(parsed.path) or _NOISE.search(title):
            continue
        score = candidate_score(title, target, None, None)
        if score < MIN_SECTION_SCORE:
            continue
        current = scored.get(target)
        if current is None or score > current.score:
            scored[target] = LlmsCandidate(title, target, "page", None, score)

    roots = [
        candidate for candidate in scored.values()
        if not any(_is_ancestor(other, candidate.url) for other in scored)
    ]
    roots.sort(key=lambda item: (-item.score, urlsplit(item.url).path.count("/"), item.url))
    return roots[:limit]
