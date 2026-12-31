"""APA (American Psychological Association) feed: APA news, APA Style blog,
Monitor on Psychology, and selected PsycNet journal TOC RSS feeds.

All sources are native RSS, so the generator is a plain ``multi_rss.run``
aggregate.
"""

import argparse
import sys

from multi_rss import run

FEED_NAME = "apa"
BLOG_URL = "https://www.apa.org/news/"

SOURCES = [
    ("APA News", "https://www.apa.org/news/apa/rss.xml", 30),
    ("APA Style Blog", "https://apastyle.apa.org/blog/rss.xml", 30),
    ("APA Monitor", "https://www.apa.org/monitor/monitor-rss.xml", 30),
    ("Psychological Review", "https://psycnet.apa.org/journals/rev.rss", 20),
    ("Technology, Mind, and Behavior", "https://psycnet.apa.org/journals/tmb.rss", 20),
    ("Emotion", "https://psycnet.apa.org/journals/emo.rss", 20),
    ("European Psychologist", "https://psycnet.apa.org/journals/epp.rss", 20),
    ("Experimental Psychology", "https://psycnet.apa.org/journals/zea.rss", 20),
    ("Psychology of Popular Media", "https://psycnet.apa.org/journals/ppm.rss", 20),
    ("Psychology of Men & Masculinities", "https://psycnet.apa.org/journals/men.rss", 20),
    ("Experimental and Clinical Psychopharmacology", "https://psycnet.apa.org/journals/pha.rss", 20),
    ("Psychology of Addictive Behaviors", "https://psycnet.apa.org/journals/adb.rss", 20),
    ("Dreaming", "https://psycnet.apa.org/journals/drm.rss", 20),
    ("Psychological Bulletin", "https://psycnet.apa.org/journals/bul.rss", 20),
]


def main(full=False):
    return run(
        feed_name=FEED_NAME,
        title="APA — American Psychological Association",
        subtitle="APA news, APA Style blog, Monitor on Psychology, and PsycNet "
                 "journal table-of-contents feeds.",
        blog_url=BLOG_URL,
        author="American Psychological Association",
        sources=SOURCES,
        max_entries=240,
        full=full,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Generate the APA Atom feed")
    parser.add_argument(
        "--full", action="store_true", help="Ignore cache and rebuild from scratch"
    )
    sys.exit(0 if main(full=parser.parse_args().full) else 1)
