"""Shared pipeline for combined multi-source Atom feeds.

Several generators in this repo do the same thing: pull a handful of native
RSS/Atom feeds (and sometimes a custom scraper), merge them into one Atom feed
with per-source category labels, dedupe across sources, and accumulate history
in a JSON cache. This module is that pipeline; per-feed scripts just declare
their sources and call :func:`run`.
"""

from __future__ import annotations

import html
import re
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta, timezone
from functools import partial
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

import requests
from bs4 import BeautifulSoup
from dateutil import parser as date_parser
from enrich import enrich_entries
from entry_identity import ENTRY_ID_FIELD, entry_id_for
from entry_refresh import SYNTHETIC_TITLE_FIELD, merge_refreshed_entries
from feedgen.feed import FeedGenerator
from google_news import entry_url
from request_pacer import RateLimitExhausted, RequestPacer
from utils import (
    add_entry_media,
    allocate_fair_share,
    dedupe_entries,
    deserialize_entries,
    feed_item_image,
    load_cache,
    merge_entries,
    normalize_link,
    normalize_title,
    sanitize_xml,
    save_atom_feed,
    save_cache,
    set_entry_source,
    setup_feed_extensions,
    setup_feed_links,
    setup_logging,
    sort_posts_for_feed,
)

logger = setup_logging()

DESC_LIMIT = 500
DEFAULT_MAX_ENTRIES = 200


FEEDSEEK_HEADERS = {"User-Agent": "Feedseek/1.0 (+https://github.com/trvny/feedseek)"}
PLAIN_HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/124.0"}
# Two isolated generators may share an IP; leave room for other edge traffic.
_PROXY_PACER = RequestPacer(interval=1.5, retry_floor=10.0)
_TORRENTCLAW_PACER = RequestPacer(interval=1.0, retry_floor=4.0)


def _fetch_plain(url):
    """Plain requests GET with a browser User-Agent."""
    try:
        headers = FEEDSEEK_HEADERS if urlsplit(url).hostname == "torrentclaw.com" else PLAIN_HEADERS
        return requests.get(url, headers=headers, timeout=30)
    except Exception as exc:
        logger.warning("Fetch failed for %s: %s", url, exc)
        return None


def _fetch_impersonated(url):
    """curl_cffi Chrome-impersonated GET, or None if unavailable/failed."""
    try:
        from curl_cffi import requests as creq
    except ImportError:
        logger.warning("curl_cffi unavailable; using plain requests for %s", url)
        return None
    try:
        return creq.get(url, impersonate="chrome", timeout=30)
    except Exception as exc:
        logger.warning("Impersonated fetch failed for %s: %s", url, exc)
        return None


def get_html(url, *, retry_delay=4):
    """Fetch a URL, trying both HTTP clients before giving up.

    Some origins only answer one of the two: Cloudflare-style TLS
    fingerprinting rejects plain requests, while a few WAFs (notably
    news.samsung.com/global) reject the curl_cffi Chrome fingerprint and serve
    an ordinary browser-UA request fine. So a non-200 from the impersonated
    request is retried plainly.

    Those same WAFs also rate-limit bursts per IP, which shows up as a 403 on a
    URL that answered a moment earlier, so one full round is retried after a
    short pause before the fetch is called a failure.
    """
    try:
        host = urlsplit(url).hostname
        pacer = {
            "feeds.bartek.lol": _PROXY_PACER,
            "torrentclaw.com": _TORRENTCLAW_PACER,
        }.get(host)
    except ValueError:
        logger.warning("Malformed feed URL: %s", url)
        return None
    last_status = None
    # TorrentClaw requires a descriptive client identity; anonymous RSS is public.
    clients = (_fetch_plain,) if host == "torrentclaw.com" else (_fetch_impersonated, _fetch_plain)
    for attempt in (0, 1):
        if attempt:
            time.sleep(retry_delay)
        for client in clients:
            try:
                resp = pacer.request(partial(client, url)) if pacer else client(url)
            except RateLimitExhausted:
                return None
            if resp is None:
                continue
            if resp.status_code == 200:
                return resp.text
            last_status = resp.status_code
            if pacer and last_status == 429:
                logger.warning("HTTP cooldown exhausted for %s", url)
                return None
            if client is _fetch_impersonated:
                logger.info("Retrying %s with plain requests (HTTP %s)", url, last_status)

    logger.warning("Fetch for %s failed (last HTTP %s)", url, last_status)
    return None


