#!/usr/bin/env python3
"""Build a static GitHub Pages site from the generated feeds.

Scans ``feeds/feed_*.xml``, reads each Atom feed's metadata, and writes a
self-contained ``public/`` directory containing:

  * ``index.html``   - human landing page + feed autodiscovery <link> tags
  * the feed XML files (copied, so they serve as application/xml on Pages)
  * ``sitemap.xml``  - for search engines
  * ``robots.txt``   - allows crawling, points at the sitemap
  * ``llms.txt``     - llmstxt.org file: LLM-friendly directory of the feeds
  * ``model-feeds.json`` - small machine-readable catalog of published Model Feed URLs
  * ``subscriptions.opml`` and ``reader/`` - the portable browser reader bundle
  * ``webmcp.js``    - host-agnostic WebMCP tools for the registry and reader
  * ``.nojekyll``    - stop GitHub Pages running the files through Jekyll

Run it as ``uv run --locked site/build_site.py``: public feed selection is
loaded from the canonical ``feeds.yaml`` registry through the shared model loader.

The site base URL is taken from ``$SITE_URL`` (set by actions/configure-pages),
falling back to ``$GITHUB_REPOSITORY`` (``owner/repo`` -> Pages URL), and
finally to the trvny/feedseek default for local runs.
"""

from __future__ import annotations

import hashlib
import html
import json
import os
import shutil
import sys
from lxml import etree
from lxml.etree import _Element
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.parse import urlencode, urljoin

ATOM = "{http://www.w3.org/2005/Atom}"

# Repo root (this script lives in site/).
ROOT = Path(__file__).resolve().parent.parent
SITE_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "feed_generators"))
sys.path.insert(0, str(SITE_DIR))

from sitemap_variants import build_sitemap_variants  # noqa: E402

from validate_feeds import validate_model_sidecar  # noqa: E402
from models import (  # noqa: E402
    RESERVED_PUBLIC_STEMS, load_active_publication_keys, load_public_names,
    load_published_feeds, public_feed_name,
)
from safe_feed_xml import FeedXmlError, parse_feed_xml  # noqa: E402
from utils import PUBLIC_BASE, REPO_SLUG, favicon_proxy  # noqa: E402
from websub_config import HUB_URL as WEBSUB_HUB, PILOT_KEYS as WEBSUB_PILOT_KEYS  # noqa: E402

FEEDS_DIR = ROOT / "feeds"
ASSETS_DIR = ROOT / "assets"
OUT_DIR = ROOT / "public"
DISCOVERY_SKILL = ROOT / "plugins/feedseek/skills/feedseek-discovery/SKILL.md"

# Shared favicon mark used inline in reader.html's RSS_FALLBACK icon (kept as
# an inline data: URI fallback only). The primary <link> tags now point at
# real files copied from assets/icons/ so search engines, RSS readers, and
# other tools that fetch icons directly (rather than executing the page) get
# an actual image back at a stable, cacheable URL.
FAVICON_SVG = (
    "data:image/svg+xml,%3Csvg%20xmlns='http://www.w3.org/2000/svg'%20"
    "viewBox='0%200%2024%2024'%3E%3Crect%20width='24'%20height='24'%20rx='5'%20"
    "fill='%23d6541a'/%3E%3Ccircle%20cx='7'%20cy='17'%20r='2'%20fill='%23fff'/%3E"
    "%3Cpath%20d='M5%2011a8%208%200%200%201%208%208h2.6A10.6%2010.6%200%200%200"
    "%205%208.4z'%20fill='%23fff'/%3E%3Cpath%20d='M5%205a14%2014%200%200%201%2014"
    "%2014h2.6A16.6%2016.6%200%200%200%205%202.4z'%20fill='%23fff'/%3E%3C/svg%3E"
)

THEME_COLOR = "#d6541a"

# Icon files copied from assets/icons/ into <out>/icons/ so every request
# path (index, reader, direct /icons/... fetch) resolves to a real image.
ICON_FILES = [
    "favicon-16x16.png",
    "favicon-32x32.png",
    "favicon-96x96.png",
    "apple-touch-icon.png",
    "android-chrome-192x192.png",
    "android-chrome-512x512.png",
]

# Full favicon <link>/<meta> block, shared by index.html and reader.html.
ICON_LINKS = f"""  <link rel="icon" type="image/svg+xml" href="favicon.svg">
  <link rel="icon" type="image/png" sizes="32x32" href="icons/favicon-32x32.png">
  <link rel="icon" type="image/png" sizes="16x16" href="icons/favicon-16x16.png">
  <link rel="icon" type="image/png" sizes="96x96" href="icons/favicon-96x96.png">
  <link rel="shortcut icon" href="favicon.ico">
  <link rel="apple-touch-icon" sizes="180x180" href="icons/apple-touch-icon.png">
  <link rel="mask-icon" href="favicon.svg" color="{THEME_COLOR}">
  <link rel="manifest" href="site.webmanifest">
  <meta name="theme-color" content="{THEME_COLOR}">"""

WEBMANIFEST = f"""{{
  "name": "Feedseek | RSS, Atom & JSON Model Feed directory",
  "short_name": "Feeds",
  "icons": [
    {{ "src": "icons/android-chrome-192x192.png", "sizes": "192x192", "type": "image/png", "purpose": "any" }},
    {{ "src": "icons/android-chrome-512x512.png", "sizes": "512x512", "type": "image/png", "purpose": "any" }}
  ],
  "theme_color": "{THEME_COLOR}",
  "background_color": "#f3efe6",
  "display": "standalone",
  "start_url": "."
}}
"""


CANONICAL_PAGE_BASE = PUBLIC_BASE
GITHUB_PAGES_BASE = "https://trvny.github.io/feedseek/"
def search_page_base(base: str) -> str:
    """Canonical HTML host; preserve feed publication URLs and IDs."""
    return CANONICAL_PAGE_BASE if base == GITHUB_PAGES_BASE else base


def site_base_url() -> str:
    """Resolve the published base URL, always with a single trailing slash."""
    explicit = os.environ.get("SITE_URL", "").strip()
    if explicit:
        return search_page_base(explicit.rstrip("/") + "/")

    repo = os.environ.get("GITHUB_REPOSITORY", "").strip()
    if "/" in repo:
        owner, name = repo.split("/", 1)
        return search_page_base(f"https://{owner}.github.io/{name}/")

    return PUBLIC_BASE


def _text(elem: _Element | None) -> str:
    return (elem.text or "").strip() if elem is not None else ""


def parse_feed(path: Path) -> dict:
    """Extract display metadata from an Atom or RSS 2.0 feed file."""
    info: dict[str, object] = {
        "filename": path.name,
        "title": path.stem.replace("feed_", "").replace("_", " ").title(),
        "subtitle": "",
        "source": "",
        "author": "",
        "icon": "",
        "logo": "",
        "updated": None,
        "entries": 0,
        "format": "atom",
    }
    try:
        root = parse_feed_xml(path).getroot()
    except (FeedXmlError, OSError):
        return info

    if root.tag == "rss":
        info["format"] = "rss"
        ch = root.find("channel")
        if ch is None:
            return info
        if _text(ch.find("title")):
            info["title"] = _text(ch.find("title"))
        info["subtitle"] = _text(ch.find("description"))
        info["source"] = _text(ch.find("link"))
        image = ch.find("image")
        if image is not None:
            info["icon"] = _absolute_icon(
                _text(image.find("url")),
                str(info["source"]),
            )
        items = ch.findall("item")
        info["entries"] = len(items)
        dates = []
        for el in [ch.find("lastBuildDate"), ch.find("pubDate")] + [
            it.find("pubDate") for it in items
        ]:
            if el is not None and _text(el):
                try:
                    dates.append(parsedate_to_datetime(_text(el)))
                except (TypeError, ValueError):
                    pass
        if dates:
            dt = max(dates)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            info["updated"] = dt.astimezone(timezone.utc)
        return info

    if _text(root.find(f"{ATOM}title")):
        info["title"] = _text(root.find(f"{ATOM}title"))
    info["subtitle"] = _text(root.find(f"{ATOM}subtitle"))
    info["author"] = _text(root.find(f"{ATOM}author/{ATOM}name"))
    info["icon"] = _text(root.find(f"{ATOM}icon"))
    info["logo"] = _text(root.find(f"{ATOM}logo"))

    for link in root.findall(f"{ATOM}link"):
        if link.get("rel") == "alternate" and link.get("href"):
            info["source"] = link.get("href")
            break

    updated = _text(root.find(f"{ATOM}updated"))
    if updated:
        try:
            dt = datetime.fromisoformat(updated)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            info["updated"] = dt.astimezone(timezone.utc)
        except ValueError:
            pass

    info["entries"] = len(root.findall(f"{ATOM}entry"))
    return info


def domain_of(url: str) -> str:
    if not url:
        return ""
    host = url.split("//", 1)[-1].split("/", 1)[0]
    return host[4:] if host.startswith("www.") else host


def origin_of(url: str) -> str:
    if "://" not in url:
        return ""
    scheme, rest = url.split("://", 1)
    host = rest.split("/", 1)[0]
    return f"{scheme}://{host}" if scheme and host else ""


