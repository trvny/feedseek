"""Deployed-site snapshot round trip and fail-closed checks."""

import gzip
import io
import json
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from published_snapshot import compress_site, read_pairs  # noqa: E402
from restore_published_feeds import RestoreError, write_pairs  # noqa: E402

XML = b'<rss version="2.0"><channel><title>Alpha</title></channel></rss>'
MODEL = b'{"format":"feedseek-model-feed","items":[]}'


def site_tar(path, files):
    """Create a small Pages-like tar."""
    with tarfile.open(path, "w") as archive:
        for name, data in files:
            member = tarfile.TarInfo(name)
            member.size = len(data)
            archive.addfile(member, io.BytesIO(data))


def fixture():
    """Return one complete published pair and catalog."""
    base = "https://rss.bartek.lol/"
    catalog = {"format": "feedseek-model-feed-catalog", "feeds": [
        {"key": "alpha", "feed_url": base + "alpha.xml", "model_feed_url": base + "alpha.json"}
    ]}
    return [
        ("./model-feeds.json", json.dumps(catalog).encode()),
        ("./alpha.xml", XML), ("./alpha.json", MODEL),
        ("./index.html", b"<html>example</html>"),
    ]


class PublishedSnapshotTests(unittest.TestCase):
    """Snapshot archive contract."""

    def test_roundtrip(self):
        """Keep exact deployed tar and recover validated feed names."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source, target = root / "site.tar", root / "site.tar.gz"
            site_tar(source, fixture())
            self.assertEqual(compress_site(source, target, {"alpha"}), 1)
            self.assertEqual(gzip.decompress(target.read_bytes()), source.read_bytes())
            pairs = read_pairs(target, {"alpha"}, compressed=True)
            write_pairs(root / "feeds", pairs)
            self.assertEqual((root / "feeds/feed_alpha.xml").read_bytes(), XML)
            self.assertEqual((root / "feeds/feed_alpha.json").read_bytes(), MODEL)

    def test_missing_pair_and_registry(self):
        """Reject incomplete pairs and newly enabled sources."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "site.tar"
            for files, keys in [(fixture()[:2], {"alpha"}), (fixture(), {"alpha", "beta"})]:
                with self.subTest(keys=keys):
                    site_tar(source, files)
                    with self.assertRaises(RestoreError):
                        compress_site(source, root / "site.tar.gz", keys)

    def test_duplicate_and_traversal(self):
        """Never accept duplicates or use path traversal as a feed file."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "site.tar"
            for files in [
                fixture() + [("alpha.xml", XML)],
                fixture()[:2] + [("../alpha.json", MODEL)],
            ]:
                with self.subTest(files=len(files)):
                    site_tar(source, files)
                    with self.assertRaises(RestoreError):
                        compress_site(source, root / "site.tar.gz", {"alpha"})


if __name__ == "__main__":
    unittest.main()
