import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "feed_generators"))

import bsky
import cloud


class SourceTests(unittest.TestCase):
    def test_sdk_release_fragments_and_day_first_dates(self):
        def release(n, stamp):
            return f'<section id="version-{n}"><h2>Version {n}</h2><p><strong>{stamp}</strong></p><p>Changes</p></section>'

        html = (
            release(3, "03.11.2026") + release(2, "invalid") + release(1, "02.11.2026")
        )
        with patch.object(bsky, "get_html", return_value=html):
            rows = bsky.scrape_releases({bsky.CHANGELOG_URL + "#version-1"})
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["link"], bsky.CHANGELOG_URL + "#version-3")
        self.assertEqual(rows[0]["description"], "Changes")
        self.assertEqual(rows[0]["date"].date().isoformat(), "2026-11-03")

    def test_news_scope_and_cache(self):
        def card(href):
            return f"""<a href="{href}"><time datetime="2026-11-19T12:00:00Z"></time>
                <div level="heading">News</div><div level="body" size="400">Detail</div></a>"""

        html = (
            "<main>"
            + "".join(
                map(
                    card,
                    [
                        "/pl/newsroom/news/new/",
                        cloud.NEWS_URL + "new",
                        cloud.NEWS_URL + "old/",
                        "/pl/newsroom/local_zone_launch_in_prague/",
                        "/pl/ovhcloud-new-generation-advance-bare-metal-servers/",
                        "https://other.example/pl/newsroom/news/new/",
                        "https://other.example/",
                        "/pl/newsroom/",
                    ],
                )
            )
            + "</main>"
        )
        with patch.object(cloud, "get_html", return_value=html):
            rows = cloud.scrape_news({cloud.NEWS_URL + "old"})
        self.assertEqual(
            [r["link"] for r in rows],
            [
                cloud.NEWS_URL + "new/",
                "https://corporate.ovhcloud.com/pl/newsroom/local_zone_launch_in_prague/",
                "https://corporate.ovhcloud.com/pl/ovhcloud-new-generation-advance-bare-metal-servers/",
            ],
        )
        self.assertEqual(rows[0]["description"], "Detail")

    def test_changelog_release_links(self):
        html = """<main><li><time datetime="2026-11-25"></time><h3>SDK</h3><p>Release</p>
            <a href="https://pypi.org/project/ovhcloud/0.3.0/">Package</a></li>
            <li><time datetime="2026-11-25"></time><h3>Hub</h3><a href="/reference">Docs</a></li>
            <li><time datetime="2026-11-25"></time><h3>Bad</h3><a href="javascript:void(0)">Bad</a></li></main>"""
        with patch.object(cloud, "get_html", return_value=html):
            rows = cloud.scrape_changelog(set())
        self.assertEqual(
            [row["link"] for row in rows],
            [
                "https://pypi.org/project/ovhcloud/0.3.0/",
                "https://developers.eu.ovhcloud.com/reference",
            ],
        )

    def test_missing_html(self):
        for module, scrape in (
            (bsky, bsky.scrape_releases),
            (cloud, cloud.scrape_news),
            (cloud, cloud.scrape_changelog),
        ):
            with patch.object(module, "get_html", return_value=None):
                self.assertEqual(scrape(set()), [])