def _absolute_icon(url: str, source: str) -> str:
    value = (url or "").strip()
    if not value or value.startswith("data:") or "://" in value:
        return value
    if value.startswith("//"):
        scheme = source.split(":", 1)[0] if "://" in source else "https"
        return f"{scheme}:{value}"
    return urljoin(source, value) if "://" in source else value


def favicon_candidates(feed: dict) -> list[str]:
    """Return one shared favicon path plus source-specific and local fallbacks."""
    source = feed.get("source", "")
    dom = domain_of(source)
    origin = origin_of(source)
    root_guess = f"{origin}/favicon.ico" if origin else ""
    supplied = [
        _absolute_icon(feed.get("icon", ""), source),
        _absolute_icon(feed.get("logo", ""), source),
    ]

    # A source-specific asset (for example Wykop's PNG) is valuable and should
    # win. Generic root guesses and old third-party resolver URLs are demoted:
    # the managed Feedseek endpoint can validate/fallback them server-side.
    preferred = [
        value
        for value in supplied
        if value
        and value != root_guess
        and "google.com/s2/favicons" not in value
        and "icons.duckduckgo.com/ip3/" not in value
    ]
    candidates = list(preferred)
    if dom:
        candidates.append(favicon_proxy(dom, sz=64))
    candidates.extend(value for value in supplied if value)
    candidates.append(FAVICON_SVG)

    unique = []
    for candidate in candidates:
        if candidate and candidate not in unique:
            unique.append(candidate)
    return unique


def relative_time(dt: datetime | None) -> str:
    if dt is None:
        return "unknown"
    delta = datetime.now(timezone.utc) - dt
    secs = int(delta.total_seconds())
    if secs < 0:
        return "just now"
    if secs < 3600:
        m = secs // 60
        return "just now" if m < 1 else f"{m} min ago"
    if secs < 86400:
        return f"{secs // 3600}h ago"
    days = secs // 86400
    return "1 day ago" if days == 1 else f"{days} days ago"


def short_name(path: Path) -> str:
    """feeds/feed_reuters.xml -> 'reuters' (the editable registry key)."""
    stem = path.stem
    return stem[len("feed_"):] if stem.startswith("feed_") else stem


def public_xml(feed: dict) -> str:
    """feed_reuters.xml -> reuters.xml: short Pages name."""
    return f"{public_feed_name(short_name(Path(str(feed['filename']))))}.xml"


def public_json(feed: dict) -> str:
    return Path(public_xml(feed)).with_suffix(".json").name


def load_selection() -> list[tuple[str, str]] | None:
    """Read the ordered public feed selection from ``feeds.yaml``."""
    return load_published_feeds()


def collect_feeds() -> list[dict]:
    enabled = load_active_publication_keys()
    available = {
        short_name(path): path for path in FEEDS_DIR.glob("feed_*.xml")
        if short_name(path) in enabled
    }
    selection = load_selection()

    if selection is None:
        feeds = [parse_feed(p) for p in available.values()]
        feeds.sort(key=lambda f: f["title"].lower())
        return feeds

    feeds = []
    for name, override in selection:
        path = available.get(name)
        if path is None:
            print(f"  ! feeds.yaml published_feeds lists '{name}' but feeds/feed_{name}.xml is missing — skipping")
            continue
        info = parse_feed(path)
        if override:
            info["title"] = override
        feeds.append(info)
    return feeds


def collect_all_feeds(selected: list[dict]) -> list[dict]:
    """Curated selection first, then every other generated feed by title.

    Selection only curates the landing-page cards and OPML; every generated
    pair is still published and listed in machine-readable catalogs.
    """
    enabled = load_active_publication_keys()
    selected = [
        feed for feed in selected
        if short_name(Path(str(feed["filename"]))) in enabled
    ]
    chosen = {str(f["filename"]) for f in selected}
    rest = [
        parse_feed(path) for path in FEEDS_DIR.glob("feed_*.xml")
        if path.name not in chosen and short_name(path) in enabled
    ]
    rest.sort(key=lambda f: f["title"].lower())
    return selected + rest


def require_model_sidecars(feeds: list[dict]) -> None:
    """Require a valid Model Feed at each public JSON URL."""
    missing = [
        (FEEDS_DIR / str(feed["filename"])).with_suffix(".json").name
        for feed in feeds
        if not (FEEDS_DIR / str(feed["filename"])).with_suffix(".json").is_file()
    ]
    if missing:
        joined = ", ".join(missing)
        raise SystemExit(f"Missing required Model Feed(s): {joined}")
    for feed in feeds:
        path = (FEEDS_DIR / str(feed["filename"])).with_suffix(".json")
        result = validate_model_sidecar(path)
        if result["status"] != "OK":
            raise SystemExit(f"Invalid Model Feed {path.name}: {result["message"]}")


def render_card(feed: dict, base: str) -> str:
    url = base + public_xml(feed)
    model_url = base + public_json(feed)
    dom = domain_of(feed["source"])
    title = html.escape(feed["title"])
    # Fragment, not query: one indexable Reader URL instead of one duplicate per feed.
    reader_href = html.escape("reader/#" + urlencode({"feed": public_xml(feed)}), quote=True)
    subtitle = html.escape(feed["subtitle"]) or "&nbsp;"
    desc_id = "desc-" + str(feed["filename"])
    source_attr = html.escape(feed["source"], quote=True)
    candidates = favicon_candidates(feed)
    favicon = html.escape(FAVICON_SVG, quote=True)
    fallbacks = html.escape(json.dumps(candidates), quote=True)
    icon = (
        f'<img class="fav" src="{favicon}" data-fallbacks="{fallbacks}" '
        'alt="" loading="lazy" width="20" height="20">'
    )
    meta = f'{feed["entries"]} entries · updated {html.escape(relative_time(feed["updated"]))}'
    source_link = (
        f'<a class="src" href="{source_attr}" target="_blank" rel="noopener">{html.escape(dom)} ↗</a>'
        if feed["source"]
        else ""
    )

    return f"""      <article class="card" data-search="{html.escape((feed['title'] + ' ' + dom).lower(), quote=True)}">
        <header class="card__head">
          {icon}
          <div class="card__titles">
            <h2 class="card__title"><a href="{reader_href}">{title}</a></h2>
            {source_link}
          </div>
        </header>
        <div class="card__desc">
          <p class="card__sub" id="{desc_id}" tabindex="-1">{subtitle}</p>
          <button class="card__more" type="button" data-expand-desc aria-expanded="false" aria-controls="{desc_id}" aria-label="Expand description" hidden>more…</button>
        </div>
        <footer class="card__foot">
          <span class="card__meta">{meta}</span>
          <span class="card__actions">
            <a class="btn" href="{html.escape(url, quote=True)}">Subscribe</a>
            <a class="btn btn--ghost" data-model-feed href="{html.escape(model_url, quote=True)}">Model JSON</a>
            <button class="btn btn--ghost btn--copy" type="button" aria-label="Copy URL" title="Copy URL" data-copy="{html.escape(url, quote=True)}">
              <svg class="copy-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><rect x="8" y="8" width="12" height="12" rx="2"/><path d="M16 8V6a2 2 0 0 0-2-2H6a2 2 0 0 0-2 2v8a2 2 0 0 0 2 2h2"/></svg>
              <svg class="copied-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><path d="m5 12 4 4L19 6"/></svg>
            </button>
            <span class="copy-status" role="status"></span>
          </span>
        </footer>
      </article>"""


def render_autodiscovery(feeds: list[dict], base: str) -> str:
    lines = []
    for f in feeds:
        href = html.escape(base + public_xml(f), quote=True)
        title = html.escape(f["title"], quote=True)
        mime = "application/rss+xml" if f.get("format") == "rss" else "application/atom+xml"
        lines.append(
            f'  <link rel="alternate" type="{mime}" '
            f'title="{title}" href="{href}">'
        )
        json_href = html.escape(base + public_json(f), quote=True)
        lines.append(
            '  <link rel="alternate" type="application/json" '
            f'title="{title} (Model Feed)" href="{json_href}">'
        )
    return "\n".join(lines)



def build_model_feed_catalog(feeds: list[dict], base: str) -> str:
    """Small public link manifest covering every published feed pair.

    Contains URLs and provenance only, never copied article bodies. The published
    Model Feeds remain the sole source of article content.
    """
    entries = []
    for feed in feeds:
        filename = str(feed["filename"])
        updated = feed.get("updated")
        updated_at = (
            updated.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
            if isinstance(updated, datetime)
            else None
        )
        entries.append({
            "key": short_name(Path(filename)),
            "title": str(feed["title"]),
            "description": str(feed.get("subtitle") or ""),
            "source_url": str(feed.get("source") or ""),
            "feed_url": base + public_xml(feed),
            "model_feed_url": base + public_json(feed),
            "entry_count": int(feed.get("entries") or 0),
            "updated_at": updated_at,
        })
    return json.dumps({
        "format": "feedseek-model-feed-catalog",
        "version": 1,
        "site_url": base,
        "feed_count": len(entries),
        "feeds": entries,
    }, ensure_ascii=False, indent=2) + "\n"


