#!/usr/bin/env python3
"""Discover RSS/Atom/JSON feed candidates for a site.

Manual scouting tool, not part of the hourly generator pipeline. Use this
when adding a new source to feeds.yaml, to find native feed URLs before
reaching for a scraper.

Usage:
    uv run feed_generators/discover.py <url> [--sections N]

Tries the local feedsearch-crawler library first, then portable Feed Seeker,
then the hosted feedsearch.dev API. It then probes nearby sources: ranked
feed-, changelog-, blog- and news-oriented links from the site's llms.txt and
from the page itself (same site or subdomains, section roots only). Candidates
without a native feed are listed as scraper candidates. Nearby-source failures
never block ordinary discovery.
"""

import argparse
import sys
import time

import requests
from article_image import fetch_public_page, fetch_public_text
from llms_discovery import discover_llms_candidates
from section_discovery import DEFAULT_SECTION_LIMIT, section_candidates

MAX_LLMS_PROBES = 6
SECTION_PAGE_SECONDS = 10
SECTION_PAGE_BYTES = 1024 * 1024  # nav links sit near the top; a cut prefix is enough
NEARBY_PROBE_SECONDS = 180  # soft shared budget: no new probe starts after it
SEEKER_SECONDS = 12
SEEKER_REQUEST_SECONDS = 4
SEEKER_MAX_BYTES = 512 * 1024
SEEKER_MAX_LINKS = 40
SEEKER_MAX_RESULTS = 15


def discover_local(url: str):
    """Crawl locally with feedsearch-crawler; None when unavailable or failed."""
    try:
        from feedsearch_crawler import search_with_info
    except ImportError:
        # Optional dependency (`uv sync --group discover`) — it pulls in uvloop,
        # which does not build on Windows. Absent it, main() falls through to
        # the hosted API, which is what the module docstring already promises.
        print("feedsearch-crawler not installed; skipping local crawl", file=sys.stderr)
        return None

    result = search_with_info(url, include_stats=False)
    if result.root_error:
        print(f"local crawl error: {result.root_error.message}", file=sys.stderr)
        return None
    return list(result.feeds)


def discover_hosted(url: str):
    """Ask the hosted feedsearch.dev API."""
    resp = requests.get(
        "https://feedsearch.dev/api/v1/search",
        params={"url": url, "info": "true"},
        timeout=15,
    )
    resp.raise_for_status()
    return resp.json()


def _seeker_fetch(url, deadline):
    """Reuse the public-only, elapsed-time-bounded curl transport."""
    now = time.monotonic()
    if deadline <= now:
        raise TimeoutError("Feed Seeker deadline reached")
    return fetch_public_text(
        url, min(deadline, now + SEEKER_REQUEST_SECONDS), max_bytes=SEEKER_MAX_BYTES
    )


def discover_seeker(url: str):
    """Portable fallback. No process-wide signals; retain partial results."""
    try:
        from feed_seeker import FeedSeeker
    except ImportError as exc:
        print(f"Feed Seeker unavailable: {exc}", file=sys.stderr)
        return []

    found = {}
    deadline = time.monotonic() + SEEKER_SECONDS
    def fetch(candidate):
        return _seeker_fetch(candidate, deadline)

    try:
        for candidate in FeedSeeker(url, fetcher=fetch).generate_feed_urls(max_links=SEEKER_MAX_LINKS):
            found.setdefault(candidate, {"url": candidate})
            if len(found) >= SEEKER_MAX_RESULTS or time.monotonic() >= deadline:
                break
    except (TimeoutError, requests.RequestException) as exc:
        print(f"Feed Seeker crawl ended: {exc}", file=sys.stderr)
    return list(found.values())


def discover_target(url: str):
    """Return (feeds, source): local crawl, then Feed Seeker, then hosted API."""
    for source, finder in (("local", discover_local), ("seeker", discover_seeker)):
        try:
            if feeds := finder(url):
                return list(feeds), source
        except (ImportError, TimeoutError, requests.RequestException, ValueError) as exc:
            print(f"{source} discovery failed: {exc}", file=sys.stderr)
    return list(discover_hosted(url) or []), "hosted"


