from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from besin_sinerji.config import SEED_DIR
from besin_sinerji.data import food_repository, rule_repository
from besin_sinerji.data.models import Source

NUTRIENT_KEYS = {"code", "name", "unit", "category"}
SOURCE_REQUIRED_KEYS = {"source_id", "ref_key", "title", "source_type"}
SOURCE_OPTIONAL_KEYS = {"authors", "publisher", "year", "url", "doi", "accessed_at"}


class SeedError(ValueError):
    pass


def load_json(path: Path) -> list[dict]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise SeedError(f"Seed dosyası bulunamadı: {path.name}") from exc
    except json.JSONDecodeError as exc:
        raise SeedError(f"{path.name} geçerli JSON değil: {exc}") from exc
    if not isinstance(data, list):
        raise SeedError(f"{path.name} bir JSON dizisi olmalı")
    return data


def _check_keys(record: dict, required: set[str], optional: set[str], where: str) -> None:
    missing = required - record.keys()
    unknown = record.keys() - required - optional
    if missing:
        raise SeedError(f"{where}: eksik alanlar {sorted(missing)}")
    if unknown:
        raise SeedError(f"{where}: tanınmayan alanlar {sorted(unknown)}")


def seed_nutrients(conn: sqlite3.Connection, path: Path | None = None) -> int:
    path = path or SEED_DIR / "nutrients.json"
    records = load_json(path)
    for i, record in enumerate(records, start=1):
        _check_keys(record, NUTRIENT_KEYS, set(), f"{path.name} kayıt {i}")
        food_repository.upsert_nutrient(conn, **record)
    return len(records)


def seed_sources(conn: sqlite3.Connection, path: Path | None = None) -> int:
    path = path or SEED_DIR / "sources.json"
    records = load_json(path)
    for i, record in enumerate(records, start=1):
        _check_keys(record, SOURCE_REQUIRED_KEYS, SOURCE_OPTIONAL_KEYS, f"{path.name} kayıt {i}")
        rule_repository.upsert_source(conn, Source(**record))
    return len(records)
