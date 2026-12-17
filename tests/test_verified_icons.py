"""Shared favicon routing stays stable for feeds and external readers."""

import sys
import unittest
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "feed_generators"))

from feedgen.feed import FeedGenerator  # noqa: E402

from utils import (  # noqa: E402
    FAVICON_PROXY_ORIGIN,
    favicon_proxy,
    favicon_url,
    large_icon,
    setup_feed_links,
)


def feed_with(feed_name, blog_url, icon=None):
    """Build a feed with managed icon metadata."""
    fg = FeedGenerator()
    fg.id(blog_url)
    fg.title(feed_name)
    setup_feed_links(fg, blog_url, feed_name, icon=icon)
    return fg


class ManagedIconTests(unittest.TestCase):
    """Managed favicon URLs and migration invariants."""

    def test_managed_icon_uses_protected_domain(self):
        """Publish the WAF-protected hostname."""
        self.assertEqual(
            FAVICON_PROXY_ORIGIN, "https://feeds.bartek.lol/favicon"
        )

    def test_legacy_managed_explicit_icon_keeps_original_asset_and_provider(self):
        """Keep the explicit asset and resolver across host migration."""
        from utils import _managed_explicit_icon

        legacy = (
            "https://feeds-proxy.travny.workers.dev/favicon?domain=wykop.pl&sz=64"
            "&provider=duckduckgo&url=https%3A%2F%2Fwykop.pl%2Ffavicon.png"
        )
        migrated = _managed_explicit_icon("https://wykop.pl/", legacy)
        query = parse_qs(urlsplit(migrated).query)
        self.assertTrue(migrated.startswith(FAVICON_PROXY_ORIGIN))
        self.assertEqual(query["url"], ["https://wykop.pl/favicon.png"])
        self.assertEqual(query["provider"], ["duckduckgo"])
        self.assertNotIn("feeds-proxy.travny.workers.dev", query["url"][0])

    def test_legacy_managed_icon_preserves_override_domain(self):
        """Keep the requested domain across host migration."""
        from utils import _managed_explicit_icon

        icon = (
            "https://feeds-proxy.travny.workers.dev/favicon?domain=en.wikiquote.org"
            "&sz=64&provider=duckduckgo"
        )
        migrated = _managed_explicit_icon(
            "https://gist.github.com/trvny/example", icon
        )
        query = parse_qs(urlsplit(migrated).query)
        self.assertEqual(query["domain"], ["en.wikiquote.org"])
        self.assertEqual(query["provider"], ["duckduckgo"])
        self.assertTrue(migrated.startswith(FAVICON_PROXY_ORIGIN))

    def test_managed_icon_drops_non_https_explicit_url(self):
        """Reject non-HTTPS explicit assets."""
        from utils import _managed_explicit_icon

        icon = favicon_proxy("example.com", url="http://example.com/favicon.ico")
        managed = _managed_explicit_icon("https://example.com/", icon)
        query = parse_qs(urlsplit(managed).query)
        self.assertEqual(query["domain"], ["example.com"])
        self.assertNotIn("url", query)

    def test_default_icon_uses_feedseek_resolver(self):
        """Use the protected resolver by default."""
        icon = favicon_url("https://example.com/blog")
        parts = urlsplit(icon)

        self.assertEqual(
            f"{parts.scheme}://{parts.netloc}{parts.path}",
            FAVICON_PROXY_ORIGIN,
        )
        self.assertEqual(parse_qs(parts.query), {"domain": ["example.com"], "sz": ["64"]})

    def test_provider_preference_survives_the_stable_proxy(self):
        """Keep provider preference and size."""
        icon = favicon_proxy("nasa.gov", provider="duckduckgo", sz=32)
        query = parse_qs(urlsplit(icon).query)

        self.assertEqual(query["domain"], ["nasa.gov"])
        self.assertEqual(query["provider"], ["duckduckgo"])
        self.assertEqual(query["sz"], ["32"])

    def test_explicit_source_icon_is_preserved_as_first_resolver_candidate(self):
        """Keep explicit source assets."""
        fg = feed_with(
            "wykop",
            "https://wykop.pl/",
            icon="https://wykop.pl/static/img/favicons/favicon.png",
        )
        query = parse_qs(urlsplit(fg.icon()).query)

        self.assertEqual(query["domain"], ["wykop.pl"])
        self.assertEqual(
            query["url"],
            ["https://wykop.pl/static/img/favicons/favicon.png"],
        )

    def test_feed_gets_small_icon_and_large_logo_on_same_service(self):
        """Use one resolver for both icon sizes."""
        fg = feed_with("ubuntu", "https://ubuntu.com/blog")

        self.assertTrue(fg.icon().startswith(FAVICON_PROXY_ORIGIN))
        self.assertTrue(fg.logo().startswith(FAVICON_PROXY_ORIGIN))
        self.assertEqual(parse_qs(urlsplit(fg.icon()).query)["sz"], ["64"])
        self.assertEqual(parse_qs(urlsplit(fg.logo()).query)["sz"], ["256"])

    def test_large_icon_resizes_feedseek_and_google_resolvers_only(self):
        """Resize only managed resolver URLs."""
        managed = favicon_proxy("example.com", sz=64)
        self.assertEqual(
            parse_qs(urlsplit(large_icon(managed)).query)["sz"],
            ["256"],
        )
        self.assertEqual(
            large_icon("https://www.google.com/s2/favicons?domain=x.test&sz=64"),
            "https://www.google.com/s2/favicons?domain=x.test&sz=256",
        )
        self.assertEqual(
            large_icon("https://example.com/icon.png?sz=1"),
            "https://example.com/icon.png?sz=1",
        )

    def test_unparseable_site_falls_back_without_inventing_a_domain(self):
        """Preserve unparseable source URLs."""
        self.assertEqual(favicon_url("not a url"), "not a url")


if __name__ == "__main__":
    unittest.main()