def build_agent_catalog(base: str) -> dict:
    """ARD v0.91 and AI Catalog v1.0 share one generated manifest."""
    page_base = search_page_base(base)
    return {
        "specVersion": "0.9",
        "host": {
            "displayName": "Feedseek",
            "identifier": "rss.bartek.lol",
            "documentationUrl": "https://github.com/trvny/feedseek/blob/main/docs/agents.md",
        },
        "entries": [
            {
                "@context": "https://agenticresourcediscovery.org/context/v1",
                "identifier": "urn:air:rss.bartek.lol:mcp:feedseek",
                "displayName": "Feedseek remote MCP",
                "type": "application/mcp-server-card+json",
                "url": page_base + ".well-known/mcp/server-card.json",
                "description": "Read-only remote MCP tools for feed discovery, recent-item search, digests and article fetch.",
                "capabilities": ["list_feeds", "search", "fetch", "recent"],
                "representativeQueries": [
                    "Find recent articles about AI in Feedseek",
                    "Search JBZD memes and fetch the matching entries",
                    "List all available sources and their published feed URLs",
                ],
            },
            {
                "@context": "https://agenticresourcediscovery.org/context/v1",
                "identifier": "urn:air:rss.bartek.lol:catalog:model-feeds",
                "displayName": "Feedseek Model Feed registry",
                "type": "application/json",
                "url": page_base + "model-feeds.json",
                "description": "Complete public source registry with links to stable JSON Model Feed histories.",
                "capabilities": ["feed-discovery", "model-feeds"],
                "representativeQueries": [
                    "Which feeds can I subscribe to through Feedseek?",
                    "Where is the full JSON history of a Feedseek source?",
                ],
            },
        ],
    }


def build_mcp_server_card() -> dict:
    """Static connectivity only. Runtime tools remain discoverable over MCP."""
    path = ROOT / "feeds-proxy" / "src" / "server-card.json"
    return json.loads(path.read_text(encoding="utf-8"))


def build_public_openapi() -> dict:
    """Describe the public read-only API and Model Feed URLs."""
    feed_entry = {
        "type": "object",
        "required": ["key", "title", "description", "source_url", "feed_url",
                     "model_feed_url", "entry_count", "updated_at"],
        "properties": {
            "key": {"type": "string"}, "title": {"type": "string"},
            "description": {"type": "string"}, "source_url": {"type": "string", "format": "uri"},
            "feed_url": {"type": "string", "format": "uri"},
            "model_feed_url": {"type": "string", "format": "uri"},
            "entry_count": {"type": "integer"},
            "updated_at": {"type": ["string", "null"]},
        },
    }
    indexed_entry = {
        "type": "object",
        "required": ["id", "title", "url", "summary", "source", "source_key",
                     "text_kind", "published_at", "modified_at", "tags"],
        "properties": {
            "id": {"type": "string"}, "title": {"type": "string"},
            "url": {"type": "string", "format": "uri"},
            "summary": {"type": "string"}, "source": {"type": "string"},
            "source_key": {"type": "string"}, "text_kind": {"type": ["string", "null"]},
            "published_at": {"type": ["string", "null"]},
            "modified_at": {"type": ["string", "null"]},
            "tags": {"type": "array", "items": {"type": "string"}},
        },
    }
    model_item = {
        "type": "object",
        "required": ["id", "title", "url", "summary", "text_kind",
                     "date_published", "date_modified", "image"],
        "properties": {
            "id": {"type": "string"}, "title": {"type": "string"},
            "url": {"type": ["string", "null"]},
            "summary": {"type": "string", "maxLength": 500},
            "text_kind": {"type": "string"},
            "date_published": {"type": ["string", "null"]},
            "date_modified": {"type": ["string", "null"]},
            "image": {"type": ["string", "null"]},
        },
    }
    feed_page = {
        "type": "object", "required": ["count", "next_offset", "feeds"],
        "properties": {
            "count": {"type": "integer"}, "next_offset": {"type": ["integer", "null"]},
            "feeds": {"type": "array", "items": feed_entry},
        },
    }
    recent_page = {
        "type": "object",
        "required": ["indexed_from", "truncated", "skipped_sources", "count", "entries"],
        "properties": {
            "indexed_from": {"type": ["string", "null"]},
            "truncated": {"type": "boolean"},
            "skipped_sources": {"type": "array", "items": {"type": "string"}},
            "count": {"type": "integer"},
            "entries": {"type": "array", "items": indexed_entry},
        },
    }
    full_entry = {
        "type": "object",
        "required": ["id", "title", "url", "text", "metadata"],
        "properties": {
            "id": {"type": "string"}, "title": {"type": "string"},
            "url": {"type": "string", "format": "uri"}, "text": {"type": "string"},
            "metadata": {
                "type": "object",
                "required": ["source", "source_key", "revision", "text_kind", "published_at",
                             "modified_at", "tags", "image"],
                "properties": {
                    "source": {"type": "string"}, "source_key": {"type": "string"},
                    "revision": {"type": ["string", "null"]},
                    "text_kind": {"type": ["string", "null"]},
                    "published_at": {"type": ["string", "null"]},
                    "modified_at": {"type": ["string", "null"]},
                    "tags": {"type": "array", "items": {"type": "string"}},
                    "image": {"type": ["string", "null"]},
                },
            },
        },
    }
    error_content = {
        "application/json": {
            "schema": {"type": "object", "required": ["error"], "properties": {"error": {"type": "string"}}},
        },
    }
    history_page = {
        "type": "object",
        "required": ["source_key", "title", "snapshot", "total", "next_offset", "items"],
        "properties": {
            "source_key": {"type": "string"}, "title": {"type": "string"},
            "snapshot": {"type": "string", "pattern": "^[0-9a-f]{64}$"},
            "total": {"type": "integer"},
            "next_offset": {"type": ["integer", "null"]},
            "items": {"type": "array", "items": model_item},
        },
    }
    return {
        "openapi": "3.1.0",
        "info": {
            "title": "Feedseek public Model Feed API",
            "version": "1.0.0",
            "description": "Read-only source discovery and published JSON Model Feed histories. "
                           "No authentication. Source keys come from model-feeds.json.",
        },
        "servers": [{"url": "https://rss.bartek.lol"}],
        "paths": {
            "/api/v1": {
                "get": {
                    "operationId": "describeFeedseekRestApi",
                    "summary": "Discover paginated public HTTP endpoints",
                    "responses": {"200": {
                        "description": "API endpoints",
                        "content": {"application/json": {"schema": {"type": "object"}}},
                    }},
                },
            },
            "/api/v1/feeds": {
                "get": {
                    "operationId": "listFeedsPage",
                    "summary": "Filter and paginate the published source catalog",
                    "parameters": [
                        {"name": "query", "in": "query", "schema": {"type": "string", "maxLength": 500}},
                        {"name": "limit", "in": "query", "schema": {"type": "integer", "minimum": 1, "maximum": 50}},
                        {"name": "offset", "in": "query", "schema": {"type": "integer", "minimum": 0, "maximum": 1000000}},
                    ],
                    "responses": {"200": {
                        "description": "Published feeds, current page and total",
                        "content": {"application/json": {"schema": feed_page}},
                    }},
                },
            },
            "/api/v1/recent": {
                "get": {
                    "operationId": "recentFeedseekEntries",
                    "summary": "Query recent entries without downloading the search index",
                    "parameters": [
                        {"name": "query", "in": "query", "schema": {"type": "string", "maxLength": 500}},
                        {"name": "since", "in": "query", "schema": {"type": "string", "format": "date-time"}},
                        {"name": "sources", "in": "query", "schema": {"type": "string"},
                         "description": "Comma-separated feed keys, max 20"},
                        {"name": "limit", "in": "query", "schema": {"type": "integer", "minimum": 1, "maximum": 100}},
                    ],
                    "responses": {"200": {
                        "description": "Recent normalized entries and coverage",
                        "content": {"application/json": {"schema": recent_page}},
                    }},
                },
            },
            "/api/v1/entry": {
                "get": {
                    "operationId": "getFeedseekEntry",
                    "summary": "Read an indexed entry and its best available text",
                    "parameters": [
                        {"name": "id", "in": "query", "required": True, "schema": {"type": "string"},
                         "description": "Opaque entry ID from the recent API or remote MCP."},
                    ],
                    "responses": {
                        "200": {"description": "Entry and source metadata",
                                "content": {"application/json": {"schema": full_entry}}},
                        "400": {"description": "Missing or invalid entry ID", "content": error_content},
                        "404": {"description": "Entry unavailable in the feed and index", "content": error_content},
                        "503": {"description": "Feed temporarily unavailable", "content": error_content},
                    },
                },
            },
            "/api/v1/feeds/{key}/items": {
                "get": {
                    "operationId": "getFeedseekItemsPage",
                    "summary": "Paginate compact entries from a full-history Model Feed",
                    "parameters": [
                        {"name": "key", "in": "path", "required": True, "schema": {"type": "string"}},
                        {"name": "limit", "in": "query", "schema": {"type": "integer", "minimum": 1, "maximum": 50}},
                        {"name": "offset", "in": "query", "schema": {"type": "integer", "minimum": 0, "maximum": 1000000}},
                        {"name": "snapshot", "in": "query",
                         "description": "SHA-256 snapshot returned by first page; required for offset > 0",
                         "schema": {"type": "string", "pattern": "^[0-9a-f]{64}$"}},
                    ],
                    "responses": {
                        "200": {"description": "Feed entries page with short text excerpts",
                                "content": {"application/json": {"schema": history_page}}},
                        "400": {"description": "Invalid pagination request"},
                        "404": {"description": "Unknown source key"},
                        "409": {"description": "Source changed; restart at offset 0"},
                    },
                },
            },
            "/model-feeds.json": {
                "get": {
                    "operationId": "listPublishedFeeds",
                    "summary": "List published Feedseek XML and JSON Model Feeds",
                    "responses": {"200": {
                        "description": "Feedseek source registry",
                        "content": {"application/json": {"schema": {"type": "object"}}},
                    }},
                },
            },
            "/{key}.json": {
                "get": {
                    "operationId": "getModelFeed",
                    "summary": "Read a published source's normalized JSON Model Feed",
                    "description": "Source keys from model-feeds.json are canonical; "
                                   "published legacy aliases may also resolve. "
                                   "Unknown keys return 404.",
                    "parameters": [{
                        "name": "key", "in": "path", "required": True,
                        "schema": {"type": "string"},
                        "description": "Published key from the source registry",
                    }],
                    "responses": {
                        "200": {"description": "Feedseek Model Feed",
                                "content": {"application/json": {"schema": {"type": "object"}}}},
                        "404": {"description": "No published Model Feed for this key"},
                    },
                },
            },
        },
    }


