"""An entry with no picture should get the one its own article already has.

Offline by design: every test drives the parser directly or hands
backfill_images a stub lookup. The point under test is the budget and the
bookkeeping - what gets asked, what gets remembered, what gets retried - not
whether some site is up right now.
"""

import sys
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import BoundedSemaphore, Event, Thread
from pathlib import Path
from unittest.mock import Mock, patch

from curl_cffi import CurlECode, CurlError, CurlOpt
from curl_cffi.curl import CURL_WRITEFUNC_ERROR
from curl_cffi.requests.exceptions import RequestException

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "feed_generators"))

from article_image import (  # noqa: E402
    HEAD_BYTES,
    _LookupDeferred,
    _curl_prefix,
    _decode_html_prefix,
    _public_target,
    _resolve_public_addresses,
    article_image,
    backfill_images,
    fetch_public_page,
    page_image,
)

BASE = "https://example.com/news/story"


def page(head: str) -> str:
    return f"<html><head>{head}</head><body><p>text</p></body></html>"


class PageImageTests(unittest.TestCase):
    def test_reads_open_graph(self):
        url, width, height = page_image(
            page('<meta property="og:image" content="https://cdn.test/a.jpg">'), BASE
        )
        self.assertEqual(url, "https://cdn.test/a.jpg")
        self.assertIsNone(width)
        self.assertIsNone(height)

    def test_carries_declared_dimensions(self):
        url, width, height = page_image(
            page(
                '<meta property="og:image" content="https://cdn.test/a.jpg">'
                '<meta property="og:image:width" content="1200">'
                '<meta property="og:image:height" content="630">'
            ),
            BASE,
        )
        self.assertEqual((url, width, height), ("https://cdn.test/a.jpg", 1200, 630))

    def test_falls_back_to_twitter_card(self):
        url, _, _ = page_image(
            page('<meta name="twitter:image" content="https://cdn.test/t.png">'), BASE
        )
        self.assertEqual(url, "https://cdn.test/t.png")

    def test_falls_back_to_json_ld(self):
        # News sites that skip Open Graph still ship this for Google.
        url, _, _ = page_image(
            page(
                '<script type="application/ld+json">'
                '{"@type":"NewsArticle","url":"https://example.com/news/story",'
                '"image":{"@type":"ImageObject","url":"https://cdn.test/ld.jpg"}}'
                "</script>"
            ),
            BASE,
        )
        self.assertEqual(url, "https://cdn.test/ld.jpg")

    def test_json_ld_never_returns_the_article_url_as_its_image(self):
        # The Article node has a "url" too; returning it would attach the page
        # to itself and readers would render a broken image.
        url, _, _ = page_image(
            page(
                '<script type="application/ld+json">'
                '{"@type":"NewsArticle","url":"https://example.com/news/story"}'
                "</script>"
            ),
            BASE,
        )
        self.assertIsNone(url)

    def test_invalid_json_ld_does_not_raise(self):
        url, _, _ = page_image(
            page('<script type="application/ld+json">{not json,,}</script>'), BASE
        )
        self.assertIsNone(url)

    def test_relative_urls_are_absolutized(self):
        url, _, _ = page_image(
            page('<meta property="og:image" content="/img/a.jpg">'), BASE
        )
        self.assertEqual(url, "https://example.com/img/a.jpg")

    def test_rejects_data_uris_and_placeholders(self):
        for content in ("data:image/png;base64,AAA", "https://cdn.test/placeholder.png"):
            with self.subTest(content=content):
                url, _, _ = page_image(
                    page(f'<meta property="og:image" content="{content}">'), BASE
                )
                self.assertIsNone(url)

    def test_no_metadata_yields_nothing(self):
        self.assertEqual(page_image(page("<title>x</title>"), BASE), (None, None, None))


