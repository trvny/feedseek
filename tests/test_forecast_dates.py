"""Publication clocks must describe observation, not forecast target dates."""

import sys
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "feed_generators"))

import open_meteo  # noqa: E402
import openweather  # noqa: E402
import visualcrossing  # noqa: E402
from safe_feed_xml import parse_feed_xml  # noqa: E402

ATOM = "{http://www.w3.org/2005/Atom}"
NOW = datetime(2026, 12, 7, 9, tzinfo=UTC)


class ForecastDateTests(unittest.TestCase):
    """Forecast and alert timestamp regressions."""

    def test_forecast_publication_stays_stable_across_revisions(self):
        """Keep publication time stable across updates and cache reloads."""
        for module, merge in (
            (open_meteo, open_meteo.merge_in_place),
            (openweather, openweather.merge_forecast),
            (visualcrossing, visualcrossing.merge_forecast),
        ):
            with self.subTest(module=module.__name__):
                target = NOW + timedelta(days=4)
                entry = {
                    "guid": "urn:test:forecast",
                    "date": target,
                    "updated": NOW,
                    "summary_hash": "first",
                    "title": "Forecast",
                    "link": "https://example.test/",
                    "description": "Forecast for the target day",
                }
                first = merge([entry.copy()], [])[0]
                self.assertEqual(first["published"], NOW)
                later = NOW + timedelta(hours=3)
                changed = merge(
                    [{**entry, "updated": later, "summary_hash": "second"}],
                    [first],
                )[0]
                self.assertEqual(changed["published"], NOW)
                self.assertEqual(changed["updated"], later)
                self.assertEqual(changed["date"], target)
                raw = {k: v.isoformat() if isinstance(v, datetime) else v for k, v in changed.items()}
                restored = module._deserialize([raw])[0]
                self.assertEqual(restored["published"], NOW)
                root = parse_feed_xml(module.generate_atom_feed([restored]).atom_str()).getroot()
                atom = root.find(f"{ATOM}entry")
                self.assertIsNotNone(atom)
                for key, expected in (("published", NOW), ("updated", later)):
                    stamp = atom.findtext(f"{ATOM}{key}")
                    self.assertEqual(datetime.fromisoformat(stamp), expected)
                unchanged = merge([{**entry, "updated": later}], [first])[0]
                self.assertEqual(unchanged["updated"], NOW)
                legacy = merge([], [entry])[0]
                self.assertEqual(legacy["published"], NOW)

    def test_alert_onset_is_visible_and_preserves_provider_offset(self):
        """Keep onset distinct from the observation clock."""
        before = datetime.now(UTC)
        with patch.object(visualcrossing, "LANG", "pl"):
            entries = visualcrossing.build_alert_entries({
                "tzoffset": 1,
                "alerts": [{"event": "Storm", "onset": "2027-01-02T10:00:00+02:00",
                            "description": "Provider warning"}],
            })
        entry = entries[0]
        self.assertIn("Początek ostrzeżenia: 2027-01-02T10:00:00+02:00", entry["description"])
        self.assertLess(entry["description"].index("Provider warning"),
                        entry["description"].index("2027-01-02"))
        self.assertEqual(entry["date"].utcoffset(), timedelta(hours=2))
        self.assertEqual(entry["date"], datetime.fromisoformat("2027-01-02T10:00:00+02:00"))
        self.assertLessEqual(before, entry["updated"])
        self.assertLessEqual(entry["updated"], datetime.now(UTC))

    def test_incomplete_legacy_clocks_and_hashes(self):
        """Do not invent first publication or assume unknown hashes match."""
        legacy = {"guid": "urn:test:legacy", "date": NOW}
        cached = open_meteo.merge_in_place([], [legacy])[0]
        self.assertIsNone(cached["published"])
        self.assertIsNone(cached["updated"])
        later = NOW + timedelta(hours=1)
        revised = open_meteo.merge_in_place(
            [{**legacy, "updated": later, "summary_hash": None}],
            [{**legacy, "updated": NOW, "summary_hash": None}],
        )[0]
        self.assertEqual(revised["published"], NOW)
        self.assertEqual(revised["updated"], later)

    def test_alert_without_body_retains_event_name(self):
        """Onset supplements rather than replaces the event."""
        entries = visualcrossing.build_alert_entries({
            "alerts": [{"event": "Storm", "onset": "2027-01-02T10:00:00+02:00"}],
        })
        self.assertIn("Storm", entries[0]["description"])
        self.assertIn("2027-01-02", entries[0]["description"])

    def test_unknown_legacy_clock_does_not_create_freshness(self):
        """Atom requires updated; use an old sentinel without inventing publication."""
        legacy = {
            "guid": "urn:test:legacy",
            "date": NOW + timedelta(days=4),
            "title": "Forecast",
            "link": "https://example.test/",
            "description": "Historical forecast",
        }
        for module in (open_meteo, openweather, visualcrossing):
            with self.subTest(module=module.__name__):
                root = parse_feed_xml(module.generate_atom_feed([legacy]).atom_str()).getroot()
                atom = root.find(f"{ATOM}entry")
                self.assertIsNone(atom.findtext(f"{ATOM}published"))
                self.assertEqual(
                    datetime.fromisoformat(atom.findtext(f"{ATOM}updated")),
                    datetime(1970, 1, 1, tzinfo=UTC),
                )