def build_api_catalog() -> dict:
    """RFC 9727 Linkset; status checks Worker and published catalog only."""
    return {"linkset": [{
        "anchor": "https://rss.bartek.lol/model-feeds.json",
        "service-desc": [{
            "href": "https://rss.bartek.lol/openapi.json",
            "type": "application/json",
        }],
        "service-doc": [{
            "href": "https://github.com/trvny/feedseek/blob/main/docs/agents.md",
            "type": "text/html",
        }],
        "status": [{
            "href": "https://rss.bartek.lol/health",
            "type": "application/json",
        }],
    }]}


def build_skill_index(skill_data: bytes) -> dict:
    """Single real Agent Skill. Hash exactly the bytes published as SKILL.md."""
    return {
        "$schema": "https://schemas.agentskills.io/discovery/0.2.0/schema.json",
        "skills": [{
            "name": "feedseek-discovery",
            "type": "skill-md",
            "description": "Discover Feedseek RSS and JSON Model Feeds, search recent entries with public MCP tools, and fetch full articles.",
            "url": "/.well-known/agent-skills/feedseek-discovery/SKILL.md",
            "digest": "sha256:" + hashlib.sha256(skill_data).hexdigest(),
        }],
    }


def build_index(feeds: list[dict], base: str) -> str:
    reader_badges = "https://cdn.jsdelivr.net/gh/travnie/.github@b4036fe93477223673ef8ecc0e5d66a00b677598/assets/badges"
    page_base = search_page_base(base)
    count = len(feeds)
    cards = "\n".join(render_card(f, base) for f in feeds)
    autodiscovery = render_autodiscovery(feeds, base)
    icon_version = hashlib.sha256((SITE_DIR / "reader-fetch.js").read_bytes()).hexdigest()[:12]
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    desc = (
        f"{count} self-updating, enhanced Atom/RSS feeds with LLM-friendly JSON Model Feeds, "
        "built from native feeds, APIs and the web, "
        "regenerated every 3 hours."
    )
    schema = json.dumps(
        {
            "@context": "https://schema.org",
            "@type": "WebSite",
            "name": "Feedseek",
            "url": page_base,
            "creator": {"@id": "https://bartek.lol/#creator"},
            "isPartOf": {"@id": "https://bartek.lol/#website"},
            "isBasedOn": "https://github.com/trvny/feedseek",
            "description": desc,
            "inLanguage": "en",
            "potentialAction": {
                "@type": "ReadAction",
                "target": page_base + "reader/",
            },
            "mainEntity": {
                "@type": "ItemList",
                "name": "Curated Feedseek feeds",
                "numberOfItems": count,
                "itemListElement": [
                    {
                        "@type": "ListItem",
                        "position": index,
                        "name": str(feed["title"]),
                        "url": base + public_xml(feed),
                    }
                    for index, feed in enumerate(feeds, 1)
                ],
            },
        },
        ensure_ascii=False,
        separators=(",", ":"),
    ).replace("<", "\\u003c")

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Feedseek | RSS, Atom &amp; JSON Model Feed directory</title>
  <meta name="description" content="{html.escape(desc, quote=True)}">
  <meta name="robots" content="index,follow,max-image-preview:large">
  <meta name="google-site-verification" content="xbXKq1w3ClpoMlxws6qobmZjpSmGVhi2xbrf7kwJV0s" />
  <meta name="msvalidate.01" content="23A368B2C5F4DF3471A67EA6CB057149" />
  <link rel="canonical" href="{html.escape(page_base, quote=True)}">
  <link rel="author" href="https://github.com/trvny">
  <link rel="alternate" type="text/markdown" href="{html.escape(base + "index.md", quote=True)}" title="Feedseek Markdown">
  <link rel="alternate" type="text/plain" href="{html.escape(base + "llms.txt", quote=True)}" title="Feedseek llms.txt">
  <link rel="alternate" type="application/json" href="{html.escape(base + "model-feeds.json", quote=True)}" title="Feedseek Model Feed catalog">
  <link rel="ard" type="application/ard+json" href="{html.escape(page_base + ".well-known/ard.json", quote=True)}">
  <link rel="describedby" href="{html.escape(base + "llms.txt", quote=True)}" title="Feedseek llms.txt">
{ICON_LINKS}
  <meta property="og:type" content="website">
  <meta property="og:site_name" content="Feedseek">
  <meta property="og:locale" content="en_US">
  <meta property="og:title" content="Feedseek | RSS, Atom &amp; JSON Model Feed directory">
  <meta property="og:description" content="{html.escape(desc, quote=True)}">
  <meta property="og:url" content="{html.escape(page_base, quote=True)}">
  <meta property="og:image" content="{html.escape(base + "icons/android-chrome-512x512.png", quote=True)}">
  <meta property="og:image:alt" content="Feedseek icon">
  <meta name="twitter:card" content="summary">
  <meta name="twitter:title" content="Feedseek | RSS, Atom &amp; JSON Model Feed directory">
  <meta name="twitter:description" content="{html.escape(desc, quote=True)}">
  <meta name="twitter:image" content="{html.escape(base + "icons/android-chrome-512x512.png", quote=True)}">
{autodiscovery}
  <script type="application/ld+json">{schema}</script>
  <link rel="preconnect" href="https://fonts.googleapis.com">
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
  <link href="https://fonts.googleapis.com/css2?family=Fraunces:ital,opsz,wght@0,9..144,400;0,9..144,600;0,9..144,900;1,9..144,500&family=IBM+Plex+Mono:wght@400;500;600&display=swap" rel="stylesheet">
  <style>
    :root {{
      --paper: #f3efe6;
      --paper-2: #ece6d8;
      --ink: #1d1916;
      --ink-soft: #5b524a;
      --accent: #d8412f;
      --accent-deep: #a52c1f;
      --line: #d8d0bf;
      --card: #fbf8f1;
      --radius: 4px;
    }}
    * {{ box-sizing: border-box; }}
    html {{ -webkit-text-size-adjust: 100%; }}
    body {{
      margin: 0;
      background: var(--paper);
      background-image:
        radial-gradient(circle at 12% 18%, rgba(216,65,47,.06), transparent 40%),
        radial-gradient(circle at 88% 8%, rgba(29,25,22,.05), transparent 38%);
      color: var(--ink);
      font-family: "Fraunces", Georgia, serif;
      line-height: 1.5;
      -webkit-font-smoothing: antialiased;
    }}
    .wrap {{ max-width: 1800px; margin: 0 auto; padding: clamp(28px, 6vw, 72px) clamp(20px, 4vw, 56px) 80px; }}

    .kicker {{
      font-family: "IBM Plex Mono", monospace;
      font-size: 12px; letter-spacing: .18em; text-transform: uppercase;
      color: var(--accent-deep); margin: 0 0 18px;
      display: flex; align-items: center; gap: 10px;
    }}
    .kicker::before {{ content: ""; width: 34px; height: 2px; background: var(--accent); display: inline-block; }}

    h1 {{
      font-family: "Fraunces", serif; font-weight: 900;
      font-size: clamp(48px, 11vw, 116px); line-height: .92;
      letter-spacing: -.02em; margin: 0; font-optical-sizing: auto;
    }}
    h1 em {{ font-style: italic; color: var(--accent); font-weight: 500; }}
    .lede {{
      max-width: 56ch; margin: 22px 0 0; font-size: clamp(16px, 2.2vw, 20px);
      color: var(--ink-soft);
    }}

    .toolbar {{
      display: flex; flex-wrap: wrap; align-items: baseline; gap: 14px 22px;
      margin: 40px 0 26px; padding-bottom: 18px; border-bottom: 2px solid var(--ink);
    }}
    .count {{ font-family: "IBM Plex Mono", monospace; font-size: 13px; letter-spacing: .04em; color: var(--ink-soft); }}
    .count b {{ color: var(--ink); }}
    .search {{
      margin-left: auto; flex: 1 1 240px; max-width: 340px;
      font-family: "IBM Plex Mono", monospace; font-size: 14px;
      padding: 9px 14px; border: 1.5px solid var(--line); border-radius: var(--radius);
      background: var(--card); color: var(--ink); outline: none; transition: border-color .15s;
    }}
    .search:focus {{ border-color: var(--accent); }}
    .search::placeholder {{ color: #a59a8c; }}

    .grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(min(260px, 100%), 1fr)); gap: 16px; align-items: stretch; }}

    .card {{
      min-height: 270px;
      background: var(--card); border: 1px solid var(--line); border-radius: var(--radius);
      padding: 20px 20px 16px; display: flex; flex-direction: column; gap: 12px;
      position: relative; transition: transform .14s ease, box-shadow .14s ease, border-color .14s;
    }}
    .card:hover {{ transform: translateY(-2px); box-shadow: 6px 6px 0 rgba(29,25,22,.08); border-color: var(--ink); }}
    .card__head {{ display: flex; gap: 12px; align-items: flex-start; min-height: 50px; }}
    .fav {{ width: 20px; height: 20px; object-fit: contain; border-radius: 4px; flex: none; margin-top: 4px; background: var(--paper-2); }}
    .card__titles {{ min-width: 0; }}
    .card__title a {{ color: inherit; text-decoration: none; }}
    .card__title a:hover, .card__title a:focus-visible {{ color: var(--accent); text-decoration: underline; }}
    .card__title {{ font-size: 21px; font-weight: 600; line-height: 1.12; margin: 0; letter-spacing: -.01em; }}
    .src {{
      font-family: "IBM Plex Mono", monospace; font-size: 11.5px; letter-spacing: .02em;
      color: var(--ink-soft); text-decoration: none; word-break: break-all;
    }}
    .src:hover {{ color: var(--accent); }}
    .card__desc {{
      position: relative; flex: 1 0 4.35em; min-height: 4.35em; max-height: 4.35em;
      transition: min-height .16s ease, max-height .16s ease;
    }}
    .card__desc.is-expanded {{ min-height: 8.7em; max-height: 8.7em; }}
    .card__sub {{
      height: 100%; margin: 0; font-size: 15px; line-height: 1.45; color: var(--ink-soft);
      overflow: hidden;
    }}
    .card__desc.is-expandable:not(.is-expanded) .card__sub {{ padding-right: 52px; }}
    .card__desc.is-expanded .card__sub {{ overflow-y: auto; padding-right: 6px; padding-bottom: 1.5em; scrollbar-width: thin; }}
    .card__more {{
      position: absolute; right: 0; bottom: 0; border: 0; padding: 1px 0 1px 24px;
      background: linear-gradient(90deg, transparent, var(--card) 28%);
      color: var(--accent-deep); font-family: "IBM Plex Mono", monospace; font-size: 10.5px;
      cursor: pointer;
    }}
    .card__more[hidden] {{ display: none; }}
    .card__more:hover {{ color: var(--accent); text-decoration: underline; }}
    .card__foot {{
      display: flex; flex-wrap: wrap; align-items: center; gap: 10px;
      margin-top: 2px; padding-top: 13px; border-top: 1px dashed var(--line);
    }}
    .card__meta {{ font-family: "IBM Plex Mono", monospace; font-size: 11px; color: var(--ink-soft); letter-spacing: .02em; }}
    .card__actions {{ margin-left: auto; display: flex; flex-wrap: wrap; gap: 6px; white-space: nowrap; }}
    .card__actions .btn {{ padding-inline: 7px; }}
    .card__actions .btn--copy {{ display: grid; place-items: center; min-width: 32px; min-height: 32px; padding: 0; }}
    .btn--copy svg {{ width: 16px; height: 16px; }}
    .btn--copy .copied-icon, .btn--copy.copied .copy-icon {{ display: none; }}
    .btn--copy.copied .copied-icon {{ display: block; }}
    .copy-status {{ position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); }}
    .btn {{
      font-family: "IBM Plex Mono", monospace; font-size: 12px; font-weight: 500;
      padding: 6px 12px; border-radius: var(--radius); text-decoration: none; cursor: pointer;
      border: 1.5px solid var(--accent); background: var(--accent); color: #fff; transition: .14s;
    }}
    .btn:hover {{ background: var(--accent-deep); border-color: var(--accent-deep); }}
    .btn--ghost {{ background: transparent; color: var(--accent-deep); }}
    .btn--ghost:hover {{ background: var(--accent); color: #fff; border-color: var(--accent); }}
    .btn--ghost.copied {{ background: var(--ink); border-color: var(--ink); color: #fff; }}

    .empty {{ font-family: "IBM Plex Mono", monospace; color: var(--ink-soft); padding: 40px 0; }}

    .answer-guide {{
      margin-top: 30px; padding: 16px 20px; background: var(--card);
      border: 1px solid var(--line); border-radius: var(--radius);
    }}
    .answer-guide summary {{ cursor: pointer; font-weight: 600; color: var(--ink); }}
    .answer-guide[open] summary {{ margin-bottom: 12px; }}
    .answer-guide h2 {{ margin: 14px 0 4px; font-size: 14px; }}
    .answer-guide p {{ margin: 0 0 12px; font-size: 13px; line-height: 1.6; color: var(--ink-soft); }}
    .answer-guide a {{ color: var(--accent-deep); }}
    .answer-guide .opml-readers {{ display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }}
    .opml-readers img {{ display: block; }}
    footer.site {{
      margin-top: 56px; padding-top: 22px; border-top: 2px solid var(--ink);
      font-family: "IBM Plex Mono", monospace; font-size: 12.5px; color: var(--ink-soft);
      display: flex; flex-wrap: wrap; gap: 8px 18px; justify-content: space-between;
    }}
    footer.site a {{ color: var(--accent-deep); text-decoration: none; }}
    footer.site a:hover {{ text-decoration: underline; }}
    footer.site .google-favorites {{
      display: inline-flex; align-items: center; gap: 7px; min-height: 36px;
      padding: 4px 10px; border: 1px solid var(--ink-soft); border-radius: 4px;
      color: var(--ink); line-height: 1.35;
    }}
    footer.site .google-favorites svg {{ flex: none; color: var(--accent-deep); }}
    footer.site .google-favorites:hover {{ background: var(--paper-2); border-color: var(--accent-deep); text-decoration: none; }}
    footer.site .google-favorites:focus-visible {{ outline: 2px solid var(--accent-deep); outline-offset: 3px; }}
    @media (pointer: coarse) {{ footer.site .google-favorites {{ min-height: 44px; }} }}

    @media (max-width: 520px) {{
      .toolbar {{ flex-direction: column; align-items: stretch; }}
      .search {{ margin-left: 0; max-width: none; flex: 0 0 auto; }}
      .card__actions {{ margin-left: 0; }}
    }}
  </style>
  <!-- Third-party WebMCP layer, updated remotely by its vendor. It shares this origin with the Reader,
       so it can read the visitor's stored subscriptions. -->
  <script src="https://cdn.nekuda.ai/v1/nekuda/snippet.js" data-domain="dom-8g5340bqbsha"
          data-api="https://api.nekuda.ai" async></script>
</head>
<body>
  <main class="wrap">
    <p class="kicker">Auto-generated · rebuilt every 3 hours</p>
    <h1>Feeds<em>.</em></h1>
    <p class="lede">{html.escape(desc)}</p>

    <div class="toolbar">
      <span class="count"><b id="shown">{count}</b> / {count} feeds</span>
      <a class="btn" href="reader/">Open Reader ↗</a>
      <input id="search" class="search" type="search" placeholder="filter feeds…" autocomplete="off" aria-label="Filter feeds">
    </div>

    <section class="grid" id="grid">
{cards}
    </section>
    <p class="empty" id="empty" hidden>No feeds match that filter.</p>

    <details class="answer-guide" id="about-feedseek">
      <summary>About Feedseek · feeds, updates and subscriptions</summary>
      <h2>What does Feedseek publish?</h2>
      <p>Feedseek normalizes and enriches Atom/RSS feeds from existing feeds, public APIs and web sources. Each published XML feed also has one compact JSON Model Feed with normalized plaintext for LLMs and agents. <a href="model-feeds.json">Browse the JSON catalog</a>.</p>
      <h2>How often are the feeds updated?</h2>
      <p>Published feeds are regenerated every three hours. Individual entries retain their source meaning and stable identities; an upstream feed may be normalized rather than copied unchanged.</p>
      <h2>How can AI agents access Feedseek?</h2>
      <p>Use the <a href="model-feeds.json">complete JSON catalog</a> to find direct source URLs and full published Model Feed history; use the <a href="https://github.com/trvny/feedseek/blob/main/docs/agents.md">agent guide</a> for browser WebMCP and remote MCP search over recent entries. The <a href="llms.txt">LLM directory</a> lists all published feeds, not just the curated cards above.</p>
      <h2>How can I follow the feeds?</h2>
      <p>Use a feed URL with any compatible RSS/Atom reader, <a href="subscriptions.opml">import the OPML directory</a>, or open the <a href="reader/">browser Reader</a>. <a href="https://github.com/trvny/feedseek">See how Feedseek works</a>.</p>
      <p class="opml-readers">
        <span>OPML import in self-hosted readers</span>
        <a href="https://freshrss.github.io/FreshRSS/en/users/04_Subscriptions.html#import"><img src="{reader_badges}/selfhst-freshrss.svg" alt="FreshRSS import guide" width="121" height="28" loading="lazy" referrerpolicy="no-referrer"></a>
        <a href="https://miniflux.app/docs/migration.html#opml-import"><img src="{reader_badges}/selfhst-miniflux.svg" alt="Miniflux import guide" width="111" height="28" loading="lazy" referrerpolicy="no-referrer"></a>
      </p>
      <p>Icons by <a href="https://selfh.st/icons/">selfh.st</a> · <a href="https://creativecommons.org/licenses/by/4.0/">CC BY 4.0</a> · composed into badges.</p>
    </details>

    <footer class="site">
      <span>Last build: {now}</span>
      <span>Source &amp; how it works · <a href="https://github.com/trvny/feedseek">github.com/trvny/feedseek</a></span>
      <span><a href="https://bartek.lol/">travny ↗</a></span>
      <a class="google-favorites" href="https://www.google.com/preferences/favorites?q=rss.bartek.lol" rel="noreferrer"><svg aria-hidden="true" focusable="false" width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linejoin="round"><path d="m12 3 2.8 5.7 6.3.9-4.6 4.5 1.1 6.3L12 17.4l-5.6 3 1.1-6.3L3 9.6l6.2-.9L12 3Z"/></svg><span>Add to favorites on Google</span></a>
    </footer>
  </main>

  <script src="reader-fetch.js?v={icon_version}"></script>
  <script>
    const search = document.getElementById('search');
    const cards = Array.from(document.querySelectorAll('.card'));
    const shown = document.getElementById('shown');
    const empty = document.getElementById('empty');
    const descriptions = Array.from(document.querySelectorAll('.card__desc'));
    const refreshDescriptionToggles = () => {{
      descriptions.forEach(container => {{
        const card = container.closest('.card');
        if (card?.hidden || container.classList.contains('is-expanded')) return;
        const text = container.querySelector('.card__sub');
        const toggle = container.querySelector('[data-expand-desc]');
        if (!text || !toggle) return;
        const overflow = text.scrollHeight > text.clientHeight + 1;
        container.classList.toggle('is-expandable', overflow);
        toggle.hidden = !overflow;
      }});
    }};
    requestAnimationFrame(refreshDescriptionToggles);
    window.addEventListener('resize', () => requestAnimationFrame(refreshDescriptionToggles));
    search.addEventListener('input', () => {{
      const q = search.value.trim().toLowerCase();
      let n = 0;
      cards.forEach(c => {{
        const hit = !q || c.dataset.search.includes(q);
        c.hidden = !hit;
        if (hit) n++;
      }});
      shown.textContent = n;
      empty.hidden = n !== 0;
      requestAnimationFrame(refreshDescriptionToggles);
    }});
    document.querySelectorAll('.fav[data-fallbacks]').forEach(image => {{
      const candidates = JSON.parse(image.dataset.fallbacks || '[]');
      window.FeedseekReaderUtils?.loadFavicon?.(image, candidates, image.getAttribute('src'));
    }});
    const copyTimers = new WeakMap();
    document.addEventListener('click', async (e) => {{
      const expand = e.target.closest('[data-expand-desc]');
      if (expand) {{
        const container = expand.closest('.card__desc');
        const text = container?.querySelector('.card__sub');
        if (!container || !text) return;
        const expanded = !container.classList.contains('is-expanded');
        container.classList.toggle('is-expanded', expanded);
        expand.setAttribute('aria-expanded', String(expanded));
        expand.setAttribute('aria-label', expanded ? 'Collapse description' : 'Expand description');
        expand.textContent = expanded ? 'less' : 'more…';
        text.tabIndex = expanded ? 0 : -1;
        if (expanded) {{
          text.focus({{ preventScroll: true }});
        }} else {{
          text.scrollTop = 0;
          expand.focus({{ preventScroll: true }});
          requestAnimationFrame(refreshDescriptionToggles);
        }}
        return;
      }}
      const btn = e.target.closest('[data-copy]');
      if (!btn) return;
      try {{
        await navigator.clipboard.writeText(btn.dataset.copy);
      }} catch (_) {{
        window.prompt('Copy this feed URL:', btn.dataset.copy);
        return;
      }}
      const status = btn.closest('.card__actions')?.querySelector('.copy-status');
      clearTimeout(copyTimers.get(btn));
      btn.classList.add('copied');
      if (status) status.textContent = 'Feed URL copied';
      copyTimers.set(btn, setTimeout(() => {{
        btn.classList.remove('copied');
        if (status) status.textContent = '';
      }}, 1400));
    }});
  </script>
  <script src="webmcp.js"></script>
</body>
</html>
"""


def sitemap_urls(base: str) -> list[str]:
    """Canonical indexable page URLs."""
    page_base = search_page_base(base)
    return [page_base, page_base + "reader/"]


def build_sitemap(base: str, feeds: list[dict] | None = None) -> str:
    # HTML pages only. Feed XML/JSON never index as pages; agents find them via
    # llms.txt / model-feeds.json / <link rel="alternate">.
    # lastmod is page modification time, not sitemap generation time. The
    # index renders feed cards, so its newest displayed feed update is a real
    # content timestamp. The Reader is a static template (base/alias/asset
    # substitutions only) with no determinable content timestamp: omit it.
    stamps = [
        feed["updated"].astimezone(timezone.utc)
        for feed in feeds or []
        if isinstance(feed.get("updated"), datetime)
    ]
    index_stamp = (
        max(stamps).isoformat(timespec="seconds").replace("+00:00", "Z")
        if stamps else None
    )
    urls = []
    for url in sitemap_urls(base):
        lastmod = (
            f"<lastmod>{html.escape(index_stamp)}</lastmod>"
            if index_stamp and not url.endswith("/reader/") else ""
        )
        urls.append(f"  <url><loc>{html.escape(url)}</loc>{lastmod}</url>")
    body = "\n".join(urls)
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        f"{body}\n"
        "</urlset>\n"
    )


def build_robots(base: str) -> str:
    page_base = search_page_base(base)
    return (
        "# AI crawlers and user-triggered fetchers explicitly welcome.\n"
        "User-agent: GPTBot\n"
        "User-agent: OAI-SearchBot\n"
        "User-agent: OAI-AdsBot\n"
        "User-agent: ChatGPT-User\n"
        "User-agent: anthropic-ai\n"
        "User-agent: ClaudeBot\n"
        "User-agent: Claude-SearchBot\n"
        "User-agent: Claude-User\n"
        "User-agent: Claude-Agent\n"
        "User-agent: Claude-Web\n"
        "User-agent: PerplexityBot\n"
        "User-agent: Perplexity-User\n"
        "User-agent: MistralAI-Index\n"
        "User-agent: MistralAI-Training\n"
        "User-agent: MistralAI-User\n"
        "User-agent: KimiBot\n"
        "User-agent: Kimi-SearchBot\n"
        "User-agent: Kimi-User\n"
        "User-agent: Meta-WebIndexer\n"
        "User-agent: Meta-ExternalFetcher\n"
        "User-agent: Meta-ExternalAgent\n"
        "User-agent: Meta-ExternalAds\n"
        "User-agent: facebookexternalhit\n"
        "User-agent: HatchFeed\n"
        "User-agent: Googlebot\n"
        "User-agent: Googlebot-News\n"
        "User-agent: Googlebot-Image\n"
        "User-agent: Googlebot-Video\n"
        "User-agent: Googlebot-Mobile\n"
        "User-agent: GoogleOther\n"
        "User-agent: GoogleOther-Image\n"
        "User-agent: GoogleOther-Video\n"
        "User-agent: Google-InspectionTool\n"
        "User-agent: Google-Extended\n"
        "User-agent: Google-Agent\n"
        "User-agent: APIs-Google\n"
        "User-agent: Applebot\n"
        "User-agent: Applebot-Extended\n"
        "User-agent: BingBot\n"
        "User-agent: DuckDuckBot\n"
        "User-agent: DuckAssistBot\n"
        "User-agent: YandexBot\n"
        "User-agent: YandexFavicons\n"
        "User-agent: QwantBot\n"
        "User-agent: SeznamBot\n"
        "User-agent: MojeekBot\n"
        "User-agent: SeekportBot\n"
        "User-agent: search.marginalia.nu\n"
        "User-agent: CCBot\n"
        "User-agent: SemanticScholarBot\n"
        "Content-Signal: ai-train=yes, search=yes, ai-input=yes\n"
        "Allow: /\n"
        "\n"
        "User-agent: *\n"
        "Content-Signal: ai-train=yes, search=yes, ai-input=yes\n"
        "Allow: /\n"
        f"Sitemap: {page_base}sitemap.xml\n"
    )


def build_opml(feeds: list[dict], base: str) -> str:
    stamp = datetime.now(timezone.utc).strftime("%a, %d %b %Y %H:%M:%S +0000")
    lines = [
        "<?xml version='1.0' encoding='utf-8'?>",
        '<opml version="2.0">',
        "  <head>",
        "    <title>trvny subscriptions</title>",
        f"    <dateModified>{stamp}</dateModified>",
        "  </head>",
        "  <body>",
    ]
    for feed in feeds:
        title = html.escape(feed["title"], quote=True)
        attrs = (
            f'type="rss" text="{title}" title="{title}" '
            f'xmlUrl="{html.escape(base + public_xml(feed), quote=True)}"'
        )
        if feed["source"]:
            attrs += f' htmlUrl="{html.escape(feed["source"], quote=True)}"'
        icon = _absolute_icon(
            str(feed.get("icon") or "").strip(),
            str(feed.get("source") or ""),
        )
        if icon:
            escaped_icon = html.escape(icon, quote=True)
            attrs += (
                f' icon="{escaped_icon}"'
                f' favicon="{escaped_icon}"'
                f' image="{escaped_icon}"'
            )
        lines.append(f"    <outline {attrs} />")
    lines += ["  </body>", "</opml>"]
    return "\n".join(lines) + "\n"


def markdown_inline(value: object) -> str:
    """Flatten untrusted feed metadata and escape Markdown inline syntax."""
    text = " ".join(str(value or "").split())
    for char in ("\\", "`", "*", "_", "[", "]", "(", ")", "<", ">"):
        text = text.replace(char, "\\" + char)
    return text


def llms_discovery(base: str) -> list[str]:
    return [
        "## Resources",
        "",
        "- [TRAVNY project hub](https://bartek.lol/): "
        "Canonical creator identity and related applications",
        f"- [Model Feed catalog (JSON)]({base}model-feeds.json): Compact source registry and direct Model Feed URLs for agents and apps",
        f"- [ARD discovery]({search_page_base(base)}.well-known/ard.json): Remote MCP Server Card and Model Feed capability index",
        "- [API catalog](https://rss.bartek.lol/.well-known/api-catalog): RFC 9727 Linkset of read-only HTTP APIs",
        f"- [OpenAPI]({search_page_base(base)}openapi.json): Public HTTP API contract",
        "- [Agent Skills index](https://rss.bartek.lol/.well-known/agent-skills/index.json): Verified Feedseek discovery skill",
        f"- [Curated feeds (OPML)]({base}subscriptions.opml): One-shot import of the curated landing-page feeds",
        f"- [Sitemap]({search_page_base(base)}sitemap.xml): HTML pages for search engines",
        f"- [Markdown directory]({base}index.md): LLM-friendly version of the directory page",
        f"- [Live reader]({base}reader/index.md): Markdown description of the browser Reader",
        f"- [Full LLM guide]({base}llms-full.txt): Complete site/feed documentation in one file",
        "- [Source & how it works](https://github.com/trvny/feedseek)",
        "",
        "## Agent access",
        "",
        "On browser hosts that implement WebMCP, both pages expose `list_feeds` for the complete published catalog. The feed directory also exposes `search_feeds` and `set_feed_filter`; the Reader exposes `read_visible_articles`, `set_source_filter`, `start_reader_refresh` and `open_article`.",
        "",
        "- [Remote MCP server](https://rss.bartek.lol/mcp): Read-only `list_feeds` for all published sources; `search`, `fetch` and `recent` for indexed entries from the last 14 days",
        "- [Model Feed JSON Schema](https://raw.githubusercontent.com/trvny/feedseek/main/docs/schemas/model-feed.v1.schema.json): Contract of every `feed_<name>.json`",
        "- [Agent guide](https://github.com/trvny/feedseek/blob/main/docs/agents.md): Which surface to use, limits and trust model",
        "",
    ]


def build_llms_txt(feeds: list[dict], base: str) -> str:
    """llmstxt.org file: a concise, LLM-readable directory of the site.

    Served at the site root (/llms.txt) per the spec's default location.
    """
    count = len(feeds)
    lines = [
        "# Feedseek",
        "",
        f"> Self-updating, enhanced Atom/RSS feeds with LLM-friendly JSON Model Feeds: "
        f"{count} feeds built from native feeds, APIs and the web, regenerated every 3 hours.",
        "",
        *llms_discovery(base),
        "## Feeds",
        "",
    ]
    for f in feeds:
        url = base + public_xml(f)
        desc = f["subtitle"] or f["source"]
        entry = f"- [{markdown_inline(f['title'])}]({url})"
        if desc:
            entry += f": {markdown_inline(desc)}"
        lines.append(entry)
        lines.append(f"  - [Model Feed (JSON)]({base}{public_json(f)})")
    lines.append("")
    return "\n".join(lines)


def build_index_markdown(feeds: list[dict], base: str) -> str:
    count = len(feeds)
    lines = [
        "# Feedseek",
        "",
        f"> Directory of {count} self-updating enhanced Atom/RSS feeds with LLM-friendly JSON Model Feeds.",
        "",
        "Feedseek improves and normalizes feeds from native feeds, APIs and web sources, then regenerates the public set every three hours.",
        "",
        "## Resources",
        "",
        f"- [Browser directory]({base})",
        f"- [Reader]({base}reader/)",
        f"- [Model Feed catalog (JSON)]({base}model-feeds.json)",
        f"- [Curated feeds as OPML]({base}subscriptions.opml)",
        f"- [Concise LLM guide]({base}llms.txt)",
        f"- [Full LLM guide]({base}llms-full.txt)",
        "- [Source](https://github.com/trvny/feedseek)",
        "",
        "## Published feeds",
        "",
    ]
    for feed in feeds:
        url = base + public_xml(feed)
        desc = feed["subtitle"] or feed["source"]
        entry = f"- [{markdown_inline(feed['title'])}]({url})"
        if desc:
            entry += f": {markdown_inline(desc)}"
        lines.append(entry)
    lines.append("")
    return "\n".join(lines)


def build_reader_markdown(base: str) -> str:
    return f"""# Feedseek Reader

> Browser reader for the feeds published by Feedseek.

The Reader is available at {base}reader/. It can refresh the published feed set, filter sources and open articles while keeping reader state in the browser.

## Agent access

On browser hosts implementing WebMCP, the Reader exposes `list_feeds` for the complete catalog, plus `read_visible_articles`, `set_source_filter`, `start_reader_refresh` and `open_article`.

## Links

- [Feed directory]({base}index.md)
- [Concise LLM guide]({base}llms.txt)
- [Full LLM guide]({base}llms-full.txt)
- [Source](https://github.com/trvny/feedseek)
"""


def build_llms_full(feeds: list[dict], base: str) -> str:
    count = len(feeds)
    lines = [
        "# Feedseek full documentation",
        "",
        f"Source: {base}",
        "",
        f"Description: Complete LLM-oriented guide to Feedseek and its {count} published feeds.",
        "",
        "## Feed directory",
        "",
        "Feedseek publishes enhanced Atom/RSS feeds with one LLM-friendly JSON Model Feed per XML feed, plus an OPML bundle and a browser Reader. Model Feeds contain normalized plaintext and explicit text-kind metadata for LLMs and agents. Sources may begin as native feeds, APIs or web pages; the project normalizes and improves them rather than treating an existing native feed as automatically final.",
        "",
        "## Reader",
        "",
        "The browser Reader consumes the public feed set and supports source filtering, refresh and article opening. WebMCP-capable browser hosts can expose the Reader's existing UI state through bounded tools.",
        "",
        *llms_discovery(base),
        "## Published feeds",
        "",
    ]
    for feed in feeds:
        url = base + public_xml(feed)
        json_url = base + public_json(feed)
        desc = feed["subtitle"] or feed["source"] or "Enhanced Feedseek feed"
        lines.extend([
            f"### {markdown_inline(feed['title'])}",
            "",
            f"- Feed: {url}",
            f"- LLM-friendly JSON Model Feed: {json_url}",
            f"- Description: {markdown_inline(desc)}",
            "",
        ])
    return "\n".join(lines)


def build_reader_html(base: str) -> str:
    reader_html = (SITE_DIR / "reader.html").read_text(encoding="utf-8")
    reader_html = reader_html.replace(GITHUB_PAGES_BASE, search_page_base(base))
    reader_html = reader_html.replace(CANONICAL_PAGE_BASE, search_page_base(base))
    reader_html = reader_html.replace("__FEEDSEEK_LEGACY_READER__", GITHUB_PAGES_BASE + "reader/")
    aliases = {key: name for key, name in load_public_names().items() if key != name}
    alias_script = (
        "<script>globalThis.FeedseekPublicNames = "
        + json.dumps(aliases, ensure_ascii=True, separators=(",", ":"))
        + ";</script>\n"
    )
    reader_html = reader_html.replace(
        '<script src="reader-cache.js"></script>',
        alias_script + '<script src="reader-cache.js"></script>', 1,
    )
    for url, asset in (
        ("reader-fetch.js", "reader-fetch.js"),
        ("reader-cache.js", "reader-cache.js"),
        ("reader.js", "reader.js"),
        ("../webmcp.js", "webmcp.js"),
    ):
        version = hashlib.sha256((SITE_DIR / asset).read_bytes()).hexdigest()[:12]
        reader_html = reader_html.replace(f'src="{url}"', f'src="{url}?v={version}"')
    return reader_html


def copy_reader_bundle(base: str) -> None:
    """Copy the Reader after root site assets have been assembled."""
    reader_out = OUT_DIR / "reader"
    reader_out.mkdir(exist_ok=True)
    (reader_out / "index.html").write_text(build_reader_html(base), encoding="utf-8")
    for source in ("reader-fetch.js", "reader-cache.js", "reader.js"):
        shutil.copy2(SITE_DIR / source, reader_out / source)
    (reader_out / "index.md").write_text(build_reader_markdown(base), encoding="utf-8")
    for name in ("favicon.svg", "favicon.ico", "site.webmanifest"):
        asset_source = OUT_DIR / name
        if asset_source.exists():
            shutil.copy2(asset_source, reader_out / name)
    shutil.copytree(OUT_DIR / "icons", reader_out / "icons", dirs_exist_ok=True)


def add_websub_links(xml: str, topic_url: str) -> str:
    """Advertise the public hub and canonical topic in a validated Atom/RSS document."""
    tree = parse_feed_xml(xml.encode("utf-8"), strip_ignorable=False)
    root = tree.getroot()
    if root.tag == ATOM + "feed":
        container = root
    elif root.tag == "rss":
        container = root.find("channel")
    else:
        raise ValueError("WebSub requires an Atom or RSS 2.0 document")
    if container is None:
        raise ValueError("RSS channel is missing")

    for rel, href in (("self", topic_url), ("hub", WEBSUB_HUB)):
        link = next(
            (node for node in container if node.tag == ATOM + "link" and node.get("rel") == rel),
            None,
        )
        if link is None:
            etree.SubElement(container, ATOM + "link", rel=rel, href=href)
        else:
            link.set("href", href)
    return etree.tostring(tree, encoding="unicode").rstrip() + "\n"


def copy_public_feed_pair(source: Path, destination: Path, base: str) -> None:
    """Stage Pages copies without changing the tracked XML/JSON pair.

    Canonical short names (reuters.xml/.json) plus legacy feed_* copies for
    existing subscribers; both carry the short canonical URLs.
    """
    raw_base = f"https://raw.githubusercontent.com/{REPO_SLUG}/main/feeds/"
    raw_xml = raw_base + source.name
    legacy_xml = source.name.removeprefix("feed_")
    short_xml = f"{public_feed_name(short_name(source))}.xml"
    public_xml_url = base + short_xml

    xml = source.read_text(encoding="utf-8")
    # Raw (retired), legacy Pages name, and generator canonical URL all rebase onto this deployment.
    for old_url in (
        raw_xml, base + source.name, base + legacy_xml,
        f"{PUBLIC_BASE}{legacy_xml}", f"{PUBLIC_BASE}{short_xml}",
        f"{GITHUB_PAGES_BASE}{source.name}", f"{GITHUB_PAGES_BASE}{legacy_xml}",
        f"{GITHUB_PAGES_BASE}{short_xml}",
    ):
        for old, new in (
            (f'href="{old_url}" rel="self"', f'href="{public_xml_url}" rel="self"'),
            (f'rel="self" href="{old_url}"', f'rel="self" href="{public_xml_url}"'),
        ):
            xml = xml.replace(old, new)

    if REPO_SLUG == "trvny/feedseek" and short_name(source) in WEBSUB_PILOT_KEYS:
        xml = add_websub_links(xml, public_xml_url)

    sibling = source.with_suffix(".json")
    model_feed = json.loads(sibling.read_text(encoding="utf-8"))
    if not isinstance(model_feed, dict):
        raise ValueError(f"{sibling.name}: expected object")
    short_json = Path(short_xml).with_suffix(".json").name
    model_feed["feed_url"] = base + short_json
    model_feed["source_feed"] = public_xml_url
    model_text = json.dumps(model_feed, ensure_ascii=False, separators=(",", ":")) + "\n"

    legacy_json = Path(legacy_xml).with_suffix(".json").name
    for xml_name, json_name in {
        (short_xml, short_json), (legacy_xml, legacy_json),
        (source.name, sibling.name),
    }:
        (destination / xml_name).write_text(xml, encoding="utf-8")
        (destination / json_name).write_text(model_text, encoding="utf-8")


def main() -> None:
    base = site_base_url()
    # feeds: curated cards + OPML. all_feeds: every published file and catalog.
    feeds = collect_feeds()
    all_feeds = collect_all_feeds(feeds)
    if not all_feeds:
        raise SystemExit("No feeds found in feeds/ — nothing to publish.")
    require_model_sidecars(all_feeds)
    clashes = sorted(
        public_xml(f) for f in all_feeds if Path(public_xml(f)).stem in RESERVED_PUBLIC_STEMS
    )
    if clashes:
        raise SystemExit(f"Feed names clash with site files: {', '.join(clashes)}")

    if OUT_DIR.exists():
        shutil.rmtree(OUT_DIR)
    OUT_DIR.mkdir(parents=True)

    for f in all_feeds:
        copy_public_feed_pair(FEEDS_DIR / f["filename"], OUT_DIR, base)

    # Publish real favicons for direct consumers.
    shutil.copy2(SITE_DIR / "81245951337e900395962c61557b6ac6.txt", OUT_DIR)
    svg_src = ASSETS_DIR / "favicon.svg"
    ico_src = ASSETS_DIR / "icons" / "favicon.ico"
    if svg_src.exists():
        shutil.copy2(svg_src, OUT_DIR / "favicon.svg")
    if ico_src.exists():
        shutil.copy2(ico_src, OUT_DIR / "favicon.ico")

    icons_out = OUT_DIR / "icons"
    icons_out.mkdir(exist_ok=True)
    for name in ICON_FILES:
        src = ASSETS_DIR / "icons" / name
        if src.exists():
            shutil.copy2(src, icons_out / name)

    (OUT_DIR / "site.webmanifest").write_text(WEBMANIFEST, encoding="utf-8")
    shutil.copy2(SITE_DIR / "webmcp.js", OUT_DIR / "webmcp.js")
    shutil.copy2(SITE_DIR / "reader-fetch.js", OUT_DIR / "reader-fetch.js")
    shutil.copy2(SITE_DIR / "meme-widget.html", OUT_DIR / "meme-widget.html")
    (OUT_DIR / "subscriptions.opml").write_text(build_opml(feeds, base), encoding="utf-8")
    (OUT_DIR / "model-feeds.json").write_text(build_model_feed_catalog(all_feeds, base), encoding="utf-8")
    discovery = OUT_DIR / ".well-known"
    discovery.mkdir()
    catalog = json.dumps(build_agent_catalog(base), indent=2, ensure_ascii=False) + "\n"
    for name in ("ard.json", "ai-catalog.json"):
        (discovery / name).write_text(catalog, encoding="utf-8")
    (discovery / "api-catalog").write_text(
        json.dumps(build_api_catalog(), indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    (OUT_DIR / "openapi.json").write_text(
        json.dumps(build_public_openapi(), indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    skill_data = DISCOVERY_SKILL.read_bytes()
    published_skill_dir = discovery / "agent-skills" / "feedseek-discovery"
    published_skill_dir.mkdir(parents=True)
    (published_skill_dir / "SKILL.md").write_bytes(skill_data)
    (published_skill_dir.parent / "index.json").write_text(
        json.dumps(build_skill_index(skill_data), indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    mcp_discovery = discovery / "mcp"
    mcp_discovery.mkdir()
    (mcp_discovery / "server-card.json").write_text(
        json.dumps(build_mcp_server_card(), indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    copy_reader_bundle(base)

    (OUT_DIR / "index.html").write_text(build_index(feeds, base), encoding="utf-8")
    (OUT_DIR / "index.md").write_text(build_index_markdown(all_feeds, base), encoding="utf-8")
    sitemap = build_sitemap(base, feeds)
    (OUT_DIR / "sitemap.xml").write_text(sitemap, encoding="utf-8")
    for name, content in build_sitemap_variants(sitemap_urls(base), search_page_base(base), id_base=base).items():
        (OUT_DIR / name).write_text(content, encoding="utf-8")
    (OUT_DIR / "robots.txt").write_text(build_robots(base), encoding="utf-8")
    (OUT_DIR / "llms.txt").write_text(build_llms_txt(all_feeds, base), encoding="utf-8")
    (OUT_DIR / "llms-full.txt").write_text(build_llms_full(all_feeds, base), encoding="utf-8")
    (OUT_DIR / ".nojekyll").write_text("", encoding="utf-8")

    print(f"Built {len(all_feeds)} feeds ({len(feeds)} on landing page) into {OUT_DIR}/ (base: {base})")


if __name__ == "__main__":
    main()
