from __future__ import annotations

import secrets
import socket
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


def network_address() -> str:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        try:
            probe.connect(("10.255.255.255", 1))
            return probe.getsockname()[0]
        except OSError:
            return "127.0.0.1"
