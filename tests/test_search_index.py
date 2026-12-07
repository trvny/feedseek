import importlib.util
import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "site" / "build_search_index.py"
SPEC = importlib.util.spec_from_file_location("feedseek_search_index", SCRIPT)
if SPEC is None or SPEC.loader is None:
    raise RuntimeError(f"cannot load module spec from {SCRIPT}")
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)

REVISION = "a" * 40
NOW = datetime(2026, 9, 7, 12, tzinfo=timezone.utc)


class SearchIndexTests(unittest.TestCase):
    """Regression coverage for the compact ChatGPT search index."""

    def write_feed(self, root: str, key: str, items: list[dict]) -> Path:
        path = Path(root) / f"feed_{key}.json"
        path.write_text(
            json.dumps({"format": "feedseek-model-feed", "title": key.title(), "items": items}), encoding="utf-8"
        )
        return path

    def test_future_date_report_preserves_tolerance_and_groups_domains(self):
        """Count future dates without altering the index window."""
        def item(key, domain, stamp):
            """Minimal dated fixture."""
            return {
                "id": key, "title": key, "url": f"https://{domain}/{key}",
                "date_published": stamp,
            }

        with tempfile.TemporaryDirectory() as tmp:
            path = self.write_feed(tmp, "combined", [
                item("near", "one.test", "2026-09-08T11:00:00Z"),
                item("far", "one.test", "2027-03-31T00:00:00Z"),
                item("past", "two.test", "2026-09-07T10:00:00Z"),
                item("other", "two.test", "2026-09-09T12:00:00Z"),
            ])
            second = self.write_feed(tmp, "second", [
                item("same-domain", "one.test", "2026-09-10T00:00:00Z"),
                {"id": "linkless", "title": "", "date_published": "2026-09-10T00:00:00Z"},
            ])
            payload = MODULE.build_index([path, second], NOW, REVISION)

        self.assertEqual([entry["title"] for entry in payload["items"]], ["near", "past"])
        self.assertEqual(payload["future_date_sources"], [
            {"source_key": "combined", "domain": "one.test", "future_count": 2,
             "beyond_tolerance_count": 1, "latest_at": "2027-03-31T00:00:00Z"},
            {"source_key": "combined", "domain": "two.test", "future_count": 1,
             "beyond_tolerance_count": 1, "latest_at": "2026-09-09T12:00:00Z"},
            {"source_key": "second", "domain": "one.test", "future_count": 1,
             "beyond_tolerance_count": 1, "latest_at": "2026-09-10T00:00:00Z"},
            {"source_key": "second", "domain": "unknown", "future_count": 1,
             "beyond_tolerance_count": 1, "latest_at": "2026-09-10T00:00:00Z"},
        ])

    def test_enabled_feed_paths_uses_validated_registry(self):
        with tempfile.TemporaryDirectory() as tmp:
            feed_dir = Path(tmp)
            present = self.write_feed(tmp, "present", [])
            registry = {
                "present": SimpleNamespace(enabled=True),
                "missing": SimpleNamespace(enabled=True),
                "disabled": SimpleNamespace(enabled=False),
            }
            with (
                patch.object(MODULE, "FEEDS_DIR", feed_dir),
                patch.object(
                    MODULE, "load_active_publication_keys",
                    return_value={key for key, config in registry.items() if config.enabled},
                ),
            ):
                paths, missing = MODULE.enabled_feed_paths()

        self.assertEqual(paths, [present])
        self.assertEqual(missing, ["missing"])

    def test_enabled_feed_paths_uses_only_json_model_feed(self):
        with tempfile.TemporaryDirectory() as tmp:
            current = self.write_feed(tmp, "present", [])
            legacy = Path(tmp) / "feed_present.model.json"
            legacy.write_text("{}", encoding="utf-8")
            registry = {"present": SimpleNamespace(enabled=True)}
            with (
                patch.object(MODULE, "FEEDS_DIR", Path(tmp)),
                patch.object(MODULE, "load_active_publication_keys", return_value=set(registry)),
            ):
                paths, missing = MODULE.enabled_feed_paths()
            self.assertEqual(paths, [current])
            self.assertEqual(missing, [])

    def test_model_feed_text_is_used_directly(self):
        with tempfile.TemporaryDirectory() as tmp:
            model = Path(tmp) / "feed_openai.json"
            model.write_text(
                json.dumps(
                    {
                        "format": "feedseek-model-feed",
                        "title": "OpenAI",
                        "items": [
                            {
                                "id": "tag:example",
                                "title": "Fresh",
                                "url": "https://example.com/fresh",
                                "image": "https://media.example.com/fresh.webp?size=320#preview",
                                "text": "normalized model text",
                                "text_kind": "summary",
                                "date_published": "2026-09-07T10:00:00Z",
                            }
                        ],
                    }
                ),
                encoding="utf-8",
            )
            payload = MODULE.build_index([model], NOW, REVISION)

        self.assertEqual(payload["items"][0]["summary"], "normalized model text")
        self.assertEqual(payload["items"][0]["text_kind"], "summary")
        self.assertEqual(payload["items"][0]["source_key"], "openai")
        self.assertEqual(payload["items"][0]["image"], "https://media.example.com/fresh.webp?size=320")

    def test_thumbnail_requires_absolute_https_without_credentials(self):
        for value in (
            None,
            "/local.png",
            "http://example.com/a.png",
            "https://user@example.com/a.png",
            "https://example.com:8080/a.png",
            "https://[broken",
        ):
            with self.subTest(value=value):
                self.assertIsNone(MODULE.thumbnail_url(value))

    def test_index_keeps_articles_if_images_exceed_worker_budget(self):
        image = "https://media.example.com/" + "long/" * 100 + "a.webp"
        index = {"items": [{"id": "example", "title": "Żółć", "image": image}]}
        self.assertEqual(json.loads(MODULE.serialize_index(index)), index)

        with patch.object(MODULE, "MAX_INDEX_BYTES", 100):
            encoded = MODULE.serialize_index(index)
            self.assertLessEqual(len(encoded.encode("utf-8")), 100)
            self.assertEqual(json.loads(encoded), {"items": [{"id": "example", "title": "Żółć"}]})

    def test_invalid_model_json_is_skipped_without_legacy_fallback(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "feed_openai.json"
            path.write_text("{not-json", encoding="utf-8")
            legacy = Path(tmp) / "feed_openai.model.json"
            legacy.write_text("{}", encoding="utf-8")
            payload = MODULE.build_index([path], NOW, REVISION)
        self.assertEqual(payload["feed_count"], 0)
        self.assertEqual(payload["items"], [])
        self.assertEqual(payload["skipped_feeds"], [
            {"source_key": "openai", "reason": "invalid_model_feed"}
        ])

    def test_non_string_text_kind_uses_structural_fallback(self):
        with tempfile.TemporaryDirectory() as tmp:
            feed = self.write_feed(
                tmp,
                "openai",
                [
                    {
                        "id": "tag:example",
                        "title": "Fresh",
                        "url": "https://example.com/fresh",
                        "content_text": "hello",
                        "text_kind": ["bad"],
                        "_feedseek": {"textKind": {"bad": True}},
                        "date_published": "2026-09-07T10:00:00Z",
                    }
                ],
            )
            payload = MODULE.build_index([feed], NOW, REVISION)

        self.assertEqual(payload["items"][0]["text_kind"], "content")

    def test_build_index_keeps_recent_items_and_stable_opaque_ids(self):
        with tempfile.TemporaryDirectory() as tmp:
            feed = self.write_feed(
                tmp,
                "openai",
                [
                    {
                        "id": "tag:example",
                        "title": "Fresh",
                        "url": "https://example.com/fresh",
                        "content_text": "  hello   world ",
                        "date_published": "2026-09-07T10:00:00Z",
                        "tags": None,
                    },
                    {
                        "id": "old",
                        "title": "Old",
                        "url": "https://example.com/old",
                        "date_published": "2026-08-01T00:00:00Z",
                    },
                ],
            )
            payload = MODULE.build_index([feed], NOW, REVISION)

        self.assertEqual(payload["item_count"], 1)
        self.assertEqual(payload["items"][0]["summary"], "hello world")
        self.assertEqual(payload["items"][0]["text_kind"], "content")
        self.assertEqual(
            payload["items"][0]["id"], f"{REVISION}.openai:dGFnOmV4YW1wbGU"
        )
        self.assertFalse(payload["truncated"])

    def test_recent_modification_keeps_old_publication_in_index(self):
        with tempfile.TemporaryDirectory() as tmp:
            feed = self.write_feed(
                tmp,
                "openai",
                [
                    {
                        "id": "updated",
                        "title": "Updated",
                        "url": "https://example.com/updated",
                        "date_published": "2026-01-01T00:00:00Z",
                        "date_modified": "2026-09-07T11:00:00Z",
                    }
                ],
            )
            payload = MODULE.build_index([feed], NOW, REVISION)
        self.assertEqual(payload["item_count"], 1)
        self.assertEqual(
            payload["items"][0]["modified_at"], "2026-09-07T11:00:00Z"
        )

    def test_html_only_content_is_plain_text_in_summary(self):
        with tempfile.TemporaryDirectory() as tmp:
            feed = self.write_feed(
                tmp,
                "html",
                [
                    {
                        "id": "html",
                        "title": "HTML entry",
                        "url": "https://example.com/html",
                        "content_html": (
                            "<p>Hello &amp; <strong>world</strong>.</p>"
                            "<script>ignored()</script><style>.ignored{}</style>"
                            "<p>Second&nbsp;line &#33;</p>"
                        ),
                        "date_published": "2026-09-07T10:00:00Z",
                    }
                ],
            )
            payload = MODULE.build_index([feed], NOW, REVISION)
        self.assertEqual(
            payload["items"][0]["summary"], "Hello & world. Second line !"
        )

    def test_malformed_feed_is_reported_and_healthy_feed_survives(self):
        with tempfile.TemporaryDirectory() as tmp:
            good = self.write_feed(
                tmp,
                "good",
                [
                    {
                        "id": "good",
                        "title": "Good",
                        "url": "https://example.com/good",
                        "date_published": "2026-09-07T10:00:00Z",
                    }
                ],
            )
            bad = Path(tmp) / "feed_bad.json"
            bad.write_text("{not-json", encoding="utf-8")
            payload = MODULE.build_index([bad, good], NOW, REVISION)
        self.assertEqual(payload["item_count"], 1)
        self.assertEqual(payload["feed_count"], 1)
        self.assertEqual(
            payload["skipped_feeds"],
            [{"source_key": "bad", "reason": "invalid_model_feed"}],
        )

    def test_citation_url_uses_external_url_and_drops_uncitable_entries(self):
        with tempfile.TemporaryDirectory() as tmp:
            feed = self.write_feed(
                tmp,
                "links",
                [
                    {
                        "id": "fallback",
                        "title": "Fallback",
                        "external_url": "https://example.com/fallback",
                        "date_published": "2026-09-07T10:00:00Z",
                    },
                    {
                        "id": "none",
                        "title": "No URL",
                        "date_published": "2026-09-07T11:00:00Z",
                    },
                ],
            )
            payload = MODULE.build_index([feed], NOW, REVISION)
        self.assertEqual(payload["item_count"], 1)
        self.assertEqual(
            payload["items"][0]["url"], "https://example.com/fallback"
        )

    def test_global_cap_reserves_active_sources_and_reports_true_boundary(self):
        original_max = MODULE.MAX_ITEMS
        original_floor = MODULE.MIN_ITEMS_PER_FEED
        MODULE.MAX_ITEMS = 5
        MODULE.MIN_ITEMS_PER_FEED = 2
        try:
            with tempfile.TemporaryDirectory() as tmp:
                noisy_items = [
                    {
                        "id": f"a-{hour}",
                        "title": f"A {hour}",
                        "url": f"https://example.com/a/{hour}",
                        "date_published": f"2026-09-07T{hour:02d}:00:00Z",
                    }
                    for hour in range(11, 1, -1)
                ]
                quiet_items = [
                    {
                        "id": f"b-{hour}",
                        "title": f"B {hour}",
                        "url": f"https://example.com/b/{hour}",
                        "date_published": f"2026-09-06T{hour:02d}:00:00Z",
                    }
                    for hour in (11, 10)
                ]
                noisy = self.write_feed(tmp, "noisy", noisy_items)
                quiet = self.write_feed(tmp, "quiet", quiet_items)
                payload = MODULE.build_index([noisy, quiet], NOW, REVISION)
        finally:
            MODULE.MAX_ITEMS = original_max
            MODULE.MIN_ITEMS_PER_FEED = original_floor

        self.assertTrue(payload["truncated"])
        self.assertEqual(payload["item_count"], 5)
        self.assertEqual(
            sum(item["source_key"] == "quiet" for item in payload["items"]), 2
        )
        self.assertEqual(payload["indexed_from"], "2026-09-07T09:00:00Z")


if __name__ == "__main__":
    unittest.main()
