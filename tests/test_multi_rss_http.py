"""Regression coverage for protected proxy transport."""

import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "feed_generators"))
import multi_rss  # noqa: E402
from request_pacer import RequestPacer  # noqa: E402


class MultiRssHttpTests(unittest.TestCase):
    """Verify protected proxy isolation and origin failure handling."""

    def test_terminal_proxy_limit_does_not_fall_through_to_second_client(self):
        """Do not retry through a different HTTP client after terminal 429."""
        response = SimpleNamespace(status_code=429, headers={"Retry-After": "120"})
        with (
            patch.object(multi_rss, "_PROXY_PACER", RequestPacer()),
            patch.object(multi_rss, "_fetch_impersonated", return_value=response) as first,
            patch.object(multi_rss, "_fetch_plain") as second,
        ):
            self.assertIsNone(multi_rss.get_html("https://feeds.bartek.lol/1337x"))
            self.assertIsNone(multi_rss.get_html("https://feeds.bartek.lol/download-soundtracks"))
        first.assert_called_once()
        second.assert_not_called()

    def test_torrentclaw_uses_identified_public_client(self):
        url = "https://torrentclaw.com/api/rss/recent"
        response = SimpleNamespace(status_code=200, text="ok")
        with (
            patch.object(multi_rss, "_TORRENTCLAW_PACER", RequestPacer()),
            patch.object(multi_rss.requests, "get", return_value=response) as plain,
            patch.object(multi_rss, "_fetch_impersonated") as impersonated,
        ):
            self.assertEqual(multi_rss.get_html(url), "ok")
        plain.assert_called_once_with(url, headers=multi_rss.FEEDSEEK_HEADERS, timeout=30)
        impersonated.assert_not_called()

    def test_torrentclaw_respects_terminal_retry_after(self):
        response = SimpleNamespace(status_code=429, headers={"Retry-After": "120"})
        with (
            patch.object(multi_rss, "_TORRENTCLAW_PACER", RequestPacer()),
            patch.object(multi_rss, "_fetch_plain", return_value=response) as plain,
            patch.object(multi_rss, "_fetch_impersonated") as impersonated,
        ):
            self.assertIsNone(multi_rss.get_html("https://torrentclaw.com/api/rss/recent"))
            self.assertIsNone(multi_rss.get_html("https://torrentclaw.com/news"))
        plain.assert_called_once()
        impersonated.assert_not_called()

    def test_malformed_url_is_unavailable(self):
        """Invalid authorities fail without contacting either client."""
        with (
            patch.object(multi_rss, "_fetch_impersonated") as first,
            patch.object(multi_rss, "_fetch_plain") as second,
        ):
            self.assertIsNone(multi_rss.get_html("https://[broken/"))
        first.assert_not_called()
        second.assert_not_called()

    def test_other_hosts_keep_existing_client_fallback(self):
        """Ordinary origin fetches do not enter the protected proxy gate."""
        response = SimpleNamespace(status_code=200, text="ok")
        with (
            patch.object(multi_rss, "_fetch_impersonated", return_value=None),
            patch.object(multi_rss, "_fetch_plain", return_value=response),
            patch.object(multi_rss._PROXY_PACER, "request") as gate,
        ):
            self.assertEqual(multi_rss.get_html("https://example.test/"), "ok")
        gate.assert_not_called()


if __name__ == "__main__":
    unittest.main()
