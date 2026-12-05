"""Deployed-site snapshot round trip and fail-closed checks."""

import gzip
import io
import json
import os
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path
from subprocess import CompletedProcess
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from published_snapshot import compress_site, download_snapshot, read_pairs  # noqa: E402
from restore_published_feeds import RestoreError, write_pairs  # noqa: E402

XML = b'<rss version="2.0"><channel><title>Alpha</title><item><title>A</title></item></channel></rss>'
MODEL = json.dumps({
    "format": "feedseek-model-feed", "version": 1,
    "source_key": "alpha", "title": "Alpha",
    "feed_url": "https://rss.bartek.lol/alpha.json",
    "source_feed": "https://rss.bartek.lol/alpha.xml",
    "items": [{"id": "a", "title": "A", "text": "A", "text_kind": "title"}],
}).encode()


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

    def test_s3_credentials_stay_out_of_args(self):
        """Use scoped credentials through stdin, not command line."""
        env = {
            "CLOUDFLARE_ACCOUNT_ID": "a" * 32,
            "FEEDSEEK_R2_ACCESS_KEY_ID": "b" * 32,
            "FEEDSEEK_R2_SECRET_ACCESS_KEY": "c" * 64,
        }
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "download.tar.gz"
            target.write_bytes(b"fixture")
            with (
                patch.dict("os.environ", env),
                patch("published_snapshot.shutil.which", return_value=str(target.resolve())),
                patch("published_snapshot.subprocess.run", return_value=CompletedProcess(
                    [], 0, stdout="200", stderr=""
                )) as run,
            ):
                download_snapshot("feedseek-cache", "snapshots/published-site.tar.gz", target)
            command = run.call_args.args[0]
            self.assertIn("aws:amz:auto:s3", command)
            self.assertNotIn(env["FEEDSEEK_R2_ACCESS_KEY_ID"], " ".join(command))
            self.assertNotIn(env["FEEDSEEK_R2_SECRET_ACCESS_KEY"], " ".join(command))
            self.assertIn(env["FEEDSEEK_R2_ACCESS_KEY_ID"], run.call_args.kwargs["input"])
            self.assertIn(env["FEEDSEEK_R2_SECRET_ACCESS_KEY"], run.call_args.kwargs["input"])

    def test_restore_rolls_back_failed_install(self):
        """A failed final tree swap leaves the previous pair untouched."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "feeds"
            root.mkdir()
            (root / "feed_alpha.xml").write_bytes(b"old xml")
            (root / "feed_alpha.json").write_bytes(b"old json")
            replace = os.replace

            def fail_stage(source, target):
                """Inject failure only at the final directory swap."""
                if Path(source).name == "stage" and target == root:
                    raise OSError("injected swap failure")
                return replace(source, target)

            with (
                patch("restore_published_feeds.os.replace", side_effect=fail_stage),
                self.assertRaisesRegex(OSError, "injected swap failure"),
            ):
                write_pairs(root, [("alpha", XML, MODEL)])
            self.assertEqual((root / "feed_alpha.xml").read_bytes(), b"old xml")
            self.assertEqual((root / "feed_alpha.json").read_bytes(), b"old json")

    def test_truncated_gzip_rejected(self):
        """Check the gzip footer rather than stopping at the tar end marker."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source, target = root / "site.tar", root / "site.tar.gz"
            site_tar(source, fixture())
            compress_site(source, target, {"alpha"})
            target.write_bytes(target.read_bytes()[:-8])
            with self.assertRaises((EOFError, OSError, tarfile.TarError)):
                read_pairs(target, {"alpha"}, compressed=True)

    def test_invalid_model_payload_rejected(self):
        """Check model version, item shape and XML/JSON count before restore."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for model in (
                b'{"format":"feedseek-model-feed","version":2,"items":[]}',
                b'{"format":"feedseek-model-feed","version":1,"items":[]}',
                b'{"format":"feedseek-model-feed","version":1,"items":[{}]}',
                json.dumps({**json.loads(MODEL), "source_key": "beta"}).encode(),
                json.dumps({**json.loads(MODEL), "items": [
                    {"id": "a", "text": "A", "text_kind": "title"}
                ]}).encode(),
            ):
                with self.subTest(model=model):
                    files = [(name, model if name == "./alpha.json" else data)
                             for name, data in fixture()]
                    site_tar(root / "site.tar", files)
                    with self.assertRaises(RestoreError):
                        compress_site(root / "site.tar", root / "site.tar.gz", {"alpha"})


if __name__ == "__main__":
    unittest.main()