class PublicTransportTests(unittest.TestCase):
    @staticmethod
    def response(status=200, content_type="text/html", **headers):
        return Mock(status_code=status, headers={"content-type": content_type, **headers})

    @staticmethod
    def dns(*addresses):
        return [(2, 1, 6, "", (address, 443)) for address in addresses]

    @patch("article_image.socket.getaddrinfo")
    def test_resolve_pins_all_public_addresses(self, dns):
        dns.return_value = self.dns("93.184.216.34", "1.1.1.1")
        url, options = _public_target("https://example.com/news?q=1#fragment")
        self.assertEqual(url, "https://example.com/news?q=1")
        self.assertEqual(options[CurlOpt.RESOLVE], ["example.com:443:93.184.216.34,1.1.1.1"])
        self.assertEqual(options[CurlOpt.PROXY], "")
        self.assertEqual(options[CurlOpt.PROTOCOLS_STR], "http,https")

    @patch("article_image.socket.getaddrinfo")
    def test_mixed_dns_answers_fail_closed(self, dns):
        dns.return_value = self.dns("93.184.216.34", "127.0.0.1")
        with self.assertRaises(ValueError):
            _public_target(BASE)

    @patch("article_image.socket.getaddrinfo")
    def test_rejects_unsafe_authorities_before_dns(self, dns):
        for url in (
            "file:///etc/passwd", "https://localhost/", "http://127.0.0.1/",
            "http://127.1/", "http://0x7f000001/", "http://2130706433/",
            "http://169.254.169.254/", "http://[::1]/",
            "http://[::ffff:127.0.0.1]/", "http://224.0.0.1/",
            "http://[64:ff9b::7f00:1]/", "http://[2002:7f00:1::]/",
            "http://[2001::1]/", "http://[ff02::1]/", "http://100.64.0.1/",
            "https://user@example.com/", "https://example.com:444/",
            "https://example.com\\@127.0.0.1/", "https://%65xample.com/",
        ):
            with self.subTest(url=url), self.assertRaises(ValueError):
                _public_target(url)
        dns.assert_not_called()

    @patch("article_image.socket.getaddrinfo")
    def test_public_ipv6_literal_does_not_need_dns(self, dns):
        url, options = _public_target("https://[2606:4700::1111]/story")
        self.assertEqual(url, "https://[2606:4700::1111]/story")
        self.assertNotIn(CurlOpt.RESOLVE, options)
        dns.assert_not_called()

    @patch("article_image.socket.getaddrinfo")
    def test_dns_failure_and_worker_start_failure_are_retryable(self, dns):
        import socket

        dns.side_effect = socket.gaierror("DNS unavailable")
        self.assertEqual(article_image(BASE), (None, None, None, False))
        slots = BoundedSemaphore(1)
        with patch("article_image._DNS_SLOTS", slots), patch(
            "article_image.Thread.start", side_effect=RuntimeError("thread unavailable")
        ):
            self.assertEqual(article_image(BASE), (None, None, None, False))
            self.assertTrue(slots.acquire(blocking=False))
            slots.release()

    def test_expired_deadline_is_a_failed_attempt_not_local_deferral(self):
        with self.assertRaises(TimeoutError) as exc:
            _resolve_public_addresses("example.com", 443, time.monotonic() - 1)
        self.assertNotIsInstance(exc.exception, _LookupDeferred)

    @patch("curl_cffi.requests.Session.get", autospec=True)
    def test_expired_redirect_chain_spends_an_attempt(self, get):
        from ipaddress import ip_address
        from article_image import TIMEOUT

        now = [100.0]
        def fetch(session, url, **kwargs):
            now[0] += TIMEOUT
            return self.response(302, location="https://other.example/story")

        get.side_effect = fetch
        def resolve(host, port, deadline):
            if deadline <= now[0]:
                raise TimeoutError("lookup deadline exhausted")
            return {ip_address("93.184.216.34"): None}

        with patch("article_image._resolve_public_addresses", side_effect=resolve), patch(
            "article_image.time.monotonic", side_effect=lambda: now[0]
        ):
            self.assertEqual(article_image(BASE), (None, None, None, False))
        get.assert_called_once()

    def test_dns_deadline_and_global_slot_limit(self):
        entered = Event()
        released = Event()
        finished = Event()

        def blocked(*args, **kwargs):
            entered.set()
            try:
                released.wait(2)
                return self.dns("93.184.216.34")
            finally:
                finished.set()

        with patch("article_image._DNS_SLOTS", BoundedSemaphore(1)), patch(
            "article_image.socket.getaddrinfo", side_effect=blocked
        ) as dns:
            try:
                with self.assertRaises(TimeoutError):
                    _resolve_public_addresses("example.com", 443, time.monotonic() + 0.1)
                self.assertTrue(entered.is_set())
                with self.assertRaises(_LookupDeferred):
                    _resolve_public_addresses("other.example", 443, time.monotonic() + 1)
                dns.assert_called_once()
            finally:
                released.set()
                self.assertTrue(finished.wait(2))

    @patch("article_image.socket.getaddrinfo")
    @patch("curl_cffi.requests.Session.get", autospec=True)
    def test_private_redirect_never_connected(self, get, dns):
        dns.return_value = self.dns("93.184.216.34")
        get.return_value = self.response(302, location="http://169.254.169.254/")
        self.assertEqual(article_image(BASE), (None, None, None, False))
        get.assert_called_once()
        self.assertFalse(get.call_args.kwargs["allow_redirects"])

    @patch("article_image.socket.getaddrinfo")
    @patch("curl_cffi.requests.Session.get", autospec=True)
    def test_public_redirect_re_resolves_and_uses_final_base(self, get, dns):
        dns.side_effect = [self.dns("93.184.216.34"), self.dns("1.1.1.1")]

        def fetch(session, url, **kwargs):
            if url == BASE:
                return self.response(302, location="https://other.example/new/story")
            kwargs["content_callback"](b'<meta property="og:image" content="pic.jpg">')
            return self.response()

        get.side_effect = fetch
        self.assertEqual(article_image(BASE), ("https://other.example/new/pic.jpg", None, None, True))
        self.assertEqual(get.call_args_list[0].args[0].curl_options[CurlOpt.RESOLVE],
                         ["example.com:443:93.184.216.34"])
        self.assertEqual(get.call_args_list[1].args[0].curl_options[CurlOpt.RESOLVE],
                         ["other.example:443:1.1.1.1"])
        self.assertIsNot(get.call_args_list[0].args[0], get.call_args_list[1].args[0])
        self.assertIs(get.call_args_list[0].args[0].cookies.jar,
                      get.call_args_list[1].args[0].cookies.jar)

    @patch("article_image.socket.getaddrinfo")
    @patch("curl_cffi.requests.Session.get", autospec=True)
    def test_impersonated_retry_revalidates_dns(self, get, dns):
        dns.side_effect = [self.dns("93.184.216.34"), self.dns("127.0.0.1")]
        get.return_value = self.response(403)
        self.assertEqual(article_image(BASE), (None, None, None, False))
        get.assert_called_once()

    @patch("curl_cffi.requests.Session.get", autospec=True)
    def test_stalled_denial_still_gets_bounded_browser_retry(self, get):
        from ipaddress import ip_address
        from article_image import TIMEOUT

        now = [100.0]

        def fetch(session, url, **kwargs):
            if not kwargs["impersonate"]:
                now[0] += TIMEOUT
                raise RequestException("denial body stalled", CurlECode.OPERATION_TIMEDOUT, self.response(403))
            self.assertGreater(kwargs["timeout"], 0)
            self.assertLessEqual(kwargs["timeout"], TIMEOUT)
            kwargs["content_callback"](b'<meta property="og:image" content="/ready.jpg">')
            return self.response()

        get.side_effect = fetch
        with patch(
            "article_image._resolve_public_addresses",
            return_value={ip_address("93.184.216.34"): None},
        ), patch("article_image.time.monotonic", side_effect=lambda: now[0]):
            self.assertEqual(article_image(BASE), ("https://example.com/ready.jpg", None, None, True))
        self.assertEqual(get.call_count, 2)

    @patch("article_image.socket.getaddrinfo")
    @patch("curl_cffi.requests.Session.get", autospec=True)
    def test_fallback_redirect_validates_target(self, get, dns):
        dns.return_value = self.dns("93.184.216.34")
        get.side_effect = [self.response(403), self.response(302, location="http://127.0.0.1/")]
        self.assertEqual(article_image(BASE), (None, None, None, False))
        self.assertEqual(get.call_count, 2)
        self.assertEqual(get.call_args.kwargs["impersonate"], "chrome")

    @patch("article_image.socket.getaddrinfo")
    @patch("curl_cffi.requests.Session.get", autospec=True)
    def test_redirect_budget(self, get, dns):
        from article_image import MAX_REDIRECTS

        dns.return_value = self.dns("93.184.216.34")
        get.return_value = self.response(302, location=BASE)
        self.assertEqual(article_image(BASE), (None, None, None, False))
        self.assertEqual(get.call_count, MAX_REDIRECTS + 1)

    @patch("curl_cffi.requests.Session.get", autospec=True)
    def test_callback_aborts_at_limit(self, get):
        response = self.response()

        def fetch(session, url, **kwargs):
            callback = kwargs["content_callback"]
            self.assertEqual(callback(b"abc"), 3)
            self.assertEqual(callback(b"x" * HEAD_BYTES), CURL_WRITEFUNC_ERROR)
            self.assertFalse(kwargs.get("stream", False))
            raise RequestException("cap", CurlECode.WRITE_ERROR, response)

        get.side_effect = fetch
        self.assertEqual(_curl_prefix(BASE, {}, 10), (response, b"abc" + b"x" * (HEAD_BYTES - 3), False))

    @patch("article_image.socket.getaddrinfo")
    @patch("curl_cffi.requests.Session.get", autospec=True)
    def test_partial_timeout_preserves_metadata(self, get, dns):
        dns.return_value = self.dns("93.184.216.34")

        def fetch(session, url, **kwargs):
            kwargs["content_callback"](b'<head><!-- </head> --><script>const s="</head>";</script>')
            kwargs["content_callback"](b'</head><body><script type="application/ld+json">{"image":"/body.jpg"}</script>')
            raise RequestException("timeout", CurlECode.OPERATION_TIMEDOUT, self.response())

        get.side_effect = fetch
        self.assertEqual(article_image(BASE), ("https://example.com/body.jpg", None, None, True))

    @patch("article_image.socket.getaddrinfo")
    @patch("curl_cffi.requests.Session.get", autospec=True)
    def test_capped_miss_is_retryable(self, get, dns):
        dns.return_value = self.dns("93.184.216.34")

        def fetch(session, url, **kwargs):
            kwargs["content_callback"](b"x" * HEAD_BYTES)
            raise RequestException("cap", CurlECode.WRITE_ERROR, self.response())

        get.side_effect = fetch
        self.assertEqual(article_image(BASE), (None, None, None, False))

    @patch("article_image.socket.getaddrinfo")
    @patch("curl_cffi.requests.Session.get", autospec=True)
    def test_complete_miss_is_settled(self, get, dns):
        dns.return_value = self.dns("93.184.216.34")
        get.return_value = self.response()
        self.assertEqual(article_image(BASE), (None, None, None, True))

    def test_charset_detection_and_http_precedence(self):
        self.assertIn("żółć", _decode_html_prefix(
            '<meta charset="iso-8859-2">żółć'.encode("iso-8859-2"), {"content-type": "text/html"}
        ))
        self.assertEqual(_decode_html_prefix(b"caf\xe9", {"content-type": "text/html; charset=iso-8859-1"}), "café")

    @patch("article_image.socket.getaddrinfo")
    @patch("curl_cffi.requests.Session.get", autospec=True)
    def test_error_without_response_is_retryable(self, get, dns):
        dns.return_value = self.dns("93.184.216.34")
        get.side_effect = RequestException("error", CurlECode.WRITE_ERROR)
        self.assertEqual(article_image(BASE), (None, None, None, False))

    @patch("article_image.socket.getaddrinfo")
    @patch("curl_cffi.requests.Session.get", autospec=True)
    def test_unexpected_error_is_retryable(self, get, dns):
        dns.return_value = self.dns("93.184.216.34")
        get.side_effect = CurlError("unavailable")
        self.assertEqual(article_image(BASE), (None, None, None, False))

    def test_cookie_jar_survives_fresh_connections_without_leaking_to_other_host(self):
        from http.cookiejar import CookieJar

        seen = []

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                seen.append(self.headers.get("Cookie"))
                self.send_response(200)
                if self.path == "/set":
                    self.send_header("Set-Cookie", "gate=yes; Path=/")
                self.end_headers()
                self.wfile.write(b"ok")

            def log_message(self, *_args):
                pass

        with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                jar = CookieJar()
                port = server.server_port
                for host, path in (("first.example", "/set"), ("first.example", "/next"), ("other.example", "/next")):
                    options = {CurlOpt.PROXY: "", CurlOpt.RESOLVE: [f"{host}:{port}:127.0.0.1"]}
                    self.assertIsNotNone(_curl_prefix(f"http://{host}:{port}{path}", options, 5, cookies=jar))
                self.assertEqual(seen, [None, "gate=yes", None])
            finally:
                server.shutdown()
                thread.join()

    def test_native_callback_aborts_real_http_response(self):
        prefix = b"abc" + b"x" * (HEAD_BYTES - 3)
        payload = prefix + b"y" * 16_384

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                body = prefix if self.path == "/exact" else payload
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                try:
                    self.wfile.write(body)
                except (BrokenPipeError, ConnectionResetError):
                    pass

            def log_message(self, *_args):
                pass

        with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                url = f"http://127.0.0.1:{server.server_port}/"
                # Exercise the low-level callback on loopback, not the public URL gate.
                response, data, complete = _curl_prefix(url, {CurlOpt.PROXY: ""}, 10, impersonate=True)
                self.assertEqual((response.status_code, data, complete), (200, prefix, False))
                response, data, complete = _curl_prefix(url + "exact", {CurlOpt.PROXY: ""}, 10)
                self.assertEqual((response.status_code, data, complete), (200, prefix, True))
                self.assertEqual(article_image(url), (None, None, None, False))
            finally:
                server.shutdown()
                thread.join()


