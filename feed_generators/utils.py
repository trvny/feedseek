"""Shared utilities for feed generators.

A trimmed, self-contained version: HTTP fetching, XML sanitization, a JSON
cache for incremental updates, and feedgen link helpers. No Selenium and no
external settings library — everything here depends only on requests, feedgen,
and standard-library time zones.
"""

import hashlib
import html as html_lib
import json
import logging
import os
import re
import sys
import unicodedata
from collections import deque
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from pathlib import Path
from typing import Any

import requests
from feedgen.feed import FeedGenerator

from websub_config import PUBLIC_BASE as CANONICAL_FEEDSEEK_BASE

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/137.0.0.0 Safari/537.36"
)
DEFAULT_HEADERS = {"User-Agent": DEFAULT_USER_AGENT}

# Used to build the rel="self" link in each feed. In GitHub Actions,
# GITHUB_REPOSITORY ("owner/repo") is set automatically, so the self link is
# correct out of the box. Override locally with RSS_REPO_SLUG if needed.
REPO_SLUG = os.getenv("RSS_REPO_SLUG") or os.getenv("GITHUB_REPOSITORY") or "trvny/feedseek"
_OWNER, _, _REPO = REPO_SLUG.partition("/")
# Public domain first. Keep forks on their own Pages host unless overridden.
_PAGES_BASE = f"https://{_OWNER.lower()}.github.io/{_REPO}"
_DEFAULT_PUBLIC_BASE = CANONICAL_FEEDSEEK_BASE if REPO_SLUG == "trvny/feedseek" else _PAGES_BASE
PUBLIC_BASE = (os.getenv("FEEDSEEK_PUBLIC_BASE") or _DEFAULT_PUBLIC_BASE).rstrip("/") + "/"


def public_feed_url(feed_name: str, ext: str = "xml") -> str:
    """Canonical subscriber-facing URL for a published feed file."""
    from models import public_feed_name

    return f"{PUBLIC_BASE}{public_feed_name(feed_name)}.{ext}"

# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------


def setup_logging(name: str | None = None) -> logging.Logger:
    """Configure logging and return a logger. Call once: ``logger = setup_logging()``."""
    logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
    if name is None:
        import inspect

        frame_info = inspect.stack()[1]
        frame = getattr(frame_info, "frame", frame_info[0])
        name = frame.f_globals.get("__name__", __name__)
    return logging.getLogger(name)


logger = setup_logging()

# ---------------------------------------------------------------------------
# Text sanitization
# ---------------------------------------------------------------------------

# XML 1.0 forbids NULL bytes and most C0/C1 control characters.
_INVALID_XML_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]")


def sanitize_xml(text: str) -> str:
    """Strip characters that are invalid in XML 1.0 from *text*."""
    return _INVALID_XML_RE.sub("", text)


# ---------------------------------------------------------------------------
# Path helpers
# ---------------------------------------------------------------------------


def get_project_root() -> Path:
    return Path(__file__).parent.parent


def get_cache_dir() -> Path:
    cache_dir = get_project_root() / "cache"
    cache_dir.mkdir(exist_ok=True)
    return cache_dir


def get_feeds_dir() -> Path:
    feeds_dir = get_project_root() / "feeds"
    feeds_dir.mkdir(exist_ok=True)
    return feeds_dir


def get_cache_file(feed_name: str) -> Path:
    return get_cache_dir() / f"{feed_name}_posts.json"


# ---------------------------------------------------------------------------
# HTTP
# ---------------------------------------------------------------------------


def fetch_page(
    url: str,
    timeout: int = 30,
    headers: dict | None = None,
    *,
    browser_fallback: bool = False,
) -> str:
    """Fetch a URL and return its text body, raising on HTTP errors.

    ``browser_fallback``: on 403, retry once with curl_cffi Chrome TLS (same
    impersonation multi_rss and many generators use) for TLS-fingerprint walls.
    """
    response = requests.get(url, headers=headers or DEFAULT_HEADERS, timeout=timeout)
    if browser_fallback and response.status_code == 403:
        from curl_cffi import requests as creq

        retry = creq.get(url, impersonate="chrome", timeout=timeout)
        retry.raise_for_status()
        return retry.text
    response.raise_for_status()
    return response.text


# ---------------------------------------------------------------------------
# Date helpers
# ---------------------------------------------------------------------------


def localize_wall_time(value: datetime, zone) -> datetime:
    """Attach an IANA zone while preserving pytz.localize(..., is_dst=False) semantics."""
    if value.tzinfo is not None:
        return value.astimezone(zone)
    first = value.replace(tzinfo=zone, fold=0)
    second = value.replace(tzinfo=zone, fold=1)
    first_offset = first.utcoffset()
    second_offset = second.utcoffset()
    if first_offset is not None and second_offset is not None and first_offset != second_offset:
        return first if first_offset < second_offset else second
    return first


def stable_fallback_date(identifier: str) -> datetime:
    """Generate a stable date from a URL/title hash for dateless posts.

    Uses hashlib rather than the builtin hash(), which is salted per process
    (PYTHONHASHSEED) and would otherwise assign a different fallback date on
    every run — defeating the whole point of a *stable* fallback.
    """
    digest = hashlib.sha256(identifier.encode("utf-8")).hexdigest()
    hash_val = int(digest, 16) % 730
    epoch = datetime(2023, 1, 1, 0, 0, 0, tzinfo=UTC)
    return epoch + timedelta(days=hash_val)


