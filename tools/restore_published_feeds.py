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
import shutil
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.parse import urljoin

import requests

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "feed_generators"))
from safe_feed_xml import FeedXmlError, parse_feed_xml  # noqa: E402
from models import load_active_publication_keys  # noqa: E402
# Fetch from Pages even when the public catalog advertises the vanity domain.
DEFAULT_BASE = "https://trvny.github.io/feedseek/"
PUBLIC_BASE = "https://rss.bartek.lol/"
KEY_RE = re.compile(r"^[A-Za-z0-9_-]+$")
MAX_FILE_BYTES = 32 * 1024 * 1024
TIMEOUT_S = 30
MAX_RETRY_AFTER_S = 60
MAX_RATE_RETRIES = 3
# Publisher edge guard: 30 requests / 10 s / IP. Leave shared-IP and redirect headroom.
DEFAULT_REQUEST_INTERVAL = 1.0
USER_AGENT = "feedseek-restore/1.0 (+https://github.com/trvny/feedseek)"


class RestoreError(RuntimeError):
    """Published state could not be restored completely."""


class RequestPacer:
    """Serialize HTTP requests and share cooldown across restore workers."""

    def __init__(self, interval: float = DEFAULT_REQUEST_INTERVAL):
        self.interval = interval
        self.next_start = 0.0
        self.lock = threading.Lock()
        self.stopped = False

    def get(self, session: requests.Session, url: str) -> requests.Response:
        """Hold the gate through each response and any rate-limit retries."""
        with self.lock:
            if self.stopped:
                raise RestoreError("publisher rate limit exhausted")
            for attempt in range(MAX_RATE_RETRIES + 1):
                delay = self.next_start - time.monotonic()
                if delay > 0:
                    time.sleep(delay)
                self.next_start = time.monotonic() + self.interval
                response = session.get(url, timeout=TIMEOUT_S, headers={"User-Agent": USER_AGENT})
                if response.status_code != 429:
                    return response
                delay = retry_delay(response.headers.get("Retry-After"), attempt)
                # Fail closed rather than retry earlier than the requested cooldown.
                if delay > MAX_RETRY_AFTER_S or attempt == MAX_RATE_RETRIES:
                    self.stopped = True
                    return response
                self.next_start = max(self.next_start, time.monotonic() + delay)
            raise AssertionError("unreachable retry loop")


def retry_delay(header: str | None, attempt: int) -> float:
    """Parse Retry-After or use exponential backoff."""
    if header:
        try:
            delay = float(header)
        except ValueError:
            try:
                date = parsedate_to_datetime(header)
                if date.tzinfo is None:
                    date = date.replace(tzinfo=UTC)
                delay = date.timestamp() - time.time()
            except (TypeError, ValueError, OverflowError):
                delay = 2 ** (attempt + 1)
        if not math.isnan(delay):
            return max(1.0, delay)
    return 2 ** (attempt + 1)


def _get(session: requests.Session, url: str, pacer: RequestPacer) -> bytes:
    """Fetch with bounded, shared rate-limit retries."""
    response = pacer.get(session, url)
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
        if not isinstance(key, str) or not KEY_RE.fullmatch(key):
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
    *, enabled_keys: set[str] | None = None, request_interval: float = DEFAULT_REQUEST_INTERVAL,
) -> int:
    """Restore active published pairs atomically; ignore retired catalog rows.

    Workers validate pairs concurrently; HTTP requests are serialized to protect the publisher.
    """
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

    write_pairs(feeds_dir, pairs)
    return len(pairs)


def write_pairs(feeds_dir: Path, pairs: list[tuple[str, bytes, bytes]]) -> None:
    """Stage all replacements, then swap the tree with rollback on failure."""
    if feeds_dir.is_symlink():
        raise RestoreError("feed destination must not be a symlink")
    feeds_dir.parent.mkdir(parents=True, exist_ok=True)
    root = Path(tempfile.mkdtemp(prefix=".feed-restore-", dir=feeds_dir.parent))
    stage, backup = root / "stage", root / "previous"
    try:
        if feeds_dir.exists():
            shutil.copytree(feeds_dir, stage, symlinks=True)
        else:
            stage.mkdir()
        for key, xml, model in pairs:
            if not KEY_RE.fullmatch(key):
                raise RestoreError("unsafe feed key")
            for suffix, data in ((".xml", xml), (".json", model)):
                payload = root / "payload"
                payload.write_bytes(data)
                os.replace(payload, stage / f"feed_{key}{suffix}")
        if feeds_dir.exists():
            os.replace(feeds_dir, backup)
        try:
            os.replace(stage, feeds_dir)
        except BaseException:
            if backup.exists():
                os.replace(backup, feeds_dir)
            raise
    finally:
        # Keep the previous tree if rollback itself failed.
        if not backup.exists() or feeds_dir.exists():
            shutil.rmtree(root, ignore_errors=True)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--feeds-dir", type=Path, default=ROOT / "feeds")
    parser.add_argument("--base", default=os.getenv("FEEDSEEK_PUBLIC_BASE", DEFAULT_BASE))
    parser.add_argument(
        "--workers", type=int, default=8, help="Pair validation workers; HTTP is serial"
    )
    parser.add_argument(
        "--request-interval", type=float, default=DEFAULT_REQUEST_INTERVAL,
        help="Minimum seconds between request starts"
    )
    args = parser.parse_args()
    try:
        enabled = load_active_publication_keys()
        count = restore(args.feeds_dir, args.base, args.workers, enabled_keys=enabled,
                        request_interval=args.request_interval)
    except (RestoreError, OSError, ValueError) as exc:
        print(f"Published feed restore failed: {exc}", file=sys.stderr)
        return 1
    print(f"Restored {count} published feed pairs into {args.feeds_dir}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
