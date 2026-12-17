from __future__ import annotations

import sqlite3
from collections.abc import Iterable, Mapping

from besin_sinerji.data.models import Condition, ConditionRule, FoodLabelTag, LabelThreshold


def upsert_label_tag(conn: sqlite3.Connection, code: str, name: str, kind: str, source_id: int | None) -> None:
    conn.execute(
        "INSERT INTO LabelTag (code, name, kind, source_id) VALUES (?, ?, ?, ?) "
        "ON CONFLICT (code) DO UPDATE SET name = excluded.name, kind = excluded.kind, source_id = excluded.source_id",
        (code, name, kind, source_id),
    )


def label_tag_names(conn: sqlite3.Connection) -> dict[str, str]:
    return {r["code"]: r["name"] for r in conn.execute("SELECT code, name FROM LabelTag")}


def label_tag_sources(conn: sqlite3.Connection) -> dict[str, int]:
    rows = conn.execute("SELECT code, source_id FROM LabelTag WHERE source_id IS NOT NULL")
    return {r["code"]: r["source_id"] for r in rows}


def upsert_threshold(conn: sqlite3.Connection, threshold: LabelThreshold) -> None:
    conn.execute(
        "INSERT INTO LabelThreshold (code, name, high_above, portion_high_above, low_max, source_id) "
        "VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT (code) DO UPDATE SET name = excluded.name, "
        "high_above = excluded.high_above, portion_high_above = excluded.portion_high_above, "
        "low_max = excluded.low_max, source_id = excluded.source_id",
        (
            threshold.code,
            threshold.name,
            threshold.high_above,
            threshold.portion_high_above,
            threshold.low_max,
            threshold.source_id,
        ),
    )


def list_thresholds(conn: sqlite3.Connection) -> dict[str, LabelThreshold]:
    return {r["code"]: LabelThreshold(**dict(r)) for r in conn.execute("SELECT * FROM LabelThreshold")}


def upsert_condition(conn: sqlite3.Connection, condition: Condition) -> None:
    conn.execute(
        "INSERT INTO HealthCondition (code, name, kind, summary) VALUES (?, ?, ?, ?) "
        "ON CONFLICT (code) DO UPDATE SET name = excluded.name, kind = excluded.kind, summary = excluded.summary",
        (condition.code, condition.name, condition.kind, condition.summary),
    )
    conn.execute("DELETE FROM ConditionAlias WHERE condition_code = ?", (condition.code,))
    conn.executemany(
        "INSERT INTO ConditionAlias (condition_code, alias) VALUES (?, ?)",
        [(condition.code, alias) for alias in condition.aliases],
    )
    conn.execute("DELETE FROM ConditionRule WHERE condition_code = ?", (condition.code,))
    for rule in condition.rules:
        conn.execute(
            "INSERT INTO ConditionRule (rule_id, condition_code, target_type, level, message, source_id, evidence) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (rule.rule_id, condition.code, rule.target_type, rule.level, rule.message, rule.source_id, rule.evidence),
        )
        conn.executemany(
            "INSERT INTO ConditionRuleTarget (rule_id, target) VALUES (?, ?)",
            [(rule.rule_id, target) for target in rule.targets],
        )


def list_conditions(conn: sqlite3.Connection) -> list[Condition]:
    aliases: dict[str, list[str]] = {}
    for r in conn.execute("SELECT condition_code, alias FROM ConditionAlias ORDER BY rowid"):
        aliases.setdefault(r["condition_code"], []).append(r["alias"])
    targets: dict[str, list[str]] = {}
    for r in conn.execute("SELECT rule_id, target FROM ConditionRuleTarget ORDER BY rowid"):
        targets.setdefault(r["rule_id"], []).append(r["target"])
    rules: dict[str, list[ConditionRule]] = {}
    for r in conn.execute("SELECT * FROM ConditionRule ORDER BY rowid"):
        rules.setdefault(r["condition_code"], []).append(
            ConditionRule(
                rule_id=r["rule_id"],
                target_type=r["target_type"],
                targets=tuple(targets.get(r["rule_id"], ())),
                level=r["level"],
                message=r["message"],
                source_id=r["source_id"],
                evidence=r["evidence"],
            )
        )
    return [
        Condition(
            code=r["code"],
            name=r["name"],
            kind=r["kind"],
            summary=r["summary"],
            aliases=tuple(aliases.get(r["code"], ())),
            rules=tuple(rules.get(r["code"], ())),
        )
        for r in conn.execute("SELECT * FROM HealthCondition ORDER BY rowid")
    ]


def replace_food_label_tags(conn: sqlite3.Connection, tags: Mapping[int, Iterable[FoodLabelTag]]) -> int:
    conn.execute("DELETE FROM FoodLabelTag")
    rows = [(food_id, t.tag, t.certainty, t.share) for food_id, items in tags.items() for t in items]
    conn.executemany("INSERT INTO FoodLabelTag (food_id, tag, certainty, share) VALUES (?, ?, ?, ?)", rows)
    return len(rows)


def get_food_label_tags(conn: sqlite3.Connection, food_ids: Iterable[int]) -> dict[int, dict[str, FoodLabelTag]]:
    ids = sorted(set(food_ids))
    result: dict[int, dict[str, FoodLabelTag]] = {food_id: {} for food_id in ids}
    if not ids:
        return result
    marks = ", ".join("?" for _ in ids)
    rows = conn.execute(f"SELECT food_id, tag, certainty, share FROM FoodLabelTag WHERE food_id IN ({marks})", ids)
    for r in rows:
        result[r["food_id"]][r["tag"]] = FoodLabelTag(r["tag"], r["certainty"], r["share"])
    return result
