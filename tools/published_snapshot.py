"""Back up the deployed Pages artifact to R2 and restore feed pairs offline."""

from __future__ import annotations

import argparse
import gzip
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path
from typing import BinaryIO, cast
from urllib.parse import quote

from jsonschema import Draft202012Validator

from backup_r2_cache import upload_archive
from restore_cache_archive import _BoundedReader
from restore_published_feeds import (
    DEFAULT_BASE,
    MAX_FILE_BYTES,
    ROOT,
    RestoreError,
    catalog_entries,
    load_active_publication_keys,
    write_pairs,
)
from restore_r2_cache import DEFAULT_BUCKET
from safe_feed_xml import parse_feed_xml
from validate_feeds import _find_entries, validate_model_payload

SNAPSHOT_KEY = "snapshots/published-site.tar.gz"
MAX_ARCHIVE_BYTES = 128 * 1024 * 1024
MAX_TAR_BYTES = 512 * 1024 * 1024
MAX_MEMBERS = 10_000
PUBLIC_FILE = re.compile(r"[A-Za-z0-9_-]+\.(?:xml|json)")


def read_pairs(
    archive: Path, keys: set[str], *, compressed: bool
) -> list[tuple[str, bytes, bytes]]:
    """Read root feed files only; never extract archive paths."""
    if not keys:
        raise RestoreError("empty publication registry")
    limit = MAX_ARCHIVE_BYTES if compressed else MAX_TAR_BYTES
    if not 0 < archive.stat().st_size <= limit:
        raise RestoreError("publication archive size outside limits")
    files: dict[str, bytes] = {}
    seen: set[str] = set()
    opener = gzip.open if compressed else open
    with opener(archive, "rb") as source:
        bounded = _BoundedReader(cast(BinaryIO, source), MAX_TAR_BYTES)
        with tarfile.open(fileobj=bounded, mode="r|") as bundle:
            for index, member in enumerate(bundle, 1):
                if index > MAX_MEMBERS:
                    raise RestoreError("too many publication archive members")
                name = member.name.removeprefix("./")
                if not PUBLIC_FILE.fullmatch(name):
                    continue
                if name in seen or not member.isfile():
                    raise RestoreError(f"duplicate or non-regular public file: {name}")
                seen.add(name)
                if not 0 < member.size <= MAX_FILE_BYTES:
                    continue
                payload = bundle.extractfile(member)
                if payload is None:
                    raise RestoreError(f"cannot read public file: {name}")
                with payload:
                    files[name] = payload.read()
        # Consume gzip footer and enforce the total limit even beyond tar EOF.
        with open(os.devnull, "wb") as sink:
            shutil.copyfileobj(bounded, sink, length=64 * 1024)

    catalog = json.loads(files.get("model-feeds.json", b""))
    rows = catalog_entries(catalog, DEFAULT_BASE)
    row_keys = [key for key, _, _ in rows]
    if len(row_keys) != len(set(row_keys)):
        raise RestoreError("duplicate catalog keys")
    missing = keys - set(row_keys)
    if missing:
        raise RestoreError("snapshot lacks active feeds: " + ", ".join(sorted(missing)))
    schema_path = ROOT / "docs/schemas/model-feed.v1.schema.json"
    schema = Draft202012Validator(json.loads(schema_path.read_bytes()))
    pairs = []
    for key, xml_url, json_url in rows:
        if key not in keys:
            continue
        xml = files.get(xml_url.removeprefix(DEFAULT_BASE))
        model = files.get(json_url.removeprefix(DEFAULT_BASE))
        if xml is None or model is None:
            raise RestoreError(f"snapshot lacks complete pair: {key}")
        count = len(_find_entries(parse_feed_xml(xml).getroot()))
        if count == 0:
            raise RestoreError(f"snapshot contains empty feed: {key}")
        doc = json.loads(model)
        if not schema.is_valid(doc) or doc["source_key"] != key:
            raise RestoreError(f"{key}: Model Feed schema or source key mismatch")
        result = validate_model_payload(Path(f"feed_{key}.json"), doc, expected_count=count)
        if result["status"] != "OK":
            raise RestoreError(f"{key}: {result['message']}")
        pairs.append((key, xml, model))
    return pairs


