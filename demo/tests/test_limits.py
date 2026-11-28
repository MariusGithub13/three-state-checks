"""Tests for demo/limits.py (sliding-window rate limiter)."""

from __future__ import annotations

import time

import pytest

from demo.limits import RateLimiter


class TestBasicAllow:
    def test_first_run_allowed(self):
        rl = RateLimiter(max_runs=5, window_seconds=60)
        assert rl.is_allowed("1.2.3.4") is True

    def test_runs_up_to_limit_all_allowed(self):
        rl = RateLimiter(max_runs=5, window_seconds=60)
        for _ in range(5):
            assert rl.is_allowed("1.2.3.4") is True

    def test_different_ips_independent(self):
        rl = RateLimiter(max_runs=1, window_seconds=60)
        assert rl.is_allowed("1.2.3.4") is True
        assert rl.is_allowed("5.6.7.8") is True


class TestRateLimit:
    def test_21st_run_refused(self):
        rl = RateLimiter(max_runs=20, window_seconds=3600)
        for _ in range(20):
            assert rl.is_allowed("1.2.3.4") is True
        assert rl.is_allowed("1.2.3.4") is False

    def test_refused_does_not_consume_slot(self):
        """is_allowed returning False should not record a new timestamp."""
        rl = RateLimiter(max_runs=3, window_seconds=60)
        for _ in range(3):
            rl.is_allowed("1.2.3.4")
        # All refused; count should not grow beyond 3
        refused = rl.is_allowed("1.2.3.4")
        assert refused is False
        # Still 3 entries recorded (not 4)
        assert len(rl._timestamps["1.2.3.4"]) == 3

    def test_exact_limit_boundary(self):
        rl = RateLimiter(max_runs=1, window_seconds=60)
        assert rl.is_allowed("1.2.3.4") is True
        assert rl.is_allowed("1.2.3.4") is False


class TestSlidingWindow:
    def test_window_slides(self):
        """After the window expires, the IP can run again."""
        rl = RateLimiter(max_runs=2, window_seconds=0.1)
        assert rl.is_allowed("1.2.3.4") is True
        assert rl.is_allowed("1.2.3.4") is True
        assert rl.is_allowed("1.2.3.4") is False
        # Wait for window to expire
        time.sleep(0.15)
        assert rl.is_allowed("1.2.3.4") is True

    def test_partial_window_refill(self):
        """Only the old entries fall out of the window."""
        rl = RateLimiter(max_runs=2, window_seconds=0.2)
        rl.is_allowed("1.2.3.4")  # t=0
        time.sleep(0.15)
        rl.is_allowed("1.2.3.4")  # t=0.15 (limit reached)
        assert rl.is_allowed("1.2.3.4") is False
        time.sleep(0.1)  # t=0.25; first entry (t=0) has expired, second (t=0.15) has not
        # Now only 1 entry is in window, so one more is allowed
        assert rl.is_allowed("1.2.3.4") is True


class TestRemaining:
    def test_remaining_starts_at_max(self):
        rl = RateLimiter(max_runs=5, window_seconds=60)
        assert rl.remaining("1.2.3.4") == 5

    def test_remaining_decrements(self):
        rl = RateLimiter(max_runs=5, window_seconds=60)
        rl.is_allowed("1.2.3.4")
        assert rl.remaining("1.2.3.4") == 4

    def test_remaining_zero_at_limit(self):
        rl = RateLimiter(max_runs=3, window_seconds=60)
        for _ in range(3):
            rl.is_allowed("1.2.3.4")
        assert rl.remaining("1.2.3.4") == 0