class BackfillTests(unittest.TestCase):
    def entries(self, count, **extra):
        return [
            {"link": f"https://example.com/{i}", "title": str(i), **extra}
            for i in range(count)
        ]

    def test_fills_missing_images_and_leaves_existing_alone(self):
        entries = self.entries(2)
        entries[0]["image"] = "https://cdn.test/kept.jpg"
        asked = []

        def lookup(url, session):
            asked.append(url)
            return "https://cdn.test/new.jpg", 800, 400, True

        found = backfill_images(entries, lookup=lookup)
        self.assertEqual(found, 1)
        self.assertEqual(asked, ["https://example.com/1"])
        self.assertEqual(entries[0]["image"], "https://cdn.test/kept.jpg")
        self.assertEqual(entries[1]["image"], "https://cdn.test/new.jpg")
        self.assertEqual(entries[1]["image_width"], 800)

    def test_settled_miss_is_remembered_so_it_is_not_refetched(self):
        entries = self.entries(1)
        backfill_images(entries, lookup=lambda url, session: (None, None, None, True))
        self.assertTrue(entries[0]["image_checked"])
        # Second run must not spend budget on it again.
        asked = []
        backfill_images(
            entries,
            lookup=lambda url, session: (asked.append(url), (None, None, None, True))[1],
        )
        self.assertEqual(asked, [])

    def test_local_dns_capacity_does_not_consume_attempts(self):
        entries = self.entries(1)

        def deferred(url, session):
            raise _LookupDeferred("DNS slots busy")

        for _ in range(4):
            backfill_images(entries, lookup=deferred)
        self.assertNotIn("image_attempts", entries[0])
        self.assertNotIn("image_checked", entries[0])
        self.assertEqual(backfill_images(
            entries, lookup=lambda url, session: ("https://cdn.test/a.jpg", None, None, True)
        ), 1)

    def test_transient_failure_stays_pending(self):
        # A timeout must not brand an article imageless forever.
        entries = self.entries(1)
        backfill_images(entries, lookup=lambda url, session: (None, None, None, False))
        self.assertNotIn("image_checked", entries[0])
        self.assertNotIn("image", entries[0])

    def test_budget_is_capped_and_spent_on_the_newest(self):
        # Entries arrive oldest-first, so the tail is what a reader sees first.
        entries = self.entries(10)
        asked = []

        def lookup(url, session):
            asked.append(url)
            return "https://cdn.test/x.jpg", None, None, True

        backfill_images(entries, limit=3, lookup=lookup)
        self.assertEqual(
            sorted(asked),
            sorted(f"https://example.com/{i}" for i in (7, 8, 9)),
        )

    def test_wall_clock_budget_stops_a_hung_origin_from_blocking_the_run(self):
        # 55 feeds each waiting out an unresponsive host would threaten the
        # scheduled job's timeout, so slow work is abandoned, not awaited.
        entries = self.entries(4)

        def lookup(url, session):
            if url.endswith(("2", "3")):
                time.sleep(0.6)
            return "https://cdn.test/fast.jpg", None, None, True

        found = backfill_images(entries, workers=4, max_seconds=0.15, lookup=lookup)
        self.assertEqual(found, 2)
        self.assertEqual(entries[0]["image"], "https://cdn.test/fast.jpg")
        # The slow two keep no verdict at all, so the next run retries them.
        for entry in entries[2:]:
            self.assertNotIn("image", entry)
            self.assertNotIn("image_checked", entry)

    def test_results_land_on_the_right_entry_when_they_finish_out_of_order(self):
        entries = self.entries(3)

        def lookup(url, session):
            if url.endswith("0"):
                time.sleep(0.2)  # finishes last despite being submitted first
            return f"https://cdn.test/{url[-1]}.jpg", None, None, True

        backfill_images(entries, workers=3, lookup=lookup)
        self.assertEqual(
            [e["image"] for e in entries],
            ["https://cdn.test/0.jpg", "https://cdn.test/1.jpg", "https://cdn.test/2.jpg"],
        )

    def test_a_raising_lookup_does_not_sink_the_feed(self):
        entries = self.entries(2)

        def lookup(url, session):
            if url.endswith("0"):
                raise RuntimeError("boom")
            return "https://cdn.test/ok.jpg", None, None, True

        self.assertEqual(backfill_images(entries, lookup=lookup), 1)
        self.assertEqual(entries[1]["image"], "https://cdn.test/ok.jpg")

    def test_entries_sharing_one_link_are_left_alone(self):
        # foobar2000 publishes 326 changelog entries across four URLs; one
        # picture repeated 326 times reads as a rendering bug, not illustration.
        entries = [{"link": "https://example.com/changelog", "title": str(i)} for i in range(3)]
        entries.append({"link": "https://example.com/article", "title": "own page"})
        asked = []

        def lookup(url, session):
            asked.append(url)
            return "https://cdn.test/x.jpg", None, None, True

        backfill_images(entries, lookup=lookup)
        self.assertEqual(asked, ["https://example.com/article"])

    def test_a_resolved_wrapper_is_what_gets_asked(self):
        # A Google News wrapper has no og:image; the article behind it does.
        entries = [
            {
                "link": "https://news.google.com/rss/articles/CBMiABC",
                "article_url": "https://www.reuters.com/world/story",
                "title": "t",
            }
        ]
        asked = []

        def lookup(url, session):
            asked.append(url)
            return None, None, None, True

        backfill_images(entries, lookup=lookup)
        self.assertEqual(asked, ["https://www.reuters.com/world/story"])

    def test_a_zero_budget_means_none_not_unlimited(self):
        # FEEDSEEK_IMAGE_LOOKUPS=0 is how you turn this off for one run; the
        # obvious reading of "if limit" turned it into no ceiling at all.
        entries = self.entries(5)
        asked = []
        backfill_images(entries, limit=0, lookup=lambda url, s: asked.append(url))
        self.assertEqual(asked, [])

    def test_nothing_to_do_makes_no_requests(self):
        entries = self.entries(3, image="https://cdn.test/a.jpg")
        called = []
        self.assertEqual(
            backfill_images(entries, lookup=lambda *a: called.append(a)), 0
        )
        self.assertEqual(called, [])

    def test_non_http_links_are_skipped(self):
        entries = [{"link": "magnet:?xt=urn:btih:abc", "title": "t"}]
        called = []
        backfill_images(entries, lookup=lambda *a: called.append(a))
        self.assertEqual(called, [])

    def test_transient_failure_is_retried_up_to_max_attempts(self):
        entries = self.entries(1)
        backfill_images(entries, lookup=lambda url, session: (None, None, None, False))
        self.assertEqual(entries[0]["image_attempts"], 1)
        self.assertEqual(entries[0]["image_attempt_url"], "https://example.com/0")
        self.assertNotIn("image_checked", entries[0])

        backfill_images(entries, lookup=lambda url, session: (None, None, None, False))
        self.assertEqual(entries[0]["image_attempts"], 2)
        self.assertEqual(entries[0]["image_attempt_url"], "https://example.com/0")
        self.assertNotIn("image_checked", entries[0])

        backfill_images(entries, lookup=lambda url, session: (None, None, None, False))
        self.assertEqual(entries[0]["image_attempts"], 3)
        self.assertEqual(entries[0]["image_attempt_url"], "https://example.com/0")
        self.assertNotIn("image_checked", entries[0])

        # Fourth run: must not be retried anymore (same URL, max attempts reached)
        called = []
        backfill_images(
            entries,
            lookup=lambda url, session: (called.append(url), (None, None, None, False))[1],
        )
        self.assertEqual(called, [])

    def test_successful_lookup_after_failures_cleans_up_attempts(self):
        entries = self.entries(1)
        call_count = [0]

        def lookup(url, session):
            call_count[0] += 1
            if call_count[0] <= 1:
                return None, None, None, False
            return "https://cdn.test/ok.jpg", 800, 400, True

        backfill_images(entries, lookup=lookup)
        self.assertEqual(entries[0]["image_attempts"], 1)
        self.assertEqual(entries[0]["image_attempt_url"], "https://example.com/0")
        self.assertNotIn("image", entries[0])

        backfill_images(entries, lookup=lookup)
        self.assertEqual(entries[0]["image"], "https://cdn.test/ok.jpg")
        self.assertNotIn("image_attempts", entries[0])
        self.assertNotIn("image_attempt_url", entries[0])

    def test_wrapper_url_failures_do_not_block_real_article_url(self):
        # After MAX_ATTEMPTS failures against a Google News wrapper URL,
        # setting article_url to the real article URL makes it eligible again.
        entries = [
            {
                "link": "https://news.google.com/rss/articles/CBMiABC",
                "article_url": "https://news.google.com/rss/articles/CBMiABC",
                "title": "t",
            }
        ]
        # Fail 3 times against the wrapper URL
        for _ in range(3):
            backfill_images(
                entries,
                lookup=lambda url, session: (None, None, None, False),
            )
        # After 3 failures, attempts should be capped for the wrapper URL
        self.assertEqual(entries[0]["image_attempts"], 3)
        self.assertEqual(entries[0]["image_attempt_url"], "https://news.google.com/rss/articles/CBMiABC")
        self.assertNotIn("image_checked", entries[0])
        
        # Fourth run with same wrapper URL: should not be retried
        called = []
        backfill_images(
            entries,
            lookup=lambda url, session: (called.append(url), (None, None, None, False))[1],
        )
        self.assertEqual(called, [])
        
        # Now set article_url to the real article - should be eligible again
        entries[0]["article_url"] = "https://www.reuters.com/world/story"
        called = []
        backfill_images(
            entries,
            lookup=lambda url, session: (called.append(url), ("https://cdn.test/ok.jpg", 800, 400, True))[1],
        )
        # Should have been looked up with the new URL
        self.assertEqual(called, ["https://www.reuters.com/world/story"])
        self.assertEqual(entries[0]["image"], "https://cdn.test/ok.jpg")
        # On successful lookup, attempt tracking is cleaned up
        self.assertNotIn("image_attempts", entries[0])
        self.assertNotIn("image_attempt_url", entries[0])


    def test_shared_target_is_skipped_even_when_siblings_are_resolved(self):
        """A shared page stays off-limits once its siblings stop being pending.

        The duplicate guard exists so one page's picture is not stamped onto
        every entry that links to it. Counting only pending entries would let
        the last unresolved sibling look unique and collect it anyway.
        """
        entries = self.entries(2)
        for entry in entries:
            entry["link"] = "https://example.test/shared"
        entries[0]["image"] = "https://cdn.test/already.jpg"

        called = []
        backfill_images(
            entries,
            lookup=lambda url, session: (called.append(url), (None, None, None, True))[1],
        )
        self.assertEqual(called, [])

    def test_lookup_abandoned_by_the_time_budget_still_counts_an_attempt(self):
        """A hung origin must reach the cap like any other dead end.

        The wall-clock budget abandons the future without a result, so nothing
        in the completion loop ever sees it. Left uncounted, an origin that
        hangs rather than refusing would be asked again on every run forever.
        """
        entries = self.entries(1)

        def hangs(url, session):
            time.sleep(0.4)
            return None, None, None, True

        backfill_images(entries, lookup=hangs, max_seconds=0.05, workers=1)
        self.assertEqual(entries[0]["image_attempts"], 1)
        self.assertEqual(entries[0]["image_attempt_url"], entries[0]["link"])

    def test_queued_lookups_are_not_charged_an_attempt(self):
        """Only a lookup that actually ran counts against the cap.

        The budget expires with far more lookups submitted than workers, so
        most futures are still queued. Charging those would retire entries
        that were never fetched at all - the opposite of what the cap is for.
        """
        entries = self.entries(3)

        def hangs(url, session):
            time.sleep(0.4)
            return None, None, None, True

        backfill_images(entries, lookup=hangs, max_seconds=0.05, workers=1)
        charged = [e for e in entries if e.get("image_attempts")]
        self.assertEqual(len(charged), 1, "only the one that started may be charged")