# ---------------------------------------------------------------------------
# Cache management
# ---------------------------------------------------------------------------

CACHE_RESTORE_ENV = "FEEDSEEK_CACHE_RESTORED"
CACHE_RESTORE_MARKER = ".r2-restored"


def _running_generator_cli() -> bool:
    try:
        script = Path(sys.argv[0]).resolve()
    except (OSError, RuntimeError):
        return False
    return script.parent == Path(__file__).resolve().parent and script.name not in {
        "invoke_generator.py",
        "run_all_feeds.py",
    }


def require_fresh_cache_restore() -> None:
    """Require a one-shot R2 restore for direct incremental generator runs."""
    if not _running_generator_cli():
        return
    marker = get_cache_dir() / CACHE_RESTORE_MARKER
    if "--full" in sys.argv:
        marker.unlink(missing_ok=True)
        os.environ.pop(CACHE_RESTORE_ENV, None)
        return
    if os.environ.get(CACHE_RESTORE_ENV) == "1":
        return
    try:
        marker.unlink()
    except FileNotFoundError as exc:
        raise RuntimeError(
            "Incremental generator execution requires a fresh R2 cache restore; "
            "run `make cache-restore` immediately before this command, or use --full."
        ) from exc
    os.environ[CACHE_RESTORE_ENV] = "1"


def load_cache(feed_name: str, entries_key: str = "entries") -> dict:
    """Load existing cache or return an empty structure."""
    require_fresh_cache_restore()
    cache_file = get_cache_file(feed_name)
    if cache_file.exists():
        try:
            # Cache snapshots cross platforms through R2; the default encoding
            # does not. UnicodeDecodeError means the same thing here
            # as a bad parse: refetch rather than take the run down.
            with open(cache_file, encoding="utf-8") as f:
                data = json.load(f)
                logger.info("Loaded cache with %d entries", len(data.get(entries_key, [])))
                return data
        except (json.JSONDecodeError, UnicodeDecodeError):
            logger.warning("Corrupted cache file %s, starting fresh", cache_file)
    logger.info("No cache file found, will do full fetch")
    return {"last_updated": None, entries_key: []}


# Nothing bounded cache growth before this. Caches held every entry ever seen:
# 4chan had 21 109 of them (7.9 MB) to publish a 200-entry feed, and pap kept
# entries back to April 2021. At 82 335 entries across 91 files the directory
# was already 49.9 MB, and the R2 backup step silently keeps the previous
# snapshot once the cache passes FEEDSEEK_CACHE_MAX_BYTES (128 MB) — so
# unbounded growth was on course to disable the backup without failing anything.
#
# 2000 is deliberately generous: every accumulator feed documented in
# docs/feeds.md is far below it (the largest, beatport_top100, holds 200), so
# none of them lose history. It trims 7 of 91 caches. Pass a larger limit, or
# None, for a feed that genuinely needs a deeper dedup window.
DEFAULT_CACHE_LIMIT = 2000

# Quota for sources a per-source cap mapping does not name.
DEFAULT_SOURCE_QUOTA = 30


def source_quota(per_source_cap, source: str) -> int | None:
    """Resolve one source's ceiling from an int, a mapping, or None.

    A plain int applies to every source. A mapping gives named sources their own
    ceiling and falls back to its ``""`` key (or ``DEFAULT_SOURCE_QUOTA``) for
    the rest, which is how a content farm can be held to a handful of slots
    while editorial sources keep a useful share of the same feed.
    """
    if isinstance(per_source_cap, dict):
        return per_source_cap.get(source, per_source_cap.get("", DEFAULT_SOURCE_QUOTA))
    return per_source_cap


def _deal_fair_share(selected, by_source, order, cursor, limit, ceiling_for) -> None:
    """Deal one round-robin allocation pass into ``selected``."""
    # Exhausted buckets leave the rotation; visit each remaining slot once.
    ends = {}
    for source in order:
        ceiling = ceiling_for(source)
        size = len(by_source[source])
        ends[source] = size if ceiling is None else min(size, ceiling)
    active = deque(source for source in order if cursor[source] < ends[source])
    while active and len(selected) < limit:
        source = active.popleft()
        index = cursor[source]
        selected.append(by_source[source][index])
        cursor[source] = index + 1
        if cursor[source] < ends[source]:
            active.append(source)


