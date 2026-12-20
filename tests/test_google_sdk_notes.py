import sys
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "feed_generators"))

import google


def sdk_page_html(recent_date: datetime, old_date: datetime) -> str:
    recent = recent_date.strftime("%Y-%m-%d")
    old = old_date.strftime("%Y-%m-%d")
    return f"""
<html><body>
<div class="devsite-article-body">
  <h2 id="59601_{recent}">596.0.1 ({recent})</h2>
  <h3>Google Cloud CLI</h3>
  <p>Fixed a bug in the CLI.</p>
  <h2 id="59600_{recent}">596.0.0 ({recent})</h2>
  <h3>Breaking Changes</h3>
  <p>Removed a deprecated flag.</p>
  <h2>Some unrelated heading</h2>
  <p>Not a release.</p>
  <h2 id="10000_{old}">100.0.0 ({old})</h2>
  <p>Ancient history.</p>
</div>
</body></html>
"""


class FakeResponse:
    def __init__(self, text):
        self.text = text

    def raise_for_status(self):
        pass


class GoogleSdkSourceTests(unittest.TestCase):
    def test_sdk_release_notes_parsed_with_anchor_links(self):
        recent = datetime.now(UTC) - timedelta(days=10)
        old = datetime.now(UTC) - timedelta(days=google.SDK_MAX_AGE_DAYS + 30)
        html = sdk_page_html(recent, old)
        with patch.object(google.requests, "get", return_value=FakeResponse(html)):
            entries = google.collect_sdk_release_notes()

        titles = [e["title"] for e in entries]
        self.assertIn("Cloud SDK 596.0.1", titles)
        self.assertIn("Cloud SDK 596.0.0", titles)
        # Non-version headings and out-of-window versions are excluded.
        self.assertEqual(len(entries), 2)

        first = entries[0]
        recent_str = recent.strftime("%Y-%m-%d")
        self.assertEqual(
            first["link"],
            f"{google.SDK_RELEASE_NOTES_URL}#59601_{recent_str}",
        )
        self.assertEqual(first["date"], recent.replace(hour=0, minute=0, second=0, microsecond=0))
        self.assertEqual(first["source"], google.SDK_LABEL)
        self.assertIn("Fixed a bug in the CLI.", first["description"])
        # Shared page: no per-version image backfill (all anchors strip to
        # the same URL, which would spend the image budget re-fetching it).
        self.assertTrue(first["image_checked"])

    def test_sdk_release_notes_survives_fetch_failure(self):
        with patch.object(google.requests, "get", side_effect=Exception("boom")):
            self.assertEqual(google.collect_sdk_release_notes(), [])

    def test_sdk_source_is_wired_into_collect(self):
        import inspect

        source = inspect.getsource(google.collect)
        self.assertIn("collect_sdk_release_notes", source)


if __name__ == "__main__":
    unittest.main()
