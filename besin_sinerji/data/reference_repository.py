from __future__ import annotations

import sqlite3

from besin_sinerji.data import food_repository
from besin_sinerji.data.models import NutrientReference


def set_reference(
    conn: sqlite3.Connection,
    nutrient_code: str,
    ref_type: str,
    amount: float,
    unit: str,
    sex: str,
    life_stage: str,
    age_min: int,
    age_max: int | None,
    source_id: int,
    applies_to: str = "total_intake",
    note: str | None = None,
) -> None:
    nutrient = food_repository.get_nutrient(conn, nutrient_code)
    conn.execute(
        "INSERT INTO NutrientReference (nutrient_id, sex, life_stage, age_min, age_max, ref_type, "
        "amount, unit, applies_to, source_id, note) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) "
        "ON CONFLICT (nutrient_id, sex, life_stage, age_min, ref_type) DO UPDATE SET "
        "age_max = excluded.age_max, amount = excluded.amount, unit = excluded.unit, "
        "applies_to = excluded.applies_to, source_id = excluded.source_id, note = excluded.note",
        (
            nutrient.nutrient_id,
            sex,
            life_stage,
            age_min,
            age_max,
            ref_type,
            float(amount),
            unit,
            applies_to,
            source_id,
            note,
        ),
    )


def get_references(
    conn: sqlite3.Connection, sex: str, age: int, life_stage: str = "none"
) -> dict[str, dict[str, NutrientReference]]:
    rows = conn.execute(
        "SELECT r.*, n.code FROM NutrientReference r JOIN Nutrient n ON n.nutrient_id = r.nutrient_id "
        "WHERE r.sex = ? AND r.life_stage = ? AND r.age_min <= ? "
        "AND (r.age_max IS NULL OR r.age_max >= ?) "
        "ORDER BY n.nutrient_id, r.ref_type",
        (sex, life_stage, age, age),
    )
    result: dict[str, dict[str, NutrientReference]] = {}
    for row in rows:
        result.setdefault(row["code"], {})[row["ref_type"]] = NutrientReference.from_row(row)
    return result


def count_references(conn: sqlite3.Connection) -> int:
    return conn.execute("SELECT COUNT(*) FROM NutrientReference").fetchone()[0]
