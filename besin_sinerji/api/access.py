from __future__ import annotations

import secrets
import socket
import threading
import time
from collections import deque
from collections.abc import Callable
from pathlib import Path

from besin_sinerji.config import PROJECT_ROOT

KEY_FILE = PROJECT_ROOT / "data" / "api_key.txt"
KEY_ALPHABET = "abcdefghjkmnpqrstuvwxyz23456789"
KEY_LENGTH = 12


def load_access_key(path: Path = KEY_FILE) -> str:
    if path.exists():
        key = path.read_text(encoding="utf-8").strip()
        if len(key) >= KEY_LENGTH:
            return key
    key = "".join(secrets.choice(KEY_ALPHABET) for _ in range(KEY_LENGTH))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(key + "\n", encoding="utf-8")
    return key


def key_matches(expected: str, given: str | None) -> bool:
    return bool(given) and secrets.compare_digest(expected.encode(), given.strip().encode())


class RateLimiter:
    def __init__(self, limit: int, seconds: float = 60.0, clock: Callable[[], float] = time.monotonic) -> None:
        self.limit = limit
        self.seconds = seconds
        self._clock = clock
        self._calls: dict[int, deque[float]] = {}
        self._lock = threading.Lock()

    def allow(self, key: int) -> bool:
        now = self._clock()
        with self._lock:
            for other in [k for k, calls in self._calls.items() if calls[-1] <= now - self.seconds]:
                del self._calls[other]
            calls = self._calls.setdefault(key, deque())
            while calls and calls[0] <= now - self.seconds:
                calls.popleft()
            if len(calls) >= self.limit:
                return False
            calls.append(now)
            return True


def network_address() -> str:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        try:
            probe.connect(("10.255.255.255", 1))
            return probe.getsockname()[0]
        except OSError:
            return "127.0.0.1"
