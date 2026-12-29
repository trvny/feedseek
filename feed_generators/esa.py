"""ESA feed: combined Atom from the European Space Agency's native RSS feeds —
the latest news, the per-programme feeds, the Webb/Hubble imagery feeds, and the
still-active blogs.esa.int mission blogs.

Notes on the source set (probed against esa.int):
  * www.esa.int lists its native feeds under ``/rss/<name>.rss``; the older
    ``/rssfeed/<Section_path>`` URLs are gone, and Corporate News and Week in
    Images have no successor. The specific feeds come before the overall latest
    news, so cross-source duplicates keep the more useful label.
  * esahubble.org/images shares no entries with the Webb or Hubble News feeds, so
    it is kept rather than skipped.
  * blogs.esa.int is a WordPress multisite; every sub-blog exposes ``/feed/``.
    Only the blogs still publishing are listed below -- the dormant ones
    (gaia, cryosat-ice-blog, thomas-pesquet, alexander-gerst, luca-parmitano,
    spaceport, ariane6, mex, eolaunches, ...) either 404 on /feed/ or stopped
    years ago, and the root https://blogs.esa.int/feed/ only carries the legacy
    root blog (last post 2020), not the sub-blogs. ``/atv/`` redirects to
    ``/orion/``, so only the latter is listed.
"""

import argparse
import sys

from multi_rss import run
from utils import REPO_SLUG

FEED_NAME = "esa"
ICON_URL = f"https://raw.githubusercontent.com/{REPO_SLUG}/main/assets/icons/esa.png"

_RSS = "https://www.esa.int/rss"
_BLOGS = "https://blogs.esa.int"
SOURCES = [
    ("Space Science", f"{_RSS}/science.rss", 30),
    ("Exploration", f"{_RSS}/human-and-robotic-exploration.rss", 30),
    ("Operations", f"{_RSS}/operations.rss", 30),
    ("Observing the Earth", f"{_RSS}/earth-observation-programmes.rss", 30),
    ("Space Transportation", f"{_RSS}/space-transportation.rss", 30),
    ("Navigation and Connectivity", f"{_RSS}/resilience-navigation-and-connectivity.rss", 30),
    ("Technology", f"{_RSS}/technology.rss", 30),
    ("Latest News", f"{_RSS}/latest-news-homepage.rss", 30),
    ("Webb News", "https://feeds.feedburner.com/esawebb/news/", 20),
    ("Webb Images", "https://feeds.feedburner.com/esawebb/images/", 30),
    ("Hubble News", "https://feeds.feedburner.com/hubble_news/", 20),
    ("Hubble Images", "https://esahubble.org/images/feed/", 30),
    # blogs.esa.int -- only the sub-blogs still publishing
    ("Campaign Earth", f"{_BLOGS}/campaignearth/feed/", 10),
    ("To Mars and Back", f"{_BLOGS}/to-mars-and-back/feed/", 10),
    ("Exploration Blog", f"{_BLOGS}/exploration/feed/", 10),
    ("CAVES & Pangaea", f"{_BLOGS}/caves/feed/", 10),
    ("Proba-3 Blog", f"{_BLOGS}/proba-3/feed/", 10),
    ("Space Safety", f"{_BLOGS}/spacesafety-community/feed/", 10),
    ("Concordia", f"{_BLOGS}/concordia/feed/", 10),
    ("Orion Blog", f"{_BLOGS}/orion/feed/", 10),
    ("Clean Space", f"{_BLOGS}/cleanspace/feed/", 10),
    ("Rocket Science", f"{_BLOGS}/rocketscience/feed/", 10),
]

# Article URLs moved to /articles/... in late 2026: current portal labels plus
# the ones cached entries may still carry.
MOVED_SOURCES = [label for label, url, _ in SOURCES if url.startswith(_RSS)] + [
    "Newsroom", "Corporate News", "Space News", "Launchers", "Navigation",
    "Telecommunications", "Week in Images",
]


def main(full=False):
    return run(
        feed_name=FEED_NAME,
        title="ESA",
        subtitle="Combined European Space Agency feed: latest news, the "
                 "per-programme feeds (Space Science, Exploration, Operations, "
                 "Observing the Earth, Space Transportation, Navigation and "
                 "Connectivity, Technology), the Webb and Hubble imagery feeds, "
                 "and the active blogs.esa.int mission blogs.",
        blog_url="https://www.esa.int/",
        author="ESA",
        sources=SOURCES,
        max_entries=250,
        moved_sources=MOVED_SOURCES,
        icon=ICON_URL,
        full=full,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Generate the ESA Atom feed")
    parser.add_argument("--full", action="store_true", help="Ignore cache and rebuild from scratch")
    sys.exit(0 if main(full=parser.parse_args().full) else 1)