def allocate_fair_share(
    entries: list[dict],
    limit: int,
    per_source_cap=None,
    date_field: str = "date",
    group_field: str = "source",
) -> list[dict]:
    """Pick ``limit`` entries by dealing slots round-robin across sources.

    The rule that matters: **every source places its newest entry before any
    source places a second one.** A source that publishes three times a year
    therefore keeps its latest post visible until it publishes again, instead of
    being evicted by whichever source happens to post hourly. Rounds continue —
    everyone's second-newest, then third — until ``limit`` is reached.

    This replaces a quota-plus-backfill scheme that leaked badly. There, entries
    over quota went to an overflow pool and leftover slots were refilled from it
    *by recency alone*, so the most prolific source ate every slot the quiet ones
    could not fill. Real numbers before the change: lemmy set a per-source cap of
    50, yet sh.itjust.works held 128 of 250 entries because two sibling instances
    were quiet. Steam published 7 of the 20 sources sitting in its cache.

    ``per_source_cap`` keeps its two shapes but changes meaning:

    - a **mapping** is a hard ceiling and stays hard through both passes, since
      naming a source explicitly is how this repo throttles a content farm;
    - an **int** is a first-pass target, not a wall. Once every source has hit it
      or run dry, a second pass refills whatever slots remain, again round-robin.
      Without that pass a feed would simply shrink whenever a source went quiet.

    ``group_field`` defaults to ``source``. Generators may point it at a stable
    category field when provenance and allocation buckets are intentionally
    different, for example one publisher split into many topical communities.
    Entries without that custom field fall back to ``source``, so native sibling
    streams can share the same allocator without inventing duplicate bucket data.

    ``entries`` arrives ascending (see :func:`sort_posts_for_feed`); the result is
    returned in the same order, so only membership changes, never feed ordering.
    """
    if limit is None:
        return list(entries)
    if len(entries) <= limit and not isinstance(per_source_cap, dict):
        return list(entries)

    by_source: dict[str, list[dict]] = {}
    for entry in entries:
        # A custom allocation field may apply only to one source family. Native
        # sibling streams can omit it and still retain their own fair-share bucket.
        group = entry.get(group_field) or entry.get("source") or ""
        by_source.setdefault(group, []).append(entry)
    for bucket in by_source.values():
        bucket.reverse()  # ascending input -> newest first within each source

    # Sorted rotation keeps the choice deterministic: the same cache must not
    # produce a different feed on a re-run just because dict order shifted.
    order = sorted(by_source)
    cursor = dict.fromkeys(order, 0)
    selected: list[dict] = []
    _deal_fair_share(
        selected,
        by_source,
        order,
        cursor,
        limit,
        lambda source: source_quota(per_source_cap, source),
    )
    if len(selected) < limit:
        hard = isinstance(per_source_cap, dict)
        _deal_fair_share(
            selected,
            by_source,
            order,
            cursor,
            limit,
            lambda source: source_quota(per_source_cap, source) if hard else None,
        )

    return sort_posts_for_feed(selected, date_field=date_field)


def trim_entries(
    entries: list[dict],
    limit: int | None = DEFAULT_CACHE_LIMIT,
    date_field: str = "date",
    group_field: str = "source",
) -> list[dict]:
    """Keep the newest ``limit`` entries, without letting one source starve others.

    Recency alone is not safe here. Six of the seven caches this trims belong to
    combined feeds, and their sources are wildly unequal: tvp holds 4345 TVP
    Sport and 4167 TVP Info entries against 131 Moto, 65 Rozrywka, 53 Kultura
    and 39 Informacje. A plain newest-N slice would be ~97% Sport and Info, and
    the quiet sources would vanish from the dedup state entirely — the very
    outcome the published-feed allocator exists to prevent. So the cache uses
    that same allocator: :func:`allocate_fair_share`, round-robin, no ceiling.
    A single-source cache has nothing to round-robin against and so degrades to
    a plain recency trim, which is the right behaviour for it.

    Entries arrive sorted ascending by date (see sort_posts_for_feed), which
    also parks dateless entries after the dated ones. Those are split out and
    always kept: without a date they cannot be ranked, and dropping them risks
    re-emitting the item on the next run. The result can therefore exceed
    ``limit`` by the number of dateless entries, which is normally zero because
    invoke_generator.freeze_missing_dates fills them in first.
    """
    if limit is None or len(entries) <= limit:
        return entries

    dated = [e for e in entries if e.get(date_field) is not None]
    dateless = [e for e in entries if e.get(date_field) is None]
    if len(dated) <= limit:
        return dated + dateless

    return allocate_fair_share(
        dated, limit, date_field=date_field, group_field=group_field
    ) + dateless

def save_cache(
    feed_name: str,
    entries: list[dict],
    entries_key: str = "entries",
    limit: int | None = DEFAULT_CACHE_LIMIT,
    date_field: str = "date",
    extra: dict | None = None,
    group_field: str = "source",
) -> None:
    """Save entries to the cache file, serializing datetimes to ISO strings.

    *extra* adds top-level keys alongside the entries — for bookkeeping that
    belongs with the cache but is not an entry, such as a per-URL count of
    failed fetches. It cannot overwrite ``last_updated`` or *entries_key*.
    Identical state is not rewritten: ``last_updated`` tracks the last semantic
    cache change, which keeps repository diffs quiet and R2 freshness meaningful.
    """
    require_fresh_cache_restore()
    cache_file = get_cache_file(feed_name)
    original_count = len(entries)
    entries = trim_entries(
        entries, limit=limit, date_field=date_field, group_field=group_field
    )
    if len(entries) < original_count:
        logger.info(
            "Trimmed cache from %s to %s entries (limit %s); oldest dropped first",
            original_count,
            len(entries),
            limit,
        )
    serializable = []
    for entry in entries:
        entry_copy = entry.copy()
        for key, value in entry_copy.items():
            if isinstance(value, datetime):
                entry_copy[key] = value.isoformat()
        serializable.append(entry_copy)

    payload = {entries_key: serializable}
    for key, value in (extra or {}).items():
        if key in {"last_updated", entries_key}:
            raise ValueError(f"extra key {key!r} would overwrite a reserved cache field")
        payload[key] = value

    previous = None
    if cache_file.exists():
        try:
            with open(cache_file, encoding="utf-8") as f:
                previous = json.load(f)
        except (OSError, json.JSONDecodeError, UnicodeDecodeError):
            pass

    if isinstance(previous, dict) and isinstance(previous.get("last_updated"), str):
        try:
            datetime.fromisoformat(previous["last_updated"])
        except (ValueError, TypeError, OverflowError):
            pass
        else:
            previous_payload = {
                key: value for key, value in previous.items() if key != "last_updated"
            }
            def canonical(value):
                return json.dumps(
                    value, sort_keys=True, ensure_ascii=False, separators=(",", ":")
                )

            if canonical(previous_payload) == canonical(payload):
                logger.info("Cache unchanged; keeping %s", cache_file)
                return

    data = {"last_updated": datetime.now(UTC).isoformat(), **payload}

    def _write(target):
        with open(target, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)

    write_atomically(cache_file, _write)
    logger.info("Saved cache with %s entries to %s", len(entries), cache_file)