_POLISH_MONTHS = {
    "stycznia": "January",
    "lutego": "February",
    "marca": "March",
    "kwietnia": "April",
    "maja": "May",
    "czerwca": "June",
    "lipca": "July",
    "sierpnia": "August",
    "września": "September",
    "października": "October",
    "listopada": "November",
    "grudnia": "December",
}


# Drupal pl locale, e.g. PAP Mediaroom: "czw., 10/29/2026 - 15:24" (no offset).
_POLISH_WEEKDAY = re.compile(r"^\s*(?:pon|wt|śr|sr|czw|pt|sob|niedz|nd)\.?,\s*", re.IGNORECASE)
_WARSAW = ZoneInfo("Europe/Warsaw")


def _normalize_localized_date(date_str):
    if not isinstance(date_str, str):
        return date_str
    date_str = _POLISH_WEEKDAY.sub("", date_str)
    date_str = re.sub(r"(\d)\s+-\s+(\d)", r"\1 \2", date_str)
    for localized, english in _POLISH_MONTHS.items():
        date_str = re.sub(rf"\b{localized}\b", english, date_str, flags=re.IGNORECASE)
    return date_str


def parse_date(date_str):
    """Parse a date string into a UTC datetime, including Polish month names."""
    try:
        dt = date_parser.parse(_normalize_localized_date(date_str))
        if dt.tzinfo is None:
            # Polish-localized stamps are site-local wall time.
            polish = isinstance(date_str, str) and _POLISH_WEEKDAY.match(date_str)
            dt = dt.replace(tzinfo=_WARSAW if polish else UTC)
        return dt.astimezone(UTC)
    except (ValueError, TypeError, OverflowError) as exc:
        logger.warning("Could not parse date %r: %s", date_str, exc)
        return None


def _item_link(item):
    """Link from an RSS item (text) or Atom entry (link href)."""
    for link_el in item.find_all("link"):
        href = (link_el.get("href") or "").strip()
        if href and link_el.get("rel") in (None, "alternate"):
            return href
        text = link_el.get_text(strip=True)
        if text:
            return text
    return ""


def _item_date(item, cached_date=None):
    # A real publication timestamp may legitimately be corrected upstream.
    for tag in ("pubDate", "published", "dc:date"):
        el = item.find(tag)
        if el and el.get_text(strip=True):
            return parse_date(el.get_text(strip=True))

    # Atom's <updated> often changes when metadata is edited. Once an item is
    # cached, don't let that revision timestamp reorder it as if it were new.
    if cached_date is not None:
        return cached_date
    el = item.find("updated")
    if el and el.get_text(strip=True):
        return parse_date(el.get_text(strip=True))
    return None


def _item_image(item):
    return feed_item_image(item)


def _title_from_slug(link):
    """Readable last-resort title derived from a URL slug."""
    slug = (link or "").rstrip("/").split("/")[-1].split("?")[0]
    return slug.replace("-", " ").replace("_", " ").strip().capitalize()


def _item_description(item, keep_html=False):
    for tag in ("description", "summary", "content", "content:encoded"):
        el = item.find(tag)
        if el is None:
            continue
        raw = el.get_text()
        if not raw.strip():
            continue
        if keep_html:
            return sanitize_xml(raw.strip())[:4000]
        text = BeautifulSoup(raw, "html.parser").get_text(" ", strip=True)
        if text:
            return sanitize_xml(text)[:DESC_LIMIT]
    return ""


