"""The Batch / DeepLearning.AI feed.

Neither deeplearning.ai listing exposes a working feed; both are server-rendered
Next.js pages:

    - The Batch  https://www.deeplearning.ai/the-batch/  -> issue cards in the
      serialized page payload (title, href, excerpt, date in the eyebrow)
    - Blog       https://www.deeplearning.ai/blog/       -> HTML cards

One fetch per listing per run; history accumulates in the cache.
"""

import argparse
import json
import re
import sys
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from multi_rss import get_html, parse_date, run
from utils import sanitize_xml, setup_logging

logger = setup_logging()

FEED_NAME = "thebatch"
BATCH_URL = "https://www.deeplearning.ai/the-batch/"
DLAI_BLOG_URL = "https://www.deeplearning.ai/blog/"
_PAYLOAD_RE = re.compile(r'self\.__next_f\.push\(\[1,("(?:[^"\\]|\\.)*")\]\)')


def _batch_cards(html):
    """Issue cards from the page's serialized Next.js payload."""
    payload = "".join(json.loads(chunk) for chunk in _PAYLOAD_RE.findall(html))
    cards = []
    for match in re.finditer(r'"cards":(?=\[)', payload):
        try:
            found, _ = json.JSONDecoder().raw_decode(payload, match.end())
        except ValueError:
            continue
        cards += [card for card in found if isinstance(card, dict)]
    return [card for card in cards if str(card.get("href", "")).startswith("/the-batch/issue-")]


def _clean(text, limit=500):
    text = BeautifulSoup(text or "", "html.parser").get_text(" ", strip=True)
    return sanitize_xml(re.sub(r"\s+", " ", text))[:limit]


def _entry(label, page_url, href, title, date, description, known_links):
    link = urljoin(page_url, href).rstrip("/") + "/"
    title = _clean(title, 200)
    if link in known_links or not title:
        return None
    logger.info("  [%s] %s", label, title)
    return {
        "title": title, "link": link, "date": parse_date(date) if date else None,
        "description": _clean(description) or title, "source": label,
    }


def scrape_thebatch(known_links):
    label = "The Batch"
    html = get_html(BATCH_URL)
    if html is None:
        return []
    cards = _batch_cards(html)
    if not cards:
        logger.warning("  [%s] no issues in the page payload; structure may have changed", label)
    entries = []
    for card in cards:
        try:
            entries.append(_entry(
                label, BATCH_URL, card["href"], card.get("title"),
                (card.get("eyebrow") or {}).get("title"), card.get("excerpt"), known_links,
            ))
        except Exception as e:
            logger.warning("  [%s] skipping malformed card: %s", label, e)
    return [entry for entry in entries if entry]


def scrape_blog(known_links):
    label = "DeepLearning.AI Blog"
    html = get_html(DLAI_BLOG_URL)
    if html is None:
        return []
    cards = [
        card for card in BeautifulSoup(html, "html.parser").select('a[href^="/blog/"]')
        if card.find("h2") and card.find("time", datetime=True)
    ]
    if not cards:
        logger.warning("  [%s] no posts matched; structure may have changed", label)
    entries = []
    for card in cards:
        summary = card.find("p")
        entries.append(_entry(
            label, DLAI_BLOG_URL, card["href"], card.h2.get_text(" ", strip=True),
            card.time["datetime"], summary.get_text(" ", strip=True) if summary else "", known_links,
        ))
    return [entry for entry in entries if entry]


def main(full=False):
    return run(
        feed_name=FEED_NAME,
        title="The Batch / DeepLearning.AI",
        subtitle="The Batch newsletter issues and the DeepLearning.AI blog.",
        blog_url="https://www.deeplearning.ai/the-batch",
        author="DeepLearning.AI",
        extra_scrapers=[scrape_thebatch, scrape_blog],
        full=full,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Generate The Batch Atom feed")
    parser.add_argument("--full", action="store_true", help="Ignore cache and rebuild from scratch")
    sys.exit(0 if main(full=parser.parse_args().full) else 1)
