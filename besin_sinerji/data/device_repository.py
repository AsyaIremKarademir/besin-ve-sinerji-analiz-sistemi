from __future__ import annotations

import hashlib
import secrets
import sqlite3

from besin_sinerji.data.errors import NotFoundError

TOKEN_BYTES = 32


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def register(conn: sqlite3.Connection, day: str, daily_limit: int) -> str | None:
    token = secrets.token_urlsafe(TOKEN_BYTES)
    added = conn.execute(
        "INSERT INTO Device (token_hash, created_day) SELECT ?, ? "
        "WHERE (SELECT COUNT(*) FROM Device WHERE created_day = ?) < ?",
        (_hash(token), day, day, daily_limit),
    ).rowcount
    return token if added else None


def find(conn: sqlite3.Connection, token: str) -> int | None:
    row = conn.execute("SELECT device_id FROM Device WHERE token_hash = ?", (_hash(token.strip()),)).fetchone()
    return row["device_id"] if row else None


def profile_ids(conn: sqlite3.Connection, device_id: int) -> set[int]:
    rows = conn.execute("SELECT user_id FROM DeviceProfile WHERE device_id = ?", (device_id,))
    return {r["user_id"] for r in rows}


def own(conn: sqlite3.Connection, device_id: int, user_id: int) -> None:
    conn.execute("INSERT INTO DeviceProfile (user_id, device_id) VALUES (?, ?)", (user_id, device_id))


def require_owner(conn: sqlite3.Connection, device_id: int, user_id: int) -> None:
    row = conn.execute(
        "SELECT 1 FROM DeviceProfile WHERE user_id = ? AND device_id = ?", (user_id, device_id)
    ).fetchone()
    if row is None:
        raise NotFoundError("Profil", user_id)


def requests_on(conn: sqlite3.Connection, device_id: int, kind: str, day: str) -> int:
    row = conn.execute(
        "SELECT requests FROM DeviceRequestCount WHERE device_id = ? AND kind = ? AND day = ?", (device_id, kind, day)
    ).fetchone()
    return row["requests"] if row else 0


def total_requests_on(conn: sqlite3.Connection, kind: str, day: str) -> int:
    return conn.execute(
        "SELECT COALESCE(SUM(requests), 0) FROM DeviceRequestCount WHERE kind = ? AND day = ?", (kind, day)
    ).fetchone()[0]


def reserve_request(
    conn: sqlite3.Connection, device_id: int, kind: str, day: str, device_limit: int, total_limit: int
) -> bool:
    if device_limit < 1:
        return False
    changed = conn.execute(
        "INSERT INTO DeviceRequestCount (device_id, kind, day, requests) "
        "SELECT ?, ?, ?, 1 WHERE (SELECT COALESCE(SUM(requests), 0) FROM DeviceRequestCount WHERE kind = ? AND day = ?) < ? "
        "ON CONFLICT (device_id, kind, day) DO UPDATE SET requests = requests + 1 WHERE requests < ?",
        (device_id, kind, day, kind, day, total_limit, device_limit),
    ).rowcount
    return changed > 0