def write_atomically(path, write) -> None:
    """Write via a temporary sibling and rename into place.

    Every published artifact is written straight to its final path, while the
    scheduled job persists cache state to R2 only after a healthy run. A generator
    killed mid-write - by the per-generator timeout,
    by the job timeout, by anything - would commit a truncated file over a good
    one. os.replace is atomic on both POSIX and Windows as long as source and
    destination share a filesystem, which a sibling always does: readers either
    see the previous file or the complete new one, never half of either.
    """
    path = Path(path)
    tmp = path.with_name(path.name + ".tmp")
    try:
        write(tmp)
        os.replace(tmp, path)
    except BaseException:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:  # a leftover temp file is not worth masking the real error
            pass
        raise


def _make_feedgen_writes_atomic() -> None:
    """Route every feedgen file write through :func:`write_atomically`.

    Patched on the class rather than only at shared helper call sites so direct
    feedgen writes remain atomic as a fallback safety net. Current generators
    use the shared writers, and this wrapper also protects future or legacy
    direct ``atom_file`` / ``rss_file`` calls from committing partial output.
    """
    for name in ("atom_file", "rss_file"):
        original = getattr(FeedGenerator, name)
        if getattr(original, "_feedseek_atomic", False):
            continue  # re-importing must not wrap the wrapper

        def make(original):
            def write_file(self, filename, *args, **kwargs):
                return write_atomically(
                    filename, lambda target: original(self, str(target), *args, **kwargs)
                )

            write_file._feedseek_atomic = True
            write_file.__name__ = original.__name__
            write_file.__doc__ = original.__doc__
            return write_file

        setattr(FeedGenerator, name, make(original))


_make_feedgen_writes_atomic()


def deserialize_entries(entries: list[dict], date_field: str = "date") -> list[dict]:
    """Convert cached ISO date strings back to datetime objects."""
    result = []
    for entry in entries:
        entry_copy = entry.copy()
        if isinstance(entry_copy.get(date_field), str):
            try:
                entry_copy[date_field] = datetime.fromisoformat(entry_copy[date_field])
            except ValueError:
                entry_copy[date_field] = stable_fallback_date(entry_copy.get("link", ""))
        result.append(entry_copy)
    return result


def merge_entries(
    new_entries: list[dict],
    cached_entries: list[dict],
    id_field: str = "link",
    date_field: str = "date",
) -> list[dict]:
    """Merge new entries into the cache, deduplicate by id_field, and sort."""
    existing_ids = {e[id_field] for e in cached_entries}
    merged = list(cached_entries)

    added = 0
    for entry in new_entries:
        if entry[id_field] not in existing_ids:
            merged.append(entry)
            existing_ids.add(entry[id_field])
            added += 1

    logger.info("Added %s new entries to cache", added)
    return sort_posts_for_feed(merged, date_field=date_field)


# ---------------------------------------------------------------------------
# Feed generation
# ---------------------------------------------------------------------------


FAVICON_PROXY_ORIGIN = "https://feeds.bartek.lol/favicon"
LEGACY_FAVICON_PROXY_ORIGINS = (
    "https://feeds.trfny.com/favicon",
    "https://feeds-proxy.travny.workers.dev/favicon",
)


def _favicon_domain(blog_url: str) -> str:
    """Return the source hostname used by the shared favicon resolver."""
    try:
        parts = urlsplit(blog_url)
        return (parts.hostname or "").lower()
    except Exception:
        return ""


def favicon_proxy(
    domain: str,
    *,
    sz: int = 64,
    provider: str = "google",
    url: str | None = None,
) -> str:
    """Return Feedseek's stable favicon endpoint for a source domain.

    External readers should not have to know whether a source's own favicon,
    Google S2, or DuckDuckGo happens to work today. The Feedseek favicon
    endpoint resolves those candidates server-side and returns image bytes
    from one stable first-party URL.
    """
    params = {"domain": domain, "sz": str(sz)}
    if provider == "duckduckgo":
        params["provider"] = "duckduckgo"
    if url:
        params["url"] = url
    return f"{FAVICON_PROXY_ORIGIN}?{urlencode(params)}"


def favicon_url(blog_url: str) -> str:
    """Return the managed favicon URL for a source site."""
    domain = _favicon_domain(blog_url)
    return favicon_proxy(domain) if domain else blog_url