def feed_value(feed, name: str, default=""):
    """Read a field from a dict or object feed record."""
    if isinstance(feed, dict):
        return feed.get(name, default)
    return getattr(feed, name, default)


def merge_feeds(found: dict[str, tuple[object, str]], feeds, source: str) -> None:
    """Add feeds not yet in found, keyed by URL."""
    for feed in feeds:
        url = str(feed_value(feed, "url")).strip()
        if url and url not in found:
            found[url] = (feed, source)


def llms_candidates(url: str):
    """llms.txt candidates; empty on fetch or parse errors."""
    try:
        return discover_llms_candidates(url, limit=MAX_LLMS_PROBES)
    except (requests.RequestException, UnicodeError, ValueError) as exc:
        print(f"llms.txt discovery skipped: {exc}", file=sys.stderr)
        return []


def page_section_candidates(url: str, limit: int, skip: set[str]):
    """Ranked section links from the page itself, resolved against its final URL."""
    if limit <= 0:
        return []
    try:
        page = fetch_public_page(
            url,
            time.monotonic() + SECTION_PAGE_SECONDS,
            max_bytes=SECTION_PAGE_BYTES,
            allow_partial=True,
        )
    except (TimeoutError, requests.RequestException, ValueError) as exc:
        print(f"section discovery skipped: {exc}", file=sys.stderr)
        return []
    if not page:
        print("section discovery skipped: page not fetched", file=sys.stderr)
        return []
    final_url, html = page
    ranked = section_candidates(html, final_url, limit + len(skip))
    return [item for item in ranked if item.url not in skip][:limit]


def probe_candidates(found, candidates, label: str, kind: str, deadline: float) -> list:
    """Probe nearby candidates; return those without a native feed.

    ``deadline`` is soft: checked before each probe, a running probe keeps its own timeouts.
    """
    without_feed = []
    for candidate in candidates:
        if time.monotonic() >= deadline:
            print(f"probe budget spent, skipped: {candidate.url}", file=sys.stderr)
            continue
        print(
            f"{kind} candidate: score={candidate.score} {candidate.title} -> {candidate.url}",
            file=sys.stderr,
        )
        try:
            candidate_feeds, candidate_source = discover_target(candidate.url)
        except (requests.RequestException, ValueError) as exc:
            print(f"candidate probe failed: {candidate.url}: {exc}", file=sys.stderr)
            continue
        if candidate_feeds:
            merge_feeds(found, candidate_feeds, f"{label}-{candidate_source}")
        else:
            without_feed.append(candidate)
    return without_feed


def main(argv=None):
    """CLI: native feeds on stdout; nearby candidates and scraper candidates on stderr."""
    parser = argparse.ArgumentParser(
        description="Find native feeds and nearby feed-worthy sections for a site."
    )
    parser.add_argument("url")
    parser.add_argument(
        "--sections", type=int, default=DEFAULT_SECTION_LIMIT,
        help=f"page section links to probe (default {DEFAULT_SECTION_LIMIT}; 0 disables)",
    )
    args = parser.parse_args(argv)
    url = args.url

    feeds, source = discover_target(url)
    found: dict[str, tuple[object, str]] = {}
    merge_feeds(found, feeds, source)

    llms = llms_candidates(url)
    sections = page_section_candidates(
        url, args.sections, {url, *found, *(candidate.url for candidate in llms)}
    )
    deadline = time.monotonic() + NEARBY_PROBE_SECONDS
    without_feed = (
        probe_candidates(found, llms, "llms", "llms.txt", deadline)
        + probe_candidates(found, sections, "section", "section", deadline)
    )

    for candidate in without_feed:
        print(
            f"scraper candidate (no native feed): {candidate.title} -> {candidate.url}",
            file=sys.stderr,
        )

    if not found:
        print("no native feeds found" if without_feed else "no feeds found", file=sys.stderr)
        sys.exit(1)

    sources = ", ".join(dict.fromkeys(item[1] for item in found.values()))
    print(f"# sources: {sources}", file=sys.stderr)
    for feed, _ in found.values():
        print(
            f"{feed_value(feed, 'url')}\t{feed_value(feed, 'version')}\t"
            f"score={feed_value(feed, 'score')}\t{feed_value(feed, 'title')}"
        )


if __name__ == "__main__":
    main()