_DOUBLE_ESCAPE_RE = re.compile(r"&(?:#0?39|quot|amp);")
_ROOT_TAG_RE = re.compile(r"<(?:rss|feed|rdf:RDF)\b[^>]*>")


def _decode_title(title):
    """Undo double escaping, which some publishers ship ("Mercury&amp;#039;s")."""
    return _DOUBLE_ESCAPE_RE.sub(lambda match: html.unescape(match.group()), title)


def _feed_items(xml):
    """RSS items or Atom entries of a feed document."""
    soup = BeautifulSoup(xml, "xml")
    items = soup.find_all("item") or soup.find_all("entry")
    if items or not re.search(r"<(?:item|entry)\b", xml):
        return items
    # One missing space between root attributes (science.nasa.gov) makes the
    # parser drop the whole document.
    fixed = _ROOT_TAG_RE.sub(
        lambda match: re.sub(r'(="[^"]*")(?=[A-Za-z])', r"\1 ", match.group(0)), xml, count=1
    )
    if fixed == xml:
        return items
    soup = BeautifulSoup(fixed, "xml")
    return soup.find_all("item") or soup.find_all("entry")


def scrape_feed(
    label,
    feed_url,
    known_links,
    cap=None,
    keep_html=False,
    cached_dates=None,
):
    """Parse one native RSS or Atom feed into entry dictionaries."""
    entries = []
    xml = get_html(feed_url)
    if xml is None:
        return entries
    try:
        items = _feed_items(xml)
    except Exception as exc:
        logger.warning("Could not parse %s: %s", feed_url, exc)
        return entries

    if not items:
        logger.warning("  [%s] feed has no items; format may have changed", label)
        return entries
    if cap:
        items = items[:cap]

    cached_dates = cached_dates or {}
    for item in items:
        try:
            link = _item_link(item)
            if not link or link in known_links:
                continue
            # Some feeds (Europol, GitHub Trending) carry no per-item date. New
            # items are stamped on first sight; rediscovered cached items keep
            # that first-seen value instead of moving to "now" every refresh.
            cached_date = cached_dates.get(normalize_link(link))
            date = (
                _item_date(item, cached_date)
                or cached_date
                or datetime.now(timezone.utc)
            )
            title_el = item.find("title")
            title = title_el.get_text(strip=True) if title_el else ""
            title = sanitize_xml(_decode_title(title))
            # Some feeds ship an empty <title/> (timeanddate's calendar RSS
            # does). feedgen refuses to write a titleless entry, and falling
            # back to the source label would give every such item the same
            # title, which dedupe_entries then collapses into one. Mark the
            # synthesized title so refresh never overwrites a richer cached one.
            synthetic_title = not bool(title)
            title = title or _title_from_slug(link) or label
            entries.append(
                {
                    "title": title,
                    "link": link,
                    "date": date,
                    "description": _item_description(item, keep_html=keep_html)
                    or title,
                    "source": label,
                    "image": _item_image(item),
                    SYNTHETIC_TITLE_FIELD: synthetic_title,
                }
            )
            logger.info("  [%s] %s", label, title)
        except Exception as exc:
            logger.warning("  [%s] skipping malformed item: %s", label, exc)
    return entries


def apply_per_source_cap(
    entries, per_source_cap, limit, *, group_field="source"
):
    """Trim to ``limit`` entries while guaranteeing each source a fair share.

    Kept as the public name because generators import it directly (skillsllm.py);
    the algorithm itself is :func:`utils.allocate_fair_share`, shared with the
    cache trimmer so the published feed and the dedup state stay consistent.
    """
    return allocate_fair_share(
        entries, limit, per_source_cap=per_source_cap, group_field=group_field
    )


