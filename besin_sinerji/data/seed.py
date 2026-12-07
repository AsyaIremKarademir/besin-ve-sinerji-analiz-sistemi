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


FOOD_REQUIRED_KEYS = {"name", "category", "usda_description", "aliases", "portions", "tags", "allergens"}
FOOD_OPTIONAL_KEYS = {"derived_from", "note", "fdc_id", "source_version", "status", "nutrients"}
USDA_SOURCE = "USDA FoodData Central"
DERIVED_SOURCE = "Türetilmiş tahmin"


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


def _seed_food(conn: sqlite3.Connection, record: dict, nutrient_codes: set[str], where: str) -> None:
    nutrients = record.get("nutrients")
    if not nutrients:
        raise SeedError(
            f"{where} ({record['name']}): besin değerleri yok; önce scripts/fetch_usda_foods.py çalıştırın"
        )
    unknown = set(nutrients) - nutrient_codes
    if unknown:
        raise SeedError(f"{where} ({record['name']}): tanınmayan besin ögeleri {sorted(unknown)}")

    food_id = food_repository.upsert_food(
        conn,
        name=record["name"],
        category=record["category"],
        source=USDA_SOURCE if record["usda_description"] else DERIVED_SOURCE,
        source_ref=record.get("fdc_id"),
        source_version=record.get("source_version"),
        note=record.get("note"),
    )
    value_status = record.get("status", "measured")
    for code in nutrient_codes:
        amount = nutrients.get(code)
        food_repository.set_food_nutrient(
            conn,
            food_id,
            code,
            amount,
            status="missing" if amount is None else value_status,
            source_note=None if amount is None else record.get("source_version"),
        )
    food_repository.set_aliases(conn, food_id, record["aliases"])
    food_repository.set_portions(conn, food_id, record["portions"])
    food_repository.set_tags(conn, food_id, record["tags"])
    food_repository.set_allergens(conn, food_id, record["allergens"])


def seed_foods(conn: sqlite3.Connection, path: Path | None = None) -> int:
    path = path or SEED_DIR / "foods.json"
    records = load_json(path)
    nutrient_codes = {n.code for n in food_repository.list_nutrients(conn)}
    if not nutrient_codes:
        raise SeedError("Önce besin ögesi sözlüğü yüklenmeli (seed_nutrients)")
    for i, record in enumerate(records, start=1):
        where = f"{path.name} kayıt {i}"
        _check_keys(record, FOOD_REQUIRED_KEYS, FOOD_OPTIONAL_KEYS, where)
        _seed_food(conn, record, nutrient_codes, where)
    return len(records)
