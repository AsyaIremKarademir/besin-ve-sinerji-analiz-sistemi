from __future__ import annotations

import sqlite3

from besin_sinerji.data.errors import NotFoundError
from besin_sinerji.data.models import Source

SOURCE_FIELDS = (
    "source_id",
    "ref_key",
    "title",
    "authors",
    "publisher",
    "year",
    "url",
    "doi",
    "source_type",
    "accessed_at",
)


def upsert_source(conn: sqlite3.Connection, source: Source) -> int:
    values = {field: getattr(source, field) for field in SOURCE_FIELDS}
    columns = ", ".join(values)
    placeholders = ", ".join("?" for _ in values)
    updates = ", ".join(f"{f} = excluded.{f}" for f in SOURCE_FIELDS if f != "source_id")
    conn.execute(
        f"INSERT INTO Source ({columns}) VALUES ({placeholders}) "
        f"ON CONFLICT (source_id) DO UPDATE SET {updates}",
        tuple(values.values()),
    )
    return source.source_id


def get_source(conn: sqlite3.Connection, source_id: int) -> Source:
    row = conn.execute("SELECT * FROM Source WHERE source_id = ?", (source_id,)).fetchone()
    if row is None:
        raise NotFoundError("Kaynak", source_id)
    return Source.from_row(row)


def get_source_by_key(conn: sqlite3.Connection, ref_key: str) -> Source:
    row = conn.execute("SELECT * FROM Source WHERE ref_key = ?", (ref_key,)).fetchone()
    if row is None:
        raise NotFoundError("Kaynak", ref_key)
    return Source.from_row(row)


def list_sources(conn: sqlite3.Connection) -> list[Source]:
    return [Source.from_row(r) for r in conn.execute("SELECT * FROM Source ORDER BY source_id")]
