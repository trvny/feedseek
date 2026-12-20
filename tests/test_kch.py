"""Locality, source caps and official KPP parsing."""

import sys
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "feed_generators"))

import kch
from multi_rss import apply_per_source_cap

NOW = datetime(2026, 12, 8, tzinfo=UTC)


class KchTests(unittest.TestCase):
    """KCH aggregation regressions."""

    def test_zkkm_listing(self):
        """Pinned service dates must not replace the original publication day."""
        path = (
            "/aktualnosci/kursowanie-autobusow-w-okresie-swiateczno-noworocznym-"
            "20262027,2026-11-24,p.html"
        )
        url = "https://www.zkkm.pl" + path
        card = f"""
        <div class="item news linked-item">
          <div class="item-date">24 listopada 2026</div>
          <h2 class="item-title"><a href="{path}">
            Kursowanie autobusów w okresie Świąteczno - Noworocznym 2026/2027
          </a></h2>
          <div class="item-text">Od dnia 23.12.2026 r. do 31.12.2026 r.</div>
        </div>"""
        html = (
            card.replace(path, "https://example.org" + path)
            + card.replace("11-24", "11-31")
            + card.replace("11-24", "11-26").replace("Kursowanie", "Godziny pracy biura")
            + card.replace(path, url + "?utm_source=test#details")
            + card
        )
        with patch.object(kch, "get_html", return_value=html):
            entry, = kch.scrape_zkkm(set())
            self.assertEqual(entry["link"], "https://zkkm.pl" + path)
            self.assertEqual(entry["date"], datetime(2026, 11, 23, 23, tzinfo=UTC))
            self.assertIn("23.12.2026", entry["description"])
            self.assertEqual(entry["source"], kch.ZKKM)
            self.assertEqual(kch.scrape_zkkm({url}), [])

        with (
            patch.object(kch, "get_html", return_value=card + card.replace("11-24", "11-25")),
            patch.dict(kch.PER_SOURCE_CAP, {kch.ZKKM: 1}),
        ):
            self.assertEqual(kch.scrape_zkkm({url.replace("11-24", "11-25")}), [])

    def test_zkkm_decorated_links(self):
        """A decorated permalink must work even without a clean fallback card."""
        url = "https://zkkm.pl/aktualnosci/zmiana-rozkladu-jazdy-linii-nr-38,2026-12-09,n.html"
        card = f'<div class="item news"><h2 class="item-title"><a href="{url}">Linia 38</a></h2></div>'
        for suffix in ("#details", "?utm_source=test", "?campaign_id=42#details"):
            decorated = card.replace(url, url + suffix)
            with self.subTest(suffix=suffix), patch.object(kch, "get_html", return_value=decorated):
                self.assertEqual([item["link"] for item in kch.scrape_zkkm(set())], [url])
            with self.subTest(cached=suffix), patch.object(kch, "get_html", return_value=card):
                self.assertEqual(kch.scrape_zkkm({url + suffix}), [])
            with patch.object(kch, "get_html", return_value=decorated + card):
                self.assertEqual([item["link"] for item in kch.scrape_zkkm(set())], [url])

        for invalid in (url.replace("zkkm.pl", "other.example"), url.replace("aktualnosci", "other")):
            with patch.object(kch, "get_html", return_value=card.replace(url, invalid + "?campaign_id=42")):
                self.assertEqual(kch.scrape_zkkm(set()), [])

    def test_zkkm_unavailable(self):
        """A missing listing contributes no entries."""
        with patch.object(kch, "get_html", return_value=None):
            self.assertEqual(kch.scrape_zkkm(set()), [])

    def test_local_inflections_and_google_publisher_suffix(self):
        """Locality matches Polish inflections, not publisher names."""
        for title in (
            "W Chrzanowie otwarto bibliotekę",
            "Autobus z Trzebini",
            "Górnicy z Libiążu",
            "W powiecie chrzanowskim",
            "W Alwerni",
        ):
            with self.subTest(title=title):
                self.assertTrue(kch.is_local({"title": title}))
        self.assertFalse(kch.is_local({
            "title": "Przepis na makowiec - Chrzanów NaszeMiasto",
            "description": "Chrzanów NaszeMiasto",
            "link": "https://news.google.com/rss/articles/token",
        }))
        self.assertFalse(kch.is_local({"title": "Jubileusz w Jaworznie"}))
        self.assertFalse(kch.is_local({"title": "Płazy w Polsce"}))
        self.assertFalse(kch.is_local({"title": "Wypadek w Starych Babicach"}))
        self.assertTrue(kch.is_local({"title": "Festyn w gminie Babice"}))
        self.assertTrue(kch.is_local({"title": "Spotkanie w Płazie"}))
        self.assertTrue(kch.is_local({"title": "W Płazie otwarto bibliotekę"}))
        self.assertTrue(kch.is_local({"title": "Festyn w Babicach"}, scoped=True))
        self.assertFalse(kch.is_local({"title": "Wypadek w Starych Babicach"}, scoped=True))

    def test_filter_precedes_intake_cap_and_known_links(self):
        """Filter unrelated stories before applying the intake window."""
        entries = [
            {"title": "Makowiec", "link": "a", "date": NOW + timedelta(hours=1)},
            {"title": "Trzebinia", "link": "b", "date": NOW},
            {"title": "Libiąż", "link": "c", "date": NOW - timedelta(hours=1)},
        ]
        with patch.object(kch, "scrape_feed", return_value=entries) as scrape:
            self.assertEqual(kch.scrape_filtered("Gazeta", "url", 1, set()), [entries[1]])
            self.assertEqual(kch.scrape_filtered("Gazeta", "url", 1, {"b"}), [])
        scrape.assert_called_with("Gazeta", "url", set(), cap=None)

    def test_police_listing_prefers_local_release_and_filters_regional_reposts(self):
        """Retain local KPP releases and relevant regional reposts."""
        html = """
        <ul>
          <li class="nnews"><a href="https://[broken">
            <h3>Invalid link</h3><time datetime="2026-12-03"></time></a></li>
          <li class="nnews"><a href="1,Warning.html">
            <h3>Ostrzeżenie</h3><p>Zachowaj ostrożność.</p>
            <time datetime="2026-12-03">03.12.2026</time></a></li>
          <li class="nnews"><a href="https://malopolska.policja.gov.pl/krk/2.html">
            <h3>Kraków</h3><p>W Krakowie.</p>
            <time datetime="2026-12-03">03.12.2026</time></a></li>
          <li class="nnews"><a href="https://malopolska.policja.gov.pl/krk/3.html">
            <h3>Policjanci z Chrzanowa</h3><p>Akcja.</p>
            <time datetime="2026-12-03">03.12.2026</time></a></li>
        </ul>
        """
        with patch.object(kch, "get_html", return_value=html):
            entries = kch.scrape_local_police(set())
        self.assertEqual([entry["title"] for entry in entries],
                         ["Ostrzeżenie", "Policjanci z Chrzanowa"])
        self.assertEqual(entries[0]["date"], datetime(2026, 12, 2, 23, tzinfo=UTC))
        self.assertEqual(entries[0]["source"], kch.POLICE)
        self.assertTrue(entries[0]["link"].endswith("/kch/aktualnosci/1,Warning.html"))

    def test_google_publisher_suffix_does_not_prevent_dedup(self):
        """Strip the wrapper publisher suffix and retain publisher provenance."""
        wrapper = {
            "title": "W Chrzanowie otwarto bibliotekę - Gazeta Krakowska",
            "link": "https://news.google.com/rss/articles/token",
            "date": NOW,
        }
        with patch.object(kch, "scrape_feed", return_value=[wrapper]):
            entries = kch.scrape_filtered("Gazeta Krakowska", "url", 1, set())
            self.assertEqual(
                kch.scrape_filtered("Gazeta Krakowska", "url", 1, {wrapper["link"]}), [],
            )
        self.assertEqual(entries[0]["title"], "W Chrzanowie otwarto bibliotekę")
        self.assertEqual(entries[0]["categories"], ["Gazeta Krakowska"])

    def test_empty_police_listing_warns(self):
        """Flag an upstream layout change without failing other sources."""
        with (
            patch.object(kch, "get_html", return_value="<html></html>"),
            patch.object(kch.logger, "warning") as warning,
        ):
            self.assertEqual(kch.scrape_local_police(set()), [])
        warning.assert_called_once()

    def test_caps_prevent_aggregator_starvation(self):
        """A busy aggregator cannot crowd out quiet institutions."""
        entries = [{"source": "MBP Chrzanów", "date": NOW - timedelta(days=30)}]
        entries += [
            {"source": "Google News", "date": NOW + timedelta(minutes=index)}
            for index in range(200)
        ]
        selected = apply_per_source_cap(entries, kch.PER_SOURCE_CAP, kch.MAX_ENTRIES)
        self.assertEqual(len(selected), 16)
        self.assertIn(entries[0], selected)

    def test_every_source_has_a_hard_cap(self):
        """All configured publishers have explicit ceilings."""
        labels = {source[0] for source in kch.SOURCES + kch.FILTERED_SOURCES}
        labels.add(kch.ZKKM)
        self.assertEqual(labels, set(kch.PER_SOURCE_CAP))