def generate_atom_feed(
    articles,
    *,
    feed_name,
    feed_id,
    title,
    subtitle,
    blog_url,
    author,
    icon=None,
    source_tags=None,
):
    fg = FeedGenerator()
    fg.id(feed_id)
    fg.title(title)
    fg.subtitle(subtitle)
    setup_feed_links(fg, blog_url, feed_name, icon=icon)
    fg.language("en")
    fg.author({"name": author})
    setup_feed_extensions(fg)

    for article in articles:
        fe = fg.add_entry()
        fe.id(entry_id_for(feed_name, article))
        fe.title(article["title"])
        fe.link(href=entry_url(article))
        source = article.get("source")
        if source:
            fe.category(term=source, label=source)
            set_entry_source(fe, source)
            tag = (source_tags or {}).get(source)
            if tag:
                fe.category(term=tag, label=tag)
        fe.description(article.get("description") or article["title"])
        entry_author = article.get("author")
        if isinstance(entry_author, str) and entry_author.strip():
            fe.author({"name": entry_author.strip()})
        for category in article.get("categories") or []:
            if isinstance(category, str) and category.strip():
                fe.category(term=category.strip(), label=category.strip())
        add_entry_media(
            fe,
            article.get("image"),
            width=article.get("image_width"),
            height=article.get("image_height"),
        )
        if article.get("date"):
            # Discovery time can supply required Atom updated without inventing
            # an upstream publication date. Model Feed then has no published_at.
            if article.get("date_kind") != "first_seen":
                fe.published(article["date"])
            else:
                fe.category(term="first-seen", label="First seen")
            fe.updated(article["date"])

    logger.info("Generated Atom feed")
    return fg


def _load_run_cache(feed_name, *, full=False, cache_filter=None, cache_transform=None):
    """Load and optionally filter/transform cached feed entries."""
    if full:
        logger.info("Full reset requested; ignoring existing cache")
        return {}, []
    cache = load_cache(feed_name)
    cached = deserialize_entries(cache.get("entries", []), date_field="date")
    if cache_filter is not None:
        before = len(cached)
        cached = [entry for entry in cached if cache_filter(entry)]
        if len(cached) != before:
            logger.info("cache_filter dropped %d cached entries", before - len(cached))
    if cache_transform is not None:
        cached = [cache_transform(entry) for entry in cached]
    return cache, cached


def _sync_run_cache_state(cache_state, cache, *, full=False):
    """Round-trip non-entry top-level cache bookkeeping into mutable state."""
    if cache_state is None:
        return
    cache_state.clear()
    if full:
        return
    cache_state.update(
        {
            key: value
            for key, value in cache.items()
            if key not in {"entries", "last_updated"}
        }
    )


def _run_refresh_sources(sources, refresh_sources):
    """Normalize native source refresh selection."""
    sources = tuple(sources)
    if refresh_sources is None:
        return sources, {label for label, _, _ in sources}
    return sources, set(refresh_sources)


def _scrape_run_native_sources(
    sources, refresh_sources, cached, known_links, *, keep_html=False,
    source_workers=1,
):
    """Collect native feeds in source order; optionally fetch in parallel."""
    cached_dates = {
        normalize_link(entry["link"]): entry.get("date")
        for entry in cached
        if entry.get("link") and entry.get("date") is not None
    }

    cached_links_by_source = {}
    for entry in cached:
        label = entry.get("source")
        if label in refresh_sources:
            cached_links_by_source.setdefault(label, set()).add(entry["link"])

    def scrape_source(source):
        label, url, cap = source
        logger.info("Scraping %s ...", label)
        refreshing = label in refresh_sources
        source_known_links = known_links
        if refreshing:
            source_known_links = known_links - cached_links_by_source.get(label, set())
        scraped = scrape_feed(
            label,
            url,
            source_known_links,
            cap=cap,
            keep_html=keep_html,
            cached_dates=cached_dates,
        )
        return refreshing, scraped

    if source_workers > 1 and len(sources) > 1:
        with ThreadPoolExecutor(max_workers=min(source_workers, len(sources))) as pool:
            batches = list(pool.map(scrape_source, sources))
    else:
        batches = [scrape_source(source) for source in sources]

    refresh_articles = []
    add_only_articles = []
    for refreshing, scraped in batches:
        target = refresh_articles if refreshing else add_only_articles
        target.extend(scraped)
    return refresh_articles, add_only_articles