def _managed_explicit_icon(blog_url: str, icon: str, size: int = 64) -> str:
    """Wrap a source-provided icon in the same resolver used by every feed."""
    domain = _favicon_domain(blog_url)
    if any(icon.startswith(origin) for origin in (FAVICON_PROXY_ORIGIN, *LEGACY_FAVICON_PROXY_ORIGINS)):
        query = parse_qs(urlsplit(icon).query)
        managed_domain = (query.get("domain") or [domain])[0] or domain
        explicit: str | None = next(iter(query.get("url", [])), None)
        if explicit and not explicit.startswith("https://"):
            explicit = None
        provider = "duckduckgo" if (query.get("provider") or [""])[0] == "duckduckgo" else "google"
        return favicon_proxy(managed_domain, sz=size, provider=provider, url=explicit) if managed_domain else icon
    if domain and icon.startswith("https://"):
        return favicon_proxy(domain, sz=size, url=icon)
    return icon


def large_icon(icon_url: str, size: int = 256) -> str:
    """Return a display-sized variant when the icon service supports sz."""
    if not icon_url:
        return icon_url
    if any(icon_url.startswith(origin) for origin in (FAVICON_PROXY_ORIGIN, *LEGACY_FAVICON_PROXY_ORIGINS)) or "google.com/s2/favicons" in icon_url:
        return re.sub(r"([?&]sz=)\d+", rf"\g<1>{size}", icon_url)
    return icon_url


def setup_feed_links(
    fg: FeedGenerator, blog_url: str, feed_name: str, icon: str | None = None
) -> None:
    """Set canonical feed links plus interoperable icon and logo metadata.

    Every generated feed publishes a stable Feedseek-hosted favicon URL. The
    resolver preserves an explicit source icon as its first candidate and
    otherwise resolves by source domain. Atom, JSON Feed, the Feedseek UI and
    external readers therefore share the same icon path.
    """
    fg.link(
        href=public_feed_url(feed_name),
        rel="self",
    )
    fg.link(href=blog_url, rel="alternate")
    # Match the published XML before feed timestamp comparison.
    from websub_config import HUB_URL, PILOT_KEYS

    if feed_name in PILOT_KEYS and REPO_SLUG == "trvny/feedseek":
        fg.link(href=HUB_URL, rel="hub")
    fg.generator("Feedseek", uri="https://github.com/trvny/feedseek")
    resolved = _managed_explicit_icon(blog_url, icon) if icon else favicon_url(blog_url)
    fg.icon(resolved)
    fg.logo(large_icon(resolved))


# ---------------------------------------------------------------------------
# Media (MRSS) + per-item source attribution + entry-ID compatibility seed
# ---------------------------------------------------------------------------

# Tag-URI authority: this project has controlled the trvny.github.io /
# trvny/feeds namespace since before this date. Per RFC 4151, a tag URI's
# date only needs to predate first use, not be exact.
_TAG_AUTHORITY = "trvny.github.io"
_TAG_DATE = "2024"

_EXT_MIME = {
    ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png",
    ".gif": "image/gif", ".webp": "image/webp", ".svg": "image/svg+xml",
    ".avif": "image/avif",
}


def guess_mime_type(url: str, default: str = "image/jpeg") -> str:
    """Guess an image MIME type from a URL's extension. Falls back to
    image/jpeg (the most common case) rather than failing, since a slightly
    wrong MIME type on an enclosure is harmless."""
    path = urlsplit(url).path.lower() if url else ""
    for ext, mime in _EXT_MIME.items():
        if path.endswith(ext):
            return mime
    return default


def make_entry_id(feed_name: str, link: str) -> str:
    """Build the legacy-compatible initial tag-URI ID seed from a link.

    Published entry IDs are reader state and must stay permanent. New entries
    keep this URL-derived value only as the compatibility seed used before an
    ID has been persisted in cache. Renderers must use
    :func:`entry_identity.entry_id_for`, which prefers the persisted ID so a
    later URL change does not make the same article look new again.
    """
    digest = hashlib.sha1(link.encode("utf-8")).hexdigest()[:16]
    return f"tag:{_TAG_AUTHORITY},{_TAG_DATE}:feedseek/{feed_name}/{digest}"


def setup_feed_extensions(fg: FeedGenerator) -> None:
    """Load the extensions shared image/attribution handling depends on:

    - ``media`` (feedgen built-in): media:content / media:thumbnail / media:group.
    - ``dc`` (feedgen built-in): per-item dc:creator for source attribution
      in combined/aggregated feeds.
    - ``media_full`` (this repo's media_ext.py): media:community / license /
      embed - the rest of MRSS 1.5.1 that feedgen's built-in module skips.

    Call once per FeedGenerator, before adding entries.
    """
    fg.load_extension("media")
    fg.load_extension("dc")
    from media_ext import MediaFullEntryExtension, MediaFullExtension

    fg.register_extension("media_full", MediaFullExtension, MediaFullEntryExtension)


