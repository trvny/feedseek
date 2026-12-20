"""KCH: Chrzanów county news, culture, public notices and police updates."""

import argparse
import re
import sys
from datetime import UTC, datetime
from functools import partial
from urllib.parse import urlencode, urljoin, urlsplit
from zoneinfo import ZoneInfo

from bs4 import BeautifulSoup
from google_news import is_wrapper
from multi_rss import get_html, run, scrape_feed
from utils import normalize_link, sanitize_xml, setup_logging, sort_posts_for_feed

logger = setup_logging()

FEED_NAME = "kch"
BLOG_URL = "https://przelom.pl/"
POLICE_LOCAL_URL = "https://chrzanow.policja.gov.pl/kch/aktualnosci"
POLICE = "Policja"
ZKKM_URL = "https://www.zkkm.pl/"
ZKKM = "ZKKM Chrzanów"
MAX_ENTRIES = 160
WARSAW = ZoneInfo("Europe/Warsaw")

# Local native feeds; refresh cached metadata through the shared pipeline.
SOURCES = [
    ("Przełom", "https://przelom.pl/pl/rss.xml", 25),
    ("MBP Chrzanów", "https://www.mbp.chrzanow.pl/feed/", 15),
    ("MCKiS Chrzanów", "https://www.mckis.chrzanow.pl/feed/", 15),
    ("ChTVL", "https://chtvl.chrzanow.pl/feed/", 15),
    ("ChrzanowCity", "https://chrzanowcity.pl/feed/", 15),
    ("BIP Powiat Chrzanowski", "https://bip.malopolska.pl/api/contexts/spchrzanow/rss", 15),
]

# The supplied Atom topic has an equivalent RSS endpoint with resolvable
# Google News wrapper links. NaszeMiasto's direct RSS endpoint returns 403.
GOOGLE_TOPIC_URL = (
    "https://news.google.com/rss/topics/CAAqHAgKIhZDQklTQ2pvSWJHOWpZV3hmZGpJb0FBU"
    "AE/sections/CAQiUENCSVNOam9JYkc5allXeGZkakpDRUd4dlkyRnNYM1l5WDNObFkzUnBiMjV5"
    "Q3hJSkwyMHZNREl5WW5OdWVnc0tDUzl0THpBeU1tSnpiaWdBKjEIACotCAoiJ0NCSVNGem9JYkc5"
    "allXeGZkako2Q3dvSkwyMHZNREl5WW5OdUtBQVABUAE?hl=pl&gl=PL&ceid=PL%3Apl&oc=11"
)


def google_search(query):
    """Polish Google News RSS; scope by publisher and local geography."""
    return "https://news.google.com/rss/search?" + urlencode({
        "q": query, "hl": "pl", "gl": "PL", "ceid": "PL:pl",
    })


LOCAL_QUERY = "(Chrzanów OR Trzebinia OR Libiąż OR Alwernia OR Babice)"
FILTERED_SOURCES = [
    ("Kulturalny Chrzanów", "https://kulturalnychrzanow.pl/feed", 10),
    ("NaszeMiasto", google_search("site:chrzanow.naszemiasto.pl when:30d"), 20),
    ("Gazeta Krakowska", "https://gazetakrakowska.pl/rss/gazetakrakowska.xml", 15),
    ("Gazeta Krakowska", google_search(f"site:gazetakrakowska.pl {LOCAL_QUERY} when:30d"), 20),
    (POLICE, "https://malopolska.policja.gov.pl/dokumenty/rss/386-rss-157.rss", 15),
    ("Google News", GOOGLE_TOPIC_URL, 20),
]

# Geographic scope belongs to the upstream query, not the display label.
SCOPED_URLS = {GOOGLE_TOPIC_URL, google_search("site:chrzanow.naszemiasto.pl when:30d")}

# Hard ceilings; the shared allocator deals slots round-robin. Google and
# broad regional sources cannot displace the smaller local institutions.
PER_SOURCE_CAP = {
    "Przełom": 35,
    "MBP Chrzanów": 18,
    "MCKiS Chrzanów": 18,
    "ChTVL": 15,
    "ChrzanowCity": 8,
    "BIP Powiat Chrzanowski": 18,
    "Kulturalny Chrzanów": 8,
    "NaszeMiasto": 18,
    "Gazeta Krakowska": 15,
    POLICE: 20,
    ZKKM: 10,
    "Google News": 15,
}

SOURCE_TAGS = {
    "MBP Chrzanów": "official",
    "MCKiS Chrzanów": "official",
    "BIP Powiat Chrzanowski": "official",
    POLICE: "official",
    ZKKM: "official",
}

_LOCAL = re.compile(
    r"\b(?:chrzan[oó]w\w*|trzebin\w*|libi[aą][zż]\w*|alwern\w*|"
    r"balin\w*|bol[eę]cin\w*|m[lł]oszow\w*|"
    r"kwacza[lł]\w*|wygie[lł]zow\w*|gmin(?:a|y|ie|ę)\s+babice)\b",
    re.IGNORECASE,
)


# Case-sensitive place-name forms; avoid the common noun "amphibians".
_PLAZA = re.compile(r"\b(?i:w|z|do|na)\s+P[łl]az(?:ie|y|ę|a)\b")
_BABICE = re.compile(r"\bbabic(?:e|ach|om|ami)?\b", re.IGNORECASE)
_OTHER_BABICE = re.compile(r"\bstar(?:e|ych|ym)\s+babic\w*\b", re.IGNORECASE)