def _scrape_run_extra_sources(extra_scrapers, known_links, *, workers=1):
    """Collect add-only custom sources in order, isolating scraper failures."""
    def scrape_one(scraper):
        """Isolate failures from a single custom source."""
        try:
            return list(scraper(known_links))
        except Exception as exc:
            logger.warning(
                "Scraper %s failed: %s", getattr(scraper, "__name__", scraper), exc
            )
            return []

    scrapers = tuple(extra_scrapers)
    if workers > 1 and len(scrapers) > 1:
        with ThreadPoolExecutor(max_workers=min(workers, len(scrapers))) as pool:
            batches = list(pool.map(scrape_one, scrapers))
    else:
        batches = [scrape_one(scraper) for scraper in scrapers]
    return [entry for batch in batches for entry in batch]


def _relink_moved_entries(feed_name, fresh, cached, moved_sources):
    """Point cached entries at their new URL, keeping the published identity.

    For sources whose site changed address: a fresh entry with the title of a
    cached one is the same article, not a new one. Labels may have changed too,
    so ``moved_sources`` lists old and new ones.
    """
    def unique_titles(entries):
        """Moved entries by title; shared titles are ambiguous and left out."""
        groups = {}
        for entry in entries:
            if entry.get("source") in moved_sources:
                # First source wins, as in dedupe.
                groups.setdefault(normalize_title(_decode_title(entry["title"])), {}).setdefault(
                    normalize_link(entry["link"]), entry
                )
        return {title: group for title, group in groups.items() if len(group) == 1}

    by_title = unique_titles(cached)
    known = {normalize_link(entry["link"]) for entry in cached}
    for title, group in unique_titles(fresh).items():
        ((link, entry),) = group.items()
        if title not in by_title or link in known:
            continue
        (old,) = by_title[title].values()
        # Recurring titles ("Pitch Notes") belong to different articles.
        dates = old.get("date"), entry.get("date")
        if all(dates) and abs(dates[0] - dates[1]) > timedelta(days=2):
            continue
        old[ENTRY_ID_FIELD] = entry_id_for(feed_name, old)
        old.update(link=entry["link"], source=entry["source"])


def _merge_run_entries(
    refresh_articles, add_only_articles, cached, *, dedupe_title_field="title"
):
    """Merge native refreshes and add-only items into one normalized cache list."""
    merged = merge_refreshed_entries(
        refresh_articles, cached, id_field="link", date_field="date"
    )
    merged = merge_entries(
        add_only_articles, merged, id_field="link", date_field="date"
    )
    for entry in merged:
        entry.pop(SYNTHETIC_TITLE_FIELD, None)
    merged = dedupe_entries(merged, title_field=dedupe_title_field)
    return sort_posts_for_feed(merged, date_field="date")


def _select_run_candidates(entries, limit, source_reserve=None):
    """Keep the recency window plus newest reserved entries from named sources."""
    if limit is None or len(entries) <= limit:
        candidates = list(entries)
    else:
        candidates = list(entries[-limit:])
    if not source_reserve:
        return candidates

    included = {id(entry) for entry in candidates}
    for source, reserve in source_reserve.items():
        reserve = max(0, int(reserve))
        present = sum(1 for entry in candidates if entry.get("source") == source)
        needed = reserve - present
        if needed <= 0:
            continue
        for entry in reversed(entries):
            if needed <= 0:
                break
            if entry.get("source") != source or id(entry) in included:
                continue
            candidates.append(entry)
            included.add(id(entry))
            needed -= 1
    return sort_posts_for_feed(candidates, date_field="date")