def add_entry_media(
    fe,
    image_url: str | None,
    *,
    mime_type: str | None = None,
    width: int | None = None,
    height: int | None = None,
) -> None:
    """Attach an image to an entry via MRSS + a plain enclosure.

    Emits both media:content (medium="image") and a plain RSS <enclosure> -
    per-reader support for MRSS varies (Miniflux/FreshRSS render it,
    NetNewsWire's RSS parser currently only reads <enclosure>), so shipping
    both maximizes how many readers actually show the image. Requires
    setup_feed_extensions(fg) to have been called on the parent feed.
    No-ops silently if image_url is falsy - callers don't need to guard.
    """
    if not image_url:
        return
    mime = mime_type or guess_mime_type(image_url)

    # fe.enclosure() is intentionally NOT used here -- feedgen 1.0.0 has a
    # variable-shadowing bug in FeedEntry.atom_entry() that silently drops
    # rel/type/length from entry-level <link> elements, so an Atom enclosure
    # added that way renders as an unlabeled link a reader would mistake for
    # a second alternate page. media_full.enclosure() (this repo's
    # media_ext.py) renders the correct rel="enclosure" link (Atom) /
    # <enclosure> element (RSS) directly, sidestepping the bug.
    if hasattr(fe, "media_full"):
        fe.media_full.enclosure(image_url, mime_type=mime)

    if hasattr(fe, "media"):
        content = {"url": image_url, "type": mime, "medium": "image"}
        if width:
            content["width"] = str(width)
        if height:
            content["height"] = str(height)
        fe.media.content(content)
        thumb = {"url": image_url}
        if width:
            thumb["width"] = str(width)
        if height:
            thumb["height"] = str(height)
        fe.media.thumbnail(thumb)


# Images that are not the article's picture: tracking beacons, author avatars,
# share buttons and layout spacers, all of which are commonly the first <img>
# in a feed's description HTML.
_JUNK_IMAGE_MARKERS = (
    "pixel",
    "spacer",
    "blank.",
    "1x1",
    "/avatar",
    "gravatar.com",
    "feedburner",
    "doubleclick",
    "/emoji/",
    "/badge",
    "/button",
    "share-",
    "icon-",
)
_IMG_SRC_RE = re.compile(
    r"""<img\b[^>]*?\bsrc\s*=\s*["']([^"']+)["'][^>]*>""", re.IGNORECASE
)
_IMG_DIMENSION_RE = re.compile(
    r"""\b(?:width|height)\s*=\s*["']?\s*(\d+)""", re.IGNORECASE
)


def html_image(html: str, base_url: str | None = None) -> str | None:
    """First real image inside a chunk of entry HTML.

    Measured 12.08.2026: of 150 items sampled across six upstream feeds, none
    carried MRSS or an enclosure, but 103 carried an ``<img>`` in their
    description. Reading only the structured fields threw all of them away and
    left the entry looking imageless, which is how 77% of published entries
    ended up with no picture at all.

    Skips the usual impostors - tracking beacons, avatars, share buttons - and
    anything declaring a dimension under 64px, which no article illustration
    does but every spacer gif does.
    """
    if not html or "<img" not in html.lower():
        return None
    for match in _IMG_SRC_RE.finditer(html):
        src = html_lib.unescape((match.group(1) or "").strip())
        if not src or src.startswith("data:"):
            continue
        if any(marker in src.lower() for marker in _JUNK_IMAGE_MARKERS):
            continue
        sizes = [int(value) for value in _IMG_DIMENSION_RE.findall(match.group(0))]
        if sizes and min(sizes) < 64:
            continue
        url = urljoin(base_url, src) if base_url else src
        if urlsplit(url).scheme in ("http", "https"):
            return url
    return None


def feed_item_image(item) -> str | None:
    """Pull an image URL from a BeautifulSoup-parsed RSS/Atom <item>/<entry>.

    Handles MRSS media:content / media:thumbnail (namespace-stripped by the xml
    parser to "content" / "thumbnail"), a plain <enclosure type="image/...">,
    and a bare <image><url> / Atom <link rel="image" href>. Returns None when
    nothing usable is found (add_entry_media already no-ops on None).
    """
    media_content = item.find("content", medium="image") or item.find("content")
    if media_content and media_content.get("url") and media_content.get("medium") in (None, "image"):
        return media_content["url"]

    thumbnail = item.find("thumbnail")
    if thumbnail and thumbnail.get("url"):
        return thumbnail["url"]

    enclosure = item.find("enclosure")
    if enclosure and enclosure.get("url") and "image" in (enclosure.get("type") or ""):
        return enclosure["url"]

    image_el = item.find("image")
    if image_el:
        url_el = image_el.find("url")
        if url_el and url_el.get_text(strip=True):
            return url_el.get_text(strip=True)
        if image_el.get("href"):  # Atom <link rel="image" href="..."> style
            return image_el["href"]

    # Last and by far the most productive: the picture sitting in the entry's
    # own HTML. WordPress, Ghost and most CMS feeds ship it there and nowhere
    # else, so the structured fields above find nothing on the majority of
    # feeds this project reads.
    for tag in ("encoded", "description", "content", "summary"):
        for element in item.find_all(tag):
            found = html_image(element.get_text(), _entry_base_url(item))
            if found:
                return found

    return None


def _entry_base_url(item) -> str | None:
    """The entry's own link, for resolving relative <img src> paths."""
    for link_el in item.find_all("link"):
        href = (link_el.get("href") or "").strip() or link_el.get_text(strip=True)
        if href.startswith("http"):
            return href
    return None


