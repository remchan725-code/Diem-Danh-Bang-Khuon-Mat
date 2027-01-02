"""Backoff shared by the Qt polling timers and short, worker-only GETs."""
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from math import ceil
from random import uniform


def retry_after(value):
    if not isinstance(value, str):
        return 0
    value = value.strip()
    if value.isascii() and value.isdecimal():
        return min(int(value), 86400) if len(value) <= 10 else 86400
    try:
        when = parsedate_to_datetime(value)
        seconds = (when - datetime.now(timezone.utc)).total_seconds()
        return min(86400, max(0, ceil(seconds)))
    except (ValueError, TypeError, OverflowError):
        return 0


class ReadUnavailable(RuntimeError):
    def __init__(self, seconds=0):
        super().__init__("Dịch vụ tạm thời không khả dụng")
        self.seconds = seconds


class ReadBackoff:
    def __init__(self):
        self.reset()

    def reset(self):
        self.failures = 0

    def delay_ms(self, error):
        # Add jitter *after* the server minimum, even for identical hints.
        window = 1000 << min(self.failures, 3)
        self.failures += 1
        minimum = max(window, getattr(error, "seconds", 0) * 1000)
        return ceil(minimum + uniform(0, window))
