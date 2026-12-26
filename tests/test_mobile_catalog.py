from __future__ import annotations

import sqlite3

import pytest

from besin_sinerji.data.db import connect
from besin_sinerji.data.schema import table_names
from besin_sinerji.data.seed import seed_version
from scripts.build_mobile_catalog import (
    CATALOG_PATH,
    FACTS_PATH,
    USER_TABLES,
    VERSION_PATH,
    build_catalog,
    facts_source,
    version_source,
)

REBUILD = "Seed verisi değişti: python scripts/build_mobile_catalog.py çalıştırılmalı"


@pytest.fixture(scope="module")
def shipped():
    conn = sqlite3.connect(f"{CATALOG_PATH.as_uri()}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    yield conn
    conn.close()


def test_catalog_has_current_seed_version(shipped):
    assert shipped.execute("PRAGMA user_version").fetchone()[0] == seed_version(), REBUILD
    assert VERSION_PATH.read_text(encoding="utf-8") == version_source(), REBUILD


def test_food_facts_are_current():
    assert FACTS_PATH.read_text(encoding="utf-8") == facts_source(), REBUILD


def test_catalog_has_no_user_tables(shipped):
    assert table_names(shipped).isdisjoint(USER_TABLES)


def test_catalog_is_intact(shipped):
    assert shipped.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    assert shipped.execute("PRAGMA foreign_key_check").fetchall() == []


def test_catalog_matches_fresh_seed(shipped, tmp_path):
    path = tmp_path / "taze.db"
    build_catalog(path)
    fresh = connect(path)
    try:
        assert table_names(shipped) == table_names(fresh)
        for table in sorted(table_names(fresh)):
            query = f"SELECT * FROM {table}"
            expected = sorted(map(repr, map(tuple, fresh.execute(query))))
            actual = sorted(map(repr, map(tuple, shipped.execute(query))))
            assert actual == expected, f"{table}: {REBUILD}"
    finally:
        fresh.close()