def run(
    *,
    feed_name,
    title,
    subtitle,
    blog_url,
    author,
    sources=(),
    source_workers=1,
    refresh_sources=None,
    extra_scrapers=(),
    extra_workers=1,
    keep_html=False,
    max_entries=DEFAULT_MAX_ENTRIES,
    per_source_cap=None,
    allocation_field="source",
    candidate_limit=None,
    candidate_source_reserve=None,
    language="en",
    full=False,
    cache_filter=None,
    cache_transform=None,
    cache_state=None,
    dedupe_title_field="title",
    icon=None,
    source_tags=None,
    image_backfill=True,
    moved_sources=(),
):
    """Scrape, merge, dedupe, cache, and write XML plus Model Feed JSON.

    Native RSS/Atom sources refresh cached metadata by default because their
    listing feed is already fetched on every run. Pass ``refresh_sources=()``
    to retain add-only behavior, or a label collection to refresh only those
    native sources. Extra/custom scrapers remain cache-gated and add-only.
    Set extra_workers for independent, thread-safe custom scrapers. Pass
    a mutable ``cache_state`` dict to round-trip non-entry top-level bookkeeping,
    such as resumable pagination cursors. Set ``dedupe_title_field=None`` for
    sources whose stable URL is the only identity. ``allocation_field`` can
    separate fair-share buckets from provenance; ``candidate_limit`` constrains
    the ordinary publication window to the newest N merged entries without
    shrinking the cache. ``candidate_source_reserve`` may supplement that window
    with the newest N entries from explicitly named provenance sources.
    ``moved_sources`` names sources that changed address, so already published
    articles keep their identity under the new links.
    """
    cache, cached = _load_run_cache(
        feed_name,
        full=full,
        cache_filter=cache_filter,
        cache_transform=cache_transform,
    )
    _sync_run_cache_state(cache_state, cache, full=full)
    sources, refresh_sources = _run_refresh_sources(sources, refresh_sources)
    known_links = {entry["link"] for entry in cached}
    refresh_articles, add_only_articles = _scrape_run_native_sources(
        sources,
        refresh_sources,
        cached,
        known_links,
        keep_html=keep_html,
        source_workers=source_workers,
    )
    add_only_articles.extend(
        _scrape_run_extra_sources(extra_scrapers, known_links, workers=extra_workers)
    )

    if not refresh_articles and not add_only_articles and not cached:
        logger.warning("No articles collected; skipping write to avoid an empty feed")
        return False

    if moved_sources:
        _relink_moved_entries(
            feed_name, [*refresh_articles, *add_only_articles], cached, set(moved_sources)
        )
    merged = _merge_run_entries(
        refresh_articles,
        add_only_articles,
        cached,
        dedupe_title_field=dedupe_title_field,
    )

    # Unconditional: a feed without an explicit per_source_cap used to fall back
    # to a plain recency slice, which is precisely where the starvation was worst
    # (steam published 7 of the 20 sources in its cache; cheezburger 4 of 6, with
    # two sources at zero). Round-robin needs no tuning to be fair, so there is
    # no reason to make it opt-in — per_source_cap now only adds a ceiling.
    candidates = _select_run_candidates(
        merged,
        candidate_limit,
        source_reserve=candidate_source_reserve,
    )
    feed_items = apply_per_source_cap(
        candidates,
        per_source_cap,
        max_entries,
        group_field=allocation_field,
    )

    # Resolves wrapper links and fills in missing pictures. feed_items holds the
    # same dicts as merged, so what is learned here is kept by the cache below
    # and no URL is ever looked up twice.
    enrich_entries(feed_items, images=image_backfill)
    save_cache(
        feed_name, merged, extra=cache_state, group_field=allocation_field
    )

    fg = generate_atom_feed(
        feed_items,
        feed_name=feed_name,
        feed_id=blog_url,
        title=title,
        subtitle=subtitle,
        blog_url=blog_url,
        author=author,
        icon=icon,
        source_tags=source_tags,
    )
    fg.language(language)
    save_atom_feed(fg, feed_name)
    return True