def fetch_with(result, **kwargs):
    """fetch_public_page with a stubbed transport result."""
    with patch("article_image._fetch_public_html", return_value=result):
        return fetch_public_page(BASE, time.monotonic() + 5, max_bytes=8, **kwargs)


class FetchPublicPageTests(unittest.TestCase):
    """fetch_public_page final URL and partial-body handling."""

    def test_returns_final_url_after_redirect(self):
        """Final URL after redirects is returned."""
        result = ("https://example.com/en/", 200, {"content-type": "text/html"}, b"<a>", True)
        self.assertEqual(fetch_with(result), ("https://example.com/en/", "<a>"))

    def test_capped_body_only_with_allow_partial(self):
        """Capped body is kept only with allow_partial."""
        result = (BASE, 200, {}, b"<nav>cut", False)
        self.assertIsNone(fetch_with(result))
        self.assertEqual(fetch_with(result, allow_partial=True), (BASE, "<nav>cut"))

    def test_non_200_and_failed_fetch_are_none(self):
        """Non-200 or failed fetch yields None."""
        self.assertIsNone(fetch_with((BASE, 404, {}, b"<nav>", False), allow_partial=True))
        self.assertIsNone(fetch_with(None, allow_partial=True))


if __name__ == "__main__":
    unittest.main()