def feedparser_entry_image(entry) -> str | None:
    """Pull an image URL from a feedparser entry.

    feedparser normalizes MRSS into entry.media_content / entry.media_thumbnail
    (lists of dicts), RSS enclosures into entry.enclosures, and Atom enclosure
    links into entry.links (rel="enclosure"). Returns None when nothing usable
    is found (add_entry_media already no-ops on None).
    """
    for mc in entry.get("media_content", []) or []:
        url = mc.get("url")
        if not url:
            continue
        medium = mc.get("medium")
        mtype = mc.get("type") or ""
        if medium == "image" or (medium is None and (not mtype or "image" in mtype)):
            return url

    for mt in entry.get("media_thumbnail", []) or []:
        if mt.get("url"):
            return mt["url"]

    for enc in entry.get("enclosures", []) or []:
        if enc.get("href") and "image" in (enc.get("type") or ""):
            return enc["href"]

    for link in entry.get("links", []) or []:
        if (
            link.get("rel") == "enclosure"
            and link.get("href")
            and "image" in (link.get("type") or "")
        ):
            return link["href"]

    # Same last resort as feed_item_image: most feeds put the picture only in
    # the entry body.
    bodies = [part.get("value") for part in entry.get("content", []) or []]
    bodies += [entry.get("summary"), entry.get("description")]
    for body in bodies:
        found = html_image(body or "", entry.get("link"))
        if found:
            return found

    return None


def set_entry_source(fe, source: str | None) -> None:
    """Set dc:creator on an entry to the original source/publisher name.

    For combined/aggregated feeds this preserves per-item provenance
    independent of <category> (which some readers hide or don't render),
    and is the field readers commonly show as a byline. Requires
    setup_feed_extensions(fg) to have been called. No-op if source is falsy.
    """
    if not source or not hasattr(fe, "dc"):
        return
    fe.dc.dc_creator(source)


def merge_forecast_entries(new_entries: list[dict], cached: list[dict]) -> list[dict]:
    """Keep target dates for forecast ordering, observation dates for publication."""
    by_guid = {}
    for entry in cached:
        # Legacy cache only records the last known observation.
        published = entry.get("published") or entry.get("updated")
        restored = {
            **entry, "published": published,
            "updated": entry.get("updated") or published,
        }
        if not restored["updated"]:
            # Required Atom clock; keep it separate from unknown historical publication.
            restored["fallback_updated"] = entry.get("fallback_updated") or datetime.now(UTC)
        by_guid[entry["guid"]] = restored
    for entry in new_entries:
        old = by_guid.get(entry["guid"])
        entry["published"] = (old or {}).get("published") or entry["updated"]
        if old and old.get("summary_hash") and old["summary_hash"] == entry.get("summary_hash"):
            entry["updated"] = old.get("updated") or entry["updated"]
        by_guid[entry["guid"]] = entry
    return sort_posts_for_feed(list(by_guid.values()), date_field="date")


def sort_posts_for_feed(posts: list[dict[str, Any]], date_field: str = "date") -> list[dict[str, Any]]:
    """Sort newest-last (ascending). feedgen reverses on write, so the final
    feed is newest-first. Dateless posts are placed at the end."""
    with_date = [p for p in posts if p.get(date_field) is not None]
    without_date = [p for p in posts if p.get(date_field) is None]
    with_date.sort(key=lambda x: x[date_field])
    return with_date + without_date


def _preserve_unchanged_feed_date(fg: FeedGenerator, previous: bytes | None, feed_format: str) -> None:
    """Retain the channel clock only when the remaining XML is unchanged."""
    if previous is None:
        return
    from lxml import etree
    from safe_feed_xml import parse_feed_xml

    atom = feed_format == "atom"
    render = fg.atom_str if atom else fg.rss_str
    date_path = "{http://www.w3.org/2005/Atom}updated" if atom else "channel/lastBuildDate"
    root_tag = "{http://www.w3.org/2005/Atom}feed" if atom else "rss"
    try:
        old = parse_feed_xml(previous, strip_ignorable=False).getroot()
        current = parse_feed_xml(render(pretty=True), strip_ignorable=False).getroot()
        if old.tag != root_tag or current.tag != root_tag:
            return
        old_date, current_date = old.find(date_path), current.find(date_path)
        if old_date is None or current_date is None or not old_date.text:
            return
        current_date.text = old_date.text
        if etree.tostring(old, method="c14n") != etree.tostring(current, method="c14n"):
            return
        setter = fg.updated if atom else fg.lastBuildDate
        setter(old_date.text)
    except (etree.XMLSyntaxError, etree.C14NError, ValueError, TypeError, OverflowError):
        # Missing or invalid previous metadata must not block a fresh publication.
        return


def _save_feed_pair(fg: FeedGenerator, feed_name: str, *, feed_format: str) -> Path:
    """Publish XML and model-oriented JSON as one last-known-good pair."""
    output_file = get_feeds_dir() / f"feed_{feed_name}.xml"
    json_file = output_file.with_suffix(".json")
    artifacts = (output_file, json_file)
    previous = {
        path: path.read_bytes() if path.exists() else None for path in artifacts
    }

    fg.generator("Feedseek", uri="https://github.com/trvny/feedseek")
    writer = fg.atom_file if feed_format == "atom" else fg.rss_file
    date_setter = fg.updated if feed_format == "atom" else fg.lastBuildDate
    generated_date = date_setter()
    try:
        _preserve_unchanged_feed_date(fg, previous[output_file], feed_format)
        writer(str(output_file), pretty=True)
    finally:
        date_setter(generated_date)
    logger.info("Saved %s feed to %s", feed_format.upper(), output_file)
    try:
        _write_sidecars(output_file, feed_name)
    except Exception:
        for path, content in previous.items():
            if content is None:
                path.unlink(missing_ok=True)
            else:
                write_atomically(path, lambda target, data=content: target.write_bytes(data))
        logger.exception(
            "Feed sidecar generation failed for %s; restored previous artifacts",
            feed_name,
        )
        raise
    return output_file


