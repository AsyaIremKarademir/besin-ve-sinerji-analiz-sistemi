from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterable

from besin_sinerji.data.errors import NotFoundError
from besin_sinerji.data.models import InteractionRule, Source
from besin_sinerji.data.schema import (
    ACTIVITY_LEVELS,
    DIET_PATTERNS,
    FOOD_TAGS,
    GOALS,
    LIFE_STAGES,
    SEXES,
)

PROFILE_CHOICES = {
    "sex": SEXES,
    "life_stage": LIFE_STAGES,
    "diet_pattern": DIET_PATTERNS,
    "goal": GOALS,
    "activity_level": ACTIVITY_LEVELS,
}
RULE_FIELDS = (
    "rule_id",
    "component_a",
    "component_b",
    "direction",
    "type_label",
    "scope",
    "trigger_condition",
    "condition_text",
    "effect_text",
    "limitation_text",
    "suggestion_text",
    "evidence_level",
    "version",
)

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


def validate_condition(condition: object, nutrient_codes: Iterable[str]) -> None:
    codes = set(nutrient_codes)

    def check(node: object, path: str) -> None:
        if not isinstance(node, dict) or len(node) == 0:
            raise ValueError(f"{path}: koşul boş olmayan bir nesne olmalı")
        if "all" in node or "any" in node:
            key = "all" if "all" in node else "any"
            items = node[key]
            if set(node) != {key} or not isinstance(items, list) or not items:
                raise ValueError(f"{path}.{key}: boş olmayan bir liste bekleniyor")
            for i, item in enumerate(items):
                check(item, f"{path}.{key}[{i}]")
        elif "tag" in node:
            if set(node) != {"tag"} or node["tag"] not in FOOD_TAGS:
                raise ValueError(f"{path}: geçersiz etiket {node.get('tag')!r}")
        elif "nutrient" in node:
            if not set(node) <= {"nutrient", "min"} or node["nutrient"] not in codes:
                raise ValueError(f"{path}: geçersiz besin ögesi koşulu {node!r}")
            if "min" in node and not (isinstance(node["min"], (int, float)) and node["min"] > 0):
                raise ValueError(f"{path}: 'min' pozitif bir sayı olmalı")
        elif "profile" in node:
            field = node["profile"]
            if field == "age":
                if not set(node) <= {"profile", "min", "max"} or len(node) == 1:
                    raise ValueError(f"{path}: yaş koşulu 'min' veya 'max' içermeli")
            elif field in PROFILE_CHOICES:
                values = node.get("in")
                if set(node) != {"profile", "in"} or not values or not set(values) <= set(PROFILE_CHOICES[field]):
                    raise ValueError(f"{path}: geçersiz profil değeri {values!r}")
            else:
                raise ValueError(f"{path}: bilinmeyen profil alanı {field!r}")
        elif "health_context_any" in node:
            words = node["health_context_any"]
            if set(node) != {"health_context_any"} or not words or not all(isinstance(w, str) and w.strip() for w in words):
                raise ValueError(f"{path}: anahtar kelime listesi boş olamaz")
        else:
            raise ValueError(f"{path}: tanınmayan koşul {sorted(node)}")

    check(condition, "trigger_condition")


def upsert_rule(conn: sqlite3.Connection, rule: InteractionRule) -> str:
    values = {field: getattr(rule, field) for field in RULE_FIELDS}
    values["trigger_condition"] = json.dumps(rule.trigger_condition, ensure_ascii=False)
    columns = ", ".join(values)
    placeholders = ", ".join("?" for _ in values)
    updates = ", ".join(f"{f} = excluded.{f}" for f in RULE_FIELDS if f != "rule_id")
    conn.execute(
        f"INSERT INTO InteractionRule ({columns}) VALUES ({placeholders}) "
        f"ON CONFLICT (rule_id) DO UPDATE SET {updates}, status = 'review', reviewed_at = NULL",
        tuple(values.values()),
    )
    conn.execute("DELETE FROM RuleSource WHERE rule_id = ?", (rule.rule_id,))
    conn.executemany(
        "INSERT INTO RuleSource (rule_id, source_id) VALUES (?, ?)",
        [(rule.rule_id, source_id) for source_id in rule.source_ids],
    )
    if rule.status != "review":
        conn.execute(
            "UPDATE InteractionRule SET status = ?, reviewed_at = ? WHERE rule_id = ?",
            (rule.status, rule.reviewed_at, rule.rule_id),
        )
    return rule.rule_id


def _rule_from_row(conn: sqlite3.Connection, row: sqlite3.Row) -> InteractionRule:
    sources = conn.execute(
        "SELECT source_id FROM RuleSource WHERE rule_id = ? ORDER BY source_id", (row["rule_id"],)
    )
    return InteractionRule(
        rule_id=row["rule_id"],
        component_a=row["component_a"],
        component_b=row["component_b"],
        direction=row["direction"],
        type_label=row["type_label"],
        scope=row["scope"],
        trigger_condition=json.loads(row["trigger_condition"]),
        condition_text=row["condition_text"],
        effect_text=row["effect_text"],
        evidence_level=row["evidence_level"],
        status=row["status"],
        version=row["version"],
        limitation_text=row["limitation_text"],
        suggestion_text=row["suggestion_text"],
        reviewed_at=row["reviewed_at"],
        source_ids=tuple(r["source_id"] for r in sources),
    )


def get_rule(conn: sqlite3.Connection, rule_id: str) -> InteractionRule:
    row = conn.execute("SELECT * FROM InteractionRule WHERE rule_id = ?", (rule_id,)).fetchone()
    if row is None:
        raise NotFoundError("Kural", rule_id)
    return _rule_from_row(conn, row)


def list_rules(conn: sqlite3.Connection, status: str | None = "active") -> list[InteractionRule]:
    if status is None:
        rows = conn.execute("SELECT * FROM InteractionRule")
    else:
        rows = conn.execute("SELECT * FROM InteractionRule WHERE status = ?", (status,))
    rules = [_rule_from_row(conn, r) for r in rows]
    return sorted(rules, key=lambda r: int(r.rule_id[1:]))