def compress_site(source: Path, target: Path, keys: set[str]) -> int:
    """Validate publication pairs and preserve the exact deployed tar."""
    count = len(read_pairs(source, keys, compressed=False))
    with (
        source.open("rb") as raw,
        target.open("wb") as output,
        gzip.GzipFile(filename="", fileobj=output, mode="wb", mtime=0) as zipped,
    ):
        shutil.copyfileobj(raw, zipped)
    if target.stat().st_size > MAX_ARCHIVE_BYTES:
        raise RestoreError("compressed publication exceeds limit")
    return count


def download_snapshot(bucket: str, key: str, destination: Path) -> None:
    """Download via bucket-scoped read-only S3 credentials; never log secrets."""
    access = os.environ.get("FEEDSEEK_R2_ACCESS_KEY_ID", "")
    secret = os.environ.get("FEEDSEEK_R2_SECRET_ACCESS_KEY", "")
    account = os.environ.get("CLOUDFLARE_ACCOUNT_ID", "")
    if not (
        re.fullmatch(r"[a-f0-9]{32}", account)
        and re.fullmatch(r"[a-f0-9]{32}", access)
        and re.fullmatch(r"[a-f0-9]{64}", secret)
    ):
        raise RestoreError("R2 recovery requires valid account and bucket read credentials")
    url = f"https://{account}.r2.cloudflarestorage.com/{quote(bucket, safe='')}/{quote(key)}"
    curl = shutil.which("curl")
    if curl is None or not Path(curl).is_absolute():
        raise RestoreError("curl with SigV4 support is required")
    # Fixed executable/flags; account validated, paths encoded, no shell.
    result = subprocess.run(
        [
            curl, "--disable", "--config", "-", "--aws-sigv4", "aws:amz:auto:s3",
            "--fail", "--silent", "--show-error", "--globoff", "--proto", "=https",
            "--connect-timeout", "15", "--max-time", "300",
            "--max-filesize", str(MAX_ARCHIVE_BYTES), "--output", str(destination),
            "--write-out", "%{http_code}", "--url", url,
        ],
        # Stdin config keeps credentials out of process arguments and CI output.
        input=f'user = "{access}:{secret}"\n', text=True,
        capture_output=True, timeout=320, check=False, shell=False,
    )
    if result.returncode or result.stdout != "200":
        raise RestoreError("R2 publication download failed")
    if not 0 < destination.stat().st_size <= MAX_ARCHIVE_BYTES:
        raise RestoreError("R2 publication download size outside limits")


def main() -> int:
    """Run backup after deployment or restore an existing snapshot."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["backup", "restore"])
    parser.add_argument("--archive", type=Path, help="Local tar (backup) or tar.gz (restore)")
    parser.add_argument("--feeds-dir", type=Path, default=ROOT / "feeds")
    parser.add_argument("--bucket", default=DEFAULT_BUCKET)
    parser.add_argument("--key", default=SNAPSHOT_KEY)
    args = parser.parse_args()
    try:
        keys = load_active_publication_keys()
        with tempfile.TemporaryDirectory() as tmp:
            snapshot = Path(tmp) / "published-site.tar.gz"
            if args.mode == "backup":
                if args.archive is None:
                    parser.error("backup requires --archive")
                count = compress_site(args.archive, snapshot, keys)
                upload_archive(args.bucket, args.key, snapshot)
                print(f"Backed up deployed site ({count} feed pairs) to R2.")
            else:
                if args.archive is None:
                    download_snapshot(args.bucket, args.key, snapshot)
                pairs = read_pairs(args.archive or snapshot, keys, compressed=True)
                write_pairs(args.feeds_dir, pairs)
                print(f"Restored {len(pairs)} published feed pairs from snapshot.")
    except (
        OSError, EOFError, RuntimeError, ValueError, tarfile.TarError, subprocess.SubprocessError
    ) as exc:
        print(f"Publication snapshot failed: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
