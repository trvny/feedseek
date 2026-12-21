import importlib.util
import json
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

MODULE_PATH = Path(__file__).resolve().parents[1] / "tools" / "restore_published_feeds.py"
SPEC = importlib.util.spec_from_file_location("restore_published_feeds", MODULE_PATH)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)
import request_pacer as pacing  # noqa: E402

BASE = "https://feeds.example/"
XML = b'<?xml version="1.0"?><feed xmlns="http://www.w3.org/2005/Atom"><title>A</title></feed>'
MODEL = json.dumps({"format": "feedseek-model-feed", "version": 1, "items": []}).encode()


def catalog(*keys):
    return {
        "format": "feedseek-model-feed-catalog",
        "version": 1,
        "feeds": [
            {"key": key, "feed_url": f"{BASE}{key}.xml", "model_feed_url": f"{BASE}{key}.json"} for key in keys
        ],
    }


class FakeResponse:
    """Minimal HTTP response stub."""

    def __init__(self, status, body, headers=None):
        self.status_code = status
        self.content = body
        self.headers = headers or {}


def fake_get(files):
    """Serve fixture bytes by URL."""
    def get(self, url, **kwargs):
        """Return fixture bytes or a 404."""
        body = files.get(url)
        return FakeResponse(200, body) if body is not None else FakeResponse(404, b"")

    return get


