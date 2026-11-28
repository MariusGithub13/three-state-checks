"""limits.py: sliding-window rate limiter per client IP (D7).

RateLimiter tracks the timestamps of runs for each IP in the last
*window_seconds* seconds. At most *max_runs* runs are allowed per window.
The window slides: each check discards entries older than *window_seconds*
before counting.

Thread-safe via a per-instance lock.
"""

from __future__ import annotations

import threading
import time
from collections import defaultdict


class RateLimiter:
    """Sliding-window rate limiter.

    Parameters
    ----------
    max_runs:
        Maximum number of runs allowed per IP in *window_seconds*.
    window_seconds:
        Length of the sliding window in seconds.
    """

    def __init__(self, max_runs: int = 20, window_seconds: float = 3600.0) -> None:
        self._max_runs = max_runs
        self._window = window_seconds
        self._timestamps: dict[str, list[float]] = defaultdict(list)
        self._lock = threading.Lock()

    def is_allowed(self, ip: str) -> bool:
        """Return True and record the run if the IP is within its limit.

        Returns False (and does NOT record) if the IP has already used
        all its allowed runs in the current window.
        """
        now = time.monotonic()
        cutoff = now - self._window

        with self._lock:
            ts = self._timestamps[ip]
            # Discard timestamps outside the window.
            # list slice assignment is faster than creating a new list when
            # most entries are recent (common case in production), but
            # rebuilding is cleaner here since the list is small.
            self._timestamps[ip] = [t for t in ts if t > cutoff]
            ts = self._timestamps[ip]

            if len(ts) >= self._max_runs:
                return False

            ts.append(now)
            return True

    def remaining(self, ip: str) -> int:
        """Return the number of runs the IP still has in the current window."""
        now = time.monotonic()
        cutoff = now - self._window
        with self._lock:
            ts = self._timestamps[ip]
            recent = sum(1 for t in ts if t > cutoff)
            return max(0, self._max_runs - recent)
