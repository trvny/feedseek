"""Exercise the shared edge cooldown without network or generator dependencies."""

import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "feed_generators"))
import request_pacer as pacing  # noqa: E402


class RequestPacerTests(unittest.TestCase):
    """Verify rate-limit budget and request spacing."""

    def test_proxy_spacing_and_retry_floor(self):
        """Proxy waits at least one edge window after a 429."""
        pacer = pacing.RequestPacer(interval=1.5, retry_floor=10)
        now = [100.0]
        starts = []
        responses = [
            SimpleNamespace(status_code=429, headers={"Retry-After": "2"}),
            SimpleNamespace(status_code=200),
            SimpleNamespace(status_code=200),
        ]

        def send():
            """Record request start."""
            starts.append(now[0])
            return responses.pop(0)

        def sleep(delay):
            """Advance the fake clock."""
            now[0] += delay

        with (
            patch.object(pacing.time, "monotonic", side_effect=lambda: now[0]),
            patch.object(pacing.time, "sleep", side_effect=sleep),
        ):
            self.assertEqual(pacer.request(send).status_code, 200)
            self.assertEqual(pacer.request(send).status_code, 200)
        self.assertEqual(starts, [100.0, 110.0, 111.5])

    def test_terminal_cooldown_does_not_send_again(self):
        """Long Retry-After disables additional requests within this run."""
        pacer = pacing.RequestPacer()
        response = SimpleNamespace(status_code=429, headers={"Retry-After": "120"})
        with patch.object(pacing.time, "sleep") as sleep:
            self.assertIs(pacer.request(lambda: response), response)
            with self.assertRaises(pacing.RateLimitExhausted):
                pacer.request(lambda: self.fail("unexpected request"))
        sleep.assert_not_called()


if __name__ == "__main__":
    unittest.main()