def save_atom_feed(fg: FeedGenerator, feed_name: str) -> Path:
    """Write Atom and its single model-oriented JSON sibling."""
    return _save_feed_pair(fg, feed_name, feed_format="atom")


def save_rss_feed(fg: FeedGenerator, feed_name: str) -> Path:
    """Write RSS and its single model-oriented JSON sibling."""
    return _save_feed_pair(fg, feed_name, feed_format="rss")


def _write_sidecars(xml_path: Path, feed_name: str) -> None:
    """Write one plaintext-focused JSON representation of the published XML."""
    from model_feed import write_model_feed

    model_path = write_model_feed(
        xml_path, feed_name, entry_image=feedparser_entry_image
    )
    logger.info("Saved model-oriented JSON feed to %s", model_path)


# ---------------------------------------------------------------------------
# URL / title normalization + cross-source dedupe
# ---------------------------------------------------------------------------

from urllib.parse import (  # noqa: E402
    parse_qs,
    parse_qsl,
    urlencode,
    urljoin,
    urlsplit,
    urlunsplit,
)

# Tracking/click-id query params dropped during canonicalization. utm_* is
# matched by prefix separately.
_TRACKING_PARAMS = {
    "gclid", "fbclid", "mc_cid", "mc_eid", "ref", "ref_src",
    "igshid", "yclid", "_hsenc", "_hsmi", "vero_id",
}


@lru_cache(maxsize=8192)
def normalize_link(url: str) -> str:
    """Canonicalize a URL into a still-valid form usable as both a stored link
    and a dedup key: force https, lowercase the host, drop a leading ``www.``,
    fold ``index.html`` and a trailing slash, and strip tracking query params
    (``utm_*``, ``gclid``, ``fbclid``, ...). Non-tracking query params AND the
    fragment are PRESERVED — some feeds distinguish entries only by ``?query`` or
    ``#fragment``. Returns the trimmed input on parse failure."""
    if not url:
        return url
    try:
        raw = url.strip()
        p = urlsplit(raw)
        # Opaque IDs, relative paths and non-web URIs are not HTTP identities.
        if p.scheme not in ("http", "https", "") or not p.hostname:
            return raw
        host = re.sub(r"^www\.", "", p.hostname.lower())
        if ":" in host:
            host = f"[{host}]"
        if p.port is not None:
            host = f"{host}:{p.port}"
        path = re.sub(r"/index\.html?$", "/", p.path or "")
        if len(path) > 1:
            path = path.rstrip("/")
        kept = [
            (k, v)
            for k, v in parse_qsl(p.query, keep_blank_values=True)
            if not k.lower().startswith("utm_") and k.lower() not in _TRACKING_PARAMS
        ]
        scheme = "https" if p.scheme in ("http", "https", "") else p.scheme
        return urlunsplit((scheme, host, path, urlencode(kept), p.fragment))
    except (ValueError, UnicodeError):
        return url.strip()


@lru_cache(maxsize=8192)
def normalize_title(title: str) -> str:
    """Collapse a Unicode title to a canonical, case-folded comparison key."""
    folded = unicodedata.normalize(
        "NFC", unicodedata.normalize("NFD", title or "").casefold()
    )
    chars: list[str] = []
    for char in folded:
        is_mark = unicodedata.category(char).startswith("M")
        if char.isalnum() or (is_mark and chars and chars[-1] != " "):
            chars.append(char)
        else:
            chars.append(" ")
    return " ".join("".join(chars).split())


def dedupe_entries(entries, id_field="link", title_field="title", date_field="date"):
    """Remove duplicates by normalized URL and, when enabled, normalized title.

    Pass ``title_field=None`` for sources where distinct entries may legitimately
    reuse the same title. First occurrence wins and order is preserved; a later
    duplicate that carries a date replaces a kept one that lacks it.
    """
    from entry_identity import ENTRY_ID_FIELD

    seen_url, seen_title, result, removed = {}, {}, [], 0
    for entry in entries:
        ukey = normalize_link(entry.get(id_field, ""))
        tkey = normalize_title(entry.get(title_field, "")) if title_field else ""
        idx = seen_url.get(ukey) if ukey else None
        if idx is None and tkey:
            idx = seen_title.get(tkey)
        if idx is None:
            pos = len(result)
            if ukey:
                seen_url[ukey] = pos
            if tkey:
                seen_title[tkey] = pos
            result.append(entry)
        else:
            removed += 1
            if result[idx].get(date_field) is None and entry.get(date_field) is not None:
                replacement = dict(entry)
                if result[idx].get(ENTRY_ID_FIELD):
                    replacement[ENTRY_ID_FIELD] = result[idx][ENTRY_ID_FIELD]
                result[idx] = replacement
            if ukey:
                seen_url.setdefault(ukey, idx)
            if tkey:
                seen_title.setdefault(tkey, idx)
    if removed:
        logger.info("Deduplicated %s entries", removed)
    return result
