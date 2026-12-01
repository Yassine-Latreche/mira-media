"""Password gate for the private bot.

The gate is deliberately small: a password list, a constant-time comparison,
and an in-memory lockout. Persistence of *authorized users* lives in the
database; this module only decides whether a password attempt is acceptable.
"""

from __future__ import annotations

import hmac
import time
from dataclasses import dataclass


@dataclass(slots=True)
class _Attempt:
    failures: int = 0
    window_started: float = 0.0
    locked_until: float = 0.0


class PasswordGate:
    def __init__(
        self,
        passwords: tuple[str, ...] | list[str],
        *,
        max_attempts: int = 5,
        window_seconds: float = 600.0,
        lock_seconds: float = 900.0,
        clock=time.monotonic,
    ) -> None:
        cleaned = tuple(p for p in passwords if p)
        if not cleaned:
            raise ValueError("at least one non-empty password is required")
        self._passwords = cleaned
        self._max_attempts = max_attempts
        self._window_seconds = window_seconds
        self._lock_seconds = lock_seconds
        self._clock = clock
        self._attempts: dict[int, _Attempt] = {}

    def is_locked(self, user_id: int) -> bool:
        attempt = self._attempts.get(user_id)
        if attempt is None:
            return False
        return attempt.locked_until > self._clock()

    def check(self, user_id: int, candidate: str | None) -> bool:
        now = self._clock()
        attempt = self._attempts.setdefault(user_id, _Attempt(window_started=now))

        if attempt.locked_until > now:
            return False
        if attempt.locked_until:
            # Lock expired; start a clean window.
            attempt.failures = 0
            attempt.locked_until = 0.0
            attempt.window_started = now
        elif now - attempt.window_started > self._window_seconds:
            attempt.failures = 0
            attempt.window_started = now

        if candidate and self._matches(candidate):
            self._attempts.pop(user_id, None)
            return True

        attempt.failures += 1
        if attempt.failures >= self._max_attempts:
            attempt.locked_until = now + self._lock_seconds
        return False

    def _matches(self, candidate: str) -> bool:
        # Compare against every configured password without early exit so the
        # number of passwords does not leak through timing.
        candidate_bytes = candidate.encode("utf-8")
        matched = False
        for password in self._passwords:
            if hmac.compare_digest(candidate_bytes, password.encode("utf-8")):
                matched = True
        return matched
