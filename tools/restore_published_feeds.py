"""Restore the last published feed pairs from GitHub Pages into feeds/.

Pages is the only publication of generated output; feeds/ is no longer
tracked in Git. Generators need the previous pair as last-known-good state
(failed source keeps its old feed; unchanged feeds keep their dates), and
site builds need every pair. The Model Feed catalog lists every published
pair; any missing or invalid file fails closed so a partial restore never
reaches generation or a deploy.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urljoin, urlparse

import requests

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "feed_generators"))
from safe_feed_xml import FeedXmlError, parse_feed_xml  # noqa: E402
from models import load_active_publication_keys  # noqa: E402
from request_pacer import DEFAULT_REQUEST_INTERVAL, RateLimitExhausted, RequestPacer  # noqa: E402
# Fetch from Pages even when the public catalog advertises the vanity domain.
DEFAULT_BASE = "https://trvny.github.io/feedseek/"
PUBLIC_BASE = "https://rss.bartek.lol/"
KEY_RE = re.compile(r"^[A-Za-z0-9_-]+$")
MAX_FILE_BYTES = 32 * 1024 * 1024
TIMEOUT_S = 30
USER_AGENT = "feedseek-restore/1.0 (+https://github.com/trvny/feedseek)"
# Restore reads own GitHub Pages CDN, not third-party sources or the
# publisher edge guard (30 req/10 s/IP) the 1 s default protects.
# 0.15 s caps starts at ~6.7/s: 249 requests floor ~37 s instead of ~249 s,
# while bounded 429 retries in RequestPacer still apply.
PAGES_REQUEST_INTERVAL = 0.15
# Pages occasionally returns transient 5xx; one bad response must not fail
# the whole restore. Bounded retries with backoff, then fail closed.
TRANSIENT_STATUSES = frozenset({500, 502, 503, 504})
TRANSIENT_RETRIES = 3


class RestoreError(RuntimeError):
    """Published state could not be restored completely."""


def _get(session: requests.Session, url: str, pacer: RequestPacer) -> bytes:
    """Fetch with bounded rate-limit and transient-error retries."""
    for attempt in range(TRANSIENT_RETRIES + 1):
        try:
            response = pacer.request(
                lambda: session.get(url, timeout=TIMEOUT_S, headers={"User-Agent": USER_AGENT})
            )
        except RateLimitExhausted as exc:
            raise RestoreError(str(exc)) from exc
        except (requests.ConnectionError, requests.Timeout) as exc:
            if attempt == TRANSIENT_RETRIES:
                raise RestoreError(f"GET {url} failed: {exc}") from exc
        else:
            if response.status_code not in TRANSIENT_STATUSES or attempt == TRANSIENT_RETRIES:
                break
        time.sleep(2 ** (attempt + 1))
    if response.status_code != 200:
        raise RestoreError(f"GET {url} returned {response.status_code}")
    body = response.content
    if not body or len(body) > MAX_FILE_BYTES:
        raise RestoreError(f"GET {url} returned {len(body)} bytes")
    return body


def catalog_entries(catalog: object, base: str) -> list[tuple[str, str, str]]:
    """(key, xml_url, json_url) for every catalog row on the expected origin."""
    if not isinstance(catalog, dict) or catalog.get("format") != "feedseek-model-feed-catalog":
        raise RestoreError("unexpected Model Feed catalog format")
    rows = catalog.get("feeds")
    if not isinstance(rows, list) or not rows:
        raise RestoreError("Model Feed catalog lists no feeds")
    entries = []
    for row in rows:
        key = row.get("key") if isinstance(row, dict) else None
        xml_url, json_url = (row.get("feed_url"), row.get("model_feed_url")) if isinstance(row, dict) else (None, None)
        if not isinstance(key, str) or not KEY_RE.match(key):
            raise RestoreError(f"invalid catalog key: {key!r}")
        urls = []
        for url, suffix in ((xml_url, ".xml"), (json_url, ".json")):
            if not isinstance(url, str):
                raise RestoreError(f"{key}: invalid catalog URL: {url!r}")
            if url.startswith(PUBLIC_BASE):
                # Canonical publisher host; restore from the old stable Pages backend.
                url = base + url[len(PUBLIC_BASE):]
            if not url.startswith(base):
                raise RestoreError(f"{key}: catalog URL outside {base}: {url!r}")
            name = url[len(base):]
            if not re.fullmatch(r"[A-Za-z0-9_-]+" + re.escape(suffix), name):
                raise RestoreError(f"{key}: unsafe catalog path: {url!r}")
            urls.append(url)
        entries.append((key, *urls))
    return entries


def _check_pair(key: str, xml: bytes, model: bytes) -> None:
    try:
        parse_feed_xml(xml)
    except FeedXmlError as exc:
        raise RestoreError(f"{key}: invalid XML: {exc}") from exc
    try:
        payload = json.loads(model)
    except json.JSONDecodeError as exc:
        raise RestoreError(f"{key}: invalid JSON: {exc}") from exc
    if not isinstance(payload, dict) or payload.get("format") != "feedseek-model-feed":
        raise RestoreError(f"{key}: not a Model Feed")


def restore(
    feeds_dir: Path, base: str = DEFAULT_BASE, workers: int = 8,
    *, enabled_keys: set[str] | None = None, request_interval: float | None = None,
) -> int:
    """Restore active published pairs atomically; ignore retired catalog rows.

    Workers validate pairs concurrently; HTTP requests are serialized.
    Default pacing: fast on github.io, publisher-safe elsewhere.
    """
    if request_interval is None:
        host = urlparse(base).hostname or ""
        request_interval = (
            PAGES_REQUEST_INTERVAL if host == "github.io" or host.endswith(".github.io")
            else DEFAULT_REQUEST_INTERVAL
        )
    if workers < 1 or not math.isfinite(request_interval) or not 0 <= request_interval <= 5:
        raise ValueError("invalid restore concurrency or request interval")
    pacer = RequestPacer(request_interval)
    base = base.rstrip("/") + "/"
    with requests.Session() as session:
        catalog = json.loads(_get(session, urljoin(base, "model-feeds.json"), pacer))
        entries = catalog_entries(catalog, base)
        if enabled_keys is not None:
            entries = [entry for entry in entries if entry[0] in enabled_keys]
            if not entries:
                raise RestoreError("catalog contains no enabled feeds")

        def fetch(entry: tuple[str, str, str]) -> tuple[str, bytes, bytes]:
            """Download and validate one catalog pair."""
            key, xml_url, json_url = entry
            xml, model = _get(session, xml_url, pacer), _get(session, json_url, pacer)
            _check_pair(key, xml, model)
            return key, xml, model

        with ThreadPoolExecutor(max_workers=workers) as pool:
            pairs = list(pool.map(fetch, entries))

    # Write only after every pair downloaded and parsed: all or nothing.
    feeds_dir.mkdir(parents=True, exist_ok=True)
    for key, xml, model in pairs:
        for suffix, data in ((".xml", xml), (".json", model)):
            target = feeds_dir / f"feed_{key}{suffix}"
            tmp = target.with_suffix(suffix + ".tmp")
            tmp.write_bytes(data)
            os.replace(tmp, target)
    return len(pairs)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--feeds-dir", type=Path, default=ROOT / "feeds")
    parser.add_argument("--base", default=os.getenv("FEEDSEEK_PUBLIC_BASE", DEFAULT_BASE))
    parser.add_argument(
        "--workers", type=int, default=8, help="Pair validation workers; HTTP is serial"
    )
    parser.add_argument(
        "--request-interval", type=float, default=None,
        help="Minimum seconds between request starts "
             f"(default: {PAGES_REQUEST_INTERVAL} on github.io, "
             f"{DEFAULT_REQUEST_INTERVAL} elsewhere)"
    )
    args = parser.parse_args()
    try:
        enabled = load_active_publication_keys()
        count = restore(args.feeds_dir, args.base, args.workers, enabled_keys=enabled,
                        request_interval=args.request_interval)
    except (RestoreError, requests.RequestException, ValueError) as exc:
        print(f"Published feed restore failed: {exc}", file=sys.stderr)
        return 1
    print(f"Restored {count} published feed pairs into {args.feeds_dir}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
