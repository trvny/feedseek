"""Shared bounded HTTP pacing and Retry-After handling."""

import math
import threading
import time
from datetime import UTC
from email.utils import parsedate_to_datetime

MAX_RETRY_AFTER_S = 60
MAX_RATE_RETRIES = 3
# Publisher edge guard: 30 requests / 10 s / IP. Leave shared-IP headroom.
DEFAULT_REQUEST_INTERVAL = 1.0


class RateLimitExhausted(RuntimeError):
    """No further requests allowed after terminal rate limiting."""


class RequestPacer:
    """Serialize HTTP requests and share bounded cooldown within a caller."""

    def __init__(self, interval: float = DEFAULT_REQUEST_INTERVAL, *, retry_floor: float = 1.0):
        self.interval = interval
        self.retry_floor = retry_floor
        self.next_start = 0.0
        self.lock = threading.Lock()
        self.stopped = False

    def request(self, send):
        """Hold the gate through each response and any rate-limit retries."""
        with self.lock:
            if self.stopped:
                raise RateLimitExhausted("rate limit exhausted")
            for attempt in range(MAX_RATE_RETRIES + 1):
                delay = self.next_start - time.monotonic()
                if delay > 0:
                    time.sleep(delay)
                self.next_start = time.monotonic() + self.interval
                response = send()
                if response is None or response.status_code != 429:
                    return response
                delay = max(
                    self.retry_floor,
                    retry_delay(response.headers.get("Retry-After"), attempt),
                )
                # Fail closed rather than retry earlier than the requested cooldown.
                if delay > MAX_RETRY_AFTER_S or attempt == MAX_RATE_RETRIES:
                    self.stopped = True
                    return response
                self.next_start = max(self.next_start, time.monotonic() + delay)
            raise AssertionError("unreachable retry loop")


def retry_delay(header: str | None, attempt: int) -> float:
    """Parse Retry-After or use exponential backoff."""
    if header:
        try:
            delay = float(header)
        except ValueError:
            try:
                date = parsedate_to_datetime(header)
                if date.tzinfo is None:
                    date = date.replace(tzinfo=UTC)
                delay = date.timestamp() - time.time()
            except (TypeError, ValueError, OverflowError):
                delay = 2 ** (attempt + 1)
        if not math.isnan(delay):
            return max(1.0, delay)
    return 2 ** (attempt + 1)