class RestorePublishedFeedsTests(unittest.TestCase):
    def test_skips_retired_catalog_entries_before_download(self):
        files = {
            f"{BASE}model-feeds.json": json.dumps(catalog("alpha", "multireddit")).encode(),
            f"{BASE}alpha.xml": XML,
            f"{BASE}alpha.json": MODEL,
        }
        with tempfile.TemporaryDirectory() as tmp, patch.object(
            MODULE.requests.Session, "get", fake_get(files)
        ):
            feeds = Path(tmp) / "feeds"
            self.assertEqual(MODULE.restore(feeds, BASE, enabled_keys={"alpha"}), 1)
            self.assertEqual(
                sorted(p.name for p in feeds.iterdir()),
                ["feed_alpha.json", "feed_alpha.xml"],
            )

    def test_retired_only_catalog_fails_closed(self):
        files = {f"{BASE}model-feeds.json": json.dumps(catalog("multireddit")).encode()}
        with tempfile.TemporaryDirectory() as tmp, patch.object(
            MODULE.requests.Session, "get", fake_get(files)
        ):
            with self.assertRaisesRegex(MODULE.RestoreError, "no enabled feeds"):
                MODULE.restore(Path(tmp) / "feeds", BASE, enabled_keys={"alpha"})


    def test_restores_every_catalog_pair_under_legacy_names(self):
        files = {
            f"{BASE}model-feeds.json": json.dumps(catalog("alpha", "beta")).encode(),
            f"{BASE}alpha.xml": XML,
            f"{BASE}alpha.json": MODEL,
            f"{BASE}beta.xml": XML,
            f"{BASE}beta.json": MODEL,
        }
        with tempfile.TemporaryDirectory() as tmp, patch.object(MODULE.requests.Session, "get", fake_get(files)):
            feeds = Path(tmp) / "feeds"
            self.assertEqual(MODULE.restore(feeds, BASE), 2)
            self.assertEqual(
                sorted(path.name for path in feeds.iterdir()),
                ["feed_alpha.json", "feed_alpha.xml", "feed_beta.json", "feed_beta.xml"],
            )

    def test_missing_pair_fails_closed_without_writing(self):
        files = {
            f"{BASE}model-feeds.json": json.dumps(catalog("alpha", "beta")).encode(),
            f"{BASE}alpha.xml": XML,
            f"{BASE}alpha.json": MODEL,
            f"{BASE}beta.xml": XML,
        }
        with tempfile.TemporaryDirectory() as tmp, patch.object(MODULE.requests.Session, "get", fake_get(files)):
            feeds = Path(tmp) / "feeds"
            with self.assertRaises(MODULE.RestoreError):
                MODULE.restore(feeds, BASE)
            self.assertFalse(feeds.exists())

    def test_invalid_xml_fails_closed(self):
        files = {
            f"{BASE}model-feeds.json": json.dumps(catalog("alpha")).encode(),
            f"{BASE}alpha.xml": b"<feed>",
            f"{BASE}alpha.json": MODEL,
        }
        with tempfile.TemporaryDirectory() as tmp, patch.object(MODULE.requests.Session, "get", fake_get(files)):
            with self.assertRaises(MODULE.RestoreError):
                MODULE.restore(Path(tmp) / "feeds", BASE)

    def test_dtd_rejected_without_replacing_existing_pair(self):
        for xml in (
            b'<!DOCTYPE feed SYSTEM "file:///not-a-real-file"><feed/>',
            b'<!DOCTYPE feed [<!ENTITY sample "expanded">]><feed>&sample;</feed>',
            '<!DOCTYPE feed><feed/>'.encode("utf-16"),
        ):
            with self.subTest(xml=xml):
                files = {
                    f"{BASE}model-feeds.json": json.dumps(catalog("alpha")).encode(),
                    f"{BASE}alpha.xml": xml,
                    f"{BASE}alpha.json": MODEL,
                }
                with tempfile.TemporaryDirectory() as tmp, patch.object(
                    MODULE.requests.Session, "get", fake_get(files)
                ):
                    feeds = Path(tmp) / "feeds"
                    feeds.mkdir()
                    (feeds / "feed_alpha.xml").write_bytes(XML)
                    (feeds / "feed_alpha.json").write_bytes(MODEL)
                    with self.assertRaisesRegex(MODULE.RestoreError, "document type"):
                        MODULE.restore(feeds, BASE)
                    self.assertEqual((feeds / "feed_alpha.xml").read_bytes(), XML)
                    self.assertEqual((feeds / "feed_alpha.json").read_bytes(), MODEL)

    def test_canonical_catalog_restores_from_pages_backend(self):
        canonical = catalog("alpha")
        canonical["feeds"][0]["feed_url"] = "https://rss.bartek.lol/alpha.xml"
        canonical["feeds"][0]["model_feed_url"] = "https://rss.bartek.lol/alpha.json"
        files = {
            f"{BASE}model-feeds.json": json.dumps(canonical).encode(),
            f"{BASE}alpha.xml": XML,
            f"{BASE}alpha.json": MODEL,
        }
        with tempfile.TemporaryDirectory() as tmp, patch.object(
            MODULE.requests.Session, "get", fake_get(files)
        ):
            self.assertEqual(MODULE.restore(Path(tmp) / "feeds", BASE), 1)

    def test_catalog_rejects_foreign_urls_and_unsafe_keys(self):
        foreign = catalog("alpha")
        foreign["feeds"][0]["feed_url"] = "https://evil.example/alpha.xml"
        with self.assertRaises(MODULE.RestoreError):
            MODULE.catalog_entries(foreign, BASE)
        unsafe = catalog("alpha")
        unsafe["feeds"][0]["key"] = "../alpha"
        with self.assertRaises(MODULE.RestoreError):
            MODULE.catalog_entries(unsafe, BASE)

    def test_rate_limit_retry(self):
        """Real pacer honors cooldown and spacing with a controlled clock."""
        session = MODULE.requests.Session()
        pacer = MODULE.RequestPacer()
        now = [100.0]
        starts = []
        responses = [FakeResponse(429, b"", {"Retry-After": "3"}),
                     FakeResponse(200, XML), FakeResponse(200, MODEL)]

        def get(*args, **kwargs):
            """Record request start against fake clock."""
            starts.append(now[0])
            return responses.pop(0)

        def sleep(delay):
            """Advance fake clock."""
            now[0] += delay

        with (
            patch.object(session, "get", side_effect=get),
            patch.object(pacing.time, "monotonic", side_effect=lambda: now[0]),
            patch.object(pacing.time, "sleep", side_effect=sleep),
        ):
            self.assertEqual(MODULE._get(session, BASE + "alpha.xml", pacer), XML)
            self.assertEqual(MODULE._get(session, BASE + "alpha.json", pacer), MODEL)
        self.assertEqual(starts, [100.0, 103.0, 103.0 + MODULE.DEFAULT_REQUEST_INTERVAL])

    def test_long_retry_after_fails_closed(self):
        """Stop when the cooldown exceeds the budget."""
        for header in ("120", "9" * 400):
            with self.subTest(header=header):
                session = MODULE.requests.Session()
                pacer = MODULE.RequestPacer()
                with patch.object(session, "get", return_value=FakeResponse(
                    429, b"", {"Retry-After": header}
                )) as get:
                    with self.assertRaisesRegex(MODULE.RestoreError, "429"):
                        MODULE._get(session, BASE, pacer)
                    with self.assertRaises(MODULE.RestoreError):
                        MODULE._get(session, BASE, pacer)
                    self.assertEqual(get.call_count, 1)

    def test_bounded_retries(self):
        """Stop after the configured retry count."""
        session = MODULE.requests.Session()
        pacer = MODULE.RequestPacer()
        with (
            patch.object(session, "get", return_value=FakeResponse(429, b"")) as get,
            patch.object(pacing.time, "sleep"),
        ):
            with self.assertRaisesRegex(MODULE.RestoreError, "429"):
                MODULE._get(session, BASE, pacer)
            self.assertEqual(get.call_count, pacing.MAX_RATE_RETRIES + 1)

    def test_naive_http_date_is_utc(self):
        """Interpret the obsolete asctime HTTP-date form as UTC."""
        with patch.object(pacing.time, "time", return_value=784111777):
            self.assertEqual(pacing.retry_delay("Sun Nov  6 08:49:42 1994", 0), 5)

    def test_restore_interval_validation(self):
        """Reject invalid request pacing before making network requests."""
        with tempfile.TemporaryDirectory() as tmp, patch.object(MODULE.requests.Session, "get") as get:
            for interval in (-1, 6, float("nan"), float("inf")):
                with self.subTest(interval=interval), self.assertRaises(ValueError):
                    MODULE.restore(Path(tmp), BASE, request_interval=interval)
            get.assert_not_called()

    def test_restore_custom_interval(self):
        """Pass explicit pacing through catalog and pair downloads."""
        files = {
            f"{BASE}model-feeds.json": json.dumps(catalog("alpha")).encode(),
            f"{BASE}alpha.xml": XML,
            f"{BASE}alpha.json": MODEL,
        }
        now = [100.0]
        starts = []

        def get(_session, url, **kwargs):
            """Serve fixture and record request time."""
            starts.append(now[0])
            return FakeResponse(200, files[url])

        def sleep(delay):
            """Advance fake clock."""
            now[0] += delay

        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(MODULE.requests.Session, "get", get),
            patch.object(pacing.time, "monotonic", side_effect=lambda: now[0]),
            patch.object(pacing.time, "sleep", side_effect=sleep),
        ):
            self.assertEqual(MODULE.restore(Path(tmp), BASE, workers=1, request_interval=1), 1)
        self.assertEqual(starts, [100.0, 101.0, 102.0])

    def test_default_interval_fast_on_pages_only(self):
        """github.io restore paces fast; other hosts keep publisher-safe 1 s."""
        for base, interval in (
            ("https://trvny.github.io/feedseek/", MODULE.PAGES_REQUEST_INTERVAL),
            (BASE, MODULE.DEFAULT_REQUEST_INTERVAL),
        ):
            with self.subTest(base=base):
                files = {
                    f"{base}model-feeds.json": json.dumps({
                        "format": "feedseek-model-feed-catalog", "version": 1,
                        "feeds": [{"key": "alpha", "feed_url": f"{base}alpha.xml",
                                   "model_feed_url": f"{base}alpha.json"}],
                    }).encode(),
                    f"{base}alpha.xml": XML,
                    f"{base}alpha.json": MODEL,
                }
                now = [100.0]
                starts = []

                def get(_session, url, _starts=starts, _now=now, _files=files, **kwargs):
                    _starts.append(_now[0])
                    return FakeResponse(200, _files[url])

                def sleep(delay, _now=now):
                    _now[0] += delay

                with (
                    tempfile.TemporaryDirectory() as tmp,
                    patch.object(MODULE.requests.Session, "get", get),
                    patch.object(pacing.time, "monotonic", side_effect=lambda _now=now: _now[0]),
                    patch.object(pacing.time, "sleep", side_effect=sleep),
                ):
                    self.assertEqual(MODULE.restore(Path(tmp), base, workers=1), 1)
                for got, want in zip(starts, [100.0, 100.0 + interval, 100.0 + 2 * interval], strict=True):
                    self.assertAlmostEqual(got, want)

    def test_transient_5xx_retried_then_succeeds(self):
        """A transient Pages 503 must not fail the whole restore."""
        files = {
            f"{BASE}model-feeds.json": json.dumps(catalog("alpha")).encode(),
            f"{BASE}alpha.xml": XML,
            f"{BASE}alpha.json": MODEL,
        }
        seen = {"xml": 0}

        def get(_session, url, **kwargs):
            if url.endswith("alpha.xml"):
                seen["xml"] += 1
                if seen["xml"] == 1:
                    return FakeResponse(503, b"")
            return FakeResponse(200, files[url])

        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(MODULE.requests.Session, "get", get),
            patch.object(MODULE.time, "sleep") as sleep,
        ):
            self.assertEqual(MODULE.restore(Path(tmp), BASE, workers=1, request_interval=0), 1)
        self.assertEqual(seen["xml"], 2)
        sleep.assert_called_once_with(2)

    def test_persistent_5xx_fails_closed(self):
        files = {f"{BASE}model-feeds.json": json.dumps(catalog("alpha")).encode()}

        def get(_session, url, **kwargs):
            if url in files:
                return FakeResponse(200, files[url])
            return FakeResponse(503, b"")

        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(MODULE.requests.Session, "get", get),
            patch.object(MODULE.time, "sleep"),
            self.assertRaises(MODULE.RestoreError),
        ):
            MODULE.restore(Path(tmp), BASE, workers=1, request_interval=0)

    def test_waiting_worker_stops_after_rate_limit(self):
        """Queued worker makes no HTTP request after a terminal 429."""
        session = MODULE.requests.Session()
        pacer = MODULE.RequestPacer()
        entered = threading.Event()
        release = threading.Event()
        queued = threading.Event()

        def respond(*args, **kwargs):
            """Hold the first request until another worker is queued."""
            entered.set()
            if not release.wait(5):
                raise AssertionError("request release timed out")
            return FakeResponse(429, b"", {"Retry-After": "120"})

        lock = pacer.lock

        class ObservedLock:
            """Expose contention without replacing the underlying lock."""

            def __enter__(self):
                if not lock.acquire(blocking=False):
                    queued.set()
                    if not lock.acquire(timeout=5):
                        raise AssertionError("lock acquisition timed out")
                return self

            def __exit__(self, *_exc):
                lock.release()

        pacer.lock = ObservedLock()

        with patch.object(session, "get", side_effect=respond) as get:
            with ThreadPoolExecutor(max_workers=2) as pool:
                first = pool.submit(MODULE._get, session, BASE + "alpha.xml", pacer)
                try:
                    self.assertTrue(entered.wait(5))
                    second = pool.submit(MODULE._get, session, BASE + "beta.xml", pacer)
                    self.assertTrue(queued.wait(5))
                finally:
                    release.set()
                with self.assertRaisesRegex(MODULE.RestoreError, "429"):
                    first.result(timeout=5)
                with self.assertRaisesRegex(MODULE.RestoreError, "rate limit exhausted"):
                    second.result(timeout=5)
            self.assertEqual(get.call_count, 1)


if __name__ == "__main__":
    unittest.main()