def is_local(entry, *, scoped=False):
    """Filter broad streams by story text, not the Google publisher suffix."""
    title = entry.get("title") or ""
    if is_wrapper(entry.get("link")):
        text = title.rsplit(" - ", 1)[0]
    else:
        text = f"{title} {entry.get('description') or ''}"
    return bool(
        _LOCAL.search(text) or _PLAZA.search(text)
        or (scoped and _BABICE.search(text) and not _OTHER_BABICE.search(text))
    )


def scrape_filtered(label, url, cap, known_links, *, scoped=False):
    """Select a fixed newest local window before skipping cached links."""
    entries = scrape_feed(label, url, set(), cap=None)
    eligible = []
    for entry in entries:
        if not is_local(entry, scoped=scoped):
            continue
        if is_wrapper(entry.get("link")):
            title, separator, publisher = entry["title"].rpartition(" - ")
            if separator and title.strip() and publisher.strip():
                entry["title"] = title.strip()
                entry["categories"] = [publisher.strip()]
        eligible.append(entry)
    eligible = sort_posts_for_feed(eligible)
    return [entry for entry in eligible[-cap:] if entry["link"] not in known_links]


def scrape_local_police(known_links):
    """Official KPP listing; include local releases without place names."""
    html = get_html(POLICE_LOCAL_URL)
    if not html:
        logger.warning("KPP Chrzanow listing unavailable")
        return []
    entries = []
    matched = 0
    for card in BeautifulSoup(html, "html.parser").select("li.nnews")[:30]:
        anchor = card.select_one("a[href]")
        heading = card.select_one("h3")
        stamp = card.select_one("time[datetime]")
        if not anchor or not heading or not stamp:
            continue
        try:
            link = urljoin(f"{POLICE_LOCAL_URL}/", anchor["href"])
            parts = urlsplit(link)
            hostname = parts.hostname
            date = datetime.strptime(stamp["datetime"], "%Y-%m-%d")
        except ValueError:
            continue
        title = sanitize_xml(heading.get_text(" ", strip=True))
        body = card.select_one("p")
        description = sanitize_xml(body.get_text(" ", strip=True))[:500] if body else title
        if not title:
            continue
        entry = {
            "title": title,
            "link": link,
            "date": date.replace(tzinfo=WARSAW).astimezone(UTC),
            "description": description or title,
            "source": POLICE,
        }
        local_release = (
            hostname == "chrzanow.policja.gov.pl"
            and parts.path.startswith("/kch/aktualnosci/")
        )
        regional_release = hostname == "malopolska.policja.gov.pl" and is_local(entry)
        if local_release or regional_release:
            matched += 1
            if link not in known_links:
                entries.append(entry)
    if not matched:
        logger.warning("KPP Chrzanow listing contains no parseable local releases")
    return entries


def _zkkm_link(url):
    """ZKKM identifies each notice by its dated path alone."""
    return normalize_link(url.partition("#")[0].partition("?")[0])


def scrape_zkkm(known_links):
    """Read passenger notices from the official Chrzanów transport authority."""
    html = get_html(ZKKM_URL)
    if not html:
        logger.warning("ZKKM listing unavailable")
        return []
    known = {_zkkm_link(url) for url in known_links}
    seen = set()
    entries = []
    for card in BeautifulSoup(html, "html.parser").select(".item.news", limit=24):
        anchor = card.select_one(".item-title a[href]")
        if not anchor:
            continue
        try:
            link = _zkkm_link(urljoin(ZKKM_URL, anchor["href"]))
            # The permalink carries the publication date. Service dates occur in the copy.
            match = re.fullmatch(
                r"https://zkkm\.pl/aktualnosci/[\w-]+,(\d{4}-\d{2}-\d{2}),\w+\.html", link
            )
            if not match or link in seen:
                continue
            date = datetime.strptime(match[1], "%Y-%m-%d")
        except ValueError:
            continue
        title = sanitize_xml(anchor.get_text(" ", strip=True))
        body = card.select_one(".item-text")
        description = sanitize_xml(body.get_text(" ", strip=True))[:500] if body else ""
        if not title or re.search(r"godziny pracy biura|ZKKM .*nieczynny", title, re.IGNORECASE):
            continue
        if not re.search(
            r"\b(?:autobus|kurs|lini|przystan|rozkład|komunikacj|objazd|bilet|taryf)",
            f"{title} {description}", re.IGNORECASE,
        ):
            continue
        seen.add(link)
        entries.append({
            "title": title,
            "link": link,
            "date": date.replace(tzinfo=WARSAW).astimezone(UTC),
            "description": description or title,
            "source": ZKKM,
        })
    newest = sort_posts_for_feed(entries)[-PER_SOURCE_CAP[ZKKM]:]
    return [entry for entry in newest if entry["link"] not in known]


def main(full=False):
    """Publish through the normal XML, cache and Model Feed pipeline."""
    return run(
        feed_name=FEED_NAME,
        title="KCH",
        subtitle="Chrzanów i powiat chrzanowski: wiadomości, kultura, komunikacja, BIP i policja.",
        blog_url=BLOG_URL,
        author="various",
        sources=SOURCES,
        source_workers=6,
        extra_workers=4,
        extra_scrapers=(
            scrape_local_police,
            scrape_zkkm,
            *(
                partial(scrape_filtered, label, url, cap, scoped=url in SCOPED_URLS)
                for label, url, cap in FILTERED_SOURCES
            ),
        ),
        source_tags=SOURCE_TAGS,
        max_entries=MAX_ENTRIES,
        per_source_cap=PER_SOURCE_CAP,
        language="pl",
        full=full,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Generate the KCH Atom feed")
    parser.add_argument("--full", action="store_true", help="Ignore cache and rebuild from scratch")
    sys.exit(0 if main(full=parser.parse_args().full) else 1)
