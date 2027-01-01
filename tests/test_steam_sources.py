import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "feed_generators"))

import steam  # noqa: E402


class SteamFeedTests(unittest.TestCase):
    def test_group_1850_present_with_pl_locale(self):
        urls = [url for _, url, _ in steam.SOURCES]
        self.assertIn(
            "https://store.steampowered.com/feeds/news/group/1850/?cc=PL&l=polish",
            urls,
        )

    def test_steam_workshop_community_rss_present(self):
        labels = {label: url for label, url, _ in steam.SOURCES}
        self.assertEqual(
            labels.get("Steam Workshop"),
            "https://steamcommunity.com/games/SteamWorkshop/rss",
        )

    def test_steam_news_app_and_groups_present(self):
        urls = [url for _, url, _ in steam.SOURCES]
        self.assertIn(
            "https://store.steampowered.com/feeds/news/app/593110/?cc=PL&l=polish",
            urls,
        )
        for gid in ("45479024", "39049601", "4145017"):
            self.assertIn(
                f"https://store.steampowered.com/feeds/news/group/{gid}/?cc=PL&l=polish",
                urls,
            )


if __name__ == "__main__":
    unittest.main()
